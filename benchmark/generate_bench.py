"""ScreenSense-Bench: synthetic GUI error -> cause-frame localization episodes.

Every episode is a ScreenSense recording session (PNG frames + metadata.json in
the exact format the app writes). Somewhere in the timeline an editor frame
shows the line that introduces a bug; the last frame is a terminal showing the
error it causes. Ground truth (bench_label.json) lists, for every frame,
whether the causing line is visible and its pixel bounding box.

    python -m benchmark.generate_bench --out benchmark_data --per-type 40 --seed 7

Rendering uses system monospace fonts (macOS paths are searched first).
"""

from __future__ import annotations

import argparse
import json
import random
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT_CANDIDATES = {
    "Menlo": ["/System/Library/Fonts/Menlo.ttc"],
    "Monaco": ["/System/Library/Fonts/Monaco.ttf"],
    "SF Mono": ["/System/Library/Fonts/SFNSMono.ttf"],
    "PT Mono": ["/System/Library/Fonts/PTMono.ttc"],
    "Courier New": ["/System/Library/Fonts/Supplemental/Courier New.ttf"],
    "Andale Mono": ["/System/Library/Fonts/Supplemental/Andale Mono.ttf"],
    "DejaVu Sans Mono": ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"],
}
UI_FONT_CANDIDATES = [
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]

THEMES = {
    "light": dict(bg="#FFFFFF", fg="#1F2328", gutter="#8C959F", string="#0A3069",
                  keyword="#CF222E", comment="#6E7781", number="#0550AE",
                  chrome="#ECECEC", tab="#F6F8FA", tab_active="#FFFFFF", line="#F6F8FA"),
    "dark": dict(bg="#1E1E1E", fg="#D4D4D4", gutter="#858585", string="#CE9178",
                 keyword="#569CD6", comment="#6A9955", number="#B5CEA8",
                 chrome="#323233", tab="#2D2D2D", tab_active="#1E1E1E", line="#2A2D2E"),
    "solarized": dict(bg="#FDF6E3", fg="#586E75", gutter="#93A1A1", string="#2AA198",
                      keyword="#859900", comment="#93A1A1", number="#D33682",
                      chrome="#EEE8D5", tab="#EEE8D5", tab_active="#FDF6E3", line="#EEE8D5"),
    "monokai": dict(bg="#272822", fg="#F8F8F2", gutter="#75715E", string="#E6DB74",
                    keyword="#F92672", comment="#75715E", number="#AE81FF",
                    chrome="#1E1F1C", tab="#1E1F1C", tab_active="#272822", line="#3E3D32"),
}
TERMINAL_THEMES = {
    "dark": dict(bg="#0C0C0C", fg="#CCCCCC", prompt="#16C60C", error="#E74856"),
    "light": dict(bg="#FFFFFF", fg="#1F2328", prompt="#116329", error="#CF222E"),
    "blue": dict(bg="#012456", fg="#EEEDF0", prompt="#F9F1A5", error="#F48771"),
}
KEYWORDS = {"import", "from", "as", "def", "class", "return", "for", "in", "if", "else",
            "elif", "with", "while", "try", "except", "raise", "self", "None", "True",
            "False", "const", "let", "function", "require", "module", "exports", "await",
            "async", "print", "lambda", "not", "and", "or", "is"}

ERROR_TYPES = ["missing_file", "missing_module", "key_error", "value_error",
               "type_error", "name_error", "attribute_error", "node_module"]


# ----------------------------------------------------------------- helpers --

def typo(word, rng):
    """Return a plausible misspelling of word (always different)."""
    letters = [i for i, c in enumerate(word) if c.isalpha()]
    for _ in range(20):
        kind = rng.choice(["swap", "drop", "double", "vowel"])
        w = list(word)
        i = rng.choice(letters[1:-1] if len(letters) > 3 else letters)
        if kind == "swap" and i + 1 < len(w) and w[i + 1].isalpha():
            w[i], w[i + 1] = w[i + 1], w[i]
        elif kind == "drop":
            del w[i]
        elif kind == "double":
            w.insert(i, w[i])
        else:
            vowels = "aeiou"
            if w[i].lower() in vowels:
                w[i] = rng.choice([v for v in vowels if v != w[i].lower()])
        candidate = "".join(w)
        if candidate != word and candidate.strip("._/"):
            return candidate
    return word + "s"


