#!/bin/bash
# Run every 4-bit MLX model on the Mac, one at a time (they would otherwise compete for the 8 GB of memory).
# Waits for a run that is already in progress. Usage: bash benchmark/run_ondevice_mac.sh [tags...]
cd "$(dirname "$0")/.."
TAGS=${@:-qwen25vl3b qwen3vl2b smolvlm500m smolvlm256m}
mkdir -p benchmark_runs/logs
while pgrep -f "benchmark.vlm_mlx" > /dev/null; do sleep 30; done
for t in $TAGS; do
  name=vlm_lora_${t}_mlx4
  if [ -f benchmark_runs/ondevice/${name}_test.json ]; then echo "skip $t (done)"; continue; fi
  echo "start $t $(date)"
  caffeinate -i .venv-vlm/bin/python -m benchmark.vlm_mlx --model ondevice_models/${t}_lora_mlx4 --name $name \
    --split test --prefilter reranker_mlp > benchmark_runs/logs/mac_${t}_mlx4_test.log 2>&1 \
    && echo "done $t $(date)" || echo "FAILED $t $(date)"
done
echo ALL_MAC_DONE
