"""RomeLytics NLP engine.

Same method as the old HotelYsis mini project:
- custom sentiment lexicon (positive / negative / neutral words)
- Porter stemming
- negation handling (next 4 words flip polarity)
- contrast handling ("but", "however", ...) where the last clause has more weight
- VADER compound score
- hybrid score = 0.35 * lexical score + 0.65 * VADER compound
- label: hybrid >= 0.05 positive, <= -0.05 negative, else neutral
"""
import re
from functools import lru_cache
from pathlib import Path

import pandas as pd
from nltk.sentiment import SentimentIntensityAnalyzer
from nltk.stem import PorterStemmer

BASE_DIR = Path(__file__).resolve().parent
LEXICON_PATH = BASE_DIR / "data" / "final_lexical_dictionary.csv"
HYBRID_LEXICAL_WEIGHT = 0.35
HYBRID_VADER_WEIGHT = 0.65

token_pattern = re.compile(r"[a-zA-Z]+")
contrast_split_pattern = re.compile(
    r"\b(?:but|however|though|although|yet|nevertheless|nonetheless|still|except)\b",
    flags=re.IGNORECASE,
)
negation_words = {
    "not", "no", "never", "none", "nobody", "nothing", "neither", "nowhere",
    "hardly", "scarcely", "barely", "dont", "doesnt", "didnt", "isnt", "arent",
    "wasnt", "werent", "wont", "wouldnt", "cant", "cannot", "couldnt", "shouldnt",
}
contrast_words = {
    "but", "however", "though", "although", "yet", "nevertheless", "nonetheless",
    "still", "except",
}
intensifiers = {
    "very": 1.3, "really": 1.2, "extremely": 1.5, "too": 1.2,
    "quite": 1.1, "so": 1.1, "super": 1.3,
}
NEG_SCOPE = 4

stemmer = PorterStemmer()
_sia = SentimentIntensityAnalyzer()


@lru_cache(maxsize=200000)
def stem_word(word):
    return stemmer.stem(word)


def load_lexicon(path=LEXICON_PATH):
    df = pd.read_csv(path)
    df["word"] = df["word"].astype(str).str.lower().apply(stem_word)
    pos = set(df.loc[df["sentiment"] == "positive", "word"])
    neg = set(df.loc[df["sentiment"] == "negative", "word"])
    neu = set(df.loc[df["sentiment"] == "neutral", "word"])
    pos = pos - neg - neu
    neg = neg - pos - neu
    neu = neu - pos - neg
    return pos, neg, neu


POS_SET, NEG_SET, NEU_SET = load_lexicon()


def label_for(score):
    if score is None:
        return "neutral"
    if score >= 0.05:
        return "positive"
    if score <= -0.05:
        return "negative"
    return "neutral"


def _clauses(text):
    raw = [c.strip() for c in contrast_split_pattern.split(text) if c.strip()]
    return raw or [""]


def _clause_weights(count):
    if count <= 1:
        return [1.0]
    return [0.8] * (count - 1) + [1.4]


def _score_clause(tokens, clause_weight=1.0):
    neg_remaining = 0
    pos = neg = neu = 0.0
    prev = ""
    for tok in tokens:
        if tok in negation_words:
            neg_remaining = NEG_SCOPE
            prev = tok
            continue
        boost = intensifiers.get(prev, 1.0)
        if tok in POS_SET:
            if neg_remaining > 0:
                neg += 1.0 * boost * clause_weight
            else:
                pos += 1.0 * boost * clause_weight
        elif tok in NEG_SET:
            if neg_remaining > 0:
                pos += 1.0 * boost * clause_weight
            else:
                neg += 1.0 * boost * clause_weight
        elif tok in NEU_SET:
            neu += 1.0 * boost * clause_weight
        if neg_remaining > 0:
            neg_remaining -= 1
        prev = tok
    total = pos + neg + neu
    score = (pos - neg) / total if total > 0 else 0.0
    return pos, neg, neu, total, score


def vader_scores(text):
    s = _sia.polarity_scores(text)
    return s["neg"], s["neu"], s["pos"], s["compound"]


def score_review_text(text):
    """Bulk scoring: returns (pos_hits, neg_hits, neu_hits, total_hits, lexical_score)."""
    clauses = _clauses(text)
    weights = _clause_weights(len(clauses))
    pos_sum = neg_sum = neu_sum = total_sum = 0.0
    for clause, w in zip(clauses, weights):
        toks = [stem_word(t) for t in token_pattern.findall(clause.lower())]
        p, n, u, t, _ = _score_clause(toks, w)
        pos_sum += p
        neg_sum += n
        neu_sum += u
        total_sum += t
    lexical = (pos_sum - neg_sum) / total_sum if total_sum > 0 else 0.0
    return pos_sum, neg_sum, neu_sum, total_sum, lexical


