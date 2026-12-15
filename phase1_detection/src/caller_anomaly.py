# -*- coding: utf-8 -*-
"""
Caller behaviour anomaly detection.

Looks only at call metadata (no audio, no words), so it works even before
the caller says anything:

  hour                 hour of day the call arrives (0-23)
  calls_last_1h        calls from this number in the past hour
  calls_last_24h       calls from this number in the past 24 hours
  avg_prev_duration    average length (seconds) of this number's earlier calls
  days_known           days since this number first called (0 = brand new)
  in_contacts          1 if the number is in your contacts / whitelist
  is_international     1 if it is not a Pakistani number
  is_hidden            1 if caller ID is hidden
  series_hits_24h      calls in 24h from numbers sharing the same first 9 digits
                       (scam call centres dial from number series)

Main detector: an ECOD-style model (Li et al., 2022, "ECOD: Unsupervised
Outlier Detection Using Empirical Cumulative Distribution Functions").
For each feature it asks "how rare is a value this extreme among normal
callers?" and adds up -log(tail probability). Because the score is a sum of
one term per feature, its SHAP values are exact: each feature's term minus
that term's average over normal traffic.

An Isolation Forest (with TreeExplainer SHAP) is trained too, as a baseline.
It misses callers whose values go beyond anything seen in training (e.g. 6
calls in an hour when normal callers never pass 2), because tree splits
cannot extrapolate. The comparison is saved in results/anomaly_metrics.json.

The traffic here is simulated. Once Phase 3 logs real calls, retrain on them.
"""
import json
import os

import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import average_precision_score, roc_auc_score

from common import DATA_DIR, MODEL_DIR, RESULTS_DIR, SEED, utf8_console

FEATURES = ["hour", "calls_last_1h", "calls_last_24h", "avg_prev_duration", "days_known",
            "in_contacts", "is_international", "is_hidden", "series_hits_24h"]

FEATURE_TEXT = {
    "hour": "unusual time of day",
    "calls_last_1h": "many calls in the last hour",
    "calls_last_24h": "many calls today",
    "avg_prev_duration": "earlier calls were very short",
    "days_known": "brand-new number",
    "in_contacts": "not in contacts",
    "is_international": "international number",
    "is_hidden": "hidden caller ID",
    "series_hits_24h": "part of a number series calling today",
}


def simulate_normal(n, rng):
    in_contacts = rng.random(n) < 0.55
    # people in Pakistan call all day and well into the night; 1-6 am is rare
    hour = np.where(rng.random(n) < 0.97, rng.integers(8, 24, n), rng.choice([0, 7], n))
    return pd.DataFrame({
        "hour": hour,
        "calls_last_1h": rng.choice([1, 1, 1, 1, 2], n),
        "calls_last_24h": rng.choice([1, 1, 1, 2, 2, 3], n),
        "avg_prev_duration": np.where(in_contacts, rng.normal(180, 90, n),
                                      rng.normal(90, 60, n)).clip(0, 1200).round(),
        "days_known": np.where(in_contacts, rng.integers(30, 2000, n),
                               rng.choice([0, 0, 1, 5, 30, 200], n)),
        "in_contacts": in_contacts.astype(int),
        "is_international": (rng.random(n) < 0.04).astype(int),
        "is_hidden": (rng.random(n) < 0.01).astype(int),
        "series_hits_24h": rng.choice([0, 0, 0, 0, 1], n),
    })


def simulate_suspicious(n, rng):
    """Robocalls, scam call centres, repeat harassment."""
    kind = rng.choice(["robocall", "series", "harass", "night", "foreign"], n)
    rows = []
    for k in kind:
        r = {"hour": int(rng.integers(9, 21)), "calls_last_1h": 1, "calls_last_24h": 1,
             "avg_prev_duration": float(rng.integers(5, 40)), "days_known": 0,
             "in_contacts": 0, "is_international": 0, "is_hidden": 0, "series_hits_24h": 0}
        if k == "robocall":
            r.update(calls_last_1h=int(rng.integers(3, 9)), calls_last_24h=int(rng.integers(6, 25)))
        elif k == "series":
            r.update(series_hits_24h=int(rng.integers(4, 20)), calls_last_24h=int(rng.integers(1, 3)))
        elif k == "harass":
            r.update(calls_last_1h=int(rng.integers(4, 12)), calls_last_24h=int(rng.integers(10, 40)),
                     days_known=int(rng.integers(0, 30)), avg_prev_duration=float(rng.integers(0, 15)))
        elif k == "night":
            r.update(hour=int(rng.choice([0, 1, 2, 3, 4, 5])), calls_last_24h=int(rng.integers(1, 5)))
        elif k == "foreign":
            r.update(is_international=1, is_hidden=int(rng.random() < 0.5),
                     hour=int(rng.choice([1, 2, 3, 4, 10, 15])))
        rows.append(r)
    return pd.DataFrame(rows)


# which tail counts as "suspicious" for each feature
TAILS = {
    "hour": "both",
    "calls_last_1h": "right",
    "calls_last_24h": "right",
    "avg_prev_duration": "left",
    "days_known": "left",
    "in_contacts": "left",
    "is_international": "right",
    "is_hidden": "right",
    "series_hits_24h": "right",
}


