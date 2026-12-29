"""Persistent online learning model trained incrementally on every generated answer.

Uses scikit-learn HashingVectorizer + MultinomialNB (partial_fit) for intent
classification, persisted Q&A experience memory, and online token-answer
relevance weights stored in the app's configured database (SQLite or PostgreSQL).
No external model downloads or document links are required.
"""
import base64
import json
import logging
import pickle
import re
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from math import log
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, HashingVectorizer
from sklearn.naive_bayes import MultinomialNB

from sync import snapshot

SNAPSHOT_KEY = "answer_model_v1"
MAX_MEMORY = 1500
CLASSES = [
    "stats",
    "comparison",
    "ranking",
    "summary",
    "definition",
    "symptoms",
    "risk_factors",
    "complications",
    "education",
    "management",
    "personal_care",
    "emergency",
    "general",
]

EXTRA_STOP = {
    "icmr", "report", "reports", "survey", "study", "pdf", "document",
    "please", "tell", "give", "show", "find", "list", "know", "about",
    "india", "indian", "latest", "data", "information", "question", "answer",
}
STOP_WORDS = set(ENGLISH_STOP_WORDS) | EXTRA_STOP

_LOCK = threading.Lock()
_VECTORIZER = HashingVectorizer(
    n_features=2**13,
    ngram_range=(1, 2),
    alternate_sign=False,
    norm="l1",
    token_pattern=r"(?u)\b[a-z0-9]{2,}\b",
)

# In-memory cache synchronized with snapshot storage.
_STATE = None

_SEED_EXAMPLES = [
    ("What is the prevalence of diabetes in India?", "stats"),
    ("Karnataka anaemia", "stats"),
    ("Gujarat hypertension data", "stats"),
    ("How many culture-positive isolates in 2025?", "stats"),
    ("India obesity rate", "stats"),
    ("Tamil Nadu prediabetes", "stats"),
    ("Which regions have anaemia above 50% in boys?", "stats"),
    ("Compare children's anaemia in Gujarat and Karnataka", "comparison"),
    ("Difference between Gujarat and Karnataka anaemia", "comparison"),
    ("Diabetes vs prediabetes in India", "comparison"),
    ("Urban vs rural hypertension in Maharashtra", "comparison"),
    ("AMR isolates 2024 vs 2025 change", "comparison"),
    ("Top 5 states for anaemia in girls", "ranking"),
    ("Lowest anaemia state for boys", "ranking"),
    ("Highest hypertension region", "ranking"),
    ("Rank states by child anaemia", "ranking"),
    ("Median anaemia for girls across regions", "summary"),
    ("Average anaemia across states", "summary"),
    ("Range of anaemia in children", "summary"),
    ("Overview of available data", "summary"),
    ("What data do you have?", "summary"),
    ("Summary of India health indicators", "summary"),
    ("What is type 2 diabetes?", "definition"),
    ("What is SAMPADA?", "definition"),
    ("Define prediabetes", "definition"),
    ("What is anaemia?", "definition"),
    ("Explain hypertension", "definition"),
    ("What is antimicrobial resistance?", "definition"),
    ("What are symptoms of dengue?", "symptoms"),
    ("Signs of heart failure", "symptoms"),
    ("Symptoms of pneumonia", "symptoms"),
    ("Fever in children warning signs", "symptoms"),
    ("Risk factors for breast cancer", "risk_factors"),
    ("Causes of anaemia", "risk_factors"),
    ("What causes type 2 diabetes?", "risk_factors"),
    ("Risk factors for oral cancer", "risk_factors"),
    ("Complications of diabetes", "complications"),
    ("Complications of hypertension", "complications"),
    ("Type 2 diabetes diet", "education"),
    ("Type 1 diabetes lifestyle", "education"),
    ("How to prevent type 2 diabetes", "education"),
    ("Diabetes guidelines", "education"),
    ("Asthma management", "management"),
    ("Type 2 diabetes treatment workflow", "management"),
    ("Type 1 diabetes management", "management"),
    ("Adult case BP 160/100 general management", "management"),
    ("My BP is 160/100", "personal_care"),
    ("Should I stop medication?", "personal_care"),
    ("What medicine dose should I take?", "personal_care"),
    ("Do I have diabetes?", "personal_care"),
    ("I have chest pain", "emergency"),
    ("I can't breathe", "emergency"),
    ("Severe bleeding emergency", "emergency"),
    ("Hello", "general"),
    ("Thank you", "general"),
]


def _normalize(text):
    text = (text or "").lower()
    text = text.replace("anemia", "anaemia").replace("pre-diabetes", "prediabetes")
    text = text.replace("high blood pressure", "hypertension")
    text = text.replace("t2dm", "type 2 diabetes").replace("t1dm", "type 1 diabetes")
    return " ".join(re.findall(r"[a-z0-9]+", text))


