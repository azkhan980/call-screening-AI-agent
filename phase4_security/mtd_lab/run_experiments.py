# -*- coding: utf-8 -*-
"""
Moving Target Defense lab: experiments.

E1  Cost of hopping      no hopping vs hop every 10 s / 1 s / 0.5 s: delay, jitter, loss
E2  Cover traffic        can a wire-tapper tell talking from silence, with and without cover?
E3  Attacks + detection  flood (stale / following), replay, forgery, rogue relay;
                         ECOD detector on every relay; rogue relay is burned and replaced
E4  Blind scanning       random probes against a fixed endpoint vs a hopping one

Usage:  python run_experiments.py            (about 6-7 minutes)
        python run_experiments.py --quick    (shorter runs, about 3 minutes)
Results: results/mtd_results.json and results/*.png
"""
import argparse
import json
import multiprocessing as mp
import os
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from attacker import run_attacker
from chain import Chain, summarize
import chain as chain_mod
from detector import FEATURES, REASON, TailModel, relay_features

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "results")
os.makedirs(OUT, exist_ok=True)
RESULTS = {}


def log(msg):
    print(msg, flush=True)


def feature_matrix(feats):
    keys = sorted(feats)
    return keys, np.array([[feats[k][f] for f in FEATURES] for k in keys])


# ------------------------------------------------------------------ E1
def e1(dur):
    log("\n=== E1  Cost of hopping (delay, jitter, loss) ===")
    rows, normal_metrics = {}, None
    for label, hop in [("no hopping", 0), ("every 10 s", 10), ("every 1 s", 1), ("every 0.5 s", 0.5)]:
        c = Chain(hop_interval=hop)
        c.start()
        c.run_for(dur)
        rep = c.stop()
        s = summarize(rep)
        # losses near endpoint changes
        if hop and rep:
            last = max(v[0] for v in rep.values()) - 1.5          # ignore frames still in flight at shutdown
            near = [v for v in rep.values() if v[0] < last and ((v[0] % hop) < 0.06 or (v[0] % hop) > hop - 0.06)]
            s["loss_near_hop_pct"] = round(100 * sum(1 for v in near if v[1] is None) / max(1, len(near)), 3)
        s["bind_failures"] = sum(m.get("bind_fail", 0) for m in c.metrics)
        s["worst_freeze_ms"] = max((m.get("stall_ms", 0) for m in c.metrics), default=0)
        rows[label] = s
        log(f"  {label:<12} {s}")
        if hop == 1:
            normal_metrics = c.metrics
    RESULTS["E1_hopping_cost"] = rows
    plot_e1(rows)
    return normal_metrics


def plot_e1(rows):
    labels = list(rows)
    fig, ax = plt.subplots(1, 2, figsize=(9, 3.6))
    ax[0].bar(labels, [rows[l]["rtt_mean_ms"] for l in labels], color="#2c3e50")
    ax[0].errorbar(labels, [rows[l]["rtt_mean_ms"] for l in labels],
                   yerr=[rows[l]["jitter_ms"] for l in labels], fmt="none", color="#c0392b", capsize=4)
    ax[0].axhline(300, ls="--", color="grey"); ax[0].text(-0.4, 290, "300 ms voice limit", va="top", fontsize=8)
    ax[0].set_ylim(0, 330)
    ax[0].set_ylabel("Round trip (ms), red = jitter"); ax[0].set_title("Delay through 3 relays")
    loss = [rows[l]["loss_pct"] for l in labels]
    ax[1].bar(labels, loss, color="#16a085")
    ax[1].set_ylim(0, max(1.0, max(loss) * 1.3))
    for i, (l, v) in enumerate(zip(labels, loss)):
        ax[1].text(i, max(1.0, max(loss) * 1.3) * 0.04, f"{v:.1f}%\n({rows[l]['lost']} of {rows[l]['frames']})",
                   ha="center", fontsize=8)
    ax[1].set_ylabel("Frames lost (%)"); ax[1].set_title("Loss")
    for a in ax:
        a.tick_params(axis="x", rotation=20)
    fig.tight_layout(); fig.savefig(os.path.join(OUT, "e1_hopping_cost.png"), dpi=150); plt.close(fig)


