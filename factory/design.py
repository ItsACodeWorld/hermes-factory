"""R&D department: research brief to a paper design. No deployment."""

from __future__ import annotations

import hashlib

from factory.kelly import recommend_size
from factory.research import (
    KELLY_FRACTION,
    MAX_DAILY_LOSS,
    MAX_POSITION,
    choose_market,
    shrink_toward_half,
)
from factory.simulate import meme_scenario, monte_carlo, price_path_illustration

DISCLAIMERS = [
    "Entertainment and research only. Not financial advice.",
    "You can lose money, including the entire paper stake.",
    "This package does not authorize a live launch or a live order.",
]

ADJECTIVES = ["Amber", "Cedar", "Quiet", "Harbor", "Pebble", "North", "Lantern", "Kindred", "Little", "Silver"]
NOUNS = ["Moth", "Kettle", "Signal", "Compass", "Fable", "Marigold", "Atlas", "Sparrow", "Notebook", "Ferry"]
BLOCKED_TICKERS = {"BTC", "ETH", "SOL", "USDC", "USDT", "BONK", "WIF", "JUP", "RAY", "PUMP"}


def build_meme_design(bundle: dict) -> dict:
    themes = bundle.get("themes") or [{"theme": "unspecified", "count": 0}]
    theme = themes[0]["theme"]
    known = {
        (signal.get("symbol") or "").upper()
        for signal in bundle.get("meme_signals") or []
        if signal.get("symbol")
    }
    known |= {signal.get("name") or "" for signal in bundle.get("meme_signals") or []}
    name, ticker = _original_name(theme, known)
    observed = [
        {
            "symbol": signal.get("symbol"),
            "url": signal.get("url"),
            "pumpfun_style": bool(signal.get("pumpfun_style")),
            "volume_h24": signal.get("volume_h24"),
        }
        for signal in (bundle.get("meme_signals") or [])[:5]
    ]
    payload = {
        "kind": "meme_coin",
        "title": f"{name} ({ticker})",
        "theme": theme,
        "name": name,
        "ticker": ticker,
        "lore": (
            f"{name} is an original paper-mode character about '{theme}'. "
            "It is not affiliated with any listed token, brand, or person. "
            "The concept exists so a human can review a launch shape. It is not an invitation to buy."
        ),
        "tokenomics": {
            "supply": 1_000_000_000,
            "decimals": 6,
            "team_allocation": 0,
            "premint": 0,
            "notes": "Fixed supply. No team premine in this paper package.",
        },
        "token": {
            "chain": "solana",
            "standard": "spl",
            "ticker": ticker,
            "supply": 1_000_000_000,
            "decimals": 6,
            "mint_authority": "revoked",
            "freeze_authority": "revoked",
            "honeypot_flags": {
                "sell_tax_bps": 0,
                "blacklist": False,
                "hidden_mint": False,
                "sell_disabled": False,
                "trading_pause_authority": None,
                "transfer_hook": None,
            },
        },
        "launch": {
            "venue": "pump.fun-style metadata only",
            "mode": "paper",
            "submit": False,
            "bundle": False,
            "snipe": False,
            "initial_buy_sol": 0,
            "metadata": {
                "name": name,
                "symbol": ticker,
                "description": f"Paper concept. Theme: {theme}. Not a live token.",
            },
        },
        "branding_brief": {
            "palette": ["#1F3A5F", "#E6D5A8", "#F4F1EA"],
            "mascot": f"A small drawn {name.split()[-1].lower()} , no celebrity likeness.",
            "voice": "Plain and short. No price targets. No urgency.",
            "do_not": [
                "Do not use another project's name, ticker, or artwork.",
                "Do not promise a return.",
                "Do not tell holders to enter at one time.",
            ],
        },
        "observed_signals": observed,
        "source_hygiene": bundle.get("hygiene") or [],
        "risk_limits": {
            "max_position_fraction": MAX_POSITION,
            "max_daily_loss_fraction": MAX_DAILY_LOSS,
            "paper_bankroll_usd": _bankroll(),
        },
        "execution": {"mode": "paper", "submit": False, "signing": False, "broadcast": False},
        "disclaimers": list(DISCLAIMERS),
        "paper_simulation": meme_scenario(),
    }
    return payload


