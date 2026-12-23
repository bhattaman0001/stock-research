"""
finetune: train the answer-writing model on your approved answers, on this Mac, with Apple's MLX.

  1. prepare : data/finetune/approved.jsonl (answers you gave a thumbs up) plus train/valid.jsonl from finetune_data.py, if built,
               -> data/finetune/mlx/train.jsonl and valid.jsonl, in the chat format MLX reads ({"messages": [...]} per line)
  2. train   : LoRA training (small add-on weights; the base model stays as it is) -> data/finetune/adapters
  3. export  : fuse the add-on into a full model -> data/finetune/fused, then load it into Ollama as `stock-helper-ft`
               (pick it in the app's "Local model" list)

Base model: Gemma 4 12B, 4-bit (MLX build): the same model the app answers with, and an architecture Ollama can import. It is trained
with small batches and gradient checkpointing to fit in 16 GB. Training unloads the Ollama models first, so the app's answers are slow
while it runs.

Run:  .venv/bin/python -m stock_research.finetune all --iters 200
      .venv/bin/python -m stock_research.finetune prepare            (just count and write the data)
"""
from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
from pathlib import Path

from stock_research import config, llm

BASE = "mlx-community/gemma-4-12B-it-4bit"            # the same model family the app answers with (gemma4:12b)
DIR = config.DATA_DIR / "finetune"
MLX_DATA, ADAPTERS, FUSED = DIR / "mlx", DIR / "adapters", DIR / "fused"
OLLAMA_NAME = "stock-helper-ft"
MIN_EXAMPLES = 20                    # fewer than this teaches little; training still runs, with a warning


def _rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text().splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if [m.get("role") for m in row.get("messages", [])][-2:] == ["user", "assistant"]:
            out.append({"messages": row["messages"]})
    return out


def prepare(seed: int = 7, log=print) -> dict:
    """Collect every example into MLX's train/valid files. Approved answers are split 90/10; finetune_data.py's own split is kept."""
    approved = _rows(DIR / "approved.jsonl")
    train, valid = _rows(DIR / "train.jsonl"), _rows(DIR / "valid.jsonl")
    random.Random(seed).shuffle(approved)
    cut = max(1, len(approved) // 10) if len(approved) > 1 else 0
    valid += approved[:cut]
    train += approved[cut:]
    if not valid and train:
        valid = train[-1:]                                   # MLX needs a validation file; with very little data reuse one example
    MLX_DATA.mkdir(parents=True, exist_ok=True)
    for name, rows in (("train", train), ("valid", valid)):
        (MLX_DATA / f"{name}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    stats = {"approved": len(approved), "train": len(train), "valid": len(valid)}
    log(f"Examples: {stats['train']} to train on, {stats['valid']} to check against ({stats['approved']} of them answers you approved).")
    if len(train) < MIN_EXAMPLES:
        log(f"Note: under {MIN_EXAMPLES} examples the model learns little. Give more answers a thumbs up, or build more with finetune_data.py.")
    return stats


def _ollama() -> str:
    return next((str(Path(p).expanduser()) for p in llm.OLLAMA_PLACES if Path(p).expanduser().exists()), "ollama")


def _run(args: list[str], log=print) -> None:
    log("$ " + " ".join(args))
    subprocess.run(args, check=True)


def train(iters: int = 200, log=print) -> None:
    """LoRA on the 4-bit base: batch 1, 8 layers, gradient checkpointing, so it fits next to macOS in 16 GB."""
    for m in llm.available_models():                         # free the memory Ollama holds; it reloads on the next question
        subprocess.run([_ollama(), "stop", m], capture_output=True)
    _run([sys.executable, "-m", "mlx_lm", "lora", "--model", BASE, "--train", "--data", str(MLX_DATA), "--adapter-path", str(ADAPTERS),
          "--iters", str(iters), "--batch-size", "1", "--num-layers", "8", "--max-seq-length", "3072", "--grad-checkpoint",
          "--steps-per-eval", str(max(10, iters // 4)), "--save-every", str(max(10, iters // 2))], log)


def _text_only(config_path: Path) -> None:
    """MLX trains and saves only the text part of Gemma 4, but the saved settings still announce its audio and vision parts; Ollama
    then refuses to run it ("embed_audio weights are missing"). Drop those entries so the model is plainly text-only."""
    cfg = json.loads(config_path.read_text())
    for key in [k for k in cfg if k.startswith(("audio", "vision")) or k in ("boa_token_id", "eoa_token_index")]:
        cfg.pop(key)
    config_path.write_text(json.dumps(cfg, indent=2))


def export(log=print) -> None:
    """Fuse the add-on into the base (full precision, so Ollama can read it), then create the Ollama model, stored at 4-bit (int4)."""
    _run([sys.executable, "-m", "mlx_lm", "fuse", "--model", BASE, "--adapter-path", str(ADAPTERS), "--save-path", str(FUSED), "--dequantize"], log)
    _text_only(FUSED / "config.json")
    modelfile = DIR / "Modelfile"
    modelfile.write_text(f"FROM {FUSED}\nPARAMETER temperature 0.1\n")
    _run([_ollama(), "create", OLLAMA_NAME, "--quantize", "int4", "-f", str(modelfile)], log)
    import shutil
    shutil.rmtree(FUSED, ignore_errors=True)                 # ~22 GB, no longer needed once Ollama has its own copy
    log(f"Done: pick '{OLLAMA_NAME}' in the app's Local model list to use it.")


def main() -> None:
    p = argparse.ArgumentParser(description="Fine-tune the answer model on your approved answers (MLX, on this Mac).")
    p.add_argument("step", choices=["prepare", "train", "export", "all"])
    p.add_argument("--iters", type=int, default=200, help="training steps (about 1 to 3 seconds each on an M1 Pro)")
    a = p.parse_args()
    if a.step in ("prepare", "all"):
        if not prepare()["train"]:
            sys.exit("Nothing to train on yet: give some answers a thumbs up first.")
    if a.step in ("train", "all"):
        train(a.iters)
    if a.step in ("export", "all"):
        export()


if __name__ == "__main__":
    main()
