"""English, Azerbaijani and Russian coverage of the shared catalog (app/translations.tsv) used by the React build."""
import ast
import re
from pathlib import Path

from app.overview_data import RUN_STATES

ROOT = Path(__file__).resolve().parents[1]
CATALOG = {}
for _line in (ROOT / "app" / "translations.tsv").read_text(encoding="utf-8").splitlines():
    if _line.strip():
        _english, _azerbaijani, _russian = _line.split("	")
        CATALOG[_english] = {"az": _azerbaijani, "ru": _russian}
PLACEHOLDER = re.compile(r"{(\w+)}")
# Product names and acronyms that are intentionally identical in every language.
INVARIANT = {"BPS", "TCS", "ID", "Telegram", "Jira Cloud"}


def state_literals(filename, key):
    """String values assigned to a dict key such as "state" in a module (dynamic message keys)."""
    tree = ast.parse((ROOT / "app" / filename).read_text(encoding="utf-8"))
    return {value.value for node in ast.walk(tree) if isinstance(node, ast.Dict)
            for name, value in zip(node.keys, node.values)
            if isinstance(name, ast.Constant) and name.value == key and isinstance(value, ast.Constant)}


def test_dynamic_message_keys_are_in_the_catalog():
    dynamic = {state for state, _ in RUN_STATES.values()} | {"Paused", "Awaiting first check"}
    dynamic |= state_literals("integration_status.py", "state") | state_literals("overview_data.py", "state")
    dynamic |= {"Owner", "Analyst", "HIGH", "MEDIUM", "LOW"}
    missing = sorted(key for key in dynamic if key not in CATALOG)
    assert not missing, missing


def test_catalog_file_is_well_formed():
    lines = [line for line in (ROOT / "app" / "translations.tsv").read_text(encoding="utf-8").splitlines() if line.strip()]
    keys = [line.split("\t")[0] for line in lines]
    assert all(line.count("\t") == 2 for line in lines)
    assert len(keys) == len(set(keys)), "duplicate English keys"
    assert len(lines) == len(CATALOG)


def test_every_entry_is_translated_with_matching_placeholders():
    for english, translations in CATALOG.items():
        for locale in ("az", "ru"):
            text = translations[locale]
            assert text.strip(), (locale, english)
            assert set(PLACEHOLDER.findall(text)) == set(PLACEHOLDER.findall(english)), (locale, english)
            assert "\t" not in text and "�" not in text


def test_sentences_are_not_left_in_english():
    untranslated = [(locale, english) for english, translations in CATALOG.items()
                    for locale in ("az", "ru")
                    if translations[locale] == english and english not in INVARIANT
                    and len(english) > 30 and " " in english]
    assert not untranslated, untranslated


def test_russian_uses_cyrillic_for_sentences():
    for english, translations in CATALOG.items():
        if len(english) > 30 and " " in english:
            assert re.search("[А-Яа-яЁё]", translations["ru"]), english