class TailModel:
    """ECOD-style additive outlier score with exact per-feature SHAP values."""

    def fit(self, df):
        self.train = {f: np.sort(df[f].to_numpy(dtype=float)) for f in FEATURES}
        self.n = len(df)
        terms = self._terms(df)
        self.baseline = terms.mean(axis=0)            # E[term] over normal callers
        total = terms.sum(axis=1)
        self.threshold = float(np.quantile(total, 0.95))
        self.scale = float(np.quantile(total, 0.999))
        return self

    def _tail_p(self, f, x):
        v = self.train[f]
        right = (self.n - np.searchsorted(v, x, side="left") + 1) / (self.n + 1)
        left = (np.searchsorted(v, x, side="right") + 1) / (self.n + 1)
        mode = TAILS[f]
        if mode == "right":
            return right
        if mode == "left":
            return left
        return np.minimum(np.minimum(left, right) * 2, 1.0)

    def _terms(self, df):
        cols = [-np.log(self._tail_p(f, df[f].to_numpy(dtype=float))) for f in FEATURES]
        return np.column_stack(cols)

    def score_samples(self, df):
        return self._terms(df).sum(axis=1)

    def shap_values(self, df):
        return self._terms(df) - self.baseline


class CallerAnomaly:
    def __init__(self, model):
        self.model = model
        # a field we don't know is treated as typical, not as zero
        self.defaults = {f: float(np.median(v)) for f, v in model.train.items()}

    def score(self, meta):
        """0 = normal, 1 = very unusual. Returns score, flag and plain-language reasons."""
        row = {f: meta[f] if meta.get(f) is not None else self.defaults[f] for f in FEATURES}
        x = pd.DataFrame([row])[FEATURES]
        raw = float(self.model.score_samples(x)[0])
        score = float(np.clip(raw / (self.model.scale * 1.5), 0, 1))
        sv = self.model.shap_values(x)[0]
        reasons = [(FEATURE_TEXT[f], round(float(v), 2))
                   for f, v in sorted(zip(FEATURES, sv), key=lambda t: -t[1]) if v > 1.0][:3]
        return {"anomaly_score": round(score, 3), "flagged": raw >= self.model.threshold,
                "reasons": reasons}


def main():
    utf8_console()
    rng = np.random.default_rng(SEED)

    train = simulate_normal(4000, rng)
    test_norm = simulate_normal(1000, rng)
    test_sus = simulate_suspicious(250, rng)
    test = pd.concat([test_norm.assign(y=0), test_sus.assign(y=1)], ignore_index=True)

    def evaluate(name, train_scores, test_scores):
        thr = np.quantile(train_scores, 0.95)          # flag the top 5% of normal traffic
        flagged = test_scores >= thr
        r = {"roc_auc": round(float(roc_auc_score(test["y"], test_scores)), 4),
             "average_precision": round(float(average_precision_score(test["y"], test_scores)), 4),
             "caught_at_5pct_threshold": round(float(flagged[test["y"] == 1].mean()), 4),
             "false_alarm_at_5pct_threshold": round(float(flagged[test["y"] == 0].mean()), 4)}
        print(f"{name:<22} AUC {r['roc_auc']:.3f}  AP {r['average_precision']:.3f}  "
              f"caught {r['caught_at_5pct_threshold']:.1%}  false alarms {r['false_alarm_at_5pct_threshold']:.1%}")
        return r

    # baseline: Isolation Forest
    iso = IsolationForest(n_estimators=300, contamination="auto", random_state=SEED)
    iso.fit(train[FEATURES])
    iso_res = evaluate("Isolation Forest", -iso.score_samples(train[FEATURES]),
                       -iso.score_samples(test[FEATURES]))

    # main: ECOD-style tail model
    model = TailModel().fit(train)
    ecod_res = evaluate("Tail model (ECOD)", model.score_samples(train),
                        model.score_samples(test))

    joblib.dump(model, os.path.join(MODEL_DIR, "caller_anomaly.joblib"))
    pd.concat([train.assign(split="train"), test.assign(split="test")]).to_csv(
        os.path.join(DATA_DIR, "call_metadata_simulated.csv"), index=False)

    # global SHAP summary for the tail model
    sample = test.sample(400, random_state=SEED)
    imp = np.abs(model.shap_values(sample)).mean(axis=0)
    order = np.argsort(imp)
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.barh([FEATURES[i] for i in order], imp[order], color="#2c3e50")
    ax.set_xlabel("Mean |SHAP|")
    ax.set_title("What makes a caller look unusual")
    fig.tight_layout()
    fig.savefig(os.path.join(RESULTS_DIR, "anomaly_feature_importance.png"), dpi=150)
    plt.close(fig)

    ca = CallerAnomaly(model)
    print("\nExamples:")
    for name, meta in [
        ("Saved contact, afternoon", dict(hour=15, calls_last_1h=1, calls_last_24h=1, avg_prev_duration=240,
                                          days_known=800, in_contacts=1)),
        ("New number, 6 calls this hour", dict(hour=11, calls_last_1h=6, calls_last_24h=14,
                                               avg_prev_duration=10, days_known=0)),
        ("Hidden foreign number at 3 am", dict(hour=3, is_international=1, is_hidden=1)),
        ("Number series hitting today", dict(hour=13, series_hits_24h=12)),
    ]:
        r = ca.score(meta)
        print(f"  {name:<32} score={r['anomaly_score']:.2f} flagged={r['flagged']}  {r['reasons']}")

    with open(os.path.join(RESULTS_DIR, "anomaly_metrics.json"), "w", encoding="utf-8") as f:
        json.dump({"isolation_forest": iso_res, "tail_model_ecod": ecod_res,
                   "chosen": "tail_model_ecod",
                   "note": "Simulated call metadata. Retrain on real call logs from Phase 3."},
                  f, indent=2)


if __name__ == "__main__":
    # run through the module name so the saved model can be loaded from other scripts
    import caller_anomaly
    caller_anomaly.main()
