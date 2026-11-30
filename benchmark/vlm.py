"""VLM cause-frame scoring and grounding: zero-shot and LoRA fine-tuning (Qwen2.5-VL by default).

Score:  P(first answer token = "yes") vs "no" for (error text, earlier screenshot).
Ground: for the top-ranked frame, the model copies the causing line ("yes\\n<line>");
        the copied text is matched to the frame's OCR lines to get a box.

    # zero-shot / fine-tuned inference, sharded over GPUs (one process per GPU)
    CUDA_VISIBLE_DEVICES=0 python -m benchmark.vlm infer --split test --shard 0 --nshards 4 [--adapter DIR]
    python -m benchmark.vlm merge --split test --name vlm_zeroshot --nshards 4
    # LoRA fine-tuning with DDP
    torchrun --nproc_per_node 4 -m benchmark.vlm train --out benchmark_runs/vlm_lora
    # other backbones (same recipe): --model Qwen/Qwen3-VL-2B-Instruct | HuggingFaceTB/SmolVLM-500M-Instruct
    # merge a LoRA adapter into its base model for on-device conversion (fp16 safetensors + processor)
    python -m benchmark.vlm export --model MODEL --adapter DIR --out DIR
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import re
import time
from pathlib import Path

import torch

from benchmark.common import load_episodes, save_predictions
from benchmark.vlm_common import MAX_PIXELS, PROMPT, error_tail, load_image, match_line  # noqa: F401

MODEL_ID = "Qwen/Qwen2.5-VL-3B-Instruct"
DATA = Path("benchmark_data")
RUNS = Path("benchmark_runs")

VISION_NAMES = ("visual", "vision_model", "vision_tower")
LORA_TARGETS = r"^(?!.*(visual|vision)).*\.(q_proj|k_proj|v_proj|o_proj|gate_proj|up_proj|down_proj)$"


def vision_tower(model):
    for owner in (model, getattr(model, "model", None)):
        for name in VISION_NAMES:
            module = getattr(owner, name, None) if owner is not None else None
            if module is not None:
                return module
    raise RuntimeError("could not find the vision tower")


def _cast_floats(values, dtype):
    return tuple(v.to(dtype) if torch.is_tensor(v) and v.is_floating_point() else v for v in values)


def vision_fp32(model):
    """Keep the vision encoder in fp32: fp16 activations overflow on some screenshots.

    Inputs to the encoder are cast to fp32 and inputs to a separate fp16 connector (SmolVLM) back
    to fp16; Qwen-VL already casts inside the model, so these hooks do not change its numerics.
    """
    tower = vision_tower(model).float()
    tower.register_forward_pre_hook(
        lambda m, args, kwargs: (_cast_floats(args, torch.float32),
                                 dict(zip(kwargs, _cast_floats(kwargs.values(), torch.float32)))),
        with_kwargs=True)
    for owner in (model, getattr(model, "model", None)):
        connector = getattr(owner, "connector", None) if owner is not None else None
        if connector is not None:
            dtype = next(connector.parameters()).dtype
            connector.register_forward_pre_hook(lambda m, args, d=dtype: _cast_floats(args, d))
    return model


def end_of_turn(tokenizer):
    """The token that closes an assistant turn in the model's chat template."""
    vocab = tokenizer.get_vocab()
    for tok in ("<end_of_utterance>", "<|im_end|>"):  # SmolVLM's vocabulary also contains <|im_end|>
        if tok in vocab:
            return tok
    return tokenizer.eos_token


def load_model(adapter=None, device="cuda", model_id=MODEL_ID):
    from transformers import AutoModelForImageTextToText, AutoProcessor

    processor = AutoProcessor.from_pretrained(model_id)
    model = AutoModelForImageTextToText.from_pretrained(
        model_id, dtype=torch.float16, attn_implementation="sdpa")
    vision_fp32(model)
    model = model.to(device)
    if adapter:
        from peft import PeftModel
        model = PeftModel.from_pretrained(model, adapter)
    model.eval()
    return model, processor


def build_inputs(processor, image, error, answer_prefix=""):
    messages = [{"role": "user", "content": [
        {"type": "image"}, {"type": "text", "text": PROMPT.format(error=error)}]}]
    text = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    return processor(text=[text + answer_prefix], images=[image], return_tensors="pt")


def yes_no_ids(processor):
    tok = processor.tokenizer
    return (tok.encode("yes", add_special_tokens=False)[0],
            tok.encode("no", add_special_tokens=False)[0])


# ------------------------------------------------------------------ infer --