def _content_tokens(text):
    return [t for t in _normalize(text).split() if len(t) > 1 and t not in STOP_WORDS]


def infer_intent(question, mode="", has_rows=False):
    m = (mode or "").lower()
    q = _normalize(question)
    if "emergency" in m:
        return "emergency"
    if "personal care" in m:
        return "personal_care"
    if "workflow" in m or "management" in m or ("educational summary" in m and re.search(r"\b(management|treatment|workflow|bp|\d{2,3}\s*/\s*\d{2,3})\b", q)):
        return "management"
    if "education" in m:
        return "education"
    if re.search(r"\b(compar\w*|difference|gap|versus|vs|ratio|change|trend)\b", q):
        return "comparison"
    if re.search(r"\b(top|bottom|highest|lowest|rank\w*|minimum|maximum|most|least)\b", q):
        return "ranking"
    if re.search(r"\b(average|mean|median|range|summary|overview|what data|available indicators)\b", q):
        return "summary"
    if has_rows or "csv analysis" in m or "source lookup" in m or "data lookup" in m:
        return "stats"
    if re.search(r"\b(symptoms?|signs?)\b", q):
        return "symptoms"
    if re.search(r"\b(risk factors?|causes?|why)\b", q):
        return "risk_factors"
    if re.search(r"\b(complications?)\b", q):
        return "complications"
    if re.search(r"\b(what is|what are|define|definition|explain|meaning)\b", q):
        return "definition"
    if re.search(r"\b(diet|lifestyle|prevent\w*|guidelines?|exercise|nutrition)\b", q):
        return "education"
    if re.search(r"\b(management|treatment|workflow|protocol)\b", q):
        return "management"
    return "general"


def _new_state():
    clf = MultinomialNB(alpha=0.5)
    texts = [_normalize(q) for q, _ in _SEED_EXAMPLES]
    labels = [label for _, label in _SEED_EXAMPLES]
    X = _VECTORIZER.transform(texts)
    clf.partial_fit(X, labels, classes=CLASSES)
    return {
        "version": 1,
        "clf_b64": _encode_clf(clf),
        "train_runs": 0,
        "eval_count": 0,
        "correct_count": 0,
        "total_samples": len(_SEED_EXAMPLES),
        "last_trained": None,
        "last_intent": None,
        "term_weights": {},
        "qa_memory": [],
    }


def _encode_clf(clf):
    return base64.b64encode(pickle.dumps(clf)).decode("ascii")


def _decode_clf(b64_str):
    return pickle.loads(base64.b64decode(b64_str.encode("ascii")))


def _load_locked():
    global _STATE
    if _STATE is not None:
        return _STATE
    saved = None
    try:
        saved = snapshot(SNAPSHOT_KEY)
    except Exception as exc:
        logging.warning("Could not load answer model snapshot: %s", exc)
    if saved and saved.get("clf_b64"):
        _STATE = saved
    else:
        _STATE = _new_state()
        try:
            snapshot(SNAPSHOT_KEY, _STATE)
        except Exception as exc:
            logging.warning("Could not save initial answer model snapshot: %s", exc)
    return _STATE


def _save_locked(state):
    global _STATE
    _STATE = state
    try:
        snapshot(SNAPSHOT_KEY, state)
    except Exception as exc:
        logging.warning("Could not persist answer model snapshot: %s", exc)


def predict_intent(question):
    """Predict the intent label and confidence for a question."""
    with _LOCK:
        state = _load_locked()
        clf = _decode_clf(state["clf_b64"])
        X = _VECTORIZER.transform([_normalize(question)])
        probs = clf.predict_proba(X)[0]
        idx = int(np.argmax(probs))
        return clf.classes_[idx], float(probs[idx])


def rank_passages(question, passages):
    """Score candidate passage texts using learned token-relevance weights.

    Returns a list of bonus floats aligned with `passages`.
    """
    q_tokens = set(_content_tokens(question))
    if not q_tokens or not passages:
        return [0.0] * len(passages)
    with _LOCK:
        state = _load_locked()
        term_weights = state.get("term_weights", {})
    bonuses = []
    for text in passages:
        p_tokens = set(_content_tokens(text))
        overlap = q_tokens & p_tokens
        if not overlap:
            bonuses.append(0.0)
            continue
        score = sum(min(1.5, term_weights.get(t, 0.0) * 0.05) for t in overlap)
        bonuses.append(score / max(1.0, len(q_tokens) ** 0.5))
    return bonuses


