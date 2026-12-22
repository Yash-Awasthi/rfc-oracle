"""Base models for P(RFC within 24 months).

Every model is fitted "as of" a date and may only use outcomes that were known by then.
"""

import lightgbm as lgb
import numpy as np
import pandas as pd
import torch
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import QuantileTransformer
from torch import nn

from rfc_oracle.snapshots import FEATURES, HORIZON_MONTHS, STEP_MONTHS

LABEL = "rfc_24m"
LIVE = ["individual", "adopted", "iesg", "dormant"]
STATES = [*LIVE, "rfc"]
DORMANT, RFC = STATES.index("dormant"), STATES.index("rfc")
STEPS = HORIZON_MONTHS // STEP_MONTHS
NUMERIC = [name for name in FEATURES if name != "state"]


def known_by(frame, as_of, months):
    """Rows whose outcome `months` after the cutoff had been observed at `as_of`."""
    return (frame["cutoff"] + pd.DateOffset(months=months) <= as_of).to_numpy()


def recency_weight(frame, as_of, half_life_years):
    if half_life_years is None:
        return np.ones(len(frame))
    years = (as_of - frame["cutoff"]).dt.days.to_numpy() / 365.25
    return 0.5 ** (years / half_life_years)


class Encoder:
    """Numeric features, current state and, optionally, compressed title and abstract text."""

    def __init__(self, text_size=24, extra=()):
        self.text_size, self.extra = text_size, list(extra)

    def fit(self, frame):
        if self.text_size:
            texts = frame.drop_duplicates("name")["text"]
            self.tfidf = TfidfVectorizer(
                min_df=10, max_df=0.3, max_features=30000, sublinear_tf=True, stop_words="english"
            )
            self.svd = TruncatedSVD(self.text_size, random_state=0)
            self.svd.fit(self.tfidf.fit_transform(texts))
        return self

    def transform(self, frame):
        parts = [
            frame[NUMERIC].astype(float).to_numpy(),
            np.stack([(frame["state"] == s).to_numpy(float) for s in LIVE], axis=1),
        ]
        # Models saved before version 2 have no extra features.
        if extra := getattr(self, "extra", []):
            parts.append(frame[extra].astype(float).to_numpy())
        if self.text_size:
            unique = frame.drop_duplicates("name")
            vectors = self.svd.transform(self.tfidf.transform(unique["text"]))
            place = pd.Series(np.arange(len(unique)), index=unique["name"])
            parts.append(vectors[place[frame["name"]].to_numpy()])
        return np.concatenate(parts, axis=1).astype(np.float32)


def state_paths(frame, final_expiry=False):
    """State codes at steps 0 to STEPS; -1 where not observed.

    With `final_expiry`, a lineage that lapses never leaves the dormant state.
    """
    columns = ["state", *(f"state_{k}" for k in range(1, STEPS + 1))]
    paths = np.stack(
        [pd.Categorical(frame[c], categories=STATES).codes.astype(int) for c in columns], axis=1
    )
    if final_expiry:
        lapsed = np.logical_or.accumulate(paths == DORMANT, axis=1)
        paths = np.where(lapsed & (paths >= 0), DORMANT, paths)
    return paths


def boosting(**overrides):
    settings = {
        "n_estimators": 300,
        "learning_rate": 0.03,
        "num_leaves": 31,
        "min_child_samples": 100,
        "subsample": 0.8,
        "subsample_freq": 1,
        "colsample_bytree": 0.5,
        "reg_lambda": 5.0,
        "random_state": 0,
        "n_jobs": 8,
        "verbose": -1,
    }
    return lgb.LGBMClassifier(**(settings | overrides))


class DirectModel:
    """Gradient-boosted classifier for the 24-month label."""

    def __init__(self, half_life=None):
        self.half_life = half_life

    def fit(self, x, frame, as_of):
        use = known_by(frame, as_of, HORIZON_MONTHS)
        weight = recency_weight(frame[use], as_of, self.half_life)
        self.model = boosting().fit(x[use], frame.loc[use, LABEL], sample_weight=weight)
        return self

    def predict(self, x, frame):
        return self.model.predict_proba(x)[:, 1]


