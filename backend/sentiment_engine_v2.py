"""Multilingual sentiment engine v2 for RomeLytics.

Hybrid score:
  English:  hybrid = 0.35 * lexical + 0.65 * VADER compound
            (lexical = stemmed English lexicon, negation and contrast handling)
  es, de, it, fr, pt:  hybrid = 0.35 * lexical + 0.65 * model polarity
            (lexical = own language lexicon from final_lexical_dictionary_multi.csv)
  other languages:     hybrid = model polarity (no lexicon)

model polarity = P(positive) - P(negative) from model_sentiment.py.
Label: hybrid >= 0.05 positive, <= -0.05 negative, else neutral.
VADER runs only for English. The English negation bug (apostrophe contractions
like "don't" and "nothing to complain about") is fixed by apostrophe stripping
and an extended negation list.
"""
import re
from functools import lru_cache
from pathlib import Path

import pandas as pd

from language_detect import detect_language
from sentiment_engine import (
    HYBRID_LEXICAL_WEIGHT,
    HYBRID_VADER_WEIGHT,
    label_for,
    stem_word,
    vader_scores,
)

BASE_DIR = Path(__file__).resolve().parent
LEXICON_MULTI_PATH = BASE_DIR / "data" / "final_lexical_dictionary_multi.csv"
LEXICON_LANGS = ("en", "es", "de", "it", "fr", "pt")
NEG_SCOPE = 4

_TAG_RE = re.compile(r"<[^>]+>")
_TOKEN_LATIN_RE = re.compile(r"[^\W\d_]+", re.UNICODE)
_APOSTROPHE_RE = re.compile(r"([^\W\d_])['\u2019`]([^\W\d_])")
_EN_TOKEN_RE = re.compile(r"[a-z]+")

NEGATIONS = {
    "en": set("""not no never none nobody nothing neither nowhere hardly scarcely barely without
        dont doesnt didnt isnt arent wasnt werent wont wouldnt cant cannot couldnt shouldnt
        havent hasnt hadnt aint mustnt neednt lack lacks lacking missing""".split()),
    "es": set("""no nunca jamas jamás nada nadie ningun ningún ninguna ninguno ni tampoco sin
        carece carecen falta faltan escasea""".split()),
    "de": set("""nicht kein keine keinen keinem keiner keines nichts nie niemals ohne niemand
        weder mangel mangelt fehlt fehlen""".split()),
    "it": set("""non no niente nulla nessuno nessuna nessun mai senza nemmeno neanche neppure
        manca mancano mancanza""".split()),
    "fr": set("""ne n pas jamais rien personne aucun aucune sans ni non manque manquent
        manquer""".split()),
    "pt": set("""nao não nunca nada ninguem ninguém nenhum nenhuma nem tampouco sem falta
        faltam""".split()),
}

INTENSIFIERS = {
    "en": {"very": 1.3, "really": 1.2, "extremely": 1.5, "too": 1.2, "quite": 1.1,
           "so": 1.1, "super": 1.3, "absolutely": 1.3, "totally": 1.25,
           "incredibly": 1.4, "amazingly": 1.4},
    "es": {"muy": 1.3, "mucho": 1.2, "mucha": 1.2, "muchos": 1.15, "muchas": 1.15,
           "demasiado": 1.3, "demasiada": 1.3, "tan": 1.15, "super": 1.2,
           "totalmente": 1.3, "realmente": 1.2, "sumamente": 1.4, "bastante": 1.2},
    "de": {"sehr": 1.3, "wirklich": 1.2, "extrem": 1.5, "zu": 1.2, "ziemlich": 1.15,
           "so": 1.1, "total": 1.25, "absolut": 1.3, "unglaublich": 1.4, "echt": 1.2},
    "it": {"molto": 1.3, "molta": 1.3, "molti": 1.2, "molte": 1.2, "troppo": 1.3,
           "davvero": 1.2, "proprio": 1.15, "così": 1.2, "cosi": 1.2, "super": 1.2,
           "assolutamente": 1.3, "veramente": 1.2, "estremamente": 1.45,
           "abbastanza": 1.15},
    "fr": {"très": 1.3, "tres": 1.3, "vraiment": 1.2, "trop": 1.25, "assez": 1.1,
           "si": 1.1, "super": 1.2, "totalement": 1.3, "absolument": 1.3,
           "extrêmement": 1.45, "extremement": 1.45, "vachement": 1.3},
    "pt": {"muito": 1.3, "muita": 1.3, "muitos": 1.2, "muitas": 1.2, "demais": 1.25,
           "realmente": 1.2, "bem": 1.15, "tão": 1.15, "tao": 1.15, "super": 1.2,
           "totalmente": 1.3, "absolutamente": 1.3, "extremamente": 1.45},
}

