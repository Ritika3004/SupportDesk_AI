"""Language detection for multilingual support.

Script ranges catch non-Latin languages reliably; langdetect handles Latin-script
ones. Very short ASCII messages ("hi", "ORD-10001?") default to English because
statistical detectors are unreliable on them.
"""

import re

LANGUAGE_NAMES = {
    "en": "English", "es": "Spanish", "fr": "French", "de": "German", "it": "Italian",
    "pt": "Portuguese", "nl": "Dutch", "hi": "Hindi", "bn": "Bengali", "ta": "Tamil",
    "te": "Telugu", "mr": "Marathi", "gu": "Gujarati", "ar": "Arabic", "ru": "Russian",
    "ja": "Japanese", "ko": "Korean", "zh": "Chinese", "tr": "Turkish", "pl": "Polish",
    "sv": "Swedish", "id": "Indonesian", "vi": "Vietnamese", "uk": "Ukrainian",
}  # fmt: skip

_SCRIPTS = [
    ("hi", re.compile(r"[ऀ-ॿ]")),
    ("bn", re.compile(r"[ঀ-৿]")),
    ("gu", re.compile(r"[઀-૿]")),
    ("ta", re.compile(r"[஀-௿]")),
    ("te", re.compile(r"[ఀ-౿]")),
    ("ar", re.compile(r"[؀-ۿ]")),
    ("ru", re.compile(r"[Ѐ-ӿ]")),
    ("ja", re.compile(r"[぀-ヿ]")),
    ("ko", re.compile(r"[가-힯]")),
    ("zh", re.compile(r"[一-鿿]")),
]
_ORDER_RE = re.compile(r"\bORD-\d+\b", re.I)


def language_label(code: str | None) -> str:
    return LANGUAGE_NAMES.get(code or "en", (code or "en").upper())


def detect_language(text: str) -> str:
    text = _ORDER_RE.sub(" ", text or "")
    for code, rx in _SCRIPTS:
        if len(rx.findall(text)) >= 2:
            return code
    words = re.findall(r"[^\W\d_]+", text)
    if len(words) < 4:
        return "en"
    try:
        from langdetect import DetectorFactory, detect_langs

        DetectorFactory.seed = 0
        best = detect_langs(text)[0]
    except Exception:  # noqa: BLE001 - detection is best-effort
        return "en"
    code = best.lang.split("-")[0]
    if best.prob < 0.80 or code not in LANGUAGE_NAMES:
        return "en"
    return code
