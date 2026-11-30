#!/bin/bash
# Smaller VLM backbones for on-device use, trained with the same LoRA recipe as Qwen2.5-VL-3B
# (2 epochs, lr 1e-4, rank 16, effective batch 16), then scored on our val/test splits and on
# CodeSCAN, and finally merged into fp16 weights for MLX conversion.
#
#   bash benchmark/run_ondevice.sh qwen3vl2b   Qwen/Qwen3-VL-2B-Instruct            0,1,2,3
#   bash benchmark/run_ondevice.sh smolvlm500m HuggingFaceTB/SmolVLM-500M-Instruct  4,5
#   bash benchmark/run_ondevice.sh smolvlm256m HuggingFaceTB/SmolVLM-256M-Instruct  6,7
set -e
cd ~/ScreenSense_CV_Project
source ~/miniconda3/etc/profile.d/conda.sh 2>/dev/null || source ~/anaconda3/etc/profile.d/conda.sh
conda activate screensense
TAG=$1; MODEL=$2; GPUS=$3
IFS=, read -ra G <<< "$GPUS"
N=${#G[@]}
NAME=vlm_lora_$TAG
OOD_DATA=benchmark_ood/codescan
OOD_RUNS=benchmark_runs_ood/codescan
mkdir -p benchmark_runs/logs $OOD_RUNS/logs ~/ondevice_models

CUDA_VISIBLE_DEVICES=$GPUS torchrun --nproc_per_node $N --master_port $((29600 + G[0])) -m benchmark.vlm train \
  --model $MODEL --accum $((16 / N)) --out benchmark_runs/$NAME > benchmark_runs/logs/train_$TAG.log 2>&1

infer() {  # $1 data, $2 runs, $3 split
  for k in $(seq 0 $((N - 1))); do
    CUDA_VISIBLE_DEVICES=${G[$k]} python -m benchmark.vlm infer --model $MODEL --adapter benchmark_runs/$NAME \
      --data $1 --runs $2 --split $3 --shard $k --nshards $N --name $NAME > $2/logs/${NAME}_$3_$k.log 2>&1 &
  done
  wait
  python -m benchmark.vlm merge --runs $2 --split $3 --nshards $N --name $NAME
}
infer benchmark_data benchmark_runs val
infer benchmark_data benchmark_runs test
infer $OOD_DATA $OOD_RUNS test
CUDA_VISIBLE_DEVICES="" python -m benchmark.vlm export --model $MODEL --adapter benchmark_runs/$NAME \
  --out ~/ondevice_models/${TAG}_lora_fp16
echo "DONE $TAG"
