# -*- coding: utf-8 -*-
"""
Scam classifier + word-level SHAP explanations.

Model: TF-IDF on words (1-2 grams) and characters (3-5 grams, within words)
       -> multinomial logistic regression.
Character n-grams matter here: they cope with Roman Urdu spelling variants
("nahi"/"nahin"/"ni") and with Urdu script without any special tokenizer.

Explanations: SHAP LinearExplainer on the logistic regression. Character
n-gram contributions are folded back onto the words they came from, so the
explanation reads as words ("otp", "code", "block") rather than fragments.
"""
import re

import joblib
import numpy as np
import shap
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline

WORD_RE = re.compile(r"(?u)\b\w+\b")


def build_pipeline(C=4.0):
    features = FeatureUnion([
        ("word", TfidfVectorizer(analyzer="word", ngram_range=(1, 2), lowercase=True,
                                 token_pattern=r"(?u)\b\w+\b", min_df=2, sublinear_tf=True)),
        ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), lowercase=True,
                                 min_df=3, sublinear_tf=True, max_features=60000)),
    ])
    clf = LogisticRegression(C=C, max_iter=3000, class_weight="balanced")
    return Pipeline([("features", features), ("clf", clf)])


class ScamExplainer:
    """Wraps a fitted pipeline and gives word-level SHAP explanations."""

    def __init__(self, pipeline, background_texts, max_background=300, seed=0):
        self.pipe = pipeline
        self.features = pipeline.named_steps["features"]
        self.clf = pipeline.named_steps["clf"]
        self.classes = list(self.clf.classes_)

        word_vec = self.features.transformer_list[0][1]
        char_vec = self.features.transformer_list[1][1]
        self.n_word = len(word_vec.vocabulary_)
        self.feature_names = np.array(
            list(word_vec.get_feature_names_out()) + list(char_vec.get_feature_names_out()))
        self.char_vec = char_vec

        rng = np.random.default_rng(seed)
        bg = list(background_texts)
        if len(bg) > max_background:
            bg = list(rng.choice(bg, max_background, replace=False))
        X_bg = self.features.transform(bg)
        self.explainer = shap.LinearExplainer(self.clf, shap.maskers.Independent(X_bg, max_samples=X_bg.shape[0]))

    def _shap_row(self, text):
        X = self.features.transform([text])
        sv = self.explainer.shap_values(X)
        sv = np.asarray(sv)
        # shap returns (n_samples, n_features, n_classes) for multiclass
        if sv.ndim == 3:
            sv = sv[0]  # (n_features, n_classes)
        elif sv.ndim == 2:
            sv = sv.T
        return X, sv

    def explain(self, text, target=None, top_k=6):
        """Return prediction, probabilities and the words that pushed it."""
        probs = self.pipe.predict_proba([text])[0]
        pred = self.classes[int(np.argmax(probs))]
        target = target or pred
        ci = self.classes.index(target)

        X, sv = self._shap_row(text)
        contrib = sv[:, ci]
        present = X.nonzero()[1]

        words = WORD_RE.findall(text.lower())
        word_scores = {w: 0.0 for w in words}

        for j in present:
            name = self.feature_names[j]
            val = float(contrib[j])
            if j < self.n_word:
                # word unigram or bigram: split evenly over its words
                parts = name.split()
                for p in parts:
                    if p in word_scores:
                        word_scores[p] += val / len(parts)
            else:
                # character n-gram: give it to the words that contain it
                owners = [w for w in word_scores if name in f" {w} "]
                for w in owners:
                    word_scores[w] += val / len(owners)
                # n-grams with no owner (should be rare) are ignored

        ranked = sorted(word_scores.items(), key=lambda kv: kv[1], reverse=True)
        pushes_for = [(w, round(s, 3)) for w, s in ranked if s > 0][:top_k]
        pushes_against = [(w, round(s, 3)) for w, s in ranked[::-1] if s < 0][:top_k]

        return {
            "prediction": pred,
            "explained_class": target,
            "probabilities": {c: round(float(p), 4) for c, p in zip(self.classes, probs)},
            "top_words_for": pushes_for,
            "top_words_against": pushes_against,
        }


def save(pipeline, background_texts, path):
    joblib.dump({"pipeline": pipeline, "background": list(background_texts)[:300]}, path)


def load(path):
    obj = joblib.load(path)
    return obj["pipeline"], obj["background"]