CONTRAST_PHRASES = {
    "en": ["but", "however", "though", "although", "yet", "nevertheless", "nonetheless",
           "still", "except"],
    "es": ["pero", "aunque", "sin embargo", "no obstante", "sino", "a pesar de"],
    "de": ["aber", "jedoch", "obwohl", "trotzdem", "allerdings", "dennoch"],
    "it": ["ma", "però", "tuttavia", "comunque", "anche se", "sebbene", "nonostante"],
    "fr": ["mais", "cependant", "pourtant", "bien que", "quoique", "toutefois", "néanmoins"],
    "pt": ["mas", "porém", "porem", "embora", "contudo", "entretanto", "todavia"],
}


def _phrase_pattern(phrases):
    parts = [re.escape(p).replace(r"\ ", r"\s+") for p in sorted(phrases, key=len, reverse=True)]
    return re.compile(r"\b(?:" + "|".join(parts) + r")\b", flags=re.IGNORECASE)


CONTRAST_PATTERNS = {lang: _phrase_pattern(phrases) for lang, phrases in CONTRAST_PHRASES.items()}


@lru_cache(maxsize=1)
def load_multi_lexicons(path=str(LEXICON_MULTI_PATH)):
    """Return {lang: (pos_set, neg_set)}.

    English lexicon words are Porter-stemmed (same as the old engine).
    Other languages use exact lowercase words (morphology is in the dictionary).
    """
    df = pd.read_csv(path)
    df["word"] = df["word"].astype(str).str.lower().str.strip()
    lex = {}
    for lang in LEXICON_LANGS:
        sub = df[df["language"] == lang]
        pos_words = set(sub.loc[sub["sentiment"] == "positive", "word"])
        neg_words = set(sub.loc[sub["sentiment"] == "negative", "word"])
        if lang == "en":
            pos_words = {stem_word(w) for w in pos_words}
            neg_words = {stem_word(w) for w in neg_words}
        lex[lang] = (pos_words - neg_words, neg_words - pos_words)
    return lex


def clean_text(text):
    return _TAG_RE.sub(" ", text or "")


def tokenize(text, language):
    """Lowercase tokens for one language. English: apostrophes removed + Porter stem."""
    t = clean_text(text).lower().replace("\u2019", "'")
    if language == "en":
        t = _APOSTROPHE_RE.sub(r"\1\2", t)  # don't -> dont, isn't -> isnt
        return [stem_word(w) for w in _EN_TOKEN_RE.findall(t)]
    return _TOKEN_LATIN_RE.findall(t)


def _clauses(text, language):
    pattern = CONTRAST_PATTERNS.get(language)
    if pattern is None:
        return [text]
    parts = [c.strip() for c in pattern.split(text) if c.strip()]
    return parts or [text]


def _clause_weights(count):
    if count <= 1:
        return [1.0]
    return [0.8] * (count - 1) + [1.4]


def _score_clause(tokens, language, clause_weight=1.0):
    pos_set, neg_set = load_multi_lexicons()[language]
    negations = NEGATIONS[language]
    intens = INTENSIFIERS[language]
    neg_remaining = 0
    pos = neg = 0.0
    prev = ""
    for tok in tokens:
        if tok in negations:
            neg_remaining = NEG_SCOPE
            prev = tok
            continue
        boost = intens.get(prev, 1.0)
        if tok in pos_set:
            if neg_remaining > 0:
                neg += boost * clause_weight
            else:
                pos += boost * clause_weight
        elif tok in neg_set:
            if neg_remaining > 0:
                pos += boost * clause_weight
            else:
                neg += boost * clause_weight
        if neg_remaining > 0:
            neg_remaining -= 1
        prev = tok
    return pos, neg


