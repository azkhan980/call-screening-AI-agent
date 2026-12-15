# -*- coding: utf-8 -*-
"""
Build the synthetic call-transcript dataset.

Every template is expanded many times with random slot values, greetings,
spelling variants and speech-to-text style noise. Each row keeps its
template_id so training can test on templates the model has never seen
(this stops the model scoring high just by memorising sentences).

Output: data/transcripts.csv  (text, label, lang, template_id, source)

If data/my_calls.csv exists (columns: text,label), those real examples are
appended with source=real.
"""
import argparse
import os
import random
import re

import pandas as pd

from common import DATA_DIR, LABELS, SEED, utf8_console
from templates import CLOSERS, OPENERS, ROMAN_VARIANTS, SLOTS, TEMPLATES

SLOT_RE = re.compile(r"\{(\w+)\}")


def fill_slots(text, rng):
    chosen = {}

    def repl(m):
        key = m.group(1)
        # same slot name inside one sentence gets the same value
        if key not in chosen:
            chosen[key] = rng.choice(SLOTS[key])
        return chosen[key]

    return SLOT_RE.sub(repl, text)


def roman_spelling(text, rng):
    def repl(m):
        word = m.group(0)
        low = word.lower()
        if low in ROMAN_VARIANTS and rng.random() < 0.5:
            return rng.choice(ROMAN_VARIANTS[low])
        return word

    return re.sub(r"[A-Za-z]+", repl, text)


def asr_noise(text, lang, rng):
    """Make it look like speech-to-text output: no punctuation, lowercase, dropped words."""
    if rng.random() < 0.5:
        text = re.sub(r"[.,!?؟،۔]", "", text)
    if lang != "ur" and rng.random() < 0.6:
        text = text.lower()
    words = text.split()
    if len(words) > 6 and rng.random() < 0.4:
        # drop one or two random words (missed by speech recognition)
        for _ in range(rng.randint(1, 2)):
            if len(words) > 6:
                words.pop(rng.randrange(len(words)))
    if len(words) > 6 and rng.random() < 0.15:
        # caller stops mid-sentence
        words = words[: rng.randint(len(words) // 2 + 2, len(words))]
    return " ".join(words)


def expand(per_template, rng):
    rows = []
    for tid, (label, lang, text) in enumerate(TEMPLATES):
        seen = set()
        tries = 0
        while len(seen) < per_template and tries < per_template * 20:
            tries += 1
            t = fill_slots(text, rng)
            t = rng.choice(OPENERS[lang]) + t + rng.choice(CLOSERS[lang])
            if lang in ("roman", "mixed"):
                t = roman_spelling(t, rng)
            t = asr_noise(t, lang, rng)
            t = re.sub(r"\s+", " ", t).strip()
            if t and t not in seen:
                seen.add(t)
                rows.append({"text": t, "label": label, "lang": lang,
                             "template_id": tid, "source": "synthetic"})
    return rows


def main():
    utf8_console()
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-template", type=int, default=60,
                    help="variations generated from each template")
    args = ap.parse_args()

    rng = random.Random(SEED)
    rows = expand(args.per_template, rng)
    df = pd.DataFrame(rows)

    real_path = os.path.join(DATA_DIR, "my_calls.csv")
    if os.path.exists(real_path):
        real = pd.read_csv(real_path, encoding="utf-8")
        real = real[real["label"].isin(LABELS)].copy()
        real["lang"] = real.get("lang", "unknown")
        # every real example is its own group so it can land in train or test
        start = df["template_id"].max() + 1
        real["template_id"] = range(start, start + len(real))
        real["source"] = "real"
        df = pd.concat([df, real[["text", "label", "lang", "template_id", "source"]]],
                       ignore_index=True)
        print(f"Added {len(real)} real examples from my_calls.csv")

    out = os.path.join(DATA_DIR, "transcripts.csv")
    df.to_csv(out, index=False, encoding="utf-8-sig")

    print(f"Saved {len(df)} transcripts from {df['template_id'].nunique()} templates -> {out}")
    print("\nBy label:")
    print(df["label"].value_counts().to_string())
    print("\nBy language:")
    print(df["lang"].value_counts().to_string())
    print("\nA few samples:")
    for _, r in df.sample(6, random_state=1).iterrows():
        print(f"  [{r['label']:<12}] {r['text']}")


if __name__ == "__main__":
    main()
