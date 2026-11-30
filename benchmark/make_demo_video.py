"""Render a short demo video (H.264 MP4) from the episodes exported for the web demo.

    python -m benchmark.make_demo                 # first: exports docs/demo/episodes.js and frames
    python -m benchmark.make_demo_video           # writes docs/demo/screensense_demo.mp4 and a poster PNG

The video is an animated replay of saved predictions on ScreenSense-Bench test episodes (recording ->
error -> what our first-version rules return -> the fine-tuned VLM rewinds and highlights the line), not a
screen recording of the desktop app. Numbers on the summary card are read from the result files.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1280, 720, 15
GREEN, GOLD, INK, MUTED = (0, 80, 53), (164, 150, 101), (16, 24, 32), (91, 102, 112)
BG, PANEL, BLUE, RED, OKC = (246, 247, 246), (255, 255, 255), (31, 111, 235), (180, 35, 24), (26, 127, 55)
TOP = 40
SHOT = (24, TOP, 832, 520)         # x, y, w, h of the large screenshot
SIDE_X, SIDE_W = 884, 372
STRIP_Y = TOP + 520 + 28
LABEL = ""                         # episode label drawn at the top of the side panel
FONT_DIR = Path("/System/Library/Fonts")
CODE_LINE = re.compile(r"^([A-Za-z_][\w.\[\]'\"]*\s*=\s*\S.*|import \S.*|from \S+ import .*|(const|let|var) .*require\(.*)$")


def font(size, bold=False, mono=False):
    if mono:
        return ImageFont.truetype(str(FONT_DIR / "Menlo.ttc"), size)
    name = "Arial Bold.ttf" if bold else "Arial.ttf"
    return ImageFont.truetype(str(FONT_DIR / "Supplemental" / name), size)


def wrap(draw, text, f, width):
    lines = []
    for para in text.split("\n"):
        cur = ""
        for word in para.split(" "):
            trial = (cur + " " + word).strip()
            if draw.textlength(trial, font=f) <= width or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = word
        lines.append(cur)
    return lines


def text_block(draw, x, y, text, f, width, fill=INK, gap=6):
    for line in wrap(draw, text, f, width):
        draw.text((x, y), line, font=f, fill=fill)
        y += f.size + gap
    return y


class Video:
    def __init__(self, path):
        self.w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"avc1"), FPS, (W, H))
        if not self.w.isOpened():
            raise SystemExit("could not open an H.264 video writer")
        self.n = 0

    def hold(self, img, seconds):
        frame = cv2.cvtColor(np.asarray(img.convert("RGB")), cv2.COLOR_RGB2BGR)
        for _ in range(max(1, round(seconds * FPS))):
            self.w.write(frame)
            self.n += 1

    def close(self):
        self.w.release()


def base(title):
    global LABEL
    LABEL = title
    img = Image.new("RGB", (W, H), BG)
    return img, ImageDraw.Draw(img)


def rec(d):
    d.ellipse([W - 104, TOP + 17, W - 90, TOP + 31], fill=RED)
    d.text((W - 84, TOP + 14), "REC", font=font(16, bold=True), fill=RED)


def side(d, heading, body, y=None, mono=None, color=INK):
    d.rounded_rectangle([SIDE_X - 12, TOP, W - 16, TOP + SHOT[3]], radius=12, fill=PANEL, outline=(213, 219, 216))
    d.text((SIDE_X, TOP + 14), LABEL, font=font(15), fill=MUTED)
    y = TOP + 44 if y is None else y
    y = text_block(d, SIDE_X, y, heading, font(24, bold=True), SIDE_W - 12, fill=GREEN) + 8
    if body:
        y = text_block(d, SIDE_X, y, body, font(19), SIDE_W - 12, fill=color) + 8
    if mono:
        y = text_block(d, SIDE_X, y, mono, font(15, mono=True), SIDE_W - 12, fill=INK, gap=4) + 8
    return y


def screenshot(img, frame, crop=None, boxes=()):
    """Paste the frame (optionally a crop of it) into the screenshot area and draw boxes (natural coords)."""
    x0, y0, cw, ch = crop or (0, 0, frame.width, frame.height)
    view = frame.crop((round(x0), round(y0), round(x0 + cw), round(y0 + ch))).resize(SHOT[2:], Image.LANCZOS)
    img.paste(view, SHOT[:2])
    d = ImageDraw.Draw(img, "RGBA")
    sx, sy = SHOT[2] / cw, SHOT[3] / ch
    for b, color in boxes:
        pad = 4
        r = [SHOT[0] + (b[0] - pad - x0) * sx, SHOT[1] + (b[1] - pad - y0) * sy,
             SHOT[0] + (b[0] + b[2] + pad - x0) * sx, SHOT[1] + (b[1] + b[3] + pad - y0) * sy]
        d.rectangle(r, outline=color + (255,), width=4, fill=color + (40,))
    ImageDraw.Draw(img).rectangle([SHOT[0] - 1, SHOT[1] - 1, SHOT[0] + SHOT[2], SHOT[1] + SHOT[3]],
                                  outline=(190, 198, 194), width=1)


def strip(img, thumbs, upto, current=None, picked=None, error_idx=None, labels=()):
    d = ImageDraw.Draw(img)
    tw, th, gap = 132, 82, 12
    x = 24
    y = STRIP_Y
    for i, t in enumerate(thumbs[:upto + 1]):
        img.paste(t, (x, y))
        color = (200, 206, 203)
        if i == error_idx:
            color = RED
        if i == picked:
            color = BLUE
        if i == current:
            color = GOLD
        d.rectangle([x - 3, y - 3, x + tw + 2, y + th + 2], outline=color, width=4 if color != (200, 206, 203) else 1)
        d.text((x, y + th + 4), labels[i], font=font(14), fill=MUTED)
        x += tw + gap + 16


def ease(t):
    return t * t * (3 - 2 * t)


def episode_scenes(v, ep, idx, root, meta):
    frames = [Image.open(root / f["src"]).convert("RGB") for f in ep["frames"]]
    thumbs = [f.resize((132, 82), Image.LANCZOS) for f in frames]
    n = len(frames) - 1                       # error frame index
    labels = [("now" if f["t"] == 0 else f"{abs(f['t'])} s ago") for f in ep["frames"]]
    title = f"Example {idx}: {ep['type_label']}"
    rules, qwen = ep["methods"]["screensense_original"], ep["methods"]["vlm_lora"]

    img, d = base(title)
    screenshot(img, frames[0])
    side(d, title, "ScreenSense records only the windows you approve, about one screenshot per second.")
    strip(img, thumbs, 0, current=0, labels=labels)
    v.hold(img, 2.0)

    for i in range(n):                        # recording
        img, d = base(title)
        screenshot(img, frames[i])
        side(d, "Recording…", f"Screenshot {i + 1}: {ep['frames'][i]['what']}.\nNothing is wrong yet, "
             "and nothing leaves the computer.")
        rec(d)
        strip(img, thumbs, i, current=i, labels=labels)
        v.hold(img, 1.3)

    img, d = base(title)                      # the error
    screenshot(img, frames[n])
    side(d, "The program fails", "The error shows where the program stopped, not where the mistake was made:",
         mono=f"$ {ep['command']}\n{ep['error_message']}")
    strip(img, thumbs, n, current=n, error_idx=n, labels=labels)
    v.hold(img, 3.2)

    img, d = base(title)                      # what our first-version rules say
    screenshot(img, frames[n])
    rule_txt = ("No screenshot found: none of its text templates matches this error."
                if rules["frame"] is None else f"Picks screenshot {rules['frame'] + 1}.")
    side(d, "Our first version: text rules", rule_txt, color=RED if not rules["right_frame"] else OKC)
    strip(img, thumbs, n, current=n, error_idx=n, labels=labels)
    v.hold(img, 2.6)

    p = qwen["frame"]                         # rewind, one step at a time
    for i in range(n - 1, p - 1, -1):
        img, d = base(title)
        screenshot(img, frames[i])
        side(d, "Fine-tuned Qwen-VL looks back", "For every earlier screenshot it answers: does this show the "
             "line that caused the error?")
        strip(img, thumbs, n, current=i, error_idx=n, labels=labels)
        v.hold(img, 0.45)

    f = ep["frames"][p]
    boxes = [(qwen["box"], BLUE)] if qwen["box"] else []
    img, d = base(title)
    screenshot(img, frames[p], boxes=boxes)
    side(d, f"Found: screenshot {p + 1}", f"{f['what']}, {abs(f['t'])} s before the error. "
         "The causing line is highlighted:", mono=qwen["copied"] or ep["cause_line"])
    strip(img, thumbs, n, current=p, picked=p, error_idx=n, labels=labels)
    v.hold(img, 2.4)

    if qwen["box"]:                           # zoom into the line
        fw, fh = frames[p].size
        b = qwen["box"]
        rw = min(fw, max(b[2] + 360, 620))
        rh = rw * SHOT[3] / SHOT[2]
        tx = max(0, min(fw - rw, b[0] + b[2] / 2 - rw / 2))
        ty = max(0, min(fh - rh, b[1] + b[3] / 2 - rh / 2))
        steps = round(1.2 * FPS)
        for k in range(1, steps + 1):
            a = ease(k / steps)
            crop = (a * tx, a * ty, fw + a * (rw - fw), fh + a * (rh - fh))
            img, d = base(title)
            screenshot(img, frames[p], crop=crop, boxes=boxes)
            side(d, f"Found: screenshot {p + 1}", f"{f['what']}, {abs(f['t'])} s before the error. "
                 "The causing line is highlighted:", mono=qwen["copied"] or ep["cause_line"])
            strip(img, thumbs, n, current=p, picked=p, error_idx=n, labels=labels)
            v.hold(img, 1 / FPS)
        side(d, "The mistake, found", f"The error came from this line, typed {abs(f['t'])} s earlier:",
             mono=ep["cause_line"])
        v.hold(img, 3.0)
    else:
        rw = None

    x = ep.get("explanation")                 # Step 2: the app's AI analysis, answer saved by demo_explain
    if x:
        crop = (tx, ty, rw, rh) if rw else None
        img, d = base(title)
        screenshot(img, frames[p], crop=crop, boxes=boxes)
        api = "the Claude API" if x["model"].startswith("claude") else "the OpenAI API"
        pretty = {"claude-opus-5-5": "Claude Opus 5.5"}.get(x["model"], x["model"].split("-2025")[0])
        y = side(d, "Step 2 (optional): how to fix it", "Only if the user asks and approves, ScreenSense sends "
                 f"this screenshot and its text to {api} ({pretty}).")
        d.rounded_rectangle([SIDE_X, y + 8, SIDE_X + 290, y + 52], radius=8, fill=GREEN)
        d.text((SIDE_X + 18, y + 19), "Approve Selected Evidence", font=font(17, bold=True), fill=(255, 255, 255))
        strip(img, thumbs, n, current=p, picked=p, error_idx=n, labels=labels)
        v.hold(img, 3.0)

        answer = "\n".join(l.rstrip() for l in x["answer"].replace("**", "").replace("`", "").splitlines()
                           if l.strip())
        img, d = base(title)
        sx, sy, sw, sh = SHOT
        d.rounded_rectangle([sx, sy, sx + sw, sy + sh], radius=12, fill=PANEL, outline=(213, 219, 216))
        d.text((sx + 28, sy + 22), "AI explanation", font=font(26, bold=True), fill=GREEN)
        d.text((sx + 28, sy + 58), f"{x['model']} · answer to the user's question, with the approved screenshot",
               font=font(15), fill=MUTED)
        for size in (23, 21, 19, 17, 15):
            if len(wrap(d, answer, font(size), sw - 56)) * (size + 8) + 24 <= sh - 120:
                break
        y = sy + 100
        for line in answer.splitlines():
            if CODE_LINE.match(line.strip()):      # the corrected line: monospace on a green tint
                y += 10
                f = font(size - 2, mono=True)
                d.rounded_rectangle([sx + 22, y - 4, sx + sw - 22, y + size + 6], radius=6, fill=(225, 240, 231))
                d.text((sx + 32, y), line.strip(), font=f, fill=GREEN)
                y += size + 18
            else:
                y = text_block(d, sx + 28, y, line, font(size), sw - 56, gap=8)
        side(d, "Step 2: the answer", "The cause and the corrected line, from the app's own request code "
             "(src/ai_request.py). Generated once and saved for this demo.")
        strip(img, thumbs, n, current=p, picked=p, error_idx=n, labels=labels)
        v.hold(img, min(10.0, max(5.0, 3.0 + 0.07 * len(answer.split()))))


def summary_card(v, meta, ondev, ood):
    by = {m["key"]: m for m in meta["methods"]}
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 64], fill=GREEN)
    d.text((24, 17), "ScreenSense", font=font(26, bold=True), fill=(255, 255, 255))
    d.text((200, 22), "Results", font=font(20), fill=(220, 232, 226))
    rows = [
        ("On our 72 test episodes", f"Our first-version rules: {by['screensense_original']['top1']}% right screenshot. "
         f"Fine-tuned Qwen2.5-VL-3B: {by['vlm_lora']['top1']}% right screenshot, "
         f"{by['vlm_lora']['loc']}% right line."),
        ("On real VS Code screenshots", f"{ood['top1']:.1f}% right screenshot, but only {ood['loc']:.1f}% right "
         "line: the boxes come from OCR, which misses many lines on real screens."),
        ("On an 8 GB MacBook", f"Qwen3-VL-2B compressed to 4 bits ({ondev['device']['disk_gb']:.1f} GB): "
         f"{ondev['device_test']['top1']:.1f}% right screenshot, {ondev['device_test']['loc']:.1f}% right line, "
         f"about {ondev['device']['mean_cascade_cached_s']:.0f} s from error to highlighted line."),
    ]
    y = 110
    for head, body in rows:
        d.rounded_rectangle([60, y - 14, W - 60, y + 132], radius=12, fill=PANEL, outline=(213, 219, 216))
        d.text((90, y), head, font=font(28, bold=True), fill=GREEN)
        text_block(d, 90, y + 44, body, font(23), W - 180)
        y += 172
    v.hold(img, 6.5)


def title_card(v, lines, seconds):
    img = Image.new("RGB", (W, H), GREEN)
    d = ImageDraw.Draw(img)
    y = 230
    for text, size, bold, color in lines:
        f = font(size, bold=bold)
        for line in wrap(d, text, f, W - 200):
            d.text(((W - d.textlength(line, font=f)) / 2, y), line, font=f, fill=color)
            y += size + 14
        y += 10
    v.hold(img, seconds)
    return img


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--demo", default="docs/demo")
    p.add_argument("--runs", default="benchmark_runs")
    p.add_argument("--ood", default="benchmark_runs_ood/codescan")
    p.add_argument("--episodes", default="missing_file,type_error", help="error types to show, in order")
    args = p.parse_args()
    demo = Path(args.demo)
    data = json.loads((demo / "episodes.js").read_text().split("=", 1)[1].strip().rstrip(";"))
    ondev = json.loads((Path(args.runs) / "results_ondevice.json").read_text())["qwen3vl2b"]
    ood = json.loads((Path(args.ood) / "results_ood.json").read_text())["vlm_lora"]
    by_type = {e["error_type"]: e for e in data["episodes"] if not e["failure"]}

    out = demo / "screensense_demo.mp4"
    v = Video(out)
    poster = title_card(v, [("ScreenSense", 64, True, (255, 255, 255)),
                            ("Which earlier screenshot caused the error on screen now?", 32, False, (255, 255, 255)),
                            ("Animated replay of test episodes from ScreenSense-Bench, with the predictions our "
                             "models made", 20, False, (220, 232, 226)),
                            ("Group 4 · ITCS 6169/8169 Computer Vision · UNC Charlotte", 20, False, (201, 185, 138))],
                        3.5)
    poster.save(demo / "video_poster.png")
    for k, t in enumerate(args.episodes.split(","), 1):
        episode_scenes(v, by_type[t], k, Path(args.demo).parent, data["meta"])
    summary_card(v, data["meta"], ondev, ood)
    title_card(v, [("Try it yourself", 48, True, (255, 255, 255)),
                   ("Interactive demo: jiaxiangcxx.github.io/Multimodal-Screen-Context-Assistant", 24, False,
                    (255, 255, 255)),
                   ("Code, report and slides: github.com/JiaxiangCxx/Multimodal-Screen-Context-Assistant", 20, False,
                    (220, 232, 226))], 3.5)
    v.close()
    print(f"wrote {out} ({v.n / FPS:.0f} s, {out.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
