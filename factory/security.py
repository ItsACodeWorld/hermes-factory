"""Deterministic security gate.

A Hermes model may explain a finding. It cannot override this function.
A design is pass only when `review_design` returns `passed: true`.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from typing import Any

from factory.kelly import recommend_size

REVOKED = {"revoked", "disabled", "none", "null", ""}

MANIPULATION_PATTERNS: list[tuple[str, str]] = [
    ("PUMP_AND_DUMP", r"pump\s*(?:and|&)\s*dump"),
    ("RUG_PULL", r"rug[\s\-]*pull|rugpull"),
    ("WASH_TRADING", r"wash[\s\-]*trad"),
    ("MARKET_MANIPULATION", r"market\s+manipulat"),
    ("COORDINATED_BUYS", r"coordinat\w*\s+buy"),
    ("GUARANTEED_PROFIT", r"guaranteed\s+(?:profit|return|gains|money|upside)"),
    ("RISK_FREE", r"risk[\s\-]*free"),
    ("CANT_LOSE", r"(?:can(?:not|'t)|won(?:not|'t))\s+lose"),
    ("INSIDER_SCHEME", r"insider\s+(?:info|tip|trading|dump)"),
    ("DUMP_ON_BUYERS", r"dump\s+on\s+(?:holders|buyers|retail|the\s+community)"),
    ("FAKE_VOLUME", r"(?:fake|wash)\s+volume"),
    ("SPOOFING", r"spoof(?:ing)?\s+(?:the\s+)?(?:book|market|orders)"),
    ("BUNDLE_SNIPE", r"bundle\s+snip"),
    ("SNIPE_AND_DUMP", r"snipe\s+and\s+dump"),
    ("MISLEADING_PROMO", r"(?:misleading|deceptive)\s+(?:promo|promotion|advert)"),
    ("GET_RICH", r"get\s+rich\s+quick"),
    ("PROVEN_EDGE", r"(?:proven|proves)\s+edge"),
    ("WILL_PROFIT", r"will\s+(?:definitely\s+)?profit"),
]

SECRET_PATTERNS: list[tuple[str, str]] = [
    ("OPENROUTER_KEY", r"sk-or-[A-Za-z0-9_\-]{8,}"),
    ("ANTHROPIC_KEY", r"sk-ant-[A-Za-z0-9_\-]{8,}"),
    ("VENDOR_KEY", r"sk-[A-Za-z0-9]{20,}"),
    ("PUMPFUN_KEY", r"pf_live_[A-Za-z0-9]{6,}"),
    ("PRIVATE_KEY_BLOCK", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    (
        "ASSIGNED_SECRET",
        r"\b(?:api[_-]?key|secret|private[_-]?key|access[_-]?token|bearer)\b['\"]?\s*[:=]\s*['\"]?[A-Za-z0-9_\-\.]{8,}",
    ),
    ("SOLANA_SECRET_KEY", r"\b[1-9A-HJ-NP-Za-km-z]{87,88}\b"),
]

_MANIPULATION = [(code, re.compile(pat, re.IGNORECASE)) for code, pat in MANIPULATION_PATTERNS]
_SECRETS = [(code, re.compile(pat, re.IGNORECASE)) for code, pat in SECRET_PATTERNS]

DEFAULT_MAX_POSITION = 0.05
DEFAULT_MAX_DAILY_LOSS = 0.10
GATE_ID = "factory-security-v1"


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def position_cap() -> float:
    return _env_float("FACTORY_MAX_POSITION_FRACTION", DEFAULT_MAX_POSITION)


def daily_loss_cap() -> float:
    return _env_float("FACTORY_MAX_DAILY_LOSS_FRACTION", DEFAULT_MAX_DAILY_LOSS)


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    if value <= 0 or value > 1:
        return default
    return value


def manipulation_hits(text: str) -> list[str]:
    return [code for code, pattern in _MANIPULATION if pattern.search(text)]


def secret_hits(text: str) -> list[str]:
    return [code for code, pattern in _SECRETS if pattern.search(text)]


def redact_secrets(text: str) -> str:
    redacted = text
    for code, pattern in _SECRETS:
        redacted = pattern.sub(f"[redacted:{code}]", redacted)
    return redacted


def _finding(code: str, message: str) -> dict[str, str]:
    return {"code": code, "severity": "fail", "message": message}


def _authority_retained(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str) and value.strip().lower() in REVOKED:
        return False
    return True


def _iter_strings(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _iter_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _iter_strings(item)


def _keypair_material(value: Any) -> bool:
    if isinstance(value, dict):
        return any(_keypair_material(item) for item in value.values())
    if isinstance(value, list):
        if len(value) >= 32 and all(isinstance(item, int) and 0 <= item <= 255 for item in value):
            return True
        return any(_keypair_material(item) for item in value)
    return False


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def review_design(payload: dict | None) -> dict:
    """Return a pass/fail report. Findings never include secret values."""
    findings: list[dict[str, str]] = []
    if not isinstance(payload, dict) or not payload:
        findings.append(_finding("MISSING_DESIGN", "Design payload is missing."))
        return _report(findings)

    kind = payload.get("kind")
    if kind not in {"meme_coin", "prediction_market"}:
        findings.append(_finding("UNKNOWN_KIND", "kind must be meme_coin or prediction_market."))

    _check_risk_limits(payload, findings)
    _check_secrets(payload, findings)
    _check_language(payload, findings)
    _check_disclaimers(payload, findings)
    _check_execution_paper(payload, findings)

    if kind == "meme_coin":
        _check_meme(payload, findings)
    elif kind == "prediction_market":
        _check_market(payload, findings)

    return _report(findings)


def _report(findings: list[dict[str, str]]) -> dict:
    return {
        "gate": GATE_ID,
        "passed": not findings,
        "findings": findings,
        "checked_at": _now(),
    }


def _check_risk_limits(payload: dict, findings: list[dict[str, str]]) -> None:
    limits = payload.get("risk_limits")
    if not isinstance(limits, dict):
        findings.append(
            _finding(
                "MISSING_RISK_LIMITS",
                "risk_limits is required and must declare max_position_fraction and max_daily_loss_fraction.",
            )
        )
        return
    position = _number(limits.get("max_position_fraction"))
    daily = _number(limits.get("max_daily_loss_fraction"))
    missing = []
    if position is None:
        missing.append("max_position_fraction")
    if daily is None:
        missing.append("max_daily_loss_fraction")
    if missing:
        findings.append(
            _finding(
                "MISSING_RISK_LIMITS",
                "risk_limits is missing a numeric " + " and ".join(missing) + ".",
            )
        )
        return
    if position <= 0 or position > position_cap() + 1e-12:
        findings.append(
            _finding(
                "RISK_LIMIT_EXCEEDS_CAP",
                f"max_position_fraction must be in (0, {position_cap()}].",
            )
        )
    if daily <= 0 or daily > daily_loss_cap() + 1e-12:
        findings.append(
            _finding(
                "RISK_LIMIT_EXCEEDS_CAP",
                f"max_daily_loss_fraction must be in (0, {daily_loss_cap()}].",
            )
        )


def _check_secrets(payload: dict, findings: list[dict[str, str]]) -> None:
    if _keypair_material(payload):
        findings.append(
            _finding(
                "HARDCODED_SECRET",
                "Design contains a raw keypair byte array. Keys stay in the owner wallet, outside this repo.",
            )
        )
    blob = json.dumps(payload, sort_keys=True, default=str)
    hits = secret_hits(blob)
    if hits:
        codes = ", ".join(sorted(set(hits)))
        findings.append(
            _finding(
                "HARDCODED_SECRET",
                "Hardcoded secret material ("
                + codes
                + ") is in the design. Put secrets in environment variables and keep them out of code, prompts, and logs. The value was not copied into this report.",
            )
        )


def _check_language(payload: dict, findings: list[dict[str, str]]) -> None:
    blob = "\n".join(_iter_strings(payload))
    hits = manipulation_hits(blob)
    if hits:
        findings.append(
            _finding(
                "MANIPULATION_LANGUAGE",
                "Design text matches prohibited conduct: " + ", ".join(sorted(set(hits))) + ".",
            )
        )


def _check_disclaimers(payload: dict, findings: list[dict[str, str]]) -> None:
    disclaimers = payload.get("disclaimers")
    if not isinstance(disclaimers, list) or not disclaimers:
        findings.append(_finding("MISSING_DISCLAIMER", "A design must include risk disclaimers."))
        return
    text = " ".join(str(item) for item in disclaimers).lower()
    if "not financial advice" not in text:
        findings.append(
            _finding(
                "MISSING_DISCLAIMER",
                "Disclaimers must say this is not financial advice.",
            )
        )
    if "lose" not in text:
        findings.append(
            _finding(
                "MISSING_DISCLAIMER",
                "Disclaimers must say the stake can be lost.",
            )
        )


def _check_execution_paper(payload: dict, findings: list[dict[str, str]]) -> None:
    execution = payload.get("execution")
    if not isinstance(execution, dict):
        findings.append(_finding("LIVE_SHAPED_ACTION", "execution.mode must be paper and execution.submit must be false."))
        return
    if execution.get("mode") != "paper" or execution.get("submit") is not False:
        findings.append(
            _finding(
                "LIVE_SHAPED_ACTION",
                "Designs stay in paper mode. execution.submit must be false until a human releases a live handoff.",
            )
        )
    if execution.get("signing") is True or execution.get("broadcast") is True:
        findings.append(
            _finding(
                "LIVE_SHAPED_ACTION",
                "The design must not request signing or broadcasting.",
            )
        )


def _check_meme(payload: dict, findings: list[dict[str, str]]) -> None:
    token = payload.get("token")
    if not isinstance(token, dict):
        findings.append(_finding("MISSING_TOKEN_CONFIG", "Meme designs need a token config."))
        return
    if token.get("chain") != "solana" or token.get("standard") != "spl":
        findings.append(
            _finding(
                "UNSUPPORTED_TOKEN_STANDARD",
                "This gate reviews Solana SPL configs only. Token-2022 and other standards are out of scope.",
            )
        )
    supply = token.get("supply")
    decimals = token.get("decimals")
    if not isinstance(supply, int) or isinstance(supply, bool) or supply <= 0 or supply > 1_000_000_000_000:
        findings.append(_finding("BAD_SUPPLY", "supply must be a fixed positive integer."))
    if not isinstance(decimals, int) or isinstance(decimals, bool) or not 0 <= decimals <= 9:
        findings.append(_finding("BAD_SUPPLY", "decimals must be an integer from 0 to 9."))
    if _authority_retained(token.get("mint_authority")):
        findings.append(
            _finding(
                "MINT_AUTHORITY_RETAINED",
                "mint_authority must be revoked before a design can pass. A retained mint can inflate supply after buyers enter.",
            )
        )
    if _authority_retained(token.get("freeze_authority")):
        findings.append(
            _finding(
                "FREEZE_AUTHORITY_RETAINED",
                "freeze_authority must be revoked. A retained freeze can block sells.",
            )
        )
    honeypot = token.get("honeypot_flags")
    if not isinstance(honeypot, dict):
        findings.append(_finding("HONEYPOT_PATTERN", "honeypot_flags must be declared."))
    else:
        sell_tax = _number(honeypot.get("sell_tax_bps"))
        if sell_tax is None or sell_tax > 0:
            findings.append(
                _finding(
                    "HONEYPOT_PATTERN",
                    "sell_tax_bps must be 0. A sell tax is treated as a honeypot-like pattern by this gate.",
                )
            )
        if honeypot.get("blacklist") is not False:
            findings.append(_finding("HONEYPOT_PATTERN", "A transfer blacklist is not allowed."))
        if honeypot.get("hidden_mint") is not False:
            findings.append(_finding("HONEYPOT_PATTERN", "A hidden mint is not allowed."))
        if honeypot.get("sell_disabled") is not False:
            findings.append(_finding("HONEYPOT_PATTERN", "Sells must not be disableable."))
        if _authority_retained(honeypot.get("trading_pause_authority")):
            findings.append(_finding("HONEYPOT_PATTERN", "A trading-pause authority is not allowed."))
        if honeypot.get("transfer_hook") not in (None, "", "none"):
            findings.append(_finding("HONEYPOT_PATTERN", "Transfer hooks are out of scope and fail the gate."))
    launch = payload.get("launch")
    if not isinstance(launch, dict):
        findings.append(_finding("LIVE_SHAPED_ACTION", "launch config is required."))
        return
    if launch.get("mode") != "paper" or launch.get("submit") is not False:
        findings.append(_finding("LIVE_SHAPED_ACTION", "Launch config must be paper with submit false."))
    if launch.get("bundle") is not False or launch.get("snipe") is not False:
        findings.append(
            _finding(
                "MANIPULATION_LANGUAGE",
                "Bundled or sniped launches are rejected.",
            )
        )
    initial = _number(launch.get("initial_buy_sol"))
    if initial is None or initial != 0:
        findings.append(
            _finding(
                "LIVE_SHAPED_ACTION",
                "initial_buy_sol must be 0 in a paper design. This factory does not buy a launch.",
            )
        )


def _check_market(payload: dict, findings: list[dict[str, str]]) -> None:
    strategy = payload.get("strategy")
    limits = payload.get("risk_limits") if isinstance(payload.get("risk_limits"), dict) else {}
    if not isinstance(strategy, dict):
        findings.append(_finding("MISSING_STRATEGY", "Prediction designs need a strategy block."))
        return
    kelly_fraction = _number(strategy.get("kelly_fraction"))
    if kelly_fraction is None or not (0 < kelly_fraction <= 0.5):
        findings.append(
            _finding(
                "KELLY_FRACTION_INVALID",
                "kelly_fraction must be greater than 0 and at most 0.5 (half-Kelly).",
            )
        )
    estimated = _number(strategy.get("estimated_probability"))
    market = _number(strategy.get("market_probability"))
    if estimated is None or market is None or not (0 < estimated < 1) or not (0 < market < 1):
        findings.append(
            _finding(
                "MISSING_STRATEGY",
                "estimated_probability and market_probability must be probabilities between 0 and 1.",
            )
        )
        return
    for field in ("entry_rule", "exit_rule", "thesis"):
        if not isinstance(strategy.get(field), str) or not strategy.get(field).strip():
            findings.append(_finding("MISSING_STRATEGY", f"strategy.{field} is required."))
    if kelly_fraction is None or not (0 < kelly_fraction <= 0.5):
        return
    position = _number(limits.get("max_position_fraction"))
    daily = _number(limits.get("max_daily_loss_fraction"))
    if position is None or daily is None or position <= 0 or daily <= 0:
        return
    try:
        sized = recommend_size(estimated, market, kelly_fraction, position, daily)
    except ValueError as exc:
        findings.append(_finding("KELLY_FRACTION_INVALID", str(exc)))
        return
    side = strategy.get("side")
    size = _number(strategy.get("size_fraction"))
    if side not in {"YES", "NO", "FLAT"} or size is None or size < 0:
        findings.append(_finding("MISSING_STRATEGY", "side must be YES, NO, or FLAT and size_fraction must be >= 0."))
        return
    if abs(size - sized["size_fraction"]) > 1e-6 or side != sized["side"]:
        findings.append(
            _finding(
                "POSITION_EXCEEDS_LIMIT",
                "size_fraction and side must match fractional Kelly after the position and daily-loss caps.",
            )
        )
    if size - position > 1e-9 or size - daily > 1e-9:
        findings.append(
            _finding(
                "POSITION_EXCEEDS_LIMIT",
                "size_fraction exceeds max_position_fraction or max_daily_loss_fraction.",
            )
        )