def find_font(paths):
    for path in paths:
        if Path(path).is_file():
            return path
    return None


def available_fonts():
    fonts = {name: find_font(paths) for name, paths in FONT_CANDIDATES.items()}
    fonts = {k: v for k, v in fonts.items() if v}
    if not fonts:
        raise SystemExit("No monospace font found; install DejaVu Sans Mono or run on macOS.")
    return fonts


# --------------------------------------------------------------- scenarios --

@dataclass
class Scenario:
    error_type: str
    project: str
    files: dict            # filename -> list[str] (code lines)
    cause_file: str
    cause_line: int        # index into files[cause_file]
    command: str
    output: list           # terminal output lines (traceback)
    language: str = "python"
    extra_terminal: list = field(default_factory=list)  # distractor terminal outputs
    doc_terms: list = field(default_factory=list)


PROJECTS = [
    ("StudentAnalytics", "students.csv", "students", "score"),
    ("SalesDashboard", "sales_2024.csv", "orders", "revenue"),
    ("WeatherReport", "weather_data.csv", "readings", "temperature"),
    ("ImageClassifier", "train_labels.csv", "samples", "label"),
    ("InventoryTracker", "inventory.csv", "items", "quantity"),
    ("ClinicScheduler", "appointments.csv", "visits", "duration"),
    ("SensorMonitor", "sensor_log.csv", "records", "voltage"),
    ("LibrarySystem", "books.csv", "books", "rating"),
]
ROOTS = ["/home/alex/projects", "/Users/sam/code", "C:\\Users\\lee\\dev", "/workspace"]


def _path(root, project, name):
    sep = "\\" if root.startswith("C:") else "/"
    return f"{root}{sep}{project}{sep}{name}"


def _frame(root, project, name, line, func, code):
    return [f'  File "{_path(root, project, name)}", line {line}, in {func}', f"    {code}"]


def _filler_config(rng, exclude):
    pool = [("PASS_MARK", "40"), ("SUBJECTS", '["math", "science", "english"]'),
            ("REPORT_TITLE", '"Monthly Report"'), ("DEBUG", "False"), ("SEED", "42"),
            ("OUTPUT_DIR", '"reports/"'), ("LOG_LEVEL", '"INFO"'), ("RETRIES", "3"),
            ("CACHE_TTL", "3600"), ("TIMEZONE", '"UTC"'), ("MAX_ROWS", "5000")]
    rng.shuffle(pool)
    return [f"{k} = {v}" for k, v in pool if k not in exclude][: rng.randint(3, 6)]


def scenario_missing_file(rng, project):
    name, data_file, entity, column = project
    var = rng.choice(["DATA_FILE", "INPUT_PATH", "CSV_PATH", "DATASET_FILE"])
    stem, ext = data_file.rsplit(".", 1)
    wrong = typo(stem, rng) + "." + ext
    config = ["# Configuration", f'{var} = "{wrong}"', ""] + _filler_config(rng, {var})
    cause = 1
    reader = rng.choice(["open", "pandas"])
    if reader == "open":
        loader = ["import csv", f"from config import {var}", "", "",
                  f"def load_{entity}():", f"    {entity} = []", "",
                  f'    with open({var}, "r") as file:', "        reader = csv.DictReader(file)",
                  "        for row in reader:", f"            {entity}.append(row)", "",
                  f"    return {entity}"]
        call = f'with open({var}, "r") as file:'
        line_no = 8
    else:
        loader = ["import pandas as pd", f"from config import {var}", "", "",
                  f"def load_{entity}():", f"    df = pd.read_csv({var})",
                  "    df = df.dropna()", "    return df"]
        call = f"df = pd.read_csv({var})"
        line_no = 6
    main = [f"from data_loader import load_{entity}", "from report import generate_report",
            "", "", "def main():", f'    print("Starting {name}...")',
            f"    {entity} = load_{entity}()", f"    generate_report({entity})", "", "",
            'if __name__ == "__main__":', "    main()"]
    root = rng.choice(ROOTS)
    out = ["Traceback (most recent call last):"]
    out += _frame(root, name, "main.py", 12, "<module>", "main()")
    out += _frame(root, name, "main.py", 7, "main", f"{entity} = load_{entity}()")
    out += _frame(root, name, "data_loader.py", line_no, f"load_{entity}", call)
    out += [f"FileNotFoundError: [Errno 2] No such file or directory: '{wrong}'"]
    ls = [f"$ ls", f"README.md  config.py  data_loader.py  main.py  report.py  {data_file}"]
    return Scenario("missing_file", name, {"config.py": config, "data_loader.py": loader,
                    "main.py": main}, "config.py", cause, "python main.py", out,
                    extra_terminal=[ls], doc_terms=[data_file, var])