def score_lexical(text, language):
    """Return (pos_hits, neg_hits, total_hits, lexical_score) for one lexicon language."""
    clauses = _clauses(text or "", language)
    weights = _clause_weights(len(clauses))
    pos_sum = neg_sum = 0.0
    for clause, w in zip(clauses, weights):
        toks = tokenize(clause, language)
        p, n = _score_clause(toks, language, w)
        pos_sum += p
        neg_sum += n
    total = pos_sum + neg_sum
    lexical = (pos_sum - neg_sum) / total if total > 0 else 0.0
    return pos_sum, neg_sum, total, lexical


def _result(language, pos, neg, neu, hits, lexical, vader, model_polarity, model_label, hybrid):
    if vader is None:
        v_neg = v_neu = v_pos = v_comp = None
        v_sent = None
    else:
        v_neg, v_neu, v_pos, v_comp = vader
        v_sent = label_for(v_comp)
    return {
        "language": language,
        "pos_hits": pos, "neg_hits": neg, "neu_hits": neu,
        "lexicon_hits_total": hits, "lexical_score": lexical,
        "vader_neg": v_neg, "vader_neu": v_neu, "vader_pos": v_pos, "vader_compound": v_comp,
        "model_polarity": model_polarity, "model_label": model_label,
        "hybrid_score": hybrid,
        "sentiment": label_for(hybrid),
        "vader_sentiment": v_sent,
    }


def score_review_v2(text, language="en", model_polarity=None, model_label=None):
    """Score one review with a known language code (en/es/de/it/fr/pt/other)."""
    text = text or ""
    if language == "en":
        pos, neg, hits, lexical = score_lexical(text, "en")
        vader = vader_scores(text)
        hybrid = HYBRID_LEXICAL_WEIGHT * lexical + HYBRID_VADER_WEIGHT * vader[3]
        return _result("en", pos, neg, 0.0, hits, lexical, vader, None, None, hybrid)
    if language in LEXICON_LANGS:
        pos, neg, hits, lexical = score_lexical(text, language)
        if model_polarity is None:
            hybrid = lexical
        else:
            hybrid = HYBRID_LEXICAL_WEIGHT * lexical + HYBRID_VADER_WEIGHT * model_polarity
        return _result(language, pos, neg, 0.0, hits, lexical, None,
                       model_polarity, model_label, hybrid)
    hybrid = 0.0 if model_polarity is None else model_polarity
    return _result("other", None, None, None, None, None, None,
                   model_polarity, model_label, hybrid)


def score_auto(text, model=None):
    """Detect the language and score one review (uses the model for non-English)."""
    language = detect_language(text)
    if language == "en":
        return score_review_v2(text, "en")
    if model is None:
        from model_sentiment import get_model
        model = get_model()
    if not (text or "").strip():
        label, polarity = "neutral", 0.0
    else:
        label, polarity = model.score_one(text)
    return score_review_v2(text, language, model_polarity=polarity, model_label=label)


