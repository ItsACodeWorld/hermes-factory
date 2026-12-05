"""Pipeline transitions and the paper CLI."""

import json
from pathlib import Path

import pytest

from factory.cli import main
from factory.hermes_sync import validate
from factory.kelly import recommend_size
from factory.pipeline import Factory, sensitive_env_names
from factory.sources import normalize_kalshi, normalize_polymarket
from factory.store import IllegalTransition, Store


def _factory(tmp_path: Path) -> tuple[Factory, Store]:
    store = Store(tmp_path / "factory.db")
    return Factory(store), store


def test_quarter_kelly_is_capped_by_position_limit():
    sized = recommend_size(0.60, 0.50, 0.25, 0.02, 0.03)
    assert sized["side"] == "YES"
    assert sized["full_kelly"] == pytest.approx(0.20)
    assert sized["size_fraction"] == pytest.approx(0.02)


def test_no_side_when_estimate_is_below_the_market():
    sized = recommend_size(0.40, 0.55, 0.25, 0.5, 0.5)
    assert sized["side"] == "NO"
    assert sized["size_fraction"] == pytest.approx(0.25 * (0.15 / 0.55))


def test_research_cannot_skip_to_approved(tmp_path):
    factory, store = _factory(tmp_path)
    opened = factory.research(offline=True)
    meme = next(row for row in opened["designs"] if row["kind"] == "meme_coin")
    with pytest.raises(IllegalTransition):
        store.transition(meme["id"], "approved", security_report={"passed": True})
    with pytest.raises(IllegalTransition):
        store.transition(meme["id"], "security_review")
    store.close()


def test_full_paper_chain_reaches_approved_and_not_live(tmp_path):
    factory, store = _factory(tmp_path)
    result = factory.run_paper(offline=True)
    assert result["failed"] == []
    kinds = sorted(row["kind"] for row in result["designs"])
    assert kinds == ["meme_coin", "prediction_market"]
    for row in result["designs"]:
        assert row["status"] == "approved"
        assert row["security_report"]["passed"] is True
        events = [event["to_status"] for event in store.events(row["id"])]
        assert events == ["research", "design", "security_review", "approved"]
    store.close()


def test_failed_review_returns_to_rnd(tmp_path):
    factory, store = _factory(tmp_path)
    from factory.design import build_meme_design
    from factory.research import collect

    design = build_meme_design(collect(offline=True))
    design["token"]["mint_authority"] = "retained-by-deployer"
    design["risk_limits"] = {"max_daily_loss_fraction": 0.03}
    design["lore"] += " Classic pump and dump."
    design["notes"] = "private_key=abcdefghijklmnopqrstuvwxyz123456"
    reviewed = factory.ingest_and_review(design)
    codes = {item["code"] for item in reviewed["security_report"]["findings"]}
    assert reviewed["status"] == "design"
    assert reviewed["revision"] == 1
    assert "MINT_AUTHORITY_RETAINED" in codes
    assert "MISSING_RISK_LIMITS" in codes
    assert "HARDCODED_SECRET" in codes
    assert "MANIPULATION_LANGUAGE" in codes
    events = [event["to_status"] for event in store.events(reviewed["id"])]
    assert events == ["research", "design", "security_review", "design"]
    store.close()


def test_live_requires_human_approval_and_explicit_flags(tmp_path, monkeypatch):
    factory, store = _factory(tmp_path)
    result = factory.run_paper(offline=True)
    design_id = result["designs"][0]["id"]
    monkeypatch.delenv("FACTORY_LIVE", raising=False)
    with pytest.raises(Exception):
        factory.release_live(design_id, live_flag=True)
    monkeypatch.setenv("FACTORY_LIVE", "1")
    with pytest.raises(IllegalTransition):
        factory.release_live(design_id, live_flag=True)
    with pytest.raises(Exception):
        factory.approve(design_id, "approve please", "owner", "statement")
    approved = factory.approve(design_id, f"APPROVE {design_id}", "owner", "statement")
    assert approved["status"] == "human_approved"
    with pytest.raises(IllegalTransition):
        store.transition(
            design_id,
            "live",
            live_handoff={"mode": "manual_unsigned", "signing": True, "broadcast": False},
        )
    with pytest.raises(Exception):
        factory.release_live(design_id, live_flag=False)
    released = factory.release_live(design_id, live_flag=True)
    assert released["status"] == "live"
    assert released["live_handoff"]["signing"] is False
    assert released["live_handoff"]["broadcast"] is False
    assert released["live_handoff"]["mode"] == "manual_unsigned"
    store.close()


