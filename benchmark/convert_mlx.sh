#!/bin/bash
# Convert a merged fine-tuned model (python -m benchmark.vlm export) to 4-bit MLX weights for Apple silicon.
# Runs on the Linux GPU server with the CPU build of MLX:  python3 -m venv ~/mlxconv &&
#   ~/mlxconv/bin/pip install "mlx[cpu]==0.32.5" "mlx-vlm==0.8.1"
#
#   bash benchmark/convert_mlx.sh qwen25vl3b  Qwen/Qwen2.5-VL-3B-Instruct
#   bash benchmark/convert_mlx.sh qwen3vl2b   Qwen/Qwen3-VL-2B-Instruct
#   bash benchmark/convert_mlx.sh smolvlm500m HuggingFaceTB/SmolVLM-500M-Instruct
#   bash benchmark/convert_mlx.sh smolvlm256m HuggingFaceTB/SmolVLM-256M-Instruct
#
# mlx-vlm 0.8.1 reads the original Hub config layout, while transformers 5 saves a nested one; the
# architecture is unchanged by LoRA merging, so the Hub config.json is used (dtype set to float16).
set -e
TAG=$1; HUB=$2; BITS=${3:-4}
SRC=~/ondevice_models/${TAG}_lora_fp16
OUT=~/ondevice_models/${TAG}_lora_mlx${BITS}
[ -f $SRC/config.transformers5.json ] || mv $SRC/config.json $SRC/config.transformers5.json
HUBCFG=$(ls ~/.cache/huggingface/hub/models--${HUB/\//--}/snapshots/*/config.json | head -1)
python3 - "$HUBCFG" "$SRC/config.json" <<'EOF'
import json, sys
c = json.load(open(sys.argv[1]))
c["torch_dtype"] = "float16"
json.dump(c, open(sys.argv[2], "w"), indent=2)
EOF
rm -rf $OUT
~/mlxconv/bin/python -m mlx_vlm convert --hf-path $SRC --mlx-path $OUT -q --q-bits $BITS --q-group-size 64 --dtype float16
rm -f $OUT/config.transformers5.json
du -sh $OUT
