"""Multilingual and homoglyph matching of organisation names and domains (English, Azerbaijani, Russian).

Attackers and leak posts rarely write a company's name exactly as it is registered: "Kаpital Bank" may carry a
Cyrillic "а", "KapitalBank" drops the space, "Капитал Банк" is the same name in Cyrillic, "Azərcell" is often typed
"Azercell". This module folds text in explainable steps and reports which step made two names equal:

1. ``skeleton``: Unicode NFKC, case folding, diacritics removed and visually confusable letters (Cyrillic, Greek,
   IPA and fullwidth forms that look like Latin letters; a curated subset of Unicode TR39 ``confusables.txt``)
   replaced by their Latin look-alike. ``loose_skeleton`` also maps the digits used as letters (0→o, 1→l, 3→e, 5→s).
2. ``latin_fold``: Russian and Azerbaijani Cyrillic transliterated to Latin, Azerbaijani letters folded to ASCII
   (ə→e, ı→i, ö→o, ü→u, ç→c, ş→s, ğ→g).

A match found only after folding is never treated as the brand itself: it is recorded as a ``brand_variant`` with the
rule and a confidence, for an analyst to confirm or reject. Names shorter than MIN_FOLDED letters are matched
literally only, because short folded names collide with ordinary words.
"""
import re
import unicodedata
from functools import lru_cache

MIN_FOLDED = 5
MAX_VARIANTS = 12

# Letters that look like a Latin letter (TR39 confusables, Latin/Cyrillic/Greek subset), applied after case folding.
CONFUSABLES = {
    # Cyrillic
    "а": "a", "е": "e", "ё": "e", "һ": "h", "і": "i", "ї": "i", "ј": "j", "к": "k", "о": "o", "р": "p", "с": "c",
    "у": "y", "х": "x", "ѕ": "s", "ԁ": "d", "ԛ": "q", "ԝ": "w", "ӏ": "l", "ү": "y", "ѵ": "v", "ɡ": "g", "ө": "o",
    "ı": "i",
    # Greek
    "α": "a", "β": "b", "ε": "e", "η": "n", "ι": "i", "κ": "k", "ν": "v", "ο": "o", "ρ": "p", "τ": "t", "υ": "u",
    "χ": "x", "ϲ": "c", "ϳ": "j",
    # Latin and IPA look-alikes
    "ɑ": "a", "ɩ": "i", "ł": "l", "ŀ": "l", "ø": "o", "ð": "d", "ħ": "h", "ʋ": "v", "ʏ": "y", "ʀ": "r", "ɢ": "g",
    "ꞁ": "l", "ǀ": "l", "ⅼ": "l",
}
# Capitals that look like a Latin capital but whose lower case does not (Cyrillic В/Н/М/Т, Greek Η/Μ/Ν/Υ/Ζ...),
# mapped before case folding.
UPPER_CONFUSABLES = {"В": "b", "Н": "h", "К": "k", "М": "m", "Т": "t",
                     "Α": "a", "Β": "b", "Ε": "e", "Ζ": "z", "Η": "h", "Ι": "i", "Κ": "k", "Μ": "m", "Ν": "n",
                     "Ο": "o", "Ρ": "p", "Τ": "t", "Υ": "y", "Χ": "x"}
LEET = {"0": "o", "1": "l", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"}

# Russian (GOST-like) and Azerbaijani Cyrillic to Latin.
CYRILLIC_LATIN = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh", "з": "z", "и": "i", "й": "y",
    "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f",
    "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu",
    "я": "ya", "ә": "e", "ғ": "g", "ҹ": "c", "ҝ": "g", "ө": "o", "ү": "u", "һ": "h", "ј": "y", "і": "i",
}
AZERBAIJANI_ASCII = {"ə": "e", "ı": "i", "ö": "o", "ü": "u", "ç": "c", "ş": "s", "ğ": "g", "i̇": "i"}
# Legal forms dropped when names are compared or keywords generated (EN, AZ, RU).
LEGAL_FORMS = re.compile(
    r"(?i)(?<!\w)(llc|l\.l\.c\.|ltd|limited|inc|corp|corporation|plc|jsc|ojsc|cjsc|gmbh|mmc|asc|qsc|ascq|"
    r"ооо|оао|зао|пао|ао)(?!\w)\.?")
SEPARATORS = re.compile(r"[\s\-_.·'’`\"]+")

RULES = {
    "confusable": ("Unicode look-alike characters (TR39 skeleton)", "High"),
    "spacing": ("Spacing or punctuation changed", "High"),
    "transliteration": ("Cyrillic/Latin transliteration or Azerbaijani letters", "Medium"),
    "leet": ("Digits or symbols used as letters", "Medium"),
}


def _strip_marks(text):
    return "".join(ch for ch in unicodedata.normalize("NFD", text) if not unicodedata.combining(ch))


def skeleton(text):
    """Case-folded text with look-alike letters replaced by Latin ones; spacing and digits are kept."""
    text = unicodedata.normalize("NFKC", text or "")
    text = "".join(UPPER_CONFUSABLES.get(ch, ch) for ch in text).casefold()
    text = "".join(CONFUSABLES.get(ch, ch) for ch in text)
    return _strip_marks(text)


