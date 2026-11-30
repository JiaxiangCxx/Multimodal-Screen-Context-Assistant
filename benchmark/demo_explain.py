"""Step 2 for the demo: ask the app's AI analysis how to fix each exported episode, and save the answers.

    python -m benchmark.make_demo                  # exports docs/demo/episodes.js
    python -m benchmark.demo_explain --dry-run     # shows the requests, no network
    python -m benchmark.demo_explain               # calls Claude (ANTHROPIC_API_KEY) or OpenAI (OPENAI_API_KEY)
    python -m benchmark.make_demo                  # re-export: the answers are attached to the episodes

Uses src/ai_request.analyze_approved_evidence, i.e. exactly what the desktop app sends after the user
approves the evidence: the screenshot found in Step 1 (the fine-tuned VLM's top frame) and its OCR text,
plus the user's question. Only our own rendered benchmark screenshots are sent. The key is read from the
environment or from a gitignored .env file in the project folder; it is never printed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from benchmark.common import load_episodes
from src import ai_request

OUT = Path("docs/demo_explanations.json")
QUESTION = ("This error just appeared in my terminal:\n{error}\n\n"
            "ScreenSense found this earlier screenshot of {file}; the line it highlights is:\n{line}\n\n"
            "Why did the error happen, and how do I fix it? Answer in plain text without Markdown: one or two "
            "sentences on the cause, then the corrected line.")


def load_env(path=Path(".env")):
    """Read ANTHROPIC_API_KEY / OPENAI_API_KEY from a gitignored .env file (values are never printed)."""
    if not path.exists():
        return
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if line.startswith("export "):
            line = line[len("export "):]
        name, _, value = line.partition("=")
        value = value.strip().strip('"').strip("'")
        if name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY") and value and name not in os.environ:
            os.environ[name] = value


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--data", default="benchmark_data")
    p.add_argument("--demo", default="docs/demo")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--force", action="store_true", help="ask again for episodes that already have an answer")
    args = p.parse_args()

    data = json.loads((Path(args.demo) / "episodes.js").read_text().split("=", 1)[1].strip().rstrip(";"))
    episodes = {e.name: e for e in load_episodes(Path(args.data), "test")}
    saved = json.loads(OUT.read_text()) if OUT.exists() else {}
    load_env()
    provider, model = ai_request.ai_provider(), ai_request.active_model()
    print(f"AI provider: {ai_request.provider_label()}, model {model}")
    if not args.dry_run and provider == "openai" and not os.environ.get("OPENAI_API_KEY"):
        raise SystemExit("No API key: set ANTHROPIC_API_KEY or OPENAI_API_KEY (environment or .env in the project folder)")

    for ex in data["episodes"]:
        name = ex["name"]
        if name in saved and not args.force:
            print(name, "already answered")
            continue
        e = episodes[name]
        frame = ex["methods"]["vlm_lora"]["frame"]
        png = e.frame_path(frame).read_bytes()
        evidence = {"mode": "screenshot_and_ocr", "ocr_text": e.ocr_text(frame),
                    "screenshot_path": str(e.frame_path(frame)), "screenshot_bytes": png,
                    "screenshot_sha256": hashlib.sha256(png).hexdigest()}
        question = QUESTION.format(error=ex["error_message"], file=ex["frames"][frame]["what"],
                                   line=ex["methods"]["vlm_lora"]["copied"] or ex["cause_line"])
        if args.dry_run:
            instructions, request = ai_request.build_ai_input(ai_request.validate_approved_evidence(evidence),
                                                              question=question)
            print(f"--- {name}: screenshot {frame + 1}, {len(png)} bytes, model {model}")
            print(request[-1]["content"][0]["text"][:600])
            continue
        answer = ai_request.analyze_approved_evidence(evidence, allow_network=True, question=question)
        saved[name] = {"question": question, "answer": answer, "model": model,
                       "screenshot": frame, "date": datetime.now(timezone.utc).date().isoformat()}
        OUT.write_text(json.dumps(saved, indent=2))
        print(f"--- {name}\n{answer}\n")


if __name__ == "__main__":
    main()
