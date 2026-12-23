"""The forecaster used by the command-line tool."""

import numpy as np
import pandas as pd
from scipy.special import expit, logit

from rfc_oracle.backtest import candidates
from rfc_oracle.calibrate import recent_climate
from rfc_oracle.models import LABEL, STEPS, Encoder, known_by
from rfc_oracle.snapshots import FEATURES, HORIZON_MONTHS


class Forecaster:
    """The plain average, in log-odds, of the six base models."""

    def __init__(self, extra=(), climate=False):
        self.extra, self.climate = list(extra), climate

    def fit(self, data, as_of):
        self.as_of = as_of
        self.shift = recent_climate(data, as_of) if self.climate else 0.0
        self.encoder = Encoder(extra=self.extra).fit(data)
        x = self.encoder.transform(data)
        self.models = {}
        for name, model in candidates().items():
            self.models[name] = model.fit(x, data, as_of)
            print(f"fitted {name}", flush=True)
        recent = data[known_by(data, as_of, HORIZON_MONTHS)]
        recent = recent[recent["cutoff"] >= recent["cutoff"].max() - pd.DateOffset(months=30)]
        self.recent_rates = recent.groupby("state")[LABEL].mean().to_dict()
        return self

    def predict(self, rows):
        rows = rows.assign(**{f"state_{k}": None for k in range(1, STEPS + 1)})
        x = self.encoder.transform(rows)
        each = {name: model.predict(x, rows) for name, model in self.models.items()}
        odds = [logit(np.clip(p.astype(float), 1e-4, 1 - 1e-4)) for p in each.values()]
        # Models saved before version 3 have no shift.
        shift = getattr(self, "shift", 0.0)
        return expit(np.mean(odds, axis=0) + shift), pd.DataFrame(each)

    def drivers(self, rows):
        """Push of each feature on the classifier's log-odds, one row per draft."""
        x = self.encoder.transform(rows)
        parts = self.models["direct_recent"].model.predict_proba(x, pred_contrib=True)
        numeric = [name for name in FEATURES if name != "state"]
        size = len(numeric)
        table = pd.DataFrame(parts[:, :size], columns=numeric)
        table["state"] = parts[:, size : size + 4].sum(axis=1)
        # Models saved before version 2 have no extra features.
        extra = getattr(self, "extra", [])
        end = size + 4 + len(extra)
        table[extra] = parts[:, size + 4 : end]
        table["title and abstract"] = parts[:, end:-1].sum(axis=1)
        return table
