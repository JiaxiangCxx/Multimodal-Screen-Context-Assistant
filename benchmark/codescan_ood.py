"""Out-of-distribution test episodes built from real VS Code screenshots (CodeSCAN).

CodeSCAN (Naumann et al., VISAPP 2025; academic research use only) contains real
screenshots of Visual Studio Code with ~100 themes, 25 fonts and varied layouts, and
pixel-exact boxes for every visible code line (``lines_data``). Each episode here uses
the screenshots of one repository as the screen history:

* one visible line of one screenshot is chosen as the cause and the matching Python or
  Node.js error is rendered in a terminal frame (the query), exactly as in
  ScreenSense-Bench;
* the other files of the same repository are the distractor frames (frames that show
  the error's token are dropped so labels stay unambiguous);
* the cause box is CodeSCAN's line box (from the first non-space character), so OCR
  plays no part in labelling.

Only the query terminal is rendered; every candidate frame is a real screenshot.

    python -m benchmark.codescan_ood --codescan external/codescan/codescan \
        --out benchmark_ood/codescan --per-type 50
"""

from __future__ import annotations

import argparse
import json
import random
import re
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from benchmark.common import iou
from benchmark.generate_bench import ROOTS, Renderer, _frame, available_fonts, typo

OCCLUDERS = {"find_widget", "suggestion_widget", "command_pallet", "dialog_box"}
NODE_BUILTINS = {"fs", "path", "http", "https", "url", "util", "os", "events", "stream",
                 "crypto", "child_process", "assert", "buffer", "net", "zlib", "readline",
                 "querystring", "cluster", "dns", "tls", "vm", "module", "process", "timers"}
FILE_EXT = (r"csv|json|txt|ya?ml|ini|cfg|toml|db|sqlite3?|pkl|pickle|png|jpe?g|log|xml|html?"
            r"|md|npy|npz|h5|hdf5|pt|pth|zip|gz|tsv|xlsx?|parquet|conf|env|bin|wav|mp3|mp4")
RE_IMPORT = re.compile(r"^\s*(?:import\s+([A-Za-z_]\w*)|from\s+([A-Za-z_]\w*)[\w.]*\s+import\s)")
RE_FILE = re.compile(r"""(["'])([\w.~/\\-]*\.(?:""" + FILE_EXT + r"""))\1""")
RE_KEY = re.compile(r"""\[\s*(["'])([A-Za-z_][\w-]{2,})\1\s*\]""")
RE_ASSIGN = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]{3,})\s*(?::[^=]+)?=(?!=)")
RE_SELF = re.compile(r"^\s*self\.([A-Za-z_][A-Za-z0-9_]{3,})\s*(?::[^=]+)?=(?!=)")
RE_REQUIRE = re.compile(r"""require\(\s*(["'])([^"']+)\1\s*\)""")
RE_ESM = re.compile(r"""^\s*import\s.*\sfrom\s+(["'])([^"']+)\1""")

PY_TYPES = ["missing_module", "missing_file", "key_error", "name_error", "attribute_error"]


# ------------------------------------------------------------------ samples --

