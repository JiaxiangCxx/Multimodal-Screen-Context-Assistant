#!/bin/bash
# Training-split predictions of both VLMs (zero-shot on GPUs 0-3, LoRA on 4-7), then
# train/val/test metrics for every method (benchmark/eval_splits.py).
set -e
cd ~/ScreenSense_CV_Project
source ~/miniconda3/etc/profile.d/conda.sh 2>/dev/null || source ~/anaconda3/etc/profile.d/conda.sh
conda activate screensense
mkdir -p benchmark_runs/logs
for k in 0 1 2 3; do
  CUDA_VISIBLE_DEVICES=$k python -m benchmark.vlm infer --split train --shard $k --nshards 4 \
    --name vlm_zeroshot > benchmark_runs/logs/zs_train_$k.log 2>&1 &
  CUDA_VISIBLE_DEVICES=$((k+4)) python -m benchmark.vlm infer --split train --shard $k --nshards 4 \
    --adapter benchmark_runs/vlm_lora --name vlm_lora > benchmark_runs/logs/lora_train_$k.log 2>&1 &
done
wait
python -m benchmark.vlm merge --split train --nshards 4 --name vlm_zeroshot
python -m benchmark.vlm merge --split train --nshards 4 --name vlm_lora
python -m benchmark.eval_splits
echo ALL_DONE
