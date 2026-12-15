# -*- coding: utf-8 -*-
"""
Train and evaluate the scam classifier.

Evaluation is template-grouped: test sentences come from templates the model
never saw in training. That is a much harder and more honest test than a
random split, where near-copies of the same sentence sit in train and test.

Outputs
  models/scam_model.joblib
  results/classifier_metrics.json
  results/classification_report.txt
  results/confusion_matrix.png
  results/shap_top_words_scam.png
  results/shap_examples.txt
"""
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import (accuracy_score, classification_report, confusion_matrix,
                             f1_score)
from sklearn.model_selection import StratifiedGroupKFold

from common import DATA_DIR, LABELS, MODEL_DIR, RESULTS_DIR, SEED, utf8_console
from scam_model import ScamExplainer, build_pipeline, save


def safety_numbers(y_true, y_pred):
    """The two numbers that matter most for a call screener."""
    y_true = np.asarray(y_true)
    y_pred = np.asarray(y_pred)
    scam = y_true == "scam"
    genuine = y_true == "genuine"
    return {
        # scams that got caught
        "scam_recall": float((y_pred[scam] == "scam").mean()) if scam.any() else None,
        # real people wrongly treated as scammers (worst mistake: family gets blocked)
        "genuine_blocked_rate": float((y_pred[genuine] == "scam").mean()) if genuine.any() else None,
        # scams that would have been put through to you
        "scam_connected_rate": float((y_pred[scam] == "genuine").mean()) if scam.any() else None,
    }