def load_sample(folder):
    ann = json.loads((folder / "annotations.json").read_text())
    cats = {int(k): v for k, v in ann["categories"].items()}
    image = ann["images"][0]
    width, height = image["width"], image["height"]
    occluders = [a["bbox"] for a in ann["annotations"] if cats.get(a["category_id"]) in OCCLUDERS]
    lines = []
    for grid in (a for a in ann["annotations"] if cats.get(a["category_id"]) == "coding_grid"):
        gx, gy, gw, gh = grid["bbox"]
        for ld in grid.get("lines_data") or []:
            text = ld["text"]
            if not text.strip() or "\t" in text:
                continue
            cw = ld["character_width"]
            lead = len(text) - len(text.lstrip(" "))
            x0 = ld["x"] + lead * cw
            x1 = min(ld["x"] + ld["code_width"], gx + gw)
            y0, h = ld["y"], ld["height"]
            if x1 - x0 < 2 * cw or y0 < gy or y0 + h > min(gy + gh, height):
                continue
            box = [round(x0), y0, round(x1 - x0), h]
            if any(iou(box, o) > 0 or _inside(box, o) for o in occluders):
                continue
            # number of characters actually visible on this row
            visible_chars = int((x1 - ld["x"]) / cw)
            lines.append({"text": text, "box": box, "cw": cw, "x": ld["x"],
                          "visible": text[:visible_chars]})
    try:
        info = json.loads((folder / "info.json").read_text())
        config = info.get("config", {})
    except (OSError, ValueError):
        config = {}
    return {"dir": folder, "repo": folder.parent.name, "file": folder.name.replace("~", "/"),
            "size": [width, height], "lines": lines,
            "source": (folder / "source.txt").read_text(errors="ignore").splitlines(),
            "font": config.get("font"), "theme": config.get("theme") or config.get("user_settings", {}).get("workbench.colorTheme")}


def _inside(box, outer):
    x, y, w, h = box
    ox, oy, ow, oh = outer
    return ox <= x + w / 2 <= ox + ow and oy <= y + h / 2 <= oy + oh


def word_in(token, text, attribute=False):
    before = r"(?<![\w])" if attribute else r"(?<![\w.])"
    return re.search(before + re.escape(token) + r"(?![\w])", text) is not None


def visible_text(sample):
    return "\n".join(l["visible"] for l in sample["lines"])


# ------------------------------------------------------------------ targets --

def targets(sample, language):
    """Yield (error_type, line, token, extra) for lines that can cause an error."""
    stdlib = set(getattr(sys, "stdlib_module_names", ())) | {"__future__"}
    for line in sample["lines"]:
        text = line["visible"]
        if language == "javascript":
            for rx in (RE_REQUIRE, RE_ESM):
                m = rx.search(text)
                if m:
                    mod = m.group(2)
                    head = mod.split("/")[0].replace("node:", "")
                    if head not in NODE_BUILTINS and not mod.startswith("node:"):
                        yield "node_module", line, mod, {"esm": rx is RE_ESM}
            continue
        m = RE_IMPORT.match(text)
        if m:
            top = m.group(1) or m.group(2)
            if top not in stdlib:
                yield "missing_module", line, top, {}
        for m in RE_FILE.finditer(text):
            yield "missing_file", line, m.group(2), {}
        for m in RE_KEY.finditer(text):
            yield "key_error", line, m.group(2), {}
        m = RE_SELF.match(text)
        if m:
            cls = enclosing_class(sample, line["text"])
            if cls:
                yield "attribute_error", line, m.group(1), {"cls": cls}
        elif RE_ASSIGN.match(text):
            name = RE_ASSIGN.match(text).group(1)
            if not (name.startswith("__") or name in {"self", "None", "True", "False"}):
                yield "name_error", line, name, {}


def enclosing_class(sample, line_text):
    src = sample["source"]
    indent = len(line_text) - len(line_text.lstrip(" "))
    for i, s in enumerate(src):
        if s.rstrip() == line_text.rstrip():
            for j in range(i - 1, -1, -1):
                m = re.match(r"^(\s*)class\s+([A-Za-z_]\w*)", src[j])
                if m and len(m.group(1)) < indent:
                    return m.group(2)
            return None
    return None


def unique_in_frame(sample, line, token, attribute=False):
    hits = [l for l in sample["lines"] if word_in(token, l["visible"], attribute)]
    return len(hits) == 1 and hits[0] is line


# ------------------------------------------------------------------- errors --