def explain_review_v2(text, language="en", model_polarity=None, model_label=None):
    """Step-by-step NLP breakdown for the dashboard, for the review's language."""
    text = text or ""
    if language not in LEXICON_LANGS:
        language = "other"
    out = {
        "review": text, "language": language,
        "tokens": [], "stemmed": [], "negations": [], "clauses": [],
        "positive_words": [], "negative_words": [], "neutral_words": [],
        "pos_hits": 0.0, "neg_hits": 0.0, "neu_hits": 0.0,
        "lexicon_hits_total": 0.0, "lexical_score": 0.0,
        "vader": None, "model": None,
        "hybrid_score": 0.0, "hybrid_sentiment": "neutral", "vader_sentiment": None,
        "weights": {"lexical": HYBRID_LEXICAL_WEIGHT,
                    "vader": HYBRID_VADER_WEIGHT if language == "en" else 0.0,
                    "model": 0.0 if language == "en" else HYBRID_VADER_WEIGHT},
    }
    if language == "en":
        out["tokens"] = _EN_TOKEN_RE.findall(_APOSTROPHE_RE.sub(
            r"\1\2", clean_text(text).lower().replace("\u2019", "'")))
        out["stemmed"] = [stem_word(t) for t in out["tokens"]]
    elif language != "other":
        out["tokens"] = _TOKEN_LATIN_RE.findall(clean_text(text).lower().replace("\u2019", "'"))
        out["stemmed"] = list(out["tokens"])
    negations = NEGATIONS.get(language, set())
    pos_set, neg_set = load_multi_lexicons()[language] if language != "other" else (set(), set())
    intens = INTENSIFIERS.get(language, {})

    pos_sum = neg_sum = total_sum = 0.0
    if language != "other":
        clause_texts = _clauses(text, language)
        weights = _clause_weights(len(clause_texts))
        for clause_text, w in zip(clause_texts, weights):
            c_tokens = tokenize(clause_text, language)
            neg_found = []
            neg_remaining = 0
            prev = ""
            p = n = 0.0
            matches = []
            for tok in c_tokens:
                if tok in negations:
                    neg_remaining = NEG_SCOPE
                    neg_found.append(tok)
                    prev = tok
                    out["negations"].append(tok)
                    matches.append({"word": tok, "stem": tok, "type": "negation", "weight": 1})
                    continue
                boost = intens.get(prev, 1.0)
                if tok in pos_set or tok in neg_set:
                    polarity = "positive" if tok in pos_set else "negative"
                    flipped = neg_remaining > 0
                    if flipped:
                        polarity = "negative" if polarity == "positive" else "positive"
                    if polarity == "positive":
                        p += boost * w
                        out["positive_words"].append(tok)
                    else:
                        n += boost * w
                        out["negative_words"].append(tok)
                    matches.append({"word": tok, "stem": tok, "type": polarity,
                                    "weight": round(boost * w, 3), "negated": flipped})
                if neg_remaining > 0:
                    neg_remaining -= 1
                prev = tok
            c_total = p + n
            c_score = (p - n) / c_total if c_total > 0 else 0.0
            out["clauses"].append({
                "text": clause_text, "weight": w, "tokens": c_tokens, "stems": c_tokens,
                "negations": neg_found, "positive_hits": round(p, 3),
                "negative_hits": round(n, 3), "neutral_hits": 0.0,
                "score": round(c_score, 4), "matches": matches,
            })
            pos_sum += p
            neg_sum += n
            total_sum += c_total
    lexical = (pos_sum - neg_sum) / total_sum if total_sum > 0 else 0.0

    if language == "en":
        v_neg, v_neu, v_pos, v_comp = vader_scores(text)
        out["vader"] = {"neg": round(v_neg, 4), "neu": round(v_neu, 4),
                        "pos": round(v_pos, 4), "compound": round(v_comp, 4)}
        out["vader_sentiment"] = label_for(v_comp)
        hybrid = HYBRID_LEXICAL_WEIGHT * lexical + HYBRID_VADER_WEIGHT * v_comp
    elif language == "other":
        hybrid = 0.0 if model_polarity is None else model_polarity
        lexical = 0.0
    else:
        if model_polarity is None:
            hybrid = lexical
        else:
            hybrid = HYBRID_LEXICAL_WEIGHT * lexical + HYBRID_VADER_WEIGHT * model_polarity

    if model_polarity is not None:
        out["model"] = {"polarity": round(model_polarity, 4), "label": model_label}
    out["pos_hits"] = round(pos_sum, 3)
    out["neg_hits"] = round(neg_sum, 3)
    out["lexicon_hits_total"] = round(total_sum, 3)
    out["lexical_score"] = round(lexical, 4)
    out["hybrid_score"] = round(hybrid, 4)
    out["hybrid_sentiment"] = label_for(hybrid)
    return out