def loose_skeleton(text):
    return "".join(LEET.get(ch, ch) for ch in skeleton(text))


def latin_fold(text):
    """Text transliterated to plain Latin letters (Russian and Azerbaijani Cyrillic, Azerbaijani Latin)."""
    text = unicodedata.normalize("NFKC", text or "").casefold()
    for source, target in AZERBAIJANI_ASCII.items():
        text = text.replace(source, target)
    text = "".join(CYRILLIC_LATIN.get(ch, ch) for ch in text)
    return _strip_marks(text)


def squash(text):
    return SEPARATORS.sub("", text)


def without_legal_form(name):
    return " ".join(LEGAL_FORMS.sub(" ", name).split()) or name.strip()


def _pattern(folded_name, spaced):
    """Word-bounded pattern: exact spacing (words separated by whitespace), or any 0–2 separators between letters."""
    if spaced:
        body = r"[\s\-_.·'’`\"]{0,2}".join(re.escape(ch) for ch in squash(folded_name))
    else:
        body = r"\s+".join(re.escape(word) for word in folded_name.split())
    return re.compile(r"(?<![a-z0-9])" + body + r"(?![a-z0-9])")


@lru_cache(maxsize=512)
def _patterns(name):
    core = without_legal_form(name)
    return {
        "confusable": _pattern(skeleton(core), False),
        "spacing": _pattern(skeleton(core), True),
        "leet": _pattern(loose_skeleton(core), True),
        "transliteration": _pattern(latin_fold(core), True),
    }


@lru_cache(maxsize=64)
def _folded(text):
    return skeleton(text), loose_skeleton(text), latin_fold(text)


def find_variant(text, name):
    """(rule, label, confidence) when `text` names `name` only after folding; None for a literal or no match."""
    core = without_legal_form(name)
    if len(squash(skeleton(core))) < MIN_FOLDED or not text:
        return None
    if re.search(r"(?<![\w.-])" + re.escape(core) + r"(?![\w.-])", text, flags=re.I):
        return None   # the literal name: an ordinary brand mention
    plain, loose, latin = _folded(text)
    patterns = _patterns(name)
    for rule, folded in (("confusable", plain), ("spacing", plain), ("transliteration", latin), ("leet", loose)):
        pattern = patterns[rule]
        if pattern.search(folded):
            label, confidence = RULES[rule]
            return rule, label, confidence
    return None


def mentions_folded(text, domain):
    """Does the text name the domain once look-alike letters and digits are folded? (Pre-filter for shared sources.)"""
    if not text or not domain:
        return False
    target = skeleton(domain)
    plain, loose, _ = _folded(text)
    return target in plain or loose_skeleton(domain) in loose


def keyword_variants(name, aliases=()):
    """Search keywords for an organisation: [(keyword, rule, confidence)], at most MAX_VARIANTS, original first.

    Only variants that a person or a leak post plausibly writes are generated (no exhaustive homoglyph expansion,
    which would only multiply queries): the name, without its legal form, without spaces, in Cyrillic or Latin
    transliteration, with Azerbaijani letters folded, and each registered alias.
    """
    out, seen = [], set()

    def add(keyword, rule, confidence):
        keyword = " ".join(keyword.split())
        if keyword and keyword.casefold() not in seen and len(out) < MAX_VARIANTS:
            seen.add(keyword.casefold())
            out.append((keyword, rule, confidence))

    add(name, "registered name", "Exact")
    core = without_legal_form(name)
    add(core, "legal form removed", "High")
    if " " in core:
        add(core.replace(" ", ""), "spaces removed", "High")
    folded = latin_fold(core)
    if folded != core.casefold():
        add(folded, "transliterated to Latin", "Medium")
    if core.isascii():
        add(to_cyrillic(core), "transliterated to Cyrillic", "Medium")
    for alias in aliases:
        add(alias, "registered alias", "High")
    return out


LATIN_CYRILLIC = [("shch", "щ"), ("zh", "ж"), ("kh", "х"), ("ts", "ц"), ("ch", "ч"), ("sh", "ш"), ("yu", "ю"),
                  ("ya", "я"), ("a", "а"), ("b", "б"), ("c", "к"), ("d", "д"), ("e", "е"), ("f", "ф"), ("g", "г"),
                  ("h", "х"), ("i", "и"), ("j", "дж"), ("k", "к"), ("l", "л"), ("m", "м"), ("n", "н"), ("o", "о"),
                  ("p", "п"), ("q", "к"), ("r", "р"), ("s", "с"), ("t", "т"), ("u", "у"), ("v", "в"), ("w", "в"),
                  ("x", "кс"), ("y", "й"), ("z", "з")]


def to_cyrillic(name):
    """A plain Russian transliteration of a Latin name ("Kapital Bank" → "Капитал Банк"), for search keywords."""
    words = []
    for word in name.split():
        lower, out, i = word.casefold(), "", 0
        while i < len(lower):
            for latin, cyrillic in LATIN_CYRILLIC:
                if lower.startswith(latin, i):
                    out, i = out + cyrillic, i + len(latin)
                    break
            else:
                out, i = out + lower[i], i + 1
        words.append(out[:1].upper() + out[1:] if word[:1].isupper() else out)
    return " ".join(words)