def error_block(error_type, sample, line, token, extra, rng):
    """Return (command, output_lines, error_message) in the format of the real tool."""
    repo = sample["repo"].split("~")[-1]
    path = sample["file"]
    root = rng.choice(ROOTS[:2] + ROOTS[3:])  # posix roots for posix-looking tracebacks
    stem = Path(path).name
    if error_type == "node_module":
        cmd = f"node {path}"
        full = f"{root}/{repo}/{path}"
        if extra["esm"]:
            msg = f"Error [ERR_MODULE_NOT_FOUND]: Cannot find package '{token}' imported from {full}"
            out = ["node:internal/modules/esm/resolve:854", "  throw new ERR_MODULE_NOT_FOUND(packageName, "
                   "fileURLToPath(base), null);", "        ^", "", msg,
                   "    at packageResolve (node:internal/modules/esm/resolve:854:9)",
                   "  code: 'ERR_MODULE_NOT_FOUND'"]
        else:
            msg = f"Error: Cannot find module '{token}'"
            out = ["node:internal/modules/cjs/loader:1228", "  throw err;", "  ^", "", msg,
                   "Require stack:", f"- {full}",
                   "    at Module._resolveFilename (node:internal/modules/cjs/loader:1225:15)",
                   "  code: 'MODULE_NOT_FOUND',"]
        return cmd, out, msg
    cmd = f"python {path}" if path.endswith(".py") else f"python -m {repo}"
    out = ["Traceback (most recent call last):"]
    out += _frame(root, repo, "main.py", rng.randint(8, 60), "<module>", "main()")
    if error_type == "missing_module":
        out += _frame(root, repo, path, rng.randint(1, 30), "<module>", line["text"].strip())
        msg = f"ModuleNotFoundError: No module named '{token}'"
    elif error_type == "missing_file":
        out += _frame(root, repo, "utils/io.py", rng.randint(5, 40), "load",
                      'with open(path, encoding="utf-8") as f:')
        msg = f"FileNotFoundError: [Errno 2] No such file or directory: '{token}'"
    elif error_type == "key_error":
        out += _frame(root, repo, "utils/records.py", rng.randint(5, 40), "lookup",
                      "return record[key]")
        msg = f"KeyError: '{token}'"
    elif error_type == "name_error":
        wrong = typo(token, rng)
        out += _frame(root, repo, stem, rng.randint(20, 200), "run", f"result = handle({wrong})")
        msg = f"NameError: name '{wrong}' is not defined"
        if rng.random() < 0.5:
            msg += f". Did you mean: '{token}'?"
    elif error_type == "attribute_error":
        wrong = typo(token, rng)
        out += _frame(root, repo, stem, rng.randint(20, 200), "run", f"return self.{wrong}")
        msg = f"AttributeError: '{extra['cls']}' object has no attribute '{wrong}'"
        if rng.random() < 0.5:
            msg += f". Did you mean: '{token}'?"
    else:
        raise ValueError(error_type)
    return cmd, out + [msg], msg


# ----------------------------------------------------------------- episodes --

