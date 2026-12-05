"""Cheap Italian-vs-other language check for the final report (no deps).

Heuristic: counts Italian vs English function words over normalized tokens.
Good enough to catch a report written in the wrong language; it is NOT a
linguistic analyser.
"""
from __future__ import annotations

import re

_IT_WORDS = {
    "il", "lo", "la", "i", "gli", "le", "un", "uno", "una", "di", "del", "della",
    "dei", "delle", "che", "per", "con", "su", "sono", "essere", "ha", "hanno",
    "nel", "nella", "sul", "sulla", "come", "dove", "quando", "piu", "anche",
    "pero", "quindi", "secondo", "tra", "fra", "si", "non", "ciò", "questo",
    "questa", "risultati", "fonti", "secondo",
}
_EN_WORDS = {
    "the", "and", "of", "to", "is", "are", "was", "were", "with", "for", "that",
    "this", "it", "as", "by", "from", "has", "have", "had", "on", "at", "be",
    "been", "which", "their", "there", "about", "into", "than", "then", "when",
    "while", "also", "will", "within", "all", "not", "an", "its", "or", "can",
}


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-zà-ù']+", text.lower(), re.UNICODE)


def looks_italian(text: str, min_tokens: int = 40) -> bool:
    """True when English function words do NOT dominate Italian ones."""
    toks = _tokens(text)
    if len(toks) < min_tokens:
        return True  # too short to judge (e.g. title-only): don't fail
    it = sum(1 for t in toks if t in _IT_WORDS)
    en = sum(1 for t in toks if t in _EN_WORDS)
    if en == 0:
        return True
    if it == 0:
        return False
    return it / en >= 0.5  # italian must reach at least half the english count


_LANG_NAMES = {"it": "italiano", "en": "inglese"}


def language_name(code: str | None) -> str:
    """Nome leggibile della lingua del report ('it' -> 'italiano',
    'en' -> 'inglese', 'en-US' -> 'inglese'); fallback al codice stesso."""
    c = (code or "").strip().lower().replace("_", "-").split("-")[0]
    return _LANG_NAMES.get(c, c) or "italiano"


# marcatori (con spazi ai lati, sul testo normalizzato " ... ") italiani e
# inglesi: prime evidenze accentuali, poi bilancio dei marcatori funzionali
_IT_MARKS = ("perché", "cos'è", " il ", " lo ", " la ", " gli ", " le ", " del ",
             " della ", " dei ", " delle ", " nel ", " nella ", " sul ", " sulla ",
             " sono ", " non ", " quanto ", " quanta ", " quanti ", " quante ",
             " quando ", " dove ", " miglior ", " migliori ", " senza ", " fino ",
             " chi ", " come ", " cosa ", " quale ", " quali ", " storia ")
_EN_MARKS = (" the ", " is ", " are ", " was ", " were ", " what ", " how ",
             " which ", " why ", " who ", " does ", " and ", " with ", " from ",
             " about ", " best ", " much ", " many ", " should ", " there ")
_ACCENTS = ("à", "è", "é", "ì", "ò", "ù")


def detect_language(question: str) -> str:
    """'it' o 'en' dalla domanda (usato da server e CLI). Prima gli accenti,
    poi il bilancio dei marcatori funzionali; senza indizi -> 'en'."""
    low = " " + re.sub(r"\s+", " ", (question or "").lower().strip()) + " "
    if any(a in low for a in _ACCENTS) or "perché" in low or "cos'è" in low:
        return "it"
    it = sum(low.count(m) for m in _IT_MARKS)
    en = sum(low.count(m) for m in _EN_MARKS)
    if it != en:
        return "it" if it > en else "en"
    return "it" if any(m in low for m in _IT_MARKS) else "en"
