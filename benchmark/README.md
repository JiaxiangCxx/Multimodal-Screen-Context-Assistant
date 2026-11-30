# ScreenSense-Bench: visual causal error localization

Given the current error on screen, find the **earlier screenshot** that shows the
line which caused it, and **highlight that line**.

## Task and data

* **Episode** = one ScreenSense recording session (PNG frames + `metadata.json`,
  the same format the app writes) that ends with an error in a terminal.
* **Query** = OCR of the error frame (Tesseract `--psm 3`, like the live assistant).
* **Candidates** = all frames recorded before the error frame.
* **Labels** (`bench_label.json`): per frame, whether the causing line is visible
  and its pixel box; plus error type, rendering parameters and the causing line.

`generate_bench.py` renders 8 error types × 40 episodes (seed 7), split 25/6/9
per type into train/val/test (200/48/72 episodes, 2028 frames). Variation:
4 editor themes, 3 terminal themes, 5 monospace fonts, font sizes 13–18 px,
1× and 2× (Retina) scale, gutters on/off, duplicate frames, hard negatives
(same file scrolled past the bug, `ls` output with the correct filename, helper
files and READMEs that mention the correct identifiers).

| Error type | Cause shown earlier | Final error |
|---|---|---|
| missing_file | `DATA_FILE = "studnets.csv"` | `FileNotFoundError: ... 'studnets.csv'` |
| missing_module | `import pandsa as pd` | `ModuleNotFoundError: No module named 'pandsa'` |
| key_error | `TARGET_COLUMN = "socre"` | `KeyError: 'socre'` (pandas traceback) |
| value_error | `PORT = "80a0"` | `ValueError: invalid literal for int() ...` |
| type_error | `BATCH_SIZE = "32"` | `TypeError: 'str' object cannot be interpreted as an integer` |
| name_error | `learning_rte = 0.001` | `NameError: name 'learning_rate' is not defined` |
| attribute_error | `self.modle = build_model()` | `AttributeError: ... no attribute 'model'` |
| node_module | `require('./utlis/helpers')` | `Error: Cannot find module './utlis/helpers'` |

## Methods

| Key | Method |
|---|---|
| `random`, `recency`, `bm25` | trivial / lexical baselines on OCR text |
| `screensense_original` | the repository's `causal_retrieval.retrieve` (rules), unchanged |
| `reranker_logreg`, `reranker_mlp` | learned line-level reranker, 20 features, weighted BCE |
| `vlm_zeroshot` | Qwen2.5-VL-3B-Instruct: P(yes) for "does this screenshot show the cause?" + copy the line |
| `vlm_lora` | same, LoRA fine-tuned on train (answer-token cross-entropy) |
| `hybrid` | z-score fusion of `reranker_mlp` and `vlm_lora` (weight chosen on val) |

## Metrics

Top-1 / Top-3 / MRR of the first cause frame; **Loc@.5** = top-1 frame is a
cause frame and its highlighted box has IoU ≥ 0.5 with the labelled line;
frame-level precision / recall / F1 at the threshold that maximises F1 on val;
Top-1 per error type.

## Reproduce

```bash
# 1. data (any machine with the fonts; macOS fonts are used by default)
python -m benchmark.generate_bench --out benchmark_data --per-type 40 --seed 7
# 2. OCR cache (Tesseract; one thread per worker)
python -m benchmark.ocr_cache --data benchmark_data --workers 40
# 3. baselines and the original ScreenSense rules
python -m benchmark.baselines
# 4. learned reranker (+ grid search on val) and feature ablation
python -m benchmark.reranker
python -m benchmark.ablation
# 5. VLM zero-shot and LoRA (8 GPUs: 0-3 inference, 4-7 DDP training)
benchmark/run_vlm.sh zeroshot
benchmark/run_vlm.sh train
python -m benchmark.hybrid
# 6. tables and figures
python -m benchmark.evaluate
python -m benchmark.make_paper_assets --out paper_assets
```

## Out-of-distribution test on real VS Code screenshots (CodeSCAN)