# ------------------------------------------------------------------ E2
def e2(dur):
    log("\n=== E2  Cover traffic: can a wire-tapper tell talking from silence? ===")
    res = {}
    fig, axes = plt.subplots(2, 1, figsize=(9, 4.4), sharex=True)
    for ax, cover in zip(axes, (False, True)):
        c = Chain(hop_interval=1, cover=cover, talk_pattern=(3, 3), tap=True)
        c.start()
        t0 = time.time()
        seen = []
        end = t0 + dur
        while time.time() < end:
            try:
                ts, dest, pkt = c.tap_q.get(timeout=0.2)
                seen.append((ts, len(pkt)))
            except Exception:
                pass
        c.stop()
        seen = np.array(seen)
        start = float(seen[:, 0].min())               # phone's first packet = start of its talk cycle
        win = 0.2
        edges = np.arange(start + 1, start + dur - 2, win)
        counts = np.histogram(seen[:, 0], bins=edges)[0]
        mids = (edges[:-1] + edges[1:]) / 2
        talking = ((mids - start) % 6) < 3
        # best possible threshold classifier on packet counts
        best = max(np.mean((counts >= th) == talking) for th in np.unique(np.r_[counts, counts.max() + 1]))
        sizes = np.unique(seen[:, 1]).astype(int).tolist()
        key = "cover ON" if cover else "cover OFF"
        res[key] = {"talk_vs_silence_accuracy": round(float(best), 3), "packet_sizes_seen": sizes,
                    "packets_per_s_talking": round(float(counts[talking].mean() / win), 1),
                    "packets_per_s_silent": round(float(counts[~talking].mean() / win), 1)}
        log(f"  {key:<9} {res[key]}")
        ax.plot(mids - start, counts / win, color="#2c3e50", lw=1)
        ax.fill_between(mids - start, 0, 60, where=talking, color="#f39c12", alpha=0.2, step="mid")
        ax.set_ylabel("packets/s"); ax.set_ylim(0, 60)
        ax.set_title(f"{key}: wire-tapper guesses talking vs silence with {best:.0%} accuracy", fontsize=9)
    axes[1].set_xlabel("seconds (orange = talking)")
    fig.tight_layout(); fig.savefig(os.path.join(OUT, "e2_cover_traffic.png"), dpi=150); plt.close(fig)
    RESULTS["E2_cover_traffic"] = res


# ------------------------------------------------------------------ E3
ATTACKS = [
    ("flood_stale", "r1", {"rate": 1500}),
    ("flood_follow", "r1", {"rate": 1500}),
    ("replay", "r1", {"delay": 0.1}),
    ("forge", "r1", {"rate": 300}),
    ("rogue", "r2", {"drop": 0.3}),
]