class PathModel:
    """Boosted transition model, rolled forward exactly over every state path.

    One classifier estimates P(state at step k | state at step k-1, k, features at the cutoff).
    Conditioning on cutoff-time features means nothing about the future has to be simulated.
    """

    def __init__(self, half_life=None, final_expiry=False):
        self.half_life, self.final_expiry = half_life, final_expiry

    @staticmethod
    def _inputs(x, step, previous):
        previous = np.broadcast_to(previous, len(x))
        extra = np.stack([np.full(len(x), step), *(previous == i for i in range(4))], axis=1)
        return np.concatenate([x, extra.astype(np.float32)], axis=1)

    def fit(self, x, frame, as_of):
        paths = state_paths(frame, self.final_expiry)
        weights = recency_weight(frame, as_of, self.half_life)
        inputs, targets, sample_weights = [], [], []
        for step in range(1, STEPS + 1):
            before, after = paths[:, step - 1], paths[:, step]
            use = known_by(frame, as_of, STEP_MONTHS * step) & (after >= 0) & (before != RFC)
            if self.final_expiry:
                use &= before != DORMANT
            inputs.append(self._inputs(x[use], step, before[use]))
            targets.append(after[use])
            sample_weights.append(weights[use])
        self.model = boosting(n_estimators=200, learning_rate=0.05).fit(
            np.concatenate(inputs),
            np.concatenate(targets),
            sample_weight=np.concatenate(sample_weights),
        )
        if self.final_expiry:
            # The model has no way back from dormant, so use the historical rate there.
            use = known_by(frame, as_of, HORIZON_MONTHS) & (frame["state"] == "dormant").to_numpy()
            self.dormant_rate = frame.loc[use, LABEL].mean()
        return self

    def predict(self, x, frame):
        start = state_paths(frame)[:, 0]
        chance = np.eye(len(STATES))[start]
        for step in range(1, STEPS + 1):
            following = np.zeros_like(chance)
            following[:, RFC] = chance[:, RFC]
            for state in range(len(LIVE)):
                if self.final_expiry and state == DORMANT:
                    following[:, DORMANT] += chance[:, DORMANT]
                    continue
                rows = chance[:, state] > 1e-9
                if rows.any():
                    moves = self.model.predict_proba(self._inputs(x[rows], step, state))
                    moved = np.zeros((rows.sum(), len(STATES)))
                    moved[:, self.model.classes_] = moves
                    following[rows] += chance[rows, state, None] * moved
            chance = following
        result = chance[:, RFC]
        if self.final_expiry:
            result = np.where(start == DORMANT, self.dormant_rate, result)
        return result


class Residual(nn.Module):
    def __init__(self, width, dropout):
        super().__init__()
        self.layers = nn.Sequential(
            nn.LayerNorm(width),
            nn.Linear(width, width * 2),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(width * 2, width),
            nn.Dropout(dropout),
        )

    def forward(self, x):
        return x + self.layers(x)


class NeuralPathModel:
    """Residual network that outputs a transition matrix for each step, trained on whole paths."""

    def __init__(self, half_life=None, width=128, depth=3, epochs=12, seeds=3):
        self.half_life, self.width, self.depth = half_life, width, depth
        self.epochs, self.seeds = epochs, seeds

    def _scale(self, x):
        scaled = self.scaler.transform(np.nan_to_num(x, nan=0.0)) / 2
        return torch.tensor(np.concatenate([scaled, np.isnan(x)], axis=1), dtype=torch.float32)

    def fit(self, x, frame, as_of):
        self.scaler = QuantileTransformer(
            n_quantiles=200, output_distribution="normal", subsample=50000, random_state=0
        ).fit(np.nan_to_num(x, nan=0.0))
        paths = state_paths(frame)
        for step in range(1, STEPS + 1):
            paths[~known_by(frame, as_of, STEP_MONTHS * step), step] = -1
        use = paths[:, 1] >= 0
        inputs, paths = self._scale(x[use]), torch.tensor(paths[use])
        weight = recency_weight(frame[use], as_of, self.half_life)
        weight = torch.tensor(weight / weight.mean(), dtype=torch.float32)
        self.networks = [self._train(inputs, paths, weight, seed) for seed in range(self.seeds)]
        return self

    def _train(self, inputs, paths, weight, seed):
        torch.manual_seed(seed)
        network = nn.Sequential(
            nn.Linear(inputs.shape[1], self.width),
            *(Residual(self.width, 0.2) for _ in range(self.depth)),
            nn.LayerNorm(self.width),
            nn.Linear(self.width, STEPS * len(LIVE) * len(STATES)),
        )
        batch = 1024
        total = self.epochs * (len(inputs) // batch + 1)
        optimizer = torch.optim.AdamW(network.parameters(), lr=2e-3, weight_decay=0.05)
        schedule = torch.optim.lr_scheduler.OneCycleLR(optimizer, 2e-3, total_steps=total)
        for _ in range(self.epochs):
            for rows in torch.randperm(len(inputs)).split(batch):
                logs = self._log_moves(network, inputs[rows])
                before, after = paths[rows, :-1], paths[rows, 1:]
                seen = (after >= 0) & (before != RFC)
                index = before.clamp(0, RFC - 1)[..., None, None].expand(-1, -1, 1, len(STATES))
                step_logs = logs.gather(2, index).squeeze(2)
                loss = -step_logs.gather(2, after.clamp(min=0)[..., None]).squeeze(2)
                loss = ((loss * seen).sum(1) * weight[rows]).mean()
                optimizer.zero_grad()
                loss.backward()
                nn.utils.clip_grad_norm_(network.parameters(), 1.0)
                optimizer.step()
                schedule.step()
        return network.eval()

    @staticmethod
    def _log_moves(network, inputs):
        shape = (len(inputs), STEPS, len(LIVE), len(STATES))
        return network(inputs).view(shape).log_softmax(-1)

    @torch.no_grad()
    def predict(self, x, frame):
        inputs = self._scale(x)
        start = torch.tensor(state_paths(frame)[:, 0])
        results = []
        for network in self.networks:
            moves = self._log_moves(network, inputs).exp()
            chance = nn.functional.one_hot(start, len(STATES)).float()
            for step in range(STEPS):
                following = torch.einsum("ns,nst->nt", chance[:, : len(LIVE)], moves[:, step])
                following[:, RFC] += chance[:, RFC]
                chance = following
            results.append(chance[:, RFC])
        return torch.stack(results).mean(0).numpy()
