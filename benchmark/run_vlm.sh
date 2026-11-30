#!/bin/bash
# Zero-shot inference on GPUs 0-3 and LoRA training on GPUs 4-7, then fine-tuned inference.
set -e
cd "$(dirname "$0")/.."
source ~/miniconda3/etc/profile.d/conda.sh
conda activate screensense
mkdir -p benchmark_runs/logs
MODE=${1:-all}
if [ "$MODE" = "zeroshot" ] || [ "$MODE" = "all" ]; then
  for split in val test; do
    for k in 0 1 2 3; do
      CUDA_VISIBLE_DEVICES=$k python -m benchmark.vlm infer --split $split --shard $k --nshards 4 \
        --name vlm_zeroshot > benchmark_runs/logs/zeroshot_${split}_$k.log 2>&1 &
    done
    wait
    python -m benchmark.vlm merge --split $split --nshards 4 --name vlm_zeroshot
  done
fi
if [ "$MODE" = "train" ] || [ "$MODE" = "all" ]; then
  CUDA_VISIBLE_DEVICES=4,5,6,7 torchrun --nproc_per_node 4 --master_port 29517 -m benchmark.vlm train \
    --out benchmark_runs/vlm_lora > benchmark_runs/logs/train.log 2>&1
  for split in val test; do
    for k in 0 1 2 3; do
      CUDA_VISIBLE_DEVICES=$((k+4)) python -m benchmark.vlm infer --split $split --shard $k --nshards 4 \
        --adapter benchmark_runs/vlm_lora --name vlm_lora > benchmark_runs/logs/lora_${split}_$k.log 2>&1 &
    done
    wait
    python -m benchmark.vlm merge --split $split --nshards 4 --name vlm_lora
  done
fi
echo "VLM $MODE finished"