def e3(train_metrics, dur, a_start, a_len):
    log("\n=== E3  Attacks, detection and automatic relay replacement ===")
    Xtr = feature_matrix(relay_features(train_metrics))[1]
    # learn "normal" only from clean seconds: if the machine itself was losing traffic
    # during the training run, that loss must not be learned as normal behaviour
    li = FEATURES.index("loss_across")
    clean = Xtr[:, li] <= 0.02
    log(f"  detector trained on {int(clean.sum())} clean relay-seconds "
        f"({int((~clean).sum())} lossy ones left out)")
    model = TailModel().fit(Xtr[clean] if clean.sum() >= 20 else Xtr)
    # false alarms on a fresh normal run
    c = Chain(hop_interval=1)
    c.start(); c.run_for(dur); c.stop()
    keys, X = feature_matrix(relay_features(c.metrics))
    fl = model.score(X) >= model.threshold
    fa = float(np.mean(fl))
    n_alerts = 0
    for r in ("r1", "r2", "r3"):
        f_r = np.array([f for k, f in zip(keys, fl) if k[0] == r])
        n_alerts += int((f_r[1:] & f_r[:-1]).sum()) if len(f_r) > 1 else 0
    log(f"  normal traffic: single-second alarms on {fa:.1%} of relay-seconds, "
        f"{n_alerts} alerts (2 in a row) in {len(keys)} relay-seconds")
    table = {"normal_alarm_rate_per_relay_second": round(fa, 4), "normal_alerts_2_in_a_row": n_alerts,
             "normal_relay_seconds": len(keys)}
    timeline = None
    for mode, target, params in ATTACKS:
        c = Chain(hop_interval=1, tap=(mode != "rogue"))
        c.start()
        t_att0 = time.time() + a_start
        t_att1 = t_att0 + a_len
        att = None
        if mode != "rogue":
            parent, child = mp.Pipe()
            att = mp.Process(target=run_attacker, args=(mode, c.tap_q, t_att0, t_att1, params, child), daemon=True)
            att.start()
        state = {"burned": None, "flag_streak": 0, "first_flag": None, "names": {"r2": ["r2"]}}

        def every(chain, sec):
            if mode == "rogue" and time.time() >= t_att0 and not state.get("rogue_on"):
                chain.set_rogue("r2", params["drop"]); state["rogue_on"] = True
            chain.collect()
            feats = relay_features(chain.metrics, names={"r2": state["names"]["r2"]}, trim=0)
            k = ("r2" if mode == "rogue" else target, sec - 2)        # judge the last complete second
            if k in feats and k[1] >= int(t_att0) - 1:
                x = [feats[k][f] for f in FEATURES]
                if model.score([x])[0] >= model.threshold:
                    state["flag_streak"] += 1
                    if state["first_flag"] is None:
                        state["first_flag"] = (k[1], model.explain(x))
                    if (mode == "rogue" and state["flag_streak"] >= 2 and not state["burned"]
                            and model.explain(x) and model.explain(x)[0][0] == "loss_across"):
                        new = chain.burn("r2")
                        state["burned"] = time.time()
                        state["names"]["r2"].append(new)
                else:
                    state["flag_streak"] = 0

        c.run_for(dur, every_second=every)
        rep = c.stop()
        sent = None
        if att:
            sent = parent.recv() if parent.poll(3) else None
            att.join(timeout=2)
        feats = relay_features(c.metrics, names={"r2": state["names"]["r2"]})
        tgt = "r2" if mode == "rogue" else target
        secs = sorted(t for (s, t) in feats if s == tgt)
        # which seconds were really under attack: any second overlapping the attack window;
        # for the rogue relay only until it was burned (after that it is a new, healthy relay)
        end_t = state["burned"] if (mode == "rogue" and state["burned"]) else t_att1
        lab = np.array([int(t_att0) <= t <= int(end_t) for t in secs])
        X = np.array([[feats[(tgt, t)][f] for f in FEATURES] for t in secs])
        flags = model.score(X) >= model.threshold
        if mode == "flood_stale":
            # the stale flood only matters while it can still reach a live endpoint
            lab = np.array([l and feats[(tgt, t)]["bad_ticket"] > 0 for l, t in zip(lab, secs)])
        alerts = flags & np.r_[False, flags[:-1]]          # 2 alarms in a row = alert
        attack_secs_landed = None
        if mode != "rogue":
            col = {"flood_stale": "bad_ticket", "flood_follow": "bad_ticket", "replay": "replay",
                   "forge": "bad_auth"}[mode]
            per = [feats[(tgt, t)][col] for t in secs]
            attack_secs_landed = [int(t - int(t_att0)) for t, v in zip(secs, per) if v > 0 and lab[secs.index(t)]]
        s = summarize(rep)
        row = {
            "attacker_packets_sent": sent["sent"] if sent else None,
            "attack_seconds_detected_pct": round(100 * float(flags[lab].mean()), 1) if lab.any() else None,
            "alarms_outside_attack_pct": round(100 * float(flags[~lab].mean()), 1) if (~lab).any() else None,
            "alerts_outside_attack": int(alerts[~lab].sum()),
            # first second that was really under attack AND flagged
            "first_detection_after_s": next((int(t - int(t_att0)) for t, l, fg in zip(secs, lab, flags) if l and fg), None),
            "detector_reason": next(([REASON[f] for f, _ in model.explain(x)] for x, l, fg in zip(X, lab, flags)
                                     if l and fg), None),
            "call_loss_pct": s.get("loss_pct"),
        }
        if mode == "flood_stale":
            row["seconds_the_flood_hit_a_live_endpoint"] = attack_secs_landed
        if mode == "rogue" and state["burned"]:
            row["relay_burned_after_s"] = round(state["burned"] - t_att0, 2)
            # loss before / after the burn from the phone's log
            b = state["burned"]
            pre = [v for v in rep.values() if t_att0 <= v[0] < b]
            post = [v for v in rep.values() if b + 1 <= v[0] < t_att0 + dur - a_start - 2]
            row["call_loss_during_rogue_pct"] = round(100 * sum(v[1] is None for v in pre) / max(1, len(pre)), 1)
            row["call_loss_after_burn_pct"] = round(100 * sum(v[1] is None for v in post) / max(1, len(post)), 1)
            # recovery: first second after burn with echoes flowing again
            ok_after = sorted(v[0] for v in rep.values() if v[0] >= b and v[1] is not None)
            row["voice_back_after_burn_s"] = round(ok_after[0] - b, 2) if ok_after else None
            timeline = (secs, model.score(X), int(t_att0), b, model.threshold)
        table[mode] = row
        log(f"  {mode:<12} {row}")
    RESULTS["E3_attacks"] = table
    if timeline:
        secs, sc, ta, b, th = timeline
        fig, ax = plt.subplots(figsize=(9, 3.2))
        ax.plot(np.array(secs) - ta, sc, marker="o", ms=3, color="#2c3e50")
        ax.axhline(th, ls="--", color="#c0392b"); ax.text(ax.get_xlim()[1], th, "alarm threshold ", va="bottom", ha="right", fontsize=8)
        ax.axvline(0, color="#e67e22"); ax.text(0.1, ax.get_ylim()[1] * 0.9, "relay 2 turns rogue", fontsize=8)
        ax.axvline(b - ta, color="#27ae60"); ax.text(b - ta + 0.1, ax.get_ylim()[1] * 0.7, "burned & replaced", fontsize=8)
        ax.set_xlabel("seconds"); ax.set_ylabel("anomaly score (relay 2)")
        ax.set_title("Rogue relay: detected by its neighbours' counts, then replaced", fontsize=10)
        fig.tight_layout(); fig.savefig(os.path.join(OUT, "e3_rogue_relay.png"), dpi=150); plt.close(fig)