def scenario_missing_module(rng, project):
    name, data_file, entity, column = project
    module, alias = rng.choice([("pandas", "pd"), ("numpy", "np"), ("requests", None),
                                ("matplotlib.pyplot", "plt"), ("yaml", None),
                                ("seaborn", "sns"), ("scipy", None)])
    head = module.split(".")[0]
    wrong_head = typo(head, rng)
    wrong = module.replace(head, wrong_head, 1)
    line = f"import {wrong}" + (f" as {alias}" if alias else "")
    code = ["import os", "import json", line, "", f"from config import DATA_FILE", "", "",
            f"def summarize({entity}):", f"    totals = {{}}", f"    for row in {entity}:",
            f"        totals[row['{column}']] = totals.get(row['{column}'], 0) + 1",
            "    return totals"]
    file = rng.choice(["analysis.py", "report.py", "plots.py"])
    root = rng.choice(ROOTS)
    out = ["Traceback (most recent call last):"]
    out += _frame(root, name, file, 3, "<module>", line)
    out += [f"ModuleNotFoundError: No module named '{wrong_head}'"]
    pip = ["$ pip list | grep " + head, f"{head}    2.2.3"]
    config = ["# Configuration", f'DATA_FILE = "{data_file}"', ""] + _filler_config(rng, set())
    return Scenario("missing_module", name, {file: code, "config.py": config}, file, 2,
                    f"python {file}", out, extra_terminal=[pip], doc_terms=[head])


def scenario_key_error(rng, project):
    name, data_file, entity, column = project
    var = rng.choice(["TARGET_COLUMN", "SORT_KEY", "GROUP_BY", "VALUE_FIELD"])
    wrong = typo(column, rng)
    config = ["# Configuration", f'DATA_FILE = "{data_file}"', f'{var} = "{wrong}"', ""]
    config += _filler_config(rng, {var})
    code = ["import pandas as pd", f"from config import DATA_FILE, {var}", "", "",
            "def build_summary():", "    df = pd.read_csv(DATA_FILE)",
            f"    values = df[{var}]", "    return values.describe()"]
    root = rng.choice(ROOTS)
    out = ["Traceback (most recent call last):"]
    out += _frame(root, name, "summary.py", 7, "build_summary", f"values = df[{var}]")
    out += ['  File "/usr/lib/python3.12/site-packages/pandas/core/frame.py", line 4102, in __getitem__',
            "    indexer = self.columns.get_loc(key)",
            '  File "/usr/lib/python3.12/site-packages/pandas/core/indexes/base.py", line 3812, in get_loc',
            "    raise KeyError(key) from err", f"KeyError: '{wrong}'"]
    head = ["$ head -2 " + data_file, f"id,name,{column},date", "1,Ada,87,2024-03-01"]
    return Scenario("key_error", name, {"config.py": config, "summary.py": code}, "config.py",
                    2, "python summary.py", out, extra_terminal=[head], doc_terms=[column])