def test_revise_clears_human_approval(tmp_path, monkeypatch):
    factory, store = _factory(tmp_path)
    result = factory.run_paper(offline=True)
    design_id = result["designs"][0]["id"]
    factory.approve(design_id, f"APPROVE {design_id}", "ada", "statement")
    revised = factory.revise(design_id)
    assert revised["status"] == "design"
    assert revised["human_approval"] is None
    assert revised["security_report"] is None
    monkeypatch.setenv("FACTORY_LIVE", "1")
    with pytest.raises(IllegalTransition):
        factory.release_live(design_id, live_flag=True)
    store.close()


def test_cli_offline_pipeline_and_status_redaction(tmp_path, capsys):
    db = tmp_path / "factory.db"
    assert main(["--db", str(db), "pipeline", "--offline"]) == 0
    status = main(["--db", str(db), "status"])
    assert status == 0
    out = capsys.readouterr().out
    assert "meme_coin" in out
    assert "prediction_market" in out
    assert "approved" in out
    secret = "sk-or-UNIQUEFACTORYTESTKEY123456"
    # A later imported design with a secret must not echo it.
    bad = tmp_path / "bad.json"
    from factory.design import build_meme_design
    from factory.research import collect

    payload = build_meme_design(collect(offline=True))
    payload["notes"] = f"api_key = '{secret}'"
    bad.write_text(json.dumps(payload), encoding="utf-8")
    assert main(["--db", str(db), "review", "--file", str(bad)]) == 1
    capsys.readouterr()
    listed = main(["--db", str(db), "status", "--json"])
    assert listed == 0
    dumped = capsys.readouterr().out
    assert secret not in dumped
    assert "redacted" in dumped


def test_cli_live_refuses_without_flags(tmp_path, capsys, monkeypatch):
    db = tmp_path / "factory.db"
    monkeypatch.delenv("FACTORY_LIVE", raising=False)
    assert main(["--db", str(db), "pipeline", "--offline"]) == 0
    capsys.readouterr()
    code = main(["--db", str(db), "live", "--id", "pm-does-not-matter", "--live"])
    assert code == 1
    err = capsys.readouterr().err
    assert "FACTORY_LIVE=1" in err


def test_sensitive_env_is_named_not_valued(monkeypatch):
    monkeypatch.setenv("SOLANA_PRIVATE_KEY", "not-a-real-key")
    assert sensitive_env_names() == ["SOLANA_PRIVATE_KEY"]


def test_kalshi_and_polymarket_normalizers():
    assert normalize_kalshi(
        {
            "ticker": "KXMVE-EXAMPLE",
            "yes_bid_dollars": "0.40",
            "yes_ask_dollars": "0.42",
            "title": "combo",
        }
    ) is None
    assert normalize_kalshi(
        {
            "ticker": "KXHIGHNY-1",
            "yes_bid_dollars": "0",
            "yes_ask_dollars": "0",
            "last_price_dollars": "0",
            "title": "empty",
        }
    ) is None
    priced = normalize_kalshi(
        {
            "ticker": "KXHIGHNY-1",
            "yes_bid_dollars": "0.63",
            "yes_ask_dollars": "0.64",
            "title": "Highest temperature",
            "yes_sub_title": "65 to 66",
            "close_time": "2026-12-05T23:59:00Z",
        }
    )
    assert priced["yes_price"] == pytest.approx(0.635)
    assert priced["venue"] == "kalshi"
    market = normalize_polymarket(
        {
            "id": "1",
            "question": "Will it rain?",
            "slug": "rain",
            "outcomePrices": "[\"0.40\", \"0.60\"]",
            "bestBid": 0.39,
            "bestAsk": 0.41,
            "volume24hr": "10",
            "clobTokenIds": "[\"abc\"]",
        }
    )
    assert market["yes_price"] == pytest.approx(0.40)
    assert market["token_id"] == "abc"


def test_hermes_templates_validate():
    root = Path(__file__).resolve().parents[1]
    assert validate(root) == []


def test_approval_file(tmp_path, capsys):
    db = tmp_path / "factory.db"
    assert main(["--db", str(db), "pipeline", "--offline"]) == 0
    text = capsys.readouterr().out
    design_id = next(
        line.split()[0]
        for line in text.splitlines()
        if line.startswith("  mc-") or line.startswith("  pm-")
    )
    approval = tmp_path / "approval.txt"
    approval.write_text(f"APPROVE {design_id}\napprover: owner\n", encoding="utf-8")
    assert main(["--db", str(db), "approve", "--id", design_id, "--file", str(approval)]) == 0
    assert "human_approved" in capsys.readouterr().out
