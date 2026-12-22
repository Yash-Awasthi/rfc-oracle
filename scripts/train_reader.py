# /// script
# requires-python = ">=3.12,<3.15"
# dependencies = ["torch", "transformers", "pandas", "pyarrow", "numpy", "scikit-learn"]
# [tool.uv.sources]
# torch = { index = "cuda" }
# [[tool.uv.index]]
# name = "cuda"
# url = "https://download.pytorch.org/whl/cu126"
# explicit = true
# ///
"""Fine-tune a small 2018-era language model on draft discussion, one copy per past date.

Each copy learns only from outcomes known at its date and scores the drafts alive in the following
months. No draft is ever scored by a copy that has seen its later outcome.
"""

import argparse
import os
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from sklearn.metrics import average_precision_score
from torch import nn
from transformers import AutoModel, AutoTokenizer

STATES = ["individual", "adopted", "iesg", "dormant", "rfc"]
STEPS = 4
SEALED = pd.Timestamp("2022-01-01", tz="UTC")
MODEL = os.environ.get("RFC_ORACLE_READER", "distilbert-base-uncased")


class Reader(nn.Module):
    def __init__(self):
        super().__init__()
        self.body = AutoModel.from_pretrained(MODEL, use_kernels=False)
        self.head = nn.Sequential(
            nn.Dropout(0.2), nn.Linear(self.body.config.hidden_size, STEPS * len(STATES))
        )

    def forward(self, ids, mask):
        hidden = self.body(input_ids=ids, attention_mask=mask).last_hidden_state
        pooled = (hidden * mask[..., None]).sum(1) / mask.sum(1, keepdim=True)
        return self.head(pooled).view(-1, STEPS, len(STATES)).float()


def batches(tokens, order, size, pad):
    for start in range(0, len(order), size):
        rows = order[start : start + size]
        longest = max(len(tokens[i]) for i in rows)
        ids = torch.full((len(rows), longest), pad)
        for j, i in enumerate(rows):
            ids[j, : len(tokens[i])] = torch.tensor(tokens[i])
        yield rows, ids.cuda(non_blocking=True), (ids != pad).cuda(non_blocking=True)


def grouped_by_length(tokens, size, rng):
    """Random batches of similar length, which wastes less padding."""
    order = rng.permutation(len(tokens))
    pool = size * 50
    chunks = []
    for start in range(0, len(order), pool):
        part = sorted(order[start : start + pool], key=lambda i: len(tokens[i]))
        chunks += [part[i : i + size] for i in range(0, len(part), size)]
    rng.shuffle(chunks)
    return np.concatenate([np.array(c) for c in chunks if len(c) == size] or chunks)


def train(tokens, targets, args, pad):
    torch.manual_seed(0)
    rng = np.random.default_rng(0)
    model = Reader().cuda()
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.rate, weight_decay=0.01)
    total = args.epochs * (len(tokens) // args.batch + 1)
    schedule = torch.optim.lr_scheduler.OneCycleLR(
        optimizer, args.rate, total_steps=total, pct_start=0.1, anneal_strategy="linear"
    )
    targets = torch.tensor(targets).cuda()
    model.train()
    for _ in range(args.epochs):
        order = grouped_by_length(tokens, args.batch, rng)
        for rows, ids, mask in batches(tokens, order, args.batch, pad):
            with torch.autocast("cuda", dtype=torch.bfloat16):
                scores = model(ids, mask)
            loss = nn.functional.cross_entropy(
                scores.reshape(-1, len(STATES)), targets[rows].reshape(-1), ignore_index=-1
            )
            optimizer.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            schedule.step()
    return model.eval()


@torch.no_grad()
def predict(model, tokens, args, pad):
    result = np.zeros((len(tokens), STEPS, len(STATES)), dtype=np.float32)
    order = np.argsort([len(t) for t in tokens])
    for rows, ids, mask in batches(tokens, order, args.batch * 4, pad):
        with torch.autocast("cuda", dtype=torch.bfloat16):
            result[rows] = model(ids, mask).softmax(-1).cpu().numpy()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dates", nargs="+", help="training dates such as 2015-01")
    parser.add_argument("--data", type=Path, default=Path("data/reader_inputs.parquet"))
    parser.add_argument("--out", type=Path, default=Path("data/reader"))
    parser.add_argument("--months", type=int, default=12, help="how long each copy is used")
    parser.add_argument("--epochs", type=int, default=2)
    parser.add_argument("--batch", type=int, default=32)
    parser.add_argument("--rate", type=float, default=3e-5)
    parser.add_argument("--length", type=int, default=384)
    parser.add_argument("--save", type=Path, help="save the trained copy here instead of scoring")
    args = parser.parse_args()
    if args.save and len(args.dates) != 1:
        parser.error("--save needs exactly one date")
    args.out.mkdir(parents=True, exist_ok=True)

    data = pd.read_parquet(args.data)
    tokenizer = AutoTokenizer.from_pretrained(MODEL)
    tokens = tokenizer(data["text"].tolist(), truncation=True, max_length=args.length)["input_ids"]
    paths = np.stack(
        [
            pd.Categorical(data[f"state_{k}"], categories=STATES).codes.astype(np.int64)
            for k in range(1, STEPS + 1)
        ],
        axis=1,
    )
    pad = tokenizer.pad_token_id

    for text in args.dates:
        out = args.out / f"{text}.parquet"
        if out.exists() and not args.save:
            continue
        started = time.time()
        as_of = pd.Timestamp(f"{text}-01", tz="UTC")
        targets = paths.copy()
        for k in range(1, STEPS + 1):
            unknown = data["cutoff"] + pd.DateOffset(months=6 * k) > as_of
            targets[unknown.to_numpy(), k - 1] = -1
        learn = np.flatnonzero((targets >= 0).any(axis=1))
        until = as_of + pd.DateOffset(months=args.months)
        score = np.flatnonzero((data["cutoff"] >= as_of) & (data["cutoff"] < until))
        model = train([tokens[i] for i in learn], targets[learn], args, pad)
        if args.save:
            args.save.mkdir(parents=True, exist_ok=True)
            model.body.save_pretrained(args.save)
            tokenizer.save_pretrained(args.save)
            torch.save(model.head.state_dict(), args.save / "head.pt")
            print(f"saved a copy that learned from {len(learn)} rows", flush=True)
            return
        chances = predict(model, [tokens[i] for i in score], args, pad)
        result = data.iloc[score][["name", "cutoff"]].copy()
        for k in range(STEPS):
            result[f"reader_rfc_{k + 1}"] = chances[:, k, STATES.index("rfc")]
        for state in ("adopted", "iesg", "dormant"):
            result[f"reader_{state}"] = chances[:, 0, STATES.index(state)]
        result.to_parquet(out, index=False)

        note = f"{text}: learned from {len(learn)}, scored {len(score)}"
        # Outcomes in the sealed test period and later are never scored here.
        if until <= SEALED:
            y = data.iloc[score]["rfc_24m"].to_numpy(float)
            ap = average_precision_score(y, result[f"reader_rfc_{STEPS}"])
            note += f", PR-AUC {ap:.3f} (base {y.mean():.3f})"
        print(f"{note}, {time.time() - started:.0f}s", flush=True)
        del model
        torch.cuda.empty_cache()


if __name__ == "__main__":
    main()
