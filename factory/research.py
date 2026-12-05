"""Research department: public signals in, a brief out. No orders."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from importlib import resources

from factory.kelly import recommend_size
from factory.security import manipulation_hits
from factory.sources import attach_polymarket_history, load_live_bundle

STOPWORDS = {
    "a", "an", "the", "of", "and", "or", "to", "for", "in", "on", "with", "from",
    "by", "at", "as", "is", "are", "was", "were", "be", "this", "that", "it",
    "its", "into", "over", "under", "new", "coin", "token", "meme", "sol",
    "solana", "official", "fun", "pump", "dump", "guaranteed", "profit", "rug",
    "rugpull", "moon", "ape", "dev", "buyers", "holders", "wash", "insider",
    "snipe", "bundle", "inu", "you", "if", "before", "after", "will", "your",
    "just", "not", "no", "yes", "https", "http", "com", "www",
}

KELLY_FRACTION = 0.25
MAX_POSITION = 0.02
MAX_DAILY_LOSS = 0.03


def shrink_toward_half(price: float) -> float:
    """Paper hypothesis: move the market price 15% of the way toward 0.5.

    This is a sizing input, not a claim that the market is wrong.
    """
    return min(max(price * 0.85 + 0.5 * 0.15, 0.02), 0.98)


def load_offline_bundle() -> dict:
    raw = resources.files("factory").joinpath("fixtures/offline_bundle.json").read_text(encoding="utf-8")
    bundle = json.loads(raw)
    bundle["offline"] = True
    return bundle


def collect(offline: bool = False, limit: int = 8) -> dict:
    bundle = load_offline_bundle() if offline else load_live_bundle(limit=limit)
    bundle["themes"] = extract_themes(bundle.get("meme_signals") or [])
    bundle["hygiene"] = source_hygiene(bundle.get("meme_signals") or [])
    bundle["candidates"] = rank_markets(bundle.get("markets") or [])
    bundle["collected_at"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    return bundle


def extract_themes(signals: list[dict], top: int = 5) -> list[dict]:
    counts: dict[str, int] = {}
    examples: dict[str, str] = {}
    for signal in signals:
        name = signal.get("name") or ""
        description = signal.get("description") or ""
        # Names are counted twice so a listed title outweighs a long blurb.
        text = f"{name} {name} {description}"
        for token in re.findall(r"[a-z]{4,}", text.lower()):
            if token in STOPWORDS or token.isdigit():
                continue
            counts[token] = counts.get(token, 0) + 1
            examples.setdefault(token, signal.get("symbol") or signal.get("address") or "")
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:top]
    return [{"theme": theme, "count": count, "example_symbol": examples.get(theme)} for theme, count in ranked]


def source_hygiene(signals: list[dict]) -> list[dict]:
    notes = []
    for signal in signals:
        text = f"{signal.get('name') or ''} {signal.get('description') or ''}"
        hits = manipulation_hits(text)
        if hits:
            notes.append(
                {
                    "symbol": signal.get("symbol"),
                    "url": signal.get("url"),
                    "codes": hits,
                    "action": "Source blurb matched prohibited language and was not copied into the design.",
                }
            )
    return notes


def rank_markets(markets: list[dict]) -> list[dict]:
    ranked = []
    now = datetime.now(timezone.utc)
    for market in markets:
        price = market.get("yes_price")
        if not isinstance(price, (int, float)) or not 0.15 <= float(price) <= 0.85:
            continue
        if manipulation_hits(str(market.get("title") or "")):
            continue
        spread = market.get("spread")
        if isinstance(spread, (int, float)) and spread > 0.05:
            continue
        end = _parse_time(market.get("end_date"))
        if end is not None and end < now:
            continue
        estimated = shrink_toward_half(float(price))
        sized = recommend_size(estimated, float(price), KELLY_FRACTION, MAX_POSITION, MAX_DAILY_LOSS)
        volume = market.get("volume_usd") or 0
        ranked.append(
            {
                "id": market.get("id"),
                "venue": market.get("venue"),
                "title": market.get("title"),
                "yes_price": float(price),
                "estimated_probability": round(estimated, 6),
                "size_fraction": sized["size_fraction"],
                "side": sized["side"],
                "volume_usd": volume,
                "score": (sized["size_fraction"] >= 0.005) * 1_000_000 + float(volume or 0),
            }
        )
    ranked.sort(key=lambda row: (-row["score"], row["title"] or ""))
    return ranked


def choose_market(bundle: dict) -> dict | None:
    wanted = None
    candidates = bundle.get("candidates") or []
    if candidates:
        wanted = candidates[0]["id"]
    for market in bundle.get("markets") or []:
        if wanted is None or market.get("id") == wanted:
            if market.get("venue") == "polymarket" and not market.get("history") and not bundle.get("offline"):
                return attach_polymarket_history(market)
            return market
    return None


def _parse_time(value) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    text = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)
