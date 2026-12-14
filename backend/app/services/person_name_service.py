"""Roman holder names for identity documents (prefer English; transliterate Devanagari)."""

from __future__ import annotations

import re

from app.services.normalization_service import compact_label, stringify

_DEVA = re.compile(r"[\u0900-\u097F]")
_LATIN = re.compile(r"[A-Za-z]")
_ENGLISH_FIELD_HINTS = frozenset(
    {
        "nameenglish",
        "englishname",
        "nameinenglish",
        "nameineng",
        "holdernameenglish",
        "nameasinenglish",
        "nameofholderinenglish",
    }
)
_HINDI_FIELD_HINTS = frozenset(
    {
        "namehindi",
        "hindiname",
        "nameinhindi",
        "namdev",
        "nameindevanagari",
        "namehindioncard",
    }
)

# Simplified ISO 15919-style consonants and independent vowels for Aadhaar names.
_CONS = {
    "क": "ka",
    "ख": "kha",
    "ग": "ga",
    "घ": "gha",
    "ङ": "nga",
    "च": "cha",
    "छ": "chha",
    "ज": "ja",
    "झ": "jha",
    "ञ": "nya",
    "ट": "ta",
    "ठ": "tha",
    "ड": "da",
    "ढ": "dha",
    "ण": "na",
    "त": "ta",
    "थ": "tha",
    "द": "da",
    "ध": "dha",
    "न": "na",
    "प": "pa",
    "फ": "pha",
    "ब": "ba",
    "भ": "bha",
    "म": "ma",
    "य": "ya",
    "र": "ra",
    "ल": "la",
    "व": "va",
    "श": "sha",
    "ष": "sha",
    "स": "sa",
    "ह": "ha",
    "क्ष": "ksha",
    "त्र": "tra",
    "ज्ञ": "gya",
}
_VOWELS = {
    "अ": "",
    "आ": "a",
    "इ": "i",
    "ई": "i",
    "उ": "u",
    "ऊ": "u",
    "ऋ": "ri",
    "ए": "e",
    "ऐ": "ai",
    "ओ": "o",
    "औ": "au",
}
_MATRA = {
    "ा": "a",
    "ि": "i",
    "ी": "i",
    "ु": "u",
    "ू": "u",
    "ृ": "ri",
    "े": "e",
    "ै": "ai",
    "ो": "o",
    "ौ": "au",
    "ॉ": "o",
}


def has_devanagari(text: str | None) -> bool:
    return bool(text and _DEVA.search(text))


def has_latin(text: str | None) -> bool:
    return bool(text and _LATIN.search(text))


def devanagari_to_latin(text: str) -> str:
    """Best-effort Roman transliteration for Hindi names on Aadhaar."""
    if not text or not has_devanagari(text):
        return stringify(text).strip()
    parts: list[str] = []
    i = 0
    chars = text
    while i < len(chars):
        ch = chars[i]
        if ch == " " or ch == ".":
            parts.append(" ")
            i += 1
            continue
        if ch in _VOWELS:
            parts.append(_VOWELS[ch].title() if i == 0 else _VOWELS[ch])
            i += 1
            continue
        digraph = chars[i : i + 2] if i + 1 < len(chars) else ""
        if digraph in _CONS:
            base = _CONS[digraph]
            i += 2
        elif ch in _CONS:
            base = _CONS[ch]
            i += 1
        elif ch == "ं":
            parts.append("n")
            i += 1
            continue
        elif ch == "ः":
            i += 1
            continue
        elif ch == "्":
            i += 1
            continue
        else:
            if ch in _MATRA:
                parts.append(_MATRA[ch])
            elif _LATIN.match(ch):
                parts.append(ch)
            i += 1
            continue
        vowel = ""
        if i < len(chars) and chars[i] in _MATRA:
            vowel = _MATRA[chars[i]]
            i += 1
        elif i < len(chars) and chars[i] in _VOWELS:
            vowel = _VOWELS[chars[i]]
            i += 1
        token = (base + vowel).strip()
        if token:
            parts.append(token.title() if len(parts) == 0 or parts[-1].endswith(" ") else token)
    out = re.sub(r"\s+", " ", "".join(parts) if parts else re.sub(r"\s+", " ", text))
    out = re.sub(r"([a-z])([A-Z])", r"\1 \2", out)
    return re.sub(r"\s+", " ", out).strip().title()


def prefer_roman_holder_name(candidates: list[tuple[str, str]]) -> tuple[str, str | None]:
    """Pick display Name from (field_label, value) pairs. Returns (name, raw_hindi_if_transliterated)."""
    if not candidates:
        return "", None
    english: list[str] = []
    latin: list[str] = []
    hindi: list[str] = []
    for label, value in candidates:
        text = stringify(value).strip()
        if not text:
            continue
        key = compact_label(label)
        if key in _ENGLISH_FIELD_HINTS or (has_latin(text) and not has_devanagari(text)):
            if key in _ENGLISH_FIELD_HINTS or has_latin(text):
                english.append(text)
            continue
        if key in _HINDI_FIELD_HINTS or has_devanagari(text):
            hindi.append(text)
            continue
        if has_latin(text) and not has_devanagari(text):
            latin.append(text)
        elif has_devanagari(text):
            hindi.append(text)
    if english:
        return max(english, key=len), None
    if latin:
        return max(latin, key=len), None
    if hindi:
        raw = max(hindi, key=len)
        return devanagari_to_latin(raw), raw
    return candidates[0][1].strip(), None