# -*- coding: utf-8 -*-
"""
Intrusion detection on the relays: the same ECOD-style tail model as the Phase 1
caller anomaly detector, applied to each relay's per-second counters.

Features per relay per second
  bad_ticket   packets without a valid access ticket (floods, scans that land)
  bad_auth     valid ticket but failed decryption (forged packets)
  replay       packets seen before (replay attacks)
  bad_epoch    packets with an expired key epoch (very old replays)
  loss_across  share of traffic that went IN to this relay but never came OUT on
               the other side, measured by its NEIGHBOURS (a rogue relay can lie
               about its own counters, not about what its neighbours saw)

Score = sum over features of -log(tail probability); per-feature terms are the
exact SHAP values (relative to their average on normal traffic).
"""
import numpy as np

FEATURES = ["bad_ticket", "bad_auth", "replay", "bad_epoch", "loss_across"]
REASON = {"bad_ticket": "junk without a valid ticket (flood / scan)",
          "bad_auth": "forged packets (valid ticket, failed decryption)",
          "replay": "replayed packets",
          "bad_epoch": "packets with an expired key",
          "loss_across": "traffic disappearing inside this relay"}


def relay_features(metrics, chain_order=("phone", "r1", "r2", "r3", "home"), names=None, trim=3):
    """metrics: list of per-node per-second dicts. Returns {(relay_slot, t): feature dict}.
    The first and last `trim` seconds are left out: during start-up and shutdown the
    neighbours' counters are naturally out of step and look like heavy loss."""
    by = {}
    for m in metrics:
        by[(m["node"], m["t"])] = m
    secs = sorted({m["t"] for m in metrics})
    if trim and len(secs) > 2 * trim:
        secs = secs[trim:-trim]
    out = {}
    names = names or {}
    for t in secs:
        for i, slot_name in enumerate(chain_order[1:-1], start=1):
            for node in names.get(slot_name, [slot_name]):
                m = by.get((node, t))
                if not m:
                    continue
                sent_in = got_out = 0
                for nb_slot in (chain_order[i - 1], chain_order[i + 1]):
                    for nb in names.get(nb_slot, [nb_slot]):
                        nm = by.get((nb, t))
                        if nm:
                            sent_in += nm["out_to"].get(node, 0)
                            got_out += nm["in_from"].get(node, 0)
                loss = max(0.0, 1 - got_out / sent_in) if sent_in >= 20 else 0.0
                out[(slot_name, t)] = {"node": node, "bad_ticket": m["bad_ticket"], "bad_auth": m["bad_auth"],
                                       "replay": m["replay"], "bad_epoch": m["bad_epoch"],
                                       "loss_across": round(loss, 4)}
    return out


class TailModel:
    def fit(self, X):
        X = np.asarray(X, dtype=float)
        self.train = [np.sort(X[:, j]) for j in range(X.shape[1])]
        self.n = len(X)
        terms = self._terms(X)
        self.baseline = terms.mean(axis=0)
        self.threshold = float(np.quantile(terms.sum(axis=1), 0.995)) + 0.5
        return self

    def _terms(self, X):
        X = np.atleast_2d(np.asarray(X, dtype=float))
        cols = []
        for j, v in enumerate(self.train):
            right = (self.n - np.searchsorted(v, X[:, j], side="left") + 1) / (self.n + 1)
            cols.append(-np.log(np.minimum(right, 1.0)))
        return np.column_stack(cols)

    def score(self, X):
        return self._terms(X).sum(axis=1)

    def explain(self, x):
        sv = (self._terms([x]) - self.baseline)[0]
        order = np.argsort(-sv)
        return [(FEATURES[j], round(float(sv[j]), 2)) for j in order if sv[j] > 1.0][:2]