def scenario_value_error(rng, project):
    name, *_ = project
    var, good, cast, msg = rng.choice([
        ("PORT", "8080", "int", "invalid literal for int() with base 10: '{v}'"),
        ("MAX_WORKERS", "4", "int", "invalid literal for int() with base 10: '{v}'"),
        ("TIMEOUT", "30", "float", "could not convert string to float: '{v}'"),
        ("THRESHOLD", "0.75", "float", "could not convert string to float: '{v}'"),
    ])
    bad = rng.choice([good + rng.choice(["s", "x", "ms"]), good.replace("0", "o", 1)
                      if "0" in good else good + "o", "four" if good == "4" else good + "_"])
    config = ["# Runtime settings", f'{var} = "{bad}"'] + _filler_config(rng, {var})
    code = ["import logging", f"from config import {var}", "", "", "def start():",
            f"    value = {cast}({var})", '    logging.info("starting with %s", value)',
            "    return value"]
    root = rng.choice(ROOTS)
    out = ["Traceback (most recent call last):"]
    out += _frame(root, name, "server.py", 6, "start", f"value = {cast}({var})")
    out += ["ValueError: " + msg.format(v=bad)]
    return Scenario("value_error", name, {"config.py": config, "server.py": code}, "config.py",
                    1, "python server.py", out, doc_terms=[var])


def scenario_type_error(rng, project):
    name, data_file, entity, column = project
    var, good = rng.choice([("BATCH_SIZE", "32"), ("EPOCHS", "10"), ("CHUNK_SIZE", "500"),
                            ("NUM_SAMPLES", "100")])
    config = ["# Training configuration", f'{var} = "{good}"'] + _filler_config(rng, {var})
    if var == "EPOCHS":
        use = f"for epoch in range({var}):"
    else:
        use = f"for start in range(0, len(data), {var}):"
    code = ["import numpy as np", f"from config import {var}", "", "", "def run(data):",
            "    results = []", f"    {use}", "        results.append(step(data))",
            "    return results"]
    root = rng.choice(ROOTS)
    out = ["Traceback (most recent call last):"]
    out += _frame(root, name, "train.py", 7, "run", use)
    out += ["TypeError: 'str' object cannot be interpreted as an integer"]
    return Scenario("type_error", name, {"config.py": config, "train.py": code}, "config.py",
                    1, "python train.py", out, doc_terms=[var])


def scenario_name_error(rng, project):
    name, data_file, entity, column = project
    var, value = rng.choice([("learning_rate", "0.001"), ("total_count", "0"),
                             ("threshold", "0.5"), ("output_path", '"results.json"'),
                             ("max_length", "128"), ("batch_index", "0")])
    wrong = typo(var, rng)
    code = ["import json", "", "", "def process(items):", f"    {wrong} = {value}",
            "    for item in items:", "        item['seen'] = True",
            f"    return finalize(items, {var})"]
    root = rng.choice(ROOTS)
    out = ["Traceback (most recent call last):"]
    out += _frame(root, name, "pipeline.py", 8, "process", f"return finalize(items, {var})")
    msg = f"NameError: name '{var}' is not defined"
    if rng.random() < 0.5:
        msg += f". Did you mean: '{wrong}'?"
    out.append(msg)
    return Scenario("name_error", name, {"pipeline.py": code}, "pipeline.py", 4,
                    "python pipeline.py", out, doc_terms=[var])


def scenario_attribute_error(rng, project):
    name, data_file, entity, column = project
    cls, attr, value = rng.choice([("Trainer", "model", "build_model()"),
                                   ("Report", "records", "[]"),
                                   ("Client", "session", "requests.Session()"),
                                   ("Cache", "storage", "{}")])
    wrong = typo(attr, rng)
    code = [f"class {cls}:", "    def __init__(self, config):", "        self.config = config",
            f"        self.{wrong} = {value}", "", "    def run(self):",
            f"        return self.{attr}.update(self.config)"]
    root = rng.choice(ROOTS)
    out = ["Traceback (most recent call last):"]
    out += _frame(root, name, "core.py", 7, "run", f"return self.{attr}.update(self.config)")
    out += [f"AttributeError: '{cls}' object has no attribute '{attr}'. Did you mean: '{wrong}'?"]
    return Scenario("attribute_error", name, {"core.py": code}, "core.py", 3,
                    "python core.py", out, doc_terms=[attr])