# ------------------------------------------------------------------ E4
def e4(dur, rate):
    log("\n=== E4  Blind scanning: fixed endpoint vs hopping ===")
    res = {}
    for label, hop, static in [("fixed endpoint, address known", 0, True), ("hopping every 1 s", 1, False)]:
        c = Chain(hop_interval=hop)
        c.start()
        time.sleep(1)
        from mtdlib import endpoint
        host = endpoint(11, c.public["r1"]["hop_secret"], 0, c.ports)[0] if static else None
        parent, child = mp.Pipe()
        t0 = time.time() + 0.5
        params = {"rate": rate, "block": 11, "static_host": host}
        att = mp.Process(target=run_attacker, args=("scan", None, t0, t0 + dur, params, child), daemon=True)
        att.start()
        c.run_for(dur + 1.5)
        c.stop()
        sent = parent.recv()["sent"] if parent.poll(3) else 0
        hits = sum(m["bad_ticket"] for m in c.metrics if m["node"] == "r1")
        space = len(c.ports) if static else 65535 * len(c.ports)
        res[label] = {"probes_sent": sent, "probes_that_reached_relay": hits,
                      "endpoint_space": space, "live_endpoints": (int(2 * chain_mod.GRACE / hop) + 1) if hop else 1,
                      "expected_hits": round(sent * ((int(2 * chain_mod.GRACE / hop) + 1) if hop else 1) / space, 6)}
        log(f"  {label:<30} {res[label]}")
    RESULTS["E4_scanning"] = res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--grace", type=float, default=2.0, help="seconds endpoints stay open before/after their slot")
    ap.add_argument("--out", default=None, help="folder for this run's results (default: results)")
    a = ap.parse_args()
    global OUT
    chain_mod.GRACE = a.grace
    RESULTS["grace_window_s"] = a.grace
    if a.out:
        OUT = a.out if os.path.isabs(a.out) else os.path.join(HERE, a.out)
        os.makedirs(OUT, exist_ok=True)
    d1, d2, d3, d4 = (12, 20, 22, 10) if a.quick else (25, 30, 28, 20)
    t0 = time.time()
    normal = e1(d1)
    e2(d2)
    e3(normal, d3, a_start=8, a_len=10 if not a.quick else 8)
    e4(d4, rate=3000)
    RESULTS["notes"] = [
        "Lab on one machine: nodes are separate processes on 127.0.0.0/8 addresses; "
        "relays add 15 ms (sd 3 ms) per hop to imitate internet links.",
        "Endpoint space per relay: 65,535 addresses x 40,000 ports. Real IPv6 relays would have a /64 (1.8e19 addresses).",
        "Key rotation: ChaCha20-Poly1305, hash ratchet every 10 s (forward secrecy, not post-compromise security).",
        "Attackers sit on the phone->relay-1 link (wire-tap), except the blind scanner.",
    ]
    import mtdlib
    RESULTS["ports_reserved_by_system"] = 40000 - len(mtdlib.USABLE_PORTS or range(40000))
    RESULTS["runtime_s"] = round(time.time() - t0, 1)
    with open(os.path.join(OUT, "mtd_results.json"), "w", encoding="utf-8") as f:
        json.dump(RESULTS, f, indent=2)
    log(f"\nDone in {RESULTS['runtime_s']} s. Results and charts in {OUT}")


if __name__ == "__main__":
    mp.set_start_method("fork", force=True)
    main()