def score_full(text):
    """Score one review: lexical + VADER + hybrid. Returns a dict of numbers."""
    pos_hits, neg_hits, neu_hits, hits, lexical = score_review_text(text or "")
    v_neg, v_neu, v_pos, v_compound = vader_scores(text or "")
    hybrid = HYBRID_LEXICAL_WEIGHT * lexical + HYBRID_VADER_WEIGHT * v_compound
    return {
        "pos_hits": pos_hits, "neg_hits": neg_hits, "neu_hits": neu_hits,
        "lexicon_hits_total": hits, "lexical_score": lexical,
        "vader_neg": v_neg, "vader_neu": v_neu, "vader_pos": v_pos,
        "vader_compound": v_compound, "hybrid_score": hybrid,
        "sentiment": label_for(hybrid),
        "vader_sentiment": label_for(v_compound),
    }


def explain_review(text):
    """Step-by-step NLP breakdown shown in the dashboard."""
    text = text or ""
    tokens = token_pattern.findall(text.lower())
    stemmed = [stem_word(t) for t in tokens]
    negations = [t for t in tokens if t in negation_words]
    clause_texts = _clauses(text)
    weights = _clause_weights(len(clause_texts))

    clauses = []
    pos_words, neg_words, neu_words = [], [], []
    pos_sum = neg_sum = neu_sum = total_sum = 0.0
    for clause_text, w in zip(clause_texts, weights):
        c_tokens = token_pattern.findall(clause_text.lower())
        c_stems = [stem_word(t) for t in c_tokens]
        neg = []
        neg_remaining = 0
        prev = ""
        p = n = u = 0.0
        matches = []
        for raw, tok in zip(c_tokens, c_stems):
            if tok in negation_words:
                neg_remaining = NEG_SCOPE
                neg.append(raw)
                prev = tok
                matches.append({"word": raw, "stem": tok, "type": "negation", "weight": 1})
                continue
            boost = intensifiers.get(prev, 1.0)
            kind = None
            if tok in POS_SET or tok in NEG_SET:
                polarity = "positive" if tok in POS_SET else "negative"
                flipped = neg_remaining > 0
                if flipped:
                    polarity = "negative" if polarity == "positive" else "positive"
                if polarity == "positive":
                    p += boost * w
                    pos_words.append(raw)
                else:
                    n += boost * w
                    neg_words.append(raw)
                matches.append({"word": raw, "stem": tok, "type": polarity,
                                "weight": round(boost * w, 3), "negated": flipped})
            elif tok in NEU_SET:
                u += boost * w
                neu_words.append(raw)
                matches.append({"word": raw, "stem": tok, "type": "neutral",
                                "weight": round(boost * w, 3)})
            if neg_remaining > 0:
                neg_remaining -= 1
            prev = tok
        c_total = p + n + u
        c_score = (p - n) / c_total if c_total > 0 else 0.0
        clauses.append({
            "text": clause_text, "weight": w, "tokens": c_tokens, "stems": c_stems,
            "negations": neg, "positive_hits": round(p, 3), "negative_hits": round(n, 3),
            "neutral_hits": round(u, 3), "score": round(c_score, 4), "matches": matches,
        })
        pos_sum += p
        neg_sum += n
        neu_sum += u
        total_sum += c_total

    lexical = (pos_sum - neg_sum) / total_sum if total_sum > 0 else 0.0
    v_neg, v_neu, v_pos, v_compound = vader_scores(text)
    hybrid = HYBRID_LEXICAL_WEIGHT * lexical + HYBRID_VADER_WEIGHT * v_compound
    return {
        "review": text,
        "tokens": tokens,
        "stemmed": stemmed,
        "negations": negations,
        "clauses": clauses,
        "positive_words": pos_words,
        "negative_words": neg_words,
        "neutral_words": neu_words,
        "pos_hits": round(pos_sum, 3),
        "neg_hits": round(neg_sum, 3),
        "neu_hits": round(neu_sum, 3),
        "lexicon_hits_total": round(total_sum, 3),
        "lexical_score": round(lexical, 4),
        "vader": {
            "neg": round(v_neg, 4), "neu": round(v_neu, 4),
            "pos": round(v_pos, 4), "compound": round(v_compound, 4),
        },
        "hybrid_score": round(hybrid, 4),
        "hybrid_sentiment": label_for(hybrid),
        "vader_sentiment": label_for(v_compound),
        "weights": {"lexical": HYBRID_LEXICAL_WEIGHT, "vader": HYBRID_VADER_WEIGHT},
    }