def scenario_node_module(rng, project):
    name, *_ = project
    good = rng.choice(["./utils/helpers", "./lib/db", "./routes/api", "./config/settings"])
    parts = good.split("/")
    parts[1] = typo(parts[1], rng)
    wrong = "/".join(parts)
    var = good.rsplit("/", 1)[-1]
    code = ["const express = require('express');", f"const {var} = require('{wrong}');", "",
            "const app = express();", "app.use(express.json());", "",
            f"app.get('/health', (req, res) => res.json({{ ok: true }}));",
            "app.listen(3000);"]
    root = rng.choice(["/home/alex/projects", "/Users/sam/code"])
    out = ["node:internal/modules/cjs/loader:1228", "  throw err;", "  ^", "",
           f"Error: Cannot find module '{wrong}'", "Require stack:",
           f"- {root}/{name.lower()}/server.js",
           "    at Module._resolveFilename (node:internal/modules/cjs/loader:1225:15)",
           "  code: 'MODULE_NOT_FOUND',"]
    ls = ["$ ls " + parts[0] + "/" + good.split("/")[1], "index.js  " + var + ".js"]
    return Scenario("node_module", name, {"server.js": code}, "server.js", 1, "node server.js",
                    out, language="javascript", extra_terminal=[ls], doc_terms=[var])


BUILDERS = {
    "missing_file": scenario_missing_file, "missing_module": scenario_missing_module,
    "key_error": scenario_key_error, "value_error": scenario_value_error,
    "type_error": scenario_type_error, "name_error": scenario_name_error,
    "attribute_error": scenario_attribute_error, "node_module": scenario_node_module,
}

GENERIC_TERMINAL = [
    ["$ git status", "On branch main", "Changes not staged for commit:",
     "  (use \"git add <file>...\" to update what will be committed)", "\tmodified:   {f}"],
    ["$ python -m pytest -q", "....                                              [100%]",
     "4 passed in 0.31s"],
    ["$ pip install -r requirements.txt", "Requirement already satisfied: numpy in ./.venv/lib",
     "Requirement already satisfied: requests in ./.venv/lib"],
    ["$ git log --oneline -3", "a1c9e2f Update {f}", "7b3d0aa Add report script",
     "19fe0c4 Initial commit"],
]


def add_distractor_files(sc, rng):
    """Files that mention the *correct* names: lexical hard negatives."""
    term = sc.doc_terms[0] if sc.doc_terms else "value"
    ident = re.sub(r"\W+", "_", term.split(".")[0].split("/")[-1]).strip("_") or "value"
    if sc.language == "javascript":
        sc.files["helpers.js"] = [
            "// Shared helpers", f"function log_{ident}({ident}) {{",
            f"  console.log('{ident}:', {ident});", "}", "",
            f"module.exports = {{ log_{ident} }};"]
    else:
        sc.files["helpers.py"] = [
            '"""Shared helpers."""', "import logging", "", "",
            f"def finalize(items, {ident}=None):",
            f'    logging.info("finalize %s", {ident})', "    return items", "", "",
            "def describe(value):", '    return f"<{value}>"']
    readme = [f"# {sc.project}", "", "## Setup", "",
              f"1. Check `{term}` before running.", f"2. Run `{sc.command}`.", "",
              "## Notes", "", "Settings are loaded once at start-up."]
    sc.files["README.md"] = readme


DOC_TEXT = [
    "Getting started: install the dependencies and run the project from its root folder.",
    "Configuration values are read once at start-up. Restart the service after editing them.",
    "Data files are expected in the working directory unless an absolute path is given.",
    "Use a virtual environment so that package versions do not conflict between projects.",
    "The report command writes a summary table and a chart for each subject or category.",
    "If a column is missing, check the header row of the input file and the spelling.",
    "Logs are written to stdout; set LOG_LEVEL to DEBUG for more detail.",
    "Batch processing splits the input into chunks to keep memory usage predictable.",
]


# ---------------------------------------------------------------- renderer --