@torch.no_grad()
def infer(args):
    model, processor = load_model(args.adapter, model_id=args.model)
    yes_id, no_id = yes_no_ids(processor)
    episodes = load_episodes(Path(args.data), args.split)[args.shard::args.nshards]
    out = {}
    start = time.time()
    for n, e in enumerate(episodes, 1):
        error = error_tail(e.error_text)
        scored = []
        for f in e.candidates:
            inputs = build_inputs(processor, load_image(e.frame_path(f)), error).to("cuda")
            logits = model(**inputs).logits[0, -1].float()
            score = float(logits[yes_id] - logits[no_id])
            if not math.isfinite(score):
                raise RuntimeError(f"non-finite logits for {e.name} frame {f}")
            scored.append({"frame": f, "score": score, "box": None})
        scored.sort(key=lambda r: (-r["score"], -r["frame"]))
        top = scored[0]
        inputs = build_inputs(processor, load_image(e.frame_path(top["frame"])), error,
                              answer_prefix="yes\n").to("cuda")
        gen = model.generate(**inputs, max_new_tokens=48, do_sample=False)
        copied = processor.batch_decode(gen[:, inputs["input_ids"].shape[1]:],
                                        skip_special_tokens=True)[0]
        top["box"] = match_line(copied, e.ocr_lines(top["frame"]))
        top["copied"] = copied.strip()
        out[e.name] = scored
        if n % 10 == 0 or n == len(episodes):
            print(f"[shard {args.shard}] {n}/{len(episodes)} {time.time() - start:.0f}s", flush=True)
    path = Path(args.runs) / "vlm_shards" / f"{args.name}_{args.split}_{args.shard}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out))


def merge(args):
    preds = {}
    for k in range(args.nshards):
        preds.update(json.loads((Path(args.runs) / "vlm_shards" / f"{args.name}_{args.split}_{k}.json").read_text()))
    save_predictions(Path(args.runs) / "preds" / f"{args.name}_{args.split}.json", preds)
    print(f"merged {len(preds)} episodes -> {args.name}_{args.split}")


# ------------------------------------------------------------------ train --

def image_hash(path):
    return hashlib.md5(Path(path).read_bytes()).hexdigest()


def overlap(e, f):
    q = set(re.findall(r"[a-z_][a-z0-9_.]{2,}", e.error_text.lower()))
    t = set(re.findall(r"[a-z_][a-z0-9_.]{2,}", e.ocr_text(f).lower()))
    return len(q & t)


def make_examples(split, negatives=3, seed=0):
    rng = random.Random(seed)
    examples = []
    for e in load_episodes(DATA, split):
        seen = set()
        error = error_tail(e.error_text)
        pos = [f for f in e.candidates if e.is_cause(f)]
        neg = [f for f in e.candidates if not e.is_cause(f)]
        for f in pos:
            h = image_hash(e.frame_path(f))
            if h not in seen:
                seen.add(h)
                for _ in range(2):  # up-weight positives
                    examples.append((e.frame_path(f), error, "yes\n" + e.label["cause_line_text"]))
        hard = sorted(neg, key=lambda f: -overlap(e, f))
        chosen = []
        for f in hard + rng.sample(neg, len(neg)):
            h = image_hash(e.frame_path(f))
            if h not in seen and len(chosen) < negatives:
                seen.add(h)
                chosen.append(f)
        for f in chosen:
            examples.append((e.frame_path(f), error, "no"))
    rng.shuffle(examples)
    return examples


def encode_example(processor, path, error, answer):
    inputs = build_inputs(processor, load_image(path), error)
    prompt_len = inputs["input_ids"].shape[1]
    answer_ids = processor.tokenizer(answer + end_of_turn(processor.tokenizer), add_special_tokens=False,
                                      return_tensors="pt")["input_ids"]
    # Extend every per-token field (e.g. mm_token_type_ids) to the new length.
    for key, value in list(inputs.items()):
        if key != "input_ids" and torch.is_tensor(value) and value.dim() == 2 \
                and value.shape[0] == 1 and value.shape[1] == prompt_len:
            pad = torch.zeros((1, answer_ids.shape[1]), dtype=value.dtype)
            inputs[key] = torch.cat([value, pad], dim=1)
    inputs["input_ids"] = torch.cat([inputs["input_ids"], answer_ids], dim=1)
    inputs["attention_mask"] = torch.ones_like(inputs["input_ids"])
    labels = inputs["input_ids"].clone()
    labels[:, :prompt_len] = -100
    inputs["labels"] = labels
    return inputs