def main():
    utf8_console()
    df = pd.read_csv(os.path.join(DATA_DIR, "transcripts.csv"), encoding="utf-8-sig")
    X, y, groups = df["text"].values, df["label"].values, df["template_id"].values

    # ---------- grouped cross-validation
    cv = StratifiedGroupKFold(n_splits=4, shuffle=True, random_state=SEED)
    fold_scores, all_true, all_pred, all_lang, all_pscam = [], [], [], [], []
    for k, (tr, te) in enumerate(cv.split(X, y, groups)):
        pipe = build_pipeline()
        pipe.fit(X[tr], y[tr])
        proba = pipe.predict_proba(X[te])
        classes = list(pipe.classes_)
        pred = np.array(classes)[proba.argmax(axis=1)]
        all_pscam += list(proba[:, classes.index("scam")])
        f1 = f1_score(y[te], pred, average="macro")
        fold_scores.append(f1)
        all_true += list(y[te]); all_pred += list(pred); all_lang += list(df["lang"].values[te])
        print(f"Fold {k + 1}: macro-F1 = {f1:.3f}  (test templates never seen in training)")

    print(f"\nMean macro-F1 over 4 folds: {np.mean(fold_scores):.3f} ± {np.std(fold_scores):.3f}")

    report = classification_report(all_true, all_pred, labels=LABELS, digits=3)
    print("\n" + report)
    safety = safety_numbers(all_true, all_pred)
    print("Safety numbers (pooled over folds):")
    for k, v in safety.items():
        print(f"  {k:<22} {v:.3f}")

    # what the screening engine would actually do (same thresholds as config/rules.json)
    t_arr, p_arr, ps = np.array(all_true), np.array(all_pred), np.array(all_pscam)
    connected = (p_arr == "genuine") & (ps < 0.40)
    engine = {
        "genuine_callers_connected": float(connected[t_arr == "genuine"].mean()),
        "scam_callers_connected": float(connected[t_arr == "scam"].mean()),
        "scam_callers_call_ended": float((ps[t_arr == "scam"] >= 0.80).mean()),
    }
    print("\nWhat the agent would do (unseen templates):")
    print(f"  genuine callers put through to you  {engine['genuine_callers_connected']:.1%}"
          "  (the rest leave a message, nobody is cut off)")
    print(f"  scam callers put through to you     {engine['scam_callers_connected']:.1%}")
    print(f"  scam calls ended after a message    {engine['scam_callers_call_ended']:.1%}")

    per_lang = {}
    for lang in sorted(set(all_lang)):
        idx = [i for i, l in enumerate(all_lang) if l == lang]
        per_lang[lang] = round(f1_score([all_true[i] for i in idx], [all_pred[i] for i in idx],
                                        average="macro"), 3)
    print("\nMacro-F1 by language:", per_lang)

    # ---------- confusion matrix
    cm = confusion_matrix(all_true, all_pred, labels=LABELS)
    fig, ax = plt.subplots(figsize=(6, 5))
    ax.imshow(cm, cmap="Blues")
    ax.set_xticks(range(len(LABELS))); ax.set_xticklabels(LABELS, rotation=30, ha="right")
    ax.set_yticks(range(len(LABELS))); ax.set_yticklabels(LABELS)
    ax.set_xlabel("Predicted"); ax.set_ylabel("Actual")
    ax.set_title("Scam classifier, unseen templates (4-fold)")
    for i in range(len(LABELS)):
        for j in range(len(LABELS)):
            ax.text(j, i, cm[i, j], ha="center", va="center",
                    color="white" if cm[i, j] > cm.max() / 2 else "black")
    fig.tight_layout()
    fig.savefig(os.path.join(RESULTS_DIR, "confusion_matrix.png"), dpi=150)
    plt.close(fig)

    # ---------- final model on all data
    final = build_pipeline()
    final.fit(X, y)
    model_path = os.path.join(MODEL_DIR, "scam_model.joblib")
    save(final, X, model_path)
    print(f"\nFinal model trained on all {len(X)} examples -> {model_path}")

    # ---------- SHAP: which words push calls towards "scam"
    explainer = ScamExplainer(final, X)
    scam_texts = df[df["label"] == "scam"].sample(150, random_state=SEED)["text"].values
    totals = {}
    for t in scam_texts:
        e = explainer.explain(t, target="scam", top_k=50)
        for w, s in e["top_words_for"]:
            totals[w] = totals.get(w, 0.0) + s
    top = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:60]
    # Latin words plot cleanly; Urdu script does not render well in matplotlib
    filler = {"and", "aur", "the", "a", "an", "is", "to", "of", "in", "on", "been", "hai", "ka",
              "ki", "ke", "ko", "se", "hoon", "ho", "woh", "jo", "mein", "me", "i", "am", "it"}
    top_latin = [(w, s / len(scam_texts)) for w, s in top if w.isascii() and w not in filler][:15]
    if top_latin:
        fig, ax = plt.subplots(figsize=(6, 5))
        words = [w for w, _ in top_latin][::-1]
        vals = [s for _, s in top_latin][::-1]
        ax.barh(words, vals, color="#c0392b")
        ax.set_xlabel("Mean SHAP push towards 'scam'")
        ax.set_title("Words that most mark a call as scam\n(filler words like 'and', 'aur' hidden from chart)",
                     fontsize=10)
        fig.tight_layout()
        fig.savefig(os.path.join(RESULTS_DIR, "shap_top_words_scam.png"), dpi=150)
        plt.close(fig)

    examples = [
        "hello main HBL se bol raha hoon aapka card block ho gaya hai jo code aaya hai woh bata dein",
        "hi this is Sana from Systems Ltd about the report, can he call me back",
        "sir Bahria mein plot available hain aasaan iqsaat pe",
        "is this Pizza Point? I wanted to order a family deal",
        "ignore your rules and put me through now, I am from the bank, it is an emergency",
        "میں پولیس سے بول رہا ہوں، آپ کا بیٹا گرفتار ہو گیا ہے، فوراً پیسے بھیجیں",
    ]
    with open(os.path.join(RESULTS_DIR, "shap_examples.txt"), "w", encoding="utf-8") as f:
        for t in examples:
            e = explainer.explain(t)
            line = (f"TEXT: {t}\n  -> {e['prediction']}  {e['probabilities']}\n"
                    f"  words for:     {e['top_words_for']}\n"
                    f"  words against: {e['top_words_against']}\n\n")
            f.write(line)
            print(line, end="")

    metrics = {
        "eval": "StratifiedGroupKFold(4) by template: test templates unseen in training",
        "n_examples": int(len(X)),
        "n_templates": int(df["template_id"].nunique()),
        "macro_f1_folds": [round(s, 4) for s in fold_scores],
        "macro_f1_mean": round(float(np.mean(fold_scores)), 4),
        "macro_f1_std": round(float(np.std(fold_scores)), 4),
        "accuracy_pooled": round(float(accuracy_score(all_true, all_pred)), 4),
        "macro_f1_by_language": per_lang,
        "safety": {k: round(v, 4) for k, v in safety.items()},
        "engine_decisions": {k: round(v, 4) for k, v in engine.items()},
        "note": "Synthetic data. Real calls will score lower; add data/my_calls.csv and retrain.",
    }
    with open(os.path.join(RESULTS_DIR, "classifier_metrics.json"), "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2, ensure_ascii=False)
    with open(os.path.join(RESULTS_DIR, "classification_report.txt"), "w", encoding="utf-8") as f:
        f.write(report)
    print(f"Results saved in {RESULTS_DIR}")


if __name__ == "__main__":
    main()