ScreenSense-Bench is rendered by our own generator, so the fine-tuned models saturate
its test split. `benchmark/codescan_ood.py` builds a second test set whose candidate
frames are **real** Visual Studio Code screenshots from
[CodeSCAN](https://a-nau.github.io/codescan/) (Naumann et al., VISAPP 2025; ~100 themes,
25 fonts, varied layouts; *academic research use only*). Per episode, one visible line of
one screenshot is the cause, the matching Python/Node.js error is rendered as the query
terminal, and the other files of the same repository are the distractors. Cause boxes
come from CodeSCAN's pixel-exact line annotations. Nothing is retrained: rerankers,
LoRA adapter, hybrid weight and thresholds all come from ScreenSense-Bench.

```bash
# only the Python and JavaScript parts of codescan.zip are needed (~0.7 GB of 7.9 GB).
# Run inside external/codescan/: these fetch them with 8 byte-range requests (Zenodo
# rate-limits many small requests) and unpack img.png / annotations.json / source.txt
python -I ../../benchmark/codescan_fetch/cs_ranges.py   # needs `pip install remotezip`
bash ../../benchmark/codescan_fetch/cs_fetch.sh
python -I ../../benchmark/codescan_fetch/cs_unpack.py
python -m benchmark.codescan_ood --codescan external/codescan/codescan \
    --out benchmark_ood/codescan --per-type 50
benchmark/run_ood.sh        # OCR, VLM zero-shot + LoRA on 8 GPUs, then benchmark.eval_ood
```

Results are written to `benchmark_runs_ood/codescan/` (`results_ood.md`, `tab_ood.tex`,
`numbers_ood.tex`).

## On-device: smaller backbones and 4-bit MLX on a laptop

ScreenSense is meant to run on the user's own computer. We therefore train the same LoRA
recipe on smaller vision-language backbones, merge each adapter into its base model, convert
it to 4-bit MLX weights and run it on an 8 GB Apple M2 MacBook.

```bash
# on the GPU server: train, score val/test/CodeSCAN, merge (one chain per GPU group)
bash benchmark/run_ondevice.sh qwen3vl2b   Qwen/Qwen3-VL-2B-Instruct            0,1,2,3
bash benchmark/run_ondevice.sh smolvlm500m HuggingFaceTB/SmolVLM-500M-Instruct  4,5
bash benchmark/run_ondevice.sh smolvlm256m HuggingFaceTB/SmolVLM-256M-Instruct  6,7
python -m benchmark.vlm export --adapter benchmark_runs/vlm_lora \
    --out ~/ondevice_models/qwen25vl3b_lora_fp16                    # the original 3B model
# 4-bit MLX conversion with the CPU build of MLX (venv: pip install "mlx[cpu]==0.32.5" "mlx-vlm==0.8.1")
bash benchmark/convert_mlx.sh qwen25vl3b Qwen/Qwen2.5-VL-3B-Instruct   # likewise for the others
# copy ~/ondevice_models/*_mlx4 to ondevice_models/ on the Mac, then, on the Mac:
python -m benchmark.vlm_mlx --model ondevice_models/qwen25vl3b_lora_mlx4 \
    --name vlm_lora_qwen25vl3b_mlx4 --split test --prefilter reranker_mlp
python -m benchmark.eval_ondevice   # benchmark_runs/results_ondevice.{json,md}
```

`benchmark.vlm_mlx` uses the same prompt, image size, yes/no score and line matching as
`benchmark.vlm` (shared in `benchmark/vlm_common.py`) and times each frame in two parts:
the vision encoder, which does not depend on the error and could run at capture time, and
the language-model pass. With `--prefilter reranker_mlp` it also writes the predictions of a
cascade in which only the reranker's top-3 frames reach the VLM. MLX's buffer cache is off
by default (`--cache-limit-gb 0`): on an 8 GB Mac it otherwise grows until macOS swaps.

Environment used for the reported numbers: Ubuntu 24.04, 8× Quadro RTX 5000
(16 GB, no bf16), Python 3.12, PyTorch 2.14 (cu126), transformers 5.24, peft 0.22,
Tesseract 5.5.5. The VLM runs with an fp32 vision encoder and fp16 language model
(fp16 vision activations overflow on some screenshots).