def train(args):
    import torch.distributed as dist
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForImageTextToText, AutoProcessor

    distributed = "RANK" in os.environ
    if distributed:
        dist.init_process_group("nccl")
        rank, world = dist.get_rank(), dist.get_world_size()
        torch.cuda.set_device(int(os.environ["LOCAL_RANK"]))
    else:
        rank, world = 0, 1
    device = torch.device("cuda", torch.cuda.current_device())
    torch.manual_seed(args.seed)

    processor = AutoProcessor.from_pretrained(args.model)
    model = AutoModelForImageTextToText.from_pretrained(
        args.model, dtype=torch.float16, attn_implementation="sdpa")
    vision_fp32(model)
    model = model.to(device)
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    model.enable_input_require_grads()
    lora = LoraConfig(r=args.rank, lora_alpha=2 * args.rank, lora_dropout=0.05,
                      target_modules=LORA_TARGETS,
                      task_type="CAUSAL_LM")
    model = get_peft_model(model, lora)
    for p in model.parameters():
        if p.requires_grad:
            p.data = p.data.float()  # fp32 adapters, fp16 frozen base
    if rank == 0:
        model.print_trainable_parameters()
    ddp = (torch.nn.parallel.DistributedDataParallel(model, device_ids=[device.index])
           if distributed else model)

    examples = make_examples("train", seed=args.seed)
    mine = examples[rank::world]
    steps_per_epoch = math.ceil(len(mine) / args.accum)
    total = steps_per_epoch * args.epochs
    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(params, lr=args.lr, weight_decay=0.0)
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: min(1.0, (s + 1) / args.warmup) *
        0.5 * (1 + math.cos(math.pi * min(s, total) / total)))
    scaler = torch.amp.GradScaler("cuda")
    log = []
    if rank == 0:
        print(f"examples: {len(examples)} (per rank {len(mine)}), optimizer steps: {total}", flush=True)
    step, start = 0, time.time()
    ddp.train()
    for epoch in range(args.epochs):
        random.Random(args.seed + epoch).shuffle(mine)
        running, count = 0.0, 0
        for i, (path, error, answer) in enumerate(mine):
            batch = encode_example(processor, path, error, answer).to(device)
            sync = (i + 1) % args.accum == 0 or i + 1 == len(mine)
            ctx = ddp.no_sync() if distributed and not sync else torch.enable_grad()
            with ctx:
                with torch.autocast("cuda", dtype=torch.float16):
                    loss = ddp(**batch).loss / args.accum
                scaler.scale(loss).backward()
            running += loss.item() * args.accum
            count += 1
            if sync:
                scaler.unscale_(opt)
                torch.nn.utils.clip_grad_norm_(params, 1.0)
                scaler.step(opt)
                scaler.update()
                opt.zero_grad(set_to_none=True)
                sched.step()
                step += 1
                if rank == 0 and (step % 10 == 0 or step == total):
                    entry = {"step": step, "epoch": epoch + 1, "loss": running / count,
                             "lr": sched.get_last_lr()[0], "elapsed_s": round(time.time() - start)}
                    log.append(entry)
                    print(json.dumps(entry), flush=True)
                    running, count = 0.0, 0
    if rank == 0:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        model.save_pretrained(out)
        (out / "train_log.json").write_text(json.dumps(
            {"args": vars(args), "examples": len(examples), "log": log}, indent=2))
        print("saved adapter to", out, flush=True)
    if distributed:
        dist.barrier()
        dist.destroy_process_group()


def export(args):
    """Merge a LoRA adapter into its base model and save fp16 weights + processor."""
    from peft import PeftModel
    from transformers import AutoModelForImageTextToText, AutoProcessor

    processor = AutoProcessor.from_pretrained(args.model)
    model = AutoModelForImageTextToText.from_pretrained(args.model, dtype=torch.float32)
    model = PeftModel.from_pretrained(model, args.adapter).merge_and_unload()
    model = model.to(torch.float16)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(out, safe_serialization=True)
    processor.save_pretrained(out)
    print("merged", args.adapter, "into", args.model, "->", out)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("infer")
    p.add_argument("--split", default="test")
    p.add_argument("--shard", type=int, default=0)
    p.add_argument("--nshards", type=int, default=1)
    p.add_argument("--adapter", default=None)
    p.add_argument("--model", default=MODEL_ID)
    p.add_argument("--name", default="vlm_zeroshot")
    p.add_argument("--data", default=str(DATA))
    p.add_argument("--runs", default=str(RUNS))
    p = sub.add_parser("merge")
    p.add_argument("--split", default="test")
    p.add_argument("--nshards", type=int, default=1)
    p.add_argument("--name", default="vlm_zeroshot")
    p.add_argument("--runs", default=str(RUNS))
    p = sub.add_parser("train")
    p.add_argument("--out", default=str(RUNS / "vlm_lora"))
    p.add_argument("--epochs", type=int, default=2)
    p.add_argument("--lr", type=float, default=1e-4)
    p.add_argument("--rank", type=int, default=16)
    p.add_argument("--accum", type=int, default=4)
    p.add_argument("--warmup", type=int, default=10)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--model", default=MODEL_ID)
    p = sub.add_parser("export")
    p.add_argument("--model", default=MODEL_ID)
    p.add_argument("--adapter", required=True)
    p.add_argument("--out", required=True)
    args = parser.parse_args()
    {"infer": infer, "merge": merge, "train": train, "export": export}[args.cmd](args)


if __name__ == "__main__":
    main()