def build_market_design(bundle: dict) -> dict | None:
    market = choose_market(bundle)
    if market is None:
        return None
    price = float(market["yes_price"])
    estimated = shrink_toward_half(price)
    sized = recommend_size(estimated, price, KELLY_FRACTION, MAX_POSITION, MAX_DAILY_LOSS)
    bankroll = _bankroll()
    history = market.get("history") or []
    path = price_path_illustration(
        history,
        estimated_from_price=shrink_toward_half,
        bankroll=bankroll,
        kelly_fraction=KELLY_FRACTION,
        max_position_fraction=MAX_POSITION,
        max_daily_loss_fraction=MAX_DAILY_LOSS,
    )
    seed = int(hashlib.sha256(str(market.get("id")).encode()).hexdigest()[:8], 16)
    model_world = monte_carlo(
        true_p_yes=estimated,
        side=sized["side"],
        price=sized["price"],
        stake_fraction=sized["size_fraction"],
        bankroll=bankroll,
        seed=seed,
    )
    market_world = monte_carlo(
        true_p_yes=price,
        side=sized["side"],
        price=sized["price"],
        stake_fraction=sized["size_fraction"],
        bankroll=bankroll,
        seed=seed + 1,
    )
    stake = round(bankroll * sized["size_fraction"], 4)
    title = market.get("title") or market.get("id")
    thesis = (
        f"Paper hypothesis only: shrink the {market.get('venue')} yes price "
        f"{price:.4f} fifteen percent of the way toward one half, which gives {estimated:.4f}. "
        f"Fractional Kelly ({KELLY_FRACTION}) then caps the stake at the risk limits. "
        "If that distance is noise, the stake is lost. This is not a forecast."
    )
    return {
        "kind": "prediction_market",
        "title": f"{sized['side']} {title}",
        "market": {
            "venue": market.get("venue"),
            "id": market.get("id"),
            "title": title,
            "url": market.get("url"),
            "end_date": market.get("end_date"),
            "yes_price": price,
            "spread": market.get("spread"),
            "volume_usd": market.get("volume_usd"),
        },
        "strategy": {
            "thesis": thesis,
            "model": "shrink_15pct_toward_one_half",
            "estimated_probability": estimated,
            "market_probability": price,
            "side": sized["side"],
            "edge": sized["edge"],
            "full_kelly": sized["full_kelly"],
            "kelly_fraction": KELLY_FRACTION,
            "size_fraction": sized["size_fraction"],
            "price": sized["price"],
            "capped_by": sized["capped_by"],
            "paper_stake_usd": stake,
            "entry_rule": (
                "Paper fill only, at or better than the recorded yes price, "
                "and only for the sized fraction. If the book spread is wider than 0.05, stay flat. "
                "Do not place this order on an exchange from this factory."
            ),
            "exit_rule": (
                "Close the paper position if the modeled side flips, if the daily-loss limit is hit, "
                "or 24 hours before the market's end date. Do not add to a losing paper position."
            ),
        },
        "risk_limits": {
            "max_position_fraction": MAX_POSITION,
            "max_daily_loss_fraction": MAX_DAILY_LOSS,
            "paper_bankroll_usd": bankroll,
        },
        "execution": {"mode": "paper", "submit": False, "signing": False, "broadcast": False},
        "disclaimers": list(DISCLAIMERS),
        "paper_simulation": {
            "if_model_is_right": model_world,
            "if_market_is_right": market_world,
            "path_illustration": path,
        },
    }


def _original_name(theme: str, taken: set[str]) -> tuple[str, str]:
    digest = hashlib.sha256(theme.encode()).digest()
    adjective = ADJECTIVES[digest[0] % len(ADJECTIVES)]
    noun = NOUNS[digest[1] % len(NOUNS)]
    if adjective == noun:
        noun = NOUNS[(digest[1] + 1) % len(NOUNS)]
    name = f"{adjective} {noun}"
    ticker = (adjective[:2] + noun[:2]).upper()
    if ticker in BLOCKED_TICKERS or ticker in taken or name in taken:
        ticker = (ticker[:3] + "Q")[:5]
        name = f"{name} Paper"
    return name, ticker


def _bankroll() -> float:
    import os

    raw = os.environ.get("FACTORY_PAPER_BANKROLL", "1000")
    try:
        value = float(raw)
    except ValueError:
        return 1000.0
    return value if value > 0 else 1000.0
