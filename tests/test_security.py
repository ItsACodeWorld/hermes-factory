"""Security gate: bad designs fail, a clean design passes."""

import json

import pytest

from factory.design import build_market_design, build_meme_design
from factory.research import load_offline_bundle
from factory.security import redact_secrets, review_design


def _bundle():
    bundle = load_offline_bundle()
    from factory.research import extract_themes, rank_markets, source_hygiene

    bundle["themes"] = extract_themes(bundle["meme_signals"])
    bundle["hygiene"] = source_hygiene(bundle["meme_signals"])
    bundle["candidates"] = rank_markets(bundle["markets"])
    return bundle


def clean_meme() -> dict:
    return build_meme_design(_bundle())


def clean_market() -> dict:
    payload = build_market_design(_bundle())
    assert payload is not None
    return payload


def test_clean_meme_and_market_pass():
    meme = review_design(clean_meme())
    market = review_design(clean_market())
    assert meme["passed"], meme
    assert market["passed"], market


def test_third_party_manipulation_language_is_not_copied():
    payload = clean_meme()
    blob = json.dumps(payload).lower()
    assert "pump and dump" not in blob
    assert "christmas inu" not in blob
    assert payload["source_hygiene"], "expected the fixture blurb to be flagged and held back"
    assert review_design(payload)["passed"]


def test_retained_mint_authority_fails():
    payload = clean_meme()
    payload["token"]["mint_authority"] = "CreatorWalletKeepsTheMint111111111111111111"
    report = review_design(payload)
    assert not report["passed"]
    assert "MINT_AUTHORITY_RETAINED" in {item["code"] for item in report["findings"]}


def test_retained_freeze_authority_fails():
    payload = clean_meme()
    payload["token"]["freeze_authority"] = "CreatorWalletKeepsTheFreeze"
    report = review_design(payload)
    assert not report["passed"]
    assert "FREEZE_AUTHORITY_RETAINED" in {item["code"] for item in report["findings"]}


def test_honeypot_sell_tax_fails():
    payload = clean_meme()
    payload["token"]["honeypot_flags"]["sell_tax_bps"] = 10000
    report = review_design(payload)
    assert not report["passed"]
    assert "HONEYPOT_PATTERN" in {item["code"] for item in report["findings"]}


def test_missing_risk_limits_fail():
    payload = clean_market()
    del payload["risk_limits"]
    report = review_design(payload)
    assert not report["passed"]
    assert "MISSING_RISK_LIMITS" in {item["code"] for item in report["findings"]}


def test_hardcoded_key_fails_and_is_not_in_the_report():
    payload = clean_meme()
    secret = "sk-or-UNIQUEFACTORYTESTKEY123456"
    payload["notes"] = f"api_key = '{secret}'"
    report = review_design(payload)
    assert not report["passed"]
    assert "HARDCODED_SECRET" in {item["code"] for item in report["findings"]}
    assert secret not in json.dumps(report)
    assert secret not in redact_secrets(json.dumps(payload))


def test_keypair_array_fails():
    payload = clean_meme()
    payload["launch"]["metadata"]["keypair"] = [1] * 64
    report = review_design(payload)
    assert not report["passed"]
    assert "HARDCODED_SECRET" in {item["code"] for item in report["findings"]}


def test_manipulation_language_fails():
    payload = clean_meme()
    payload["lore"] += " Coordinate buys at the open, then dump on buyers. This is a pump and dump."
    report = review_design(payload)
    assert not report["passed"]
    codes = {item["code"] for item in report["findings"]}
    assert "MANIPULATION_LANGUAGE" in codes


def test_position_above_cap_fails(monkeypatch):
    monkeypatch.setenv("FACTORY_MAX_POSITION_FRACTION", "0.05")
    payload = clean_market()
    payload["risk_limits"]["max_position_fraction"] = 0.2
    report = review_design(payload)
    assert not report["passed"]
    assert "RISK_LIMIT_EXCEEDS_CAP" in {item["code"] for item in report["findings"]}


def test_revoked_authorities_are_not_retained():
    payload = clean_meme()
    payload["token"]["mint_authority"] = "revoked"
    payload["token"]["freeze_authority"] = None
    assert review_design(payload)["passed"]
