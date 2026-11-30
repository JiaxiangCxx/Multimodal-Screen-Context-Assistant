"""Package paper/ as a zip and write an "Open in Overleaf" form page.

Uses Overleaf's documented import API (https://www.overleaf.com/devs): the zip is
sent as a base64 data URL in a POST form, so it is never hosted anywhere public.
Open the generated HTML in a browser where you are logged in to Overleaf and press
the button; Overleaf creates a new project in your account.

    python paper/make_overleaf_upload.py --out /tmp/screensense_overleaf
"""

import argparse
import base64
import html
import io
import zipfile
from pathlib import Path

PAPER = Path(__file__).resolve().parent
INCLUDE = ["main.tex", "main.bib", "preamble.tex", "cvpr.sty", "ieeenat_fullname.bst"]
DIRS = ["sec", "figures", "tables"]


def build_zip():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in INCLUDE:
            zf.write(PAPER / name, name)
        for d in DIRS:
            for path in sorted((PAPER / d).rglob("*")):
                if path.is_file() and not path.name.startswith("."):
                    zf.write(path, path.relative_to(PAPER).as_posix())
    return buffer.getvalue()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    data = build_zip()
    (args.out / "ScreenSense_CVPR_report.zip").write_bytes(data)
    uri = "data:application/zip;base64," + base64.b64encode(data).decode("ascii")
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Open ScreenSense report in Overleaf</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>body{{font-family:-apple-system,Helvetica,Arial,sans-serif;margin:48px;color:#0b0b0b;background:#fcfcfb}}
button{{font-size:16px;padding:12px 20px;border-radius:8px;border:1px solid #1c5cab;background:#2a78d6;color:#fff}}</style>
</head><body>
<h1>ScreenSense CVPR report</h1>
<p>{len(data) // 1024} KB project zip. Pressing the button creates a new project in the Overleaf account
you are logged in to (main document: main.tex, engine: pdfLaTeX).</p>
<form action="https://www.overleaf.com/docs" method="post">
<input type="hidden" name="snip_uri" value="{html.escape(uri)}">
<input type="hidden" name="snip_name" value="ScreenSense_CVPR_report.zip">
<input type="hidden" name="engine" value="pdflatex">
<input type="hidden" name="main_document" value="main.tex">
<button type="submit" id="open">Open in Overleaf</button>
</form></body></html>"""
    (args.out / "open_in_overleaf.html").write_text(page, encoding="utf-8")
    print(f"zip: {len(data) / 1024:.0f} KB -> {args.out}")


if __name__ == "__main__":
    main()