def write_episode(out_root, name, frames, error_image, label_extra, rng):
    session = out_root / "test" / name
    if session.exists():
        shutil.rmtree(session)
    (session / "frames").mkdir(parents=True)
    start = datetime(2026, 11, rng.randint(1, 27), rng.randint(8, 20), rng.randint(0, 59),
                     tzinfo=timezone.utc)
    t, meta, lab = start, [], []
    for i, (src, is_cause, box, desc) in enumerate(frames, 1):
        file = f"frames/frame_{i:06d}.png"
        shutil.copyfile(src, session / file)
        t += timedelta(seconds=rng.choice([2, 3, 5, 8, 13]))
        meta.append({"file": file, "captured_at": t.isoformat()})
        lab.append({"file": file, "is_cause": is_cause, "cause_bbox": box, "kind": "editor",
                    "content": desc})
    file = f"frames/frame_{len(frames) + 1:06d}.png"
    error_image.save(session / file)
    t += timedelta(seconds=rng.choice([3, 5, 8]))
    meta.append({"file": file, "captured_at": t.isoformat()})
    lab.append({"file": file, "is_cause": False, "cause_bbox": None, "kind": "terminal",
                "content": "error"})
    (session / "metadata.json").write_text(json.dumps(
        {"format": "timestamped_png_sequence", "status": "user_stopped",
         "started_at": start.isoformat(), "ended_at": t.isoformat(), "hwnd": 0, "pid": 0,
         "title": "CodeSCAN (real screenshots)", "frames": meta, "interval_seconds": 1.0,
         "frame_count": len(meta), "synthetic": False}, indent=2))
    label = {"episode": name, "split": "test", "error_frame": len(frames), "frames": lab,
             "source": "codescan", **label_extra}
    (session / "bench_label.json").write_text(json.dumps(label, indent=2))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--codescan", type=Path, default=Path("external/codescan/codescan"))
    parser.add_argument("--out", type=Path, default=Path("benchmark_ood/codescan"))
    parser.add_argument("--per-type", type=int, default=50)
    parser.add_argument("--max-distractors", type=int, default=4)
    parser.add_argument("--seed", type=int, default=11)
    args = parser.parse_args()
    fonts = available_fonts()
    rng = random.Random(args.seed)

    repos = {}
    for language, folder in (("python", "Python"), ("javascript", "JavaScript")):
        for d in sorted((args.codescan / folder).glob("*/*")):
            if (d / "annotations.json").is_file() and (d / "img.png").is_file():
                repos.setdefault((language, d.parent.name), []).append(d)
    print(f"repositories: {len(repos)}", flush=True)

    pools = {}
    samples = {}
    for (language, repo), dirs in repos.items():
        loaded = []
        for d in dirs:
            try:
                loaded.append(load_sample(d))
            except (OSError, ValueError, KeyError) as exc:
                print("skip", d, exc)
        samples[(language, repo)] = loaded
        for s in loaded:
            for etype, line, token, extra in targets(s, language):
                if not unique_in_frame(s, line, token, etype == "attribute_error"):
                    continue
                pools.setdefault(etype, []).append((language, repo, s, line, token, extra))
    print({k: len(v) for k, v in pools.items()}, flush=True)

    out_root = args.out
    (out_root / "test").mkdir(parents=True, exist_ok=True)
    manifest = []
    used_frames = set()
    for etype in PY_TYPES + ["node_module"]:
        pool = pools.get(etype, [])
        rng.shuffle(pool)
        made = 0
        for language, repo, s, line, token, extra in pool:
            if made >= args.per_type:
                break
            if str(s["dir"]) in used_frames:
                continue
            siblings = [o for o in samples[(language, repo)] if o is not s]
            distractors = [o for o in siblings
                           if not word_in(token, visible_text(o), etype == "attribute_error")]
            rng.shuffle(distractors)
            distractors = distractors[:args.max_distractors]
            if len(distractors) < 2:
                continue
            frames = [(o["dir"] / "img.png", False, None, o["file"]) for o in distractors]
            frames.insert(rng.randint(0, len(frames)), (s["dir"] / "img.png", True, line["box"], s["file"]))
            cmd, out, msg = error_block(etype, s, line, token, extra, rng)
            r = Renderer(rng, fonts)
            error_image = r.terminal(repo.split("~")[-1], [(cmd, out)], {msg})
            name = f"session_ood_{etype}_{made:03d}"
            write_episode(out_root, name, frames, error_image, {
                "error_type": etype, "language": language, "repo": repo, "cause_file": s["file"],
                "cause_line_text": line["text"].strip(), "token": token, "error_message": msg,
                "command": cmd, "codescan_font": s["font"], "codescan_theme": s["theme"],
                "frame_size": s["size"]}, rng)
            used_frames.add(str(s["dir"]))
            manifest.append({"episode": name, "error_type": etype, "frames": len(frames) + 1})
            made += 1
        print(f"{etype}: {made} episodes", flush=True)
    (out_root / "manifest.json").write_text(json.dumps(
        {"source": "CodeSCAN (Naumann et al., 2025), academic research use only",
         "seed": args.seed, "per_type": args.per_type, "episodes": manifest}, indent=2))
    print(f"episodes: {len(manifest)}, frames: {sum(m['frames'] for m in manifest)}")


if __name__ == "__main__":
    main()
