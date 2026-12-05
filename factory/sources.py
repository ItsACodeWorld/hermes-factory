"""Public market data. Failures are recorded; they are not invented fills."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

USER_AGENT = "hermes-meme-factory/0.1 (paper research)"
DEX_BOOSTS = "https://api.dexscreener.com/token-boosts/top/v1"
DEX_TOKEN = "https://api.dexscreener.com/tokens/v1/solana/{address}"
POLY_MARKETS = "https://gamma-api.polymarket.com/markets?closed=false&limit=30&order=volume24hr&ascending=false"
POLY_HISTORY = "https://clob.polymarket.com/prices-history?interval=1w&market={token_id}&fidelity=60"
KALSHI_MARKETS = "https://api.elections.kalshi.com/trade-api/v2/markets?limit=20&status=open&series_ticker={series}"
KALSHI_SERIES = ("KXHIGHNY", "KXFED", "KXBTC", "KXETH", "KXINX")
X_SEARCH = "https://api.x.com/2/tweets/search/recent?max_results=10&tweet.fields=public_metrics,created_at&query={query}"


class SourceError(Exception):
    pass


def fetch_json(url: str, headers: dict | None = None, timeout: float = 12) -> Any:
    request_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        request_headers.update(headers)
    request = urllib.request.Request(url, headers=request_headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(2_000_000)
    except urllib.error.HTTPError as exc:
        raise SourceError(f"HTTP {exc.code} for {urllib.parse.urlparse(url).netloc}") from exc
    except urllib.error.URLError as exc:
        raise SourceError(f"network error for {urllib.parse.urlparse(url).netloc}: {exc.reason}") from exc
    try:
        return json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise SourceError(f"invalid JSON from {urllib.parse.urlparse(url).netloc}") from exc


def _f(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def normalize_dex_boost(row: dict) -> dict:
    links = row.get("links") or []
    socials = []
    for link in links:
        if not isinstance(link, dict):
            continue
        url = link.get("url")
        if isinstance(url, str) and url:
            socials.append({"type": link.get("type") or "link", "url": url})
    address = row.get("tokenAddress") or ""
    return {
        "chain": row.get("chainId"),
        "address": address,
        "symbol": None,
        "name": None,
        "description": row.get("description") or "",
        "url": row.get("url"),
        "pumpfun_style": isinstance(address, str) and address.endswith("pump"),
        "boost_total": row.get("totalAmount"),
        "price_usd": None,
        "volume_h24": None,
        "market_cap": None,
        "socials": socials,
    }


def enrich_dex_token(signal: dict, pairs: Any) -> dict:
    if not isinstance(pairs, list) or not pairs:
        return signal
    pair = pairs[0] if isinstance(pairs[0], dict) else None
    if not pair:
        return signal
    base = pair.get("baseToken") if isinstance(pair.get("baseToken"), dict) else {}
    volume = pair.get("volume") if isinstance(pair.get("volume"), dict) else {}
    signal = dict(signal)
    signal["symbol"] = base.get("symbol") or signal.get("symbol")
    signal["name"] = base.get("name") or signal.get("name")
    signal["price_usd"] = _f(pair.get("priceUsd"))
    signal["volume_h24"] = _f(volume.get("h24"))
    signal["market_cap"] = _f(pair.get("marketCap"))
    return signal


def normalize_polymarket(row: dict) -> dict | None:
    if not isinstance(row, dict):
        return None
    prices = row.get("outcomePrices")
    if isinstance(prices, str):
        try:
            prices = json.loads(prices)
        except json.JSONDecodeError:
            prices = None
    yes = _f(prices[0]) if isinstance(prices, list) and prices else None
    bid = _f(row.get("bestBid"))
    ask = _f(row.get("bestAsk"))
    if bid is not None and ask is not None and 0 < bid <= ask < 1:
        mid = (bid + ask) / 2
        spread = ask - bid
    else:
        mid = yes if yes is not None else _f(row.get("lastTradePrice"))
        spread = None
    if mid is None or not 0 < mid < 1:
        return None
    token_ids = row.get("clobTokenIds")
    if isinstance(token_ids, str):
        try:
            token_ids = json.loads(token_ids)
        except json.JSONDecodeError:
            token_ids = None
    token_id = token_ids[0] if isinstance(token_ids, list) and token_ids else None
    events = row.get("events") if isinstance(row.get("events"), list) else []
    event_slug = None
    if events and isinstance(events[0], dict):
        event_slug = events[0].get("slug")
    slug = event_slug or row.get("slug")
    url = f"https://polymarket.com/event/{slug}" if slug else "https://polymarket.com"
    volume = _f(row.get("volume24hr"))
    if volume is None:
        volume = _f(row.get("volume"))
    return {
        "venue": "polymarket",
        "id": str(row.get("id") or slug or ""),
        "title": row.get("question") or row.get("title") or "",
        "url": url,
        "yes_price": mid,
        "spread": spread,
        "volume_usd": volume,
        "end_date": row.get("endDate") or row.get("endDateIso"),
        "token_id": token_id,
        "history": [],
    }


def normalize_kalshi(row: dict) -> dict | None:
    if not isinstance(row, dict):
        return None
    ticker = str(row.get("ticker") or "")
    if "MVE" in ticker:
        return None
    bid = _f(row.get("yes_bid_dollars"))
    ask = _f(row.get("yes_ask_dollars"))
    last = _f(row.get("last_price_dollars"))
    if bid is not None and ask is not None and 0 < bid <= ask < 1:
        mid = (bid + ask) / 2
        spread = ask - bid
    elif last is not None and 0 < last < 1:
        mid = last
        spread = None
    else:
        return None
    title = row.get("title") or ""
    subtitle = row.get("yes_sub_title") or row.get("subtitle")
    if subtitle:
        title = f"{title} — {subtitle}"
    return {
        "venue": "kalshi",
        "id": ticker,
        "title": title.strip(" —"),
        "url": f"https://api.elections.kalshi.com/trade-api/v2/markets/{urllib.parse.quote(ticker)}",
        "yes_price": mid,
        "spread": spread,
        "volume_usd": _f(row.get("volume_24h_fp")),
        "end_date": row.get("close_time") or row.get("expected_expiration_time"),
        "token_id": None,
        "history": [],
    }


def load_live_bundle(limit: int = 8) -> dict:
    """Fetch public sources. Each source records ok/error and never raises out."""
    notes = [
        "Public data can be delayed, incomplete, or a paid boost rather than organic attention.",
        "pump.fun's official API is authenticated social data, not a keyless coin list. "
        "Launch-shaped signals are DexScreener profiles whose addresses end in 'pump'.",
        "Account links are not X trend measurements. Set X_BEARER_TOKEN to add recent-search counts.",
    ]
    sources = []
    signals: list[dict] = []
    try:
        payload = fetch_json(DEX_BOOSTS)
        rows = payload if isinstance(payload, list) else []
        solana = [row for row in rows if isinstance(row, dict) and row.get("chainId") == "solana"]
        for row in solana[:limit]:
            signal = normalize_dex_boost(row)
            try:
                detail = fetch_json(DEX_TOKEN.format(address=urllib.parse.quote(signal["address"])))
                signal = enrich_dex_token(signal, detail)
            except SourceError as exc:
                signal["enrich_error"] = str(exc)
            signals.append(signal)
        sources.append({"name": "dexscreener", "ok": True, "count": len(signals), "url": DEX_BOOSTS})
    except SourceError as exc:
        sources.append({"name": "dexscreener", "ok": False, "error": str(exc), "url": DEX_BOOSTS})

    markets: list[dict] = []
    try:
        payload = fetch_json(POLY_MARKETS)
        rows = payload if isinstance(payload, list) else []
        for row in rows:
            market = normalize_polymarket(row)
            if market and market["title"]:
                markets.append(market)
        sources.append({"name": "polymarket", "ok": True, "count": len(markets), "url": POLY_MARKETS})
    except SourceError as exc:
        sources.append({"name": "polymarket", "ok": False, "error": str(exc), "url": POLY_MARKETS})

    kalshi_count = 0
    kalshi_errors = []
    for series in KALSHI_SERIES:
        url = KALSHI_MARKETS.format(series=series)
        try:
            payload = fetch_json(url)
        except SourceError as exc:
            kalshi_errors.append(f"{series}: {exc}")
            continue
        rows = payload.get("markets") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            continue
        for row in rows:
            market = normalize_kalshi(row)
            if market:
                markets.append(market)
                kalshi_count += 1
    if kalshi_count:
        sources.append({"name": "kalshi", "ok": True, "count": kalshi_count, "errors": kalshi_errors})
    else:
        sources.append({"name": "kalshi", "ok": False, "error": "; ".join(kalshi_errors) or "no priced markets", "count": 0})

    social = _x_search(signals)
    sources.append(social["source"])
    return {
        "meme_signals": signals,
        "markets": markets,
        "social": social["posts"],
        "sources": sources,
        "notes": notes,
        "offline": False,
    }


def attach_polymarket_history(market: dict) -> dict:
    token_id = market.get("token_id")
    if not token_id or market.get("venue") != "polymarket":
        return market
    try:
        payload = fetch_json(POLY_HISTORY.format(token_id=urllib.parse.quote(str(token_id))))
    except SourceError as exc:
        market = dict(market)
        market["history_error"] = str(exc)
        return market
    history = payload.get("history") if isinstance(payload, dict) else None
    market = dict(market)
    market["history"] = history if isinstance(history, list) else []
    return market


def _x_search(signals: list[dict]) -> dict:
    token = os.environ.get("X_BEARER_TOKEN", "").strip()
    pointers = []
    for signal in signals:
        for social in signal.get("socials") or []:
            url = social.get("url") or ""
            if "x.com" in url or "twitter.com" in url:
                pointers.append({"token": signal.get("symbol") or signal.get("address"), "url": url})
    if not token:
        return {
            "posts": [],
            "source": {
                "name": "x",
                "ok": False,
                "error": "X_BEARER_TOKEN is not set. Profile links were recorded without engagement counts.",
                "pointers": pointers[:12],
            },
        }
    query = " OR ".join(
        f"#{symbol}" for symbol in [s.get("symbol") for s in signals if s.get("symbol")][:3]
    ) or "solana"
    url = X_SEARCH.format(query=urllib.parse.quote(query))
    try:
        payload = fetch_json(url, headers={"Authorization": f"Bearer {token}"})
    except SourceError as exc:
        return {
            "posts": [],
            "source": {"name": "x", "ok": False, "error": str(exc), "pointers": pointers[:12]},
        }
    posts = []
    for row in (payload.get("data") or []) if isinstance(payload, dict) else []:
        if not isinstance(row, dict):
            continue
        metrics = row.get("public_metrics") if isinstance(row.get("public_metrics"), dict) else {}
        posts.append(
            {
                "id": row.get("id"),
                "text": (row.get("text") or "")[:240],
                "created_at": row.get("created_at"),
                "like_count": metrics.get("like_count"),
                "repost_count": metrics.get("retweet_count"),
            }
        )
    return {
        "posts": posts,
        "source": {"name": "x", "ok": True, "count": len(posts), "pointers": pointers[:12]},
    }
