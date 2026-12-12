"""Multilingual and homoglyph matching (app.name_variants) and its use in entity extraction."""
import pytest

from test_api import api, ingest, sign_up, two_tenants, verified_domain  # noqa: F401  (fixtures/helpers)


@pytest.mark.parametrize("text, rule", [
    ("Kаpital Bank leaked db", "confusable"),          # Cyrillic "а"
    ("ΚΑΡΙΤΑL ΒΑΝΚ dump", "confusable"),               # Greek capitals
    ("KapitalBank dump", "spacing"),
    ("kapital-bank users", "spacing"),
    ("Капитал Банк база клиентов", "transliteration"),
    ("K4pital Bank", "leet"),
])
def test_brand_variants_are_found_with_their_rule(text, rule):
    from app.name_variants import find_variant
    found = find_variant(text, "Kapital Bank ASC")
    assert found is not None and found[0] == rule


@pytest.mark.parametrize("text", ["Kapital Bank", "kapital bank customers", "capital banking", "Kapitalbankrott",
                                  "nothing here", ""])
def test_literal_or_unrelated_text_is_not_a_variant(text):
    from app.name_variants import find_variant
    assert find_variant(text, "Kapital Bank") is None


def test_short_names_are_matched_literally_only():
    from app.name_variants import find_variant
    assert find_variant("АВС dump", "ABC") is None


def test_azerbaijani_letters_fold_to_ascii():
    from app.name_variants import find_variant, latin_fold
    assert latin_fold("Azərcell Şəbəkə") == "azercell sebeke"
    assert find_variant("Azercell users", "Azərcell MMC")[0] == "transliteration"


def test_keyword_variants_are_bounded_and_explained():
    from app.name_variants import MAX_VARIANTS, keyword_variants, to_cyrillic
    keywords = keyword_variants("Kapital Bank ASC", ["KB"])
    assert [k for k, _, _ in keywords] == ["Kapital Bank ASC", "Kapital Bank", "KapitalBank", "Капитал Банк", "KB"]
    assert all(rule and confidence for _, rule, confidence in keywords)
    assert to_cyrillic("Shchukin Bank") == "Щукин Банк"
    many = keyword_variants("Example Company LLC", [f"alias {i}" for i in range(30)])
    assert len(many) == MAX_VARIANTS


def test_domain_prefilter_and_lookalikes_use_the_skeleton():
    from app.signals import looks_similar, mentions_domain
    assert mentions_domain("phishing at ехаmple.com/login", "example.com")      # Cyrillic е, х, а
    assert mentions_domain("examp1e.com", "example.com")
    assert not mentions_domain("an unrelated post", "example.com")
    assert looks_similar("ехаmple.com", "example.com") and looks_similar("examp1e.com", "example.com")
    assert not looks_similar("example.com", "example.com")


def test_a_cyrillic_lookalike_domain_in_a_shared_source_becomes_a_finding(two_tenants):
    from test_auto_monitoring import findings_for
    from app import auto_monitoring as auto
    _, _, asset_a, asset_b = two_tenants
    items = [("https://t.me/leak_market_demo/40", "@leak_market_demo", "new panel: https://nоrthwind.example/login",
              None)]                                           # Cyrillic "о"
    assert auto.fan_out("telegram", "leak_market_demo", items) == 1
    assert [kind for kind, _, _ in findings_for(asset_a, "telegram")] == ["lookalike"]
    assert findings_for(asset_b, "telegram") == []


def test_brand_variant_is_recorded_with_its_rule(two_tenants):
    from app.db import get_session
    from app.models import Asset
    from app.signals import workspace_entities
    _, _, asset_a, _ = two_tenants
    with get_session() as db:
        company = db.get(Asset, asset_a).company_id
    registry = {("Brand", "Northwind Traders")}
    entities = workspace_entities("leak of northwind.example: Норсвинд? no — NorthwindTraders HR export",
                                  "northwind.example", registry)
    variants = [e.value for e in entities if e.kind == "brand_variant"]
    assert variants == ["Northwind Traders (Spacing or punctuation changed; High confidence)"]
    literal = workspace_entities("northwind.example Northwind Traders", "northwind.example", registry)
    assert [e.kind for e in literal if e.kind.startswith("brand")] == ["brand"]
    assert company


def test_variants_endpoint_is_scoped_to_the_workspace(two_tenants):
    owner_a, owner_b, _, _ = two_tenants
    brand = owner_a.post("/api/v1/assets", json={"kind": "Brand", "value": "Northwind Traders LLC"})
    assert brand.status_code == 201, brand.text
    brand_id = brand.json()["id"]
    reply = owner_a.get(f"/api/v1/assets/{brand_id}/variants")
    assert reply.status_code == 200
    keywords = [k["keyword"] for k in reply.json()["keywords"]]
    assert keywords[:3] == ["Northwind Traders LLC", "Northwind Traders", "NorthwindTraders"]
    assert {r["rule"] for r in reply.json()["matching_rules"]} >= {"Unicode look-alike characters (TR39 skeleton)"}
    assert owner_b.get(f"/api/v1/assets/{brand_id}/variants").status_code == 404   # another tenant's asset
