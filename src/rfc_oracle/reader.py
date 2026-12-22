"""Score discussion with the saved language model. Needs the `reader` extra."""

import json

import numpy as np
import pandas as pd
import torch
from torch import nn

from rfc_oracle.models import STATES, STEPS

LENGTH = 384
BATCH = 16


class Reader:
    """The live copy written by `scripts/train_reader.py --save`."""

    def __init__(self, folder):
        from transformers import AutoModel, AutoTokenizer

        self.tokenizer = AutoTokenizer.from_pretrained(folder, local_files_only=True)
        self.body = AutoModel.from_pretrained(
            folder, local_files_only=True, use_kernels=False, dtype=torch.float32
        ).eval()
        size = json.loads((folder / "config.json").read_text(encoding="utf-8"))["dim"]
        head = nn.Sequential(nn.Dropout(0.2), nn.Linear(size, STEPS * len(STATES)))
        head.load_state_dict(torch.load(folder / "head.pt", map_location="cpu", weights_only=True))
        self.head = head.eval()

    @torch.no_grad()
    def score(self, texts):
        """The `reader_` columns, one row per text."""
        tokens = self.tokenizer(texts, truncation=True, max_length=LENGTH)["input_ids"]
        chances = np.zeros((len(texts), STEPS, len(STATES)), dtype=np.float32)
        order = np.argsort([len(t) for t in tokens])
        for start in range(0, len(order), BATCH):
            rows = order[start : start + BATCH]
            batch = self.tokenizer.pad(
                {"input_ids": [tokens[i] for i in rows]}, return_tensors="pt"
            )
            mask = batch["attention_mask"]
            hidden = self.body(input_ids=batch["input_ids"], attention_mask=mask).last_hidden_state
            pooled = (hidden * mask[..., None]).sum(1) / mask.sum(1, keepdim=True)
            scores = self.head(pooled).view(-1, STEPS, len(STATES))
            chances[rows] = scores.softmax(-1).numpy()
        columns = {f"reader_rfc_{k + 1}": chances[:, k, STATES.index("rfc")] for k in range(STEPS)}
        for state in ("adopted", "iesg", "dormant"):
            columns[f"reader_{state}"] = chances[:, 0, STATES.index(state)]
        return pd.DataFrame(columns)
