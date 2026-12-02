# ScreenSense: Multimodal Screen Context Assistant

**Group 4 · ITCS 6169/8169 Computer Vision · UNC Charlotte · Fall 2026**
Rishitha Adapa, Lakshmi Deepak Chidagam, Jiaxiang Zhang

ScreenSense records only the application windows you approve. When an error appears, it finds the
**earlier screenshot** that shows the line that caused it and **draws a box on that line**, so you do not have
to scroll back and remember what you typed.

| | |
|---|---|
| ▶ **Live demo** (video of the app) | https://jiaxiangcxx.github.io/Multimodal-Screen-Context-Assistant/ |
| 📄 **Report** | [PDF](paper/ScreenSense_Report.pdf) · [LaTeX source](paper/) |
| 🖥 **Slides** | [PDF](presentation/ScreenSense_Final_Presentation.pdf) · [PPTX](presentation/ScreenSense_Final_Presentation.pptx) |
| 🚀 **Run the app yourself** | [How to use the app](#how-to-use-the-app) |
| 🔬 **Reproduce the experiments** | [benchmark/README.md](benchmark/README.md) |

[![Demo video: an error appears, ScreenSense boxes the causing line in an earlier screenshot, then Claude explains the fix](docs/app/app_run_step1.png)](https://jiaxiangcxx.github.io/Multimodal-Screen-Context-Assistant/)

## How it works

1. **Find where (this project).** Input: the error on screen and the recorded screen history. Output: the
   earlier screenshot with a box on the causing line. Runs on your computer.
   Our first version used hand-written text rules; we replace them with learned models:
   a small line reranker and a vision-language model (Qwen-VL) fine-tuned with LoRA.
2. **Explain how to fix (optional).** Only if you ask for AI analysis and approve the evidence, the found
   screenshot and its text are sent to a cloud model (Claude Opus 5.5, or OpenAI gpt-5-mini), which explains
   the cause and gives the corrected line. The demo video shows a real answer produced this way.
   Often the boxed line is already enough.

**Where each part runs.** Models are trained on a university GPU server (8× Quadro RTX 5000). The fine-tuned
models are merged, compressed to 4 bits with [MLX](https://github.com/ml-explore/mlx) and tested on an
8 GB Apple M2 MacBook.

## Results

| | Right screenshot | Right line |
|---|---|---|
| Our first-version rules, our test set (72 episodes) | 13.9% | 13.9% |
| Qwen2.5-VL-3B + LoRA, our test set | 100% | 90.3% |
| Qwen2.5-VL-3B + LoRA, real VS Code screenshots (CodeSCAN, 275 episodes) | 94.5% | 29.1% |
| Qwen3-VL-2B + LoRA, 4-bit on an 8 GB MacBook (1.8 GB), our test set | 100% | 90.3% |

On the laptop, about 5 s pass from the error to the boxed line (image part computed while recording,
top-3 prefilter). Full tables, training-set numbers and precision/recall are in our [course report](paper/ScreenSense_Report.pdf).

**Limitations.** Boxes come from OCR, which finds the causing line in only 38.5% of real screenshots (95.8%
of ours), so the right-line score drops on real screens. All training data is rendered by our generator.
The 4-bit models were tested on the laptop only on our own test set. The desktop app now runs the 4-bit
Qwen3-VL-2B for step 1, but we checked that only on the sample project below.

## How to use the app

### Install

**macOS (12 or later)**

1. Install Python 3.12 (`brew install python@3.12` or python.org).
2. Download this repository (*Code → Download ZIP*, or
   `git clone https://github.com/JiaxiangCxx/Multimodal-Screen-Context-Assistant.git`).
3. In the project folder, double-click `Install_ScreenSense.command`. It creates `.venv`, installs
   `requirements-macos.txt` and installs Tesseract OCR into `.tools/` if it is missing.
4. Allow screen capture once: *System Settings → Privacy & Security → Screen Recording* → enable Terminal
   (or the app you start ScreenSense from), then reopen it.
5. Double-click `Launch_ScreenSense.command`.

**Windows 10 or 11**

1. Install Python 3.12, [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki) and (optional, for MP4
   export) FFmpeg.
2. Download this repository and double-click `Install_ScreenSense.bat`.
3. Double-click `Launch_ScreenSense.bat`.

To check an installation on either platform (records a test window for about 8 seconds and runs the full
pipeline): `.venv/bin/python -m scripts.end_to_end_check`

### Use

1. Start ScreenSense. On *Applications*, click **Refresh Windows**, select the window to record and click
   **Approve Selected**. The automatic search needs exactly one recording window, for example an editor with
   its built-in terminal.
2. Click **Start Recording** and work as usual (one screenshot per second, stored on your computer).
3. When an error appears, open the floating assistant and click **Find my earlier mistake**.
4. If you have earlier recordings, *Search your previous recordings* asks which of them may be searched
   (**Approve Local Search**).
5. Step 1: the assistant shows the earlier screenshot with a box on the causing line (click it to enlarge).
   If the on-device model is installed (`ondevice_models/qwen3vl2b_lora_mlx4` and the `.venv-vlm`
   environment, Apple silicon; see [benchmark/README.md](benchmark/README.md)), our line reranker keeps the
   top 3 earlier screenshots and our fine-tuned Qwen3-VL-2B picks the screenshot and the line, on your
   computer. Otherwise the app uses our first-version rules.
6. Step 2 (optional): click **Explain the fix with …**, review the error text and the screenshot that would be
   sent, and approve them (**Approve Selected Evidence**). Set one key as an environment variable before
   starting the app: `ANTHROPIC_API_KEY` (Claude, used when set) or `OPENAI_API_KEY`.
   `SCREENSENSE_AI_PROVIDER=openai` or `=anthropic` forces one. The consent dialog names the service the
   evidence goes to.

### Try it with the sample project

`src/Testing_application/StudentAnalytics` is a small program for a first test:

1. Start recording an editor that has a built-in terminal (for example VS Code).
2. Open `config.py` in the editor. It contains a planted typo, `DATA_FILE = "student.csv"`; the data file is
   `students.csv`.
3. Run `python main.py` in the terminal: it fails with `FileNotFoundError`.
4. Ask ScreenSense to find the earlier mistake: it shows the `config.py` screenshot with a box on the line.
   The fix is `DATA_FILE = "students.csv"`.

### Privacy

ScreenSense records only windows you approve, re-checks the window and process identity on every frame,
stores screenshots locally, and asks before any evidence leaves your computer. Do not record windows with
passwords, payment details or other secrets.

## Repository layout

| Folder | Contents |
|---|---|
| `src/` | The desktop app (PySide6): window approval, capture (Windows Graphics Capture / macOS Quartz), keyframes, OCR, memory, retrieval, UI |
| `benchmark/` | ScreenSense-Bench generator, baselines, line reranker, Qwen-VL LoRA training and evaluation, real-screenshot test, on-device (MLX) runs, demo export |
| `paper/` | Course report: LaTeX source (CVPR 2026 template; `main.tex`) and the compiled PDF |
| `presentation/` | Final slides and the script that builds them |
| `docs/` | The demo website (GitHub Pages): `index.html` and the app video in `docs/app/` |
| `scripts/`, `tests/` | End-to-end installation check and unit tests |

The benchmark data, model weights and the CodeSCAN screenshots are not in the repository: the data is
regenerated with `python -m benchmark.generate_bench`, and CodeSCAN (academic use only) is fetched by the
scripts in `benchmark/codescan_fetch/`. See [benchmark/README.md](benchmark/README.md).

Re-record the demo video (macOS, needs the on-device model; Step 2 needs `ANTHROPIC_API_KEY`):
`.venv/bin/python -m scripts.record_app_demo`. It runs the real app from a scratch copy, clicks through it and
writes `docs/app/app_run.mp4`.

## Team

- **Rishitha Adapa:** built up the pipeline; first version of the app interface; screen capture with OCR during recording
- **Lakshmi Deepak Chidagam:** built the entire pipeline and finished it as an app
- **Jiaxiang Zhang:** finding the cause (Step 1): built the datasets (ScreenSense-Bench and the real-screenshot test);
  trained and tested the models (line reranker, Qwen + LoRA, small 4-bit models on the Mac)

## Acknowledgments

Our first version of ScreenSense (Checkpoints 1–2) is a Windows prototype built by the team
([first-version repository](https://github.com/Lakshmi-Deepak-Chidagam/ScreenSense_Multimodal_ScreenContext)).
It builds on Qt, OpenCV, scikit-image, Tesseract OCR, PyTorch, Hugging Face Transformers and PEFT,
Qwen2.5-VL, Qwen3-VL, SmolVLM and MLX. The real-screenshot evaluation uses CodeSCAN (Naumann et al., VISAPP 2025).