class Renderer:
    def __init__(self, rng, fonts):
        self.rng = rng
        self.scale = 2 if rng.random() < 0.3 else 1
        self.width, self.height = rng.choice([(1280, 800), (1440, 900), (1200, 760)])
        self.width *= self.scale
        self.height *= self.scale
        self.theme_name = rng.choice(list(THEMES))
        self.theme = THEMES[self.theme_name]
        self.term_name = rng.choice(list(TERMINAL_THEMES))
        self.term = TERMINAL_THEMES[self.term_name]
        self.font_name = rng.choice(sorted(fonts))
        self.font_size = rng.choice([13, 14, 15, 16, 18]) * self.scale
        self.font = ImageFont.truetype(fonts[self.font_name], self.font_size)
        ui = find_font(UI_FONT_CANDIDATES)
        self.ui_font = (ImageFont.truetype(ui, 13 * self.scale) if ui
                        else ImageFont.load_default())
        self.line_h = int(self.font_size * rng.choice([1.35, 1.45, 1.6]))
        self.gutter = rng.random() < 0.75
        self.prompt = rng.choice(["$ ", "% ", "user@macbook {p} % ", "PS C:\\dev\\{p}> "])

    # window chrome common to all frames
    def _chrome(self, title):
        s = self.scale
        image = Image.new("RGB", (self.width, self.height), self.theme["bg"])
        draw = ImageDraw.Draw(image)
        bar = 28 * s
        draw.rectangle([0, 0, self.width, bar], fill=self.theme["chrome"])
        for i, color in enumerate(["#FF5F57", "#FEBC2E", "#28C840"]):
            cx = (14 + 20 * i) * s
            draw.ellipse([cx - 6 * s, bar / 2 - 6 * s, cx + 6 * s, bar / 2 + 6 * s], fill=color)
        tw = draw.textlength(title, font=self.ui_font)
        fg = "#4D4D4D" if self.theme_name in ("light", "solarized") else "#CCCCCC"
        draw.text(((self.width - tw) / 2, bar / 2 - 8 * s), title, font=self.ui_font, fill=fg)
        return image, draw, bar

    def _color_tokens(self, line, language):
        """Yield (text, color) chunks with light syntax colouring."""
        t = self.theme
        comment = "#" if language == "python" else "//"
        if line.lstrip().startswith(comment):
            yield line, t["comment"]
            return
        for token in re.findall(r"""'[^']*'|"[^"]*"|\w+|\s+|[^\w\s]""", line):
            if token[:1] in "\"'":
                color = t["string"]
            elif token in KEYWORDS:
                color = t["keyword"]
            elif token.isdigit():
                color = t["number"]
            else:
                color = t["fg"]
            yield token, color

    def editor(self, filename, lines, language, project, tabs, first_line=0, highlight=None):
        """Render an editor. Returns (image, {line_index: bbox}) for visible lines."""
        s = self.scale
        image, draw, bar = self._chrome(f"{filename} — {project}")
        tab_h = 30 * s
        draw.rectangle([0, bar, self.width, bar + tab_h], fill=self.theme["tab"])
        x = 0
        for tab in tabs:
            w = int(draw.textlength(tab, font=self.ui_font)) + 36 * s
            if tab == filename:
                draw.rectangle([x, bar, x + w, bar + tab_h], fill=self.theme["tab_active"])
            draw.text((x + 18 * s, bar + 8 * s), tab, font=self.ui_font, fill=self.theme["fg"])
            x += w
        top = bar + tab_h + 10 * s
        gutter_w = int(draw.textlength("9999", font=self.font)) + 16 * s if self.gutter else 12 * s
        boxes = {}
        rows = (self.height - top) // self.line_h
        for row, index in enumerate(range(first_line, min(len(lines), first_line + rows))):
            y = top + row * self.line_h
            if highlight == index:
                draw.rectangle([0, y, self.width, y + self.line_h], fill=self.theme["line"])
            if self.gutter:
                number = str(index + 1)
                nw = draw.textlength(number, font=self.font)
                draw.text((gutter_w - 12 * s - nw, y), number, font=self.font,
                          fill=self.theme["gutter"])
            line = lines[index]
            cursor = gutter_w + 8 * s
            for text, color in self._color_tokens(line, language):
                draw.text((cursor, y), text, font=self.font, fill=color)
                cursor += draw.textlength(text, font=self.font)
            stripped = line.strip()
            if stripped:
                indent = draw.textlength(line[: len(line) - len(line.lstrip())], font=self.font)
                left, t0, right, b0 = draw.textbbox((gutter_w + 8 * s + indent, y), stripped,
                                                    font=self.font)
                boxes[index] = [int(left), int(t0), int(right - left), int(b0 - t0)]
        return image, boxes

    def terminal(self, project, blocks, error_lines=()):
        """blocks: list of (command, output_lines)."""
        s = self.scale
        image, draw, bar = self._chrome(f"Terminal — {project}")
        draw.rectangle([0, bar, self.width, self.height], fill=self.term["bg"])
        y = bar + 10 * s
        prompt = self.prompt.format(p=project)
        lines = []
        for command, output in blocks:
            lines.append((prompt + command, self.term["prompt"]))
            for out in output:
                color = self.term["error"] if out in error_lines else self.term["fg"]
                lines.append((out, color))
        rows = (self.height - y) // self.line_h
        for text, color in lines[-rows:]:
            draw.text((12 * s, y), text, font=self.font, fill=color)
            y += self.line_h
        return image

    def browser(self, title, paragraphs):
        s = self.scale
        image, draw, bar = self._chrome(f"{title} — Docs")
        draw.rectangle([0, bar, self.width, bar + 36 * s], fill="#F1F3F4")
        draw.rounded_rectangle([90 * s, bar + 6 * s, self.width - 90 * s, bar + 30 * s],
                               radius=12 * s, fill="#FFFFFF")
        draw.text((110 * s, bar + 11 * s), f"docs.example.org/{title.lower()}",
                  font=self.ui_font, fill="#5F6368")
        draw.rectangle([0, bar + 36 * s, self.width, self.height], fill="#FFFFFF")
        y = bar + 60 * s
        heading = ImageFont.truetype(self.font.path, int(self.font_size * 1.5)) \
            if hasattr(self.font, "path") else self.font
        draw.text((60 * s, y), title, font=heading, fill="#202124")
        y += int(self.font_size * 3)
        for paragraph in paragraphs:
            draw.text((60 * s, y), paragraph, font=self.ui_font, fill="#3C4043")
            y += 28 * s
        return image


