#!/bin/bash
# Out-of-distribution evaluation on real VS Code screenshots (CodeSCAN).
# OCR -> VLM zero-shot (GPUs 0-3) and VLM+LoRA (GPUs 4-7) -> all methods scored.
# No model is retrained; see benchmark/eval_ood.py.
set -e
cd ~/ScreenSense_CV_Project
source ~/miniconda3/etc/profile.d/conda.sh 2>/dev/null || source ~/anaconda3/etc/profile.d/conda.sh
conda activate screensense
DATA=${DATA:-benchmark_ood/codescan}
RUNS=${RUNS:-benchmark_runs_ood/codescan}
mkdir -p $RUNS/preds $RUNS/logs
python -m benchmark.ocr_cache --data $DATA --workers 40
for k in 0 1 2 3; do
  CUDA_VISIBLE_DEVICES=$k python -m benchmark.vlm infer --data $DATA --runs $RUNS --split test \
    --shard $k --nshards 4 --name vlm_zeroshot > $RUNS/logs/zs_$k.log 2>&1 &
  CUDA_VISIBLE_DEVICES=$((k+4)) python -m benchmark.vlm infer --data $DATA --runs $RUNS --split test \
    --shard $k --nshards 4 --adapter benchmark_runs/vlm_lora --name vlm_lora > $RUNS/logs/lora_$k.log 2>&1 &
done
wait
python -m benchmark.vlm merge --runs $RUNS --split test --nshards 4 --name vlm_zeroshot
python -m benchmark.vlm merge --runs $RUNS --split test --nshards 4 --name vlm_lora
python -m benchmark.eval_ood --data $DATA --runs $RUNS
echo ALL_DONE