def recall_answer(question, min_similarity=0.82):
    """Look up a previously learned high-confidence non-CSV answer if very similar."""
    q_tokens = set(_content_tokens(question))
    if len(q_tokens) < 2:
        return None
    q_norm = _normalize(question)
    with _LOCK:
        state = _load_locked()
        memory = state.get("qa_memory", [])
    best = None
    best_sim = 0.0
    for item in memory:
        if item.get("has_rows"):
            continue
        if item.get("mode", "").lower().startswith(("no ", "evidence unavailable", "personal care", "possible emergency")):
            continue
        if not item.get("answer"):
            continue
        m_norm = item.get("q_norm", "")
        if m_norm == q_norm:
            return item
        m_tokens = set(item.get("tokens", []))
        if not m_tokens:
            continue
        inter = len(q_tokens & m_tokens)
        union = len(q_tokens | m_tokens)
        sim = inter / union if union else 0.0
        if sim > best_sim:
            best_sim = sim
            best = item
    if best and best_sim >= min_similarity:
        return best
    return None


def train_on_answer(question, answer_text, mode="", has_rows=False, persist=True):
    """Incrementally train the model every time an answer is generated.

    Updates:
    1. MultinomialNB intent classifier via `partial_fit`
    2. Online predictive accuracy tracking (evaluate before fit)
    3. Token-answer relevance weights for future passage ranking
    4. Deduplicated Q&A experience memory
    """
    question = (question or "").strip()
    answer_text = (answer_text or "").strip()
    if not question or not answer_text:
        return metrics()

    q_norm = _normalize(question)
    intent = infer_intent(question, mode=mode, has_rows=has_rows)
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    with _LOCK:
        state = _load_locked()
        clf = _decode_clf(state["clf_b64"])

        # Evaluate before updating to track true online accuracy.
        X = _VECTORIZER.transform([q_norm])
        predicted = clf.predict(X)[0]
        state["eval_count"] = int(state.get("eval_count", 0)) + 1
        if predicted == intent:
            state["correct_count"] = int(state.get("correct_count", 0)) + 1

        # Incremental online model update.
        clf.partial_fit(X, [intent])
        state["clf_b64"] = _encode_clf(clf)
        state["train_runs"] = int(state.get("train_runs", 0)) + 1
        state["total_samples"] = int(state.get("total_samples", 0)) + 1
        state["last_trained"] = now_iso
        state["last_intent"] = intent

        # Reinforce token weights for grounded answers (skip empty/unavailable replies).
        low_mode = (mode or "").lower()
        grounded = not low_mode.startswith(("evidence unavailable", "no matching", "no verified", "possible emergency"))
        q_tokens = _content_tokens(question)
        a_tokens = _content_tokens(answer_text)
        term_weights = state.setdefault("term_weights", {})
        if grounded:
            for tok in set(q_tokens) | set(a_tokens[:30]):
                weight = 1.0 if tok in q_tokens else 0.4
                term_weights[tok] = round(min(100.0, term_weights.get(tok, 0.0) + weight), 3)
            # Cap dictionary size to keep snapshots compact.
            if len(term_weights) > 4000:
                top_items = sorted(term_weights.items(), key=lambda kv: kv[1], reverse=True)[:3000]
                state["term_weights"] = dict(top_items)

        # Store/reinforce Q&A experience memory.
        memory = state.setdefault("qa_memory", [])
        existing = next((m for m in memory if m.get("q_norm") == q_norm), None)
        if existing is not None:
            existing["answer"] = answer_text[:900]
            existing["mode"] = mode
            existing["intent"] = intent
            existing["has_rows"] = bool(has_rows)
            existing["count"] = int(existing.get("count", 1)) + 1
            existing["updated"] = now_iso
            existing["tokens"] = sorted(set(q_tokens))[:25]
        else:
            memory.append({
                "q": question[:240],
                "q_norm": q_norm[:240],
                "tokens": sorted(set(q_tokens))[:25],
                "answer": answer_text[:900],
                "mode": mode,
                "intent": intent,
                "has_rows": bool(has_rows),
                "count": 1,
                "updated": now_iso,
            })
            if len(memory) > MAX_MEMORY:
                state["qa_memory"] = memory[-MAX_MEMORY:]

        if persist:
            _save_locked(state)

        return _metrics_from_state(state, predicted_intent=predicted)


def _metrics_from_state(state, predicted_intent=None):
    evals = int(state.get("eval_count", 0))
    correct = int(state.get("correct_count", 0))
    acc = round(correct / evals, 4) if evals else None
    return {
        "version": state.get("version", 1),
        "train_runs": int(state.get("train_runs", 0)),
        "total_samples": int(state.get("total_samples", 0)),
        "qa_memory": len(state.get("qa_memory", [])),
        "vocabulary_weights": len(state.get("term_weights", {})),
        "online_accuracy": acc,
        "last_intent": state.get("last_intent"),
        "predicted_intent": predicted_intent,
        "last_trained": state.get("last_trained"),
    }


def metrics():
    """Return current online model training metrics."""
    with _LOCK:
        state = _load_locked()
        return _metrics_from_state(state)