# ---------------------------------------------------------------- episodes --

def make_episode(rng, fonts, error_type, index, split, out_root):
    project = rng.choice(PROJECTS)
    sc = BUILDERS[error_type](rng, project)
    add_distractor_files(sc, rng)
    r = Renderer(rng, fonts)
    generic = rng.choice(GENERIC_TERMINAL)
    sc.extra_terminal = sc.extra_terminal + [[g.format(f=sc.cause_file) for g in generic]]
    tabs = list(sc.files)
    rng.shuffle(tabs)
    frames = []  # (image, is_cause, bbox, kind, description)

    def editor_frame(filename, first=0, highlight=None):
        lines = sc.files[filename]
        image, boxes = r.editor(filename, lines, sc.language, sc.project, tabs, first, highlight)
        is_cause = filename == sc.cause_file and sc.cause_line in boxes
        bbox = boxes.get(sc.cause_line) if is_cause else None
        return image, is_cause, bbox, "editor", filename

    others = [f for f in sc.files if f != sc.cause_file]
    pre = []
    for _ in range(rng.randint(1, 2)):
        choice = rng.random()
        if choice < 0.4 and sc.extra_terminal:
            out = rng.choice(sc.extra_terminal)
            pre.append((r.terminal(sc.project, [(out[0][2:], out[1:])]), False, None,
                        "terminal", "shell"))
        elif choice < 0.7:
            terms = ", ".join(sc.doc_terms)
            paragraphs = rng.sample(DOC_TEXT, 4) + [f"Related settings: {terms}."]
            pre.append((r.browser(sc.project, paragraphs), False, None, "browser", "docs"))
        elif others:
            pre.append(editor_frame(rng.choice(others)))
    frames += pre

    # the cause: the line is typed/visible in the editor (1-2 frames, maybe duplicated)
    highlight = sc.cause_line if rng.random() < 0.5 else None
    cause = editor_frame(sc.cause_file, 0, highlight)
    frames.append(cause)
    if rng.random() < 0.5:
        frames.append(cause)  # stable period -> exact duplicate frame
    # hard negative: same file scrolled so the causing line is out of view
    if len(sc.files[sc.cause_file]) > 6 and rng.random() < 0.4:
        frames.append(editor_frame(sc.cause_file, sc.cause_line + 1))

    for _ in range(rng.randint(1, 3)):
        if others and rng.random() < 0.7:
            frames.append(editor_frame(rng.choice(others)))
        else:
            paragraphs = rng.sample(DOC_TEXT, 5)
            frames.append((r.browser(sc.project, paragraphs), False, None, "browser", "docs"))

    error_set = set(sc.output[-1:]) | {o for o in sc.output if "Error" in o}
    blocks = []
    if sc.extra_terminal and rng.random() < 0.5:
        out = rng.choice(sc.extra_terminal)
        blocks.append((out[0][2:], out[1:]))
    blocks.append((sc.command, sc.output))
    error_image = r.terminal(sc.project, blocks, error_set)
    frames.append((error_image, False, None, "terminal", "error"))

    session = out_root / split / f"session_{split}_{error_type}_{index:03d}"
    (session / "frames").mkdir(parents=True, exist_ok=True)
    start = datetime(2026, 11, rng.randint(1, 27), rng.randint(8, 20), rng.randint(0, 59),
                     tzinfo=timezone.utc)
    meta_frames, label_frames = [], []
    t = start
    for i, (image, is_cause, bbox, kind, desc) in enumerate(frames, 1):
        name = f"frame_{i:06d}.png"
        image.save(session / "frames" / name, optimize=False)
        t = t + timedelta(seconds=rng.choice([1, 1, 2, 3, 5, 8]))
        meta_frames.append({"file": f"frames/{name}", "captured_at": t.isoformat()})
        label_frames.append({"file": f"frames/{name}", "is_cause": bool(is_cause),
                             "cause_bbox": bbox, "kind": kind, "content": desc})
    metadata = {"format": "timestamped_png_sequence", "status": "user_stopped",
                "started_at": start.isoformat(), "ended_at": t.isoformat(),
                "hwnd": 0, "pid": 0, "title": f"{sc.project} (synthetic)",
                "frames": meta_frames, "interval_seconds": 1.0, "max_frames": 300,
                "frame_count": len(meta_frames), "synthetic": True}
    (session / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    label = {"episode": session.name, "split": split, "error_type": error_type,
             "project": sc.project, "language": sc.language,
             "cause_file": sc.cause_file, "cause_line_text": sc.files[sc.cause_file][sc.cause_line].strip(),
             "error_message": sc.output[-1] if error_type != "node_module" else sc.output[4],
             "command": sc.command, "error_frame": len(frames) - 1,
             "render": {"theme": r.theme_name, "terminal": r.term_name, "font": r.font_name,
                        "font_size": r.font_size, "scale": r.scale,
                        "size": [r.width, r.height], "gutter": r.gutter},
             "frames": label_frames}
    (session / "bench_label.json").write_text(json.dumps(label, indent=2), encoding="utf-8")
    assert any(f["is_cause"] for f in label_frames), session
    return label


def main():
    parser = argparse.ArgumentParser(description="Generate ScreenSense-Bench episodes.")
    parser.add_argument("--out", type=Path, default=Path("benchmark_data"))
    parser.add_argument("--per-type", type=int, default=40)
    parser.add_argument("--split", default="0.625,0.15,0.225", help="train,val,test fractions")
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()

    fonts = available_fonts()
    fractions = [float(x) for x in args.split.split(",")]
    manifest = []
    for t_index, error_type in enumerate(ERROR_TYPES):
        n = args.per_type
        n_train = round(n * fractions[0])
        n_val = round(n * fractions[1])
        for i in range(n):
            split = "train" if i < n_train else "val" if i < n_train + n_val else "test"
            rng = random.Random(args.seed * 100_003 + t_index * 1_009 + i)
            label = make_episode(rng, fonts, error_type, i, split, args.out)
            manifest.append({"episode": label["episode"], "split": split,
                             "error_type": error_type, "frames": len(label["frames"])})
    summary = {}
    for item in manifest:
        summary.setdefault(item["split"], 0)
        summary[item["split"]] += 1
    (args.out / "manifest.json").write_text(json.dumps(
        {"seed": args.seed, "per_type": args.per_type, "fonts": sorted(fonts),
         "error_types": ERROR_TYPES, "splits": summary, "episodes": manifest}, indent=2))
    frames = sum(m["frames"] for m in manifest)
    print(f"episodes: {len(manifest)} {summary} | frames: {frames} | fonts: {sorted(fonts)}")


if __name__ == "__main__":
    main()
