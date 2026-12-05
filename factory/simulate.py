"""Paper simulations.

Monte Carlo paths are not evidence of an edge. A single Polymarket price
path is an illustration of the sizing rule on one series, not a backtest
with a held-out sample.
"""

from __future__ import annotations

import random
from statistics import median


def _percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(q * (len(ordered) - 1)))))
    return ordered[index]


def _bet_pnl(stake: float, price: float, won: bool) -> float:
    if stake <= 0 or price <= 0 or price >= 1:
        return 0.0
    if won:
        return stake * (1.0 - price) / price
    return -stake


def monte_carlo(
    *,
    true_p_yes: float,
    side: str,
    price: float,
    stake_fraction: float,
    bankroll: float,
    trials: int = 2000,
    seed: int = 0,
) -> dict:
    rng = random.Random(seed)
    stake = bankroll * stake_fraction
    pnls: list[float] = []
    for _ in range(trials):
        yes = rng.random() < true_p_yes
        if side == "YES":
            pnls.append(_bet_pnl(stake, price, yes))
        elif side == "NO":
            pnls.append(_bet_pnl(stake, price, not yes))
        else:
            pnls.append(0.0)
    mean = sum(pnls) / len(pnls) if pnls else 0.0
    return {
        "trials": trials,
        "seed": seed,
        "true_p_yes": true_p_yes,
        "mean_pnl_usd": round(mean, 4),
        "median_pnl_usd": round(median(pnls) if pnls else 0.0, 4),
        "p05_pnl_usd": round(_percentile(pnls, 0.05), 4),
        "loss_rate": round(sum(1 for pnl in pnls if pnl < 0) / len(pnls), 4) if pnls else 0.0,
        "label": "Monte Carlo under an assumed true probability. Not a forecast and not evidence of an edge.",
    }


def price_path_illustration(
    history: list[dict],
    *,
    estimated_from_price,
    bankroll: float,
    kelly_fraction: float,
    max_position_fraction: float,
    max_daily_loss_fraction: float,
) -> dict:
    """Walk one public price path with the paper rule. Flat when the rule is flat."""
    from factory.kelly import recommend_size

    points = []
    for row in history:
        try:
            price = float(row.get("p"))
            stamp = row.get("t")
        except (TypeError, ValueError):
            continue
        if not 0 < price < 1:
            continue
        points.append((stamp, price))
    if len(points) < 5:
        return {
            "available": False,
            "reason": "Fewer than 5 public price points. No path illustration.",
            "label": "Not a backtest.",
        }

    cash = bankroll
    shares = 0.0
    held_side = "FLAT"
    entry_price = None
    trades = 0
    for _stamp, price in points:
        estimated = estimated_from_price(price)
        sized = recommend_size(
            estimated,
            price,
            kelly_fraction,
            max_position_fraction,
            max_daily_loss_fraction,
        )
        target = sized["side"]
        if held_side != "FLAT" and target != held_side:
            if held_side == "YES":
                cash += shares * price
            else:
                cash += shares * (1.0 - price)
            shares = 0.0
            held_side = "FLAT"
            entry_price = None
            trades += 1
        if held_side == "FLAT" and target in {"YES", "NO"} and sized["size_fraction"] > 0:
            stake = cash * sized["size_fraction"]
            unit = price if target == "YES" else (1.0 - price)
            if unit <= 0 or stake <= 0:
                continue
            shares = stake / unit
            cash -= stake
            held_side = target
            entry_price = price
            trades += 1
    last = points[-1][1]
    if held_side == "YES":
        equity = cash + shares * last
    elif held_side == "NO":
        equity = cash + shares * (1.0 - last)
    else:
        equity = cash
    return {
        "available": True,
        "points": len(points),
        "trades": trades,
        "ending_side": held_side,
        "entry_price": entry_price,
        "last_price": last,
        "ending_equity_usd": round(equity, 4),
        "pnl_usd": round(equity - bankroll, 4),
        "label": "Single public path, one market. Not a held-out backtest and not evidence of an edge.",
    }


def meme_scenario() -> dict:
    return {
        "position_taken": False,
        "paper_pnl_usd": 0,
        "scenarios": [
            {
                "name": "narrative fades",
                "paper_pnl_usd": 0,
                "note": "The paper design buys nothing, so a fade does not create a factory loss.",
            },
            {
                "name": "narrative spikes and mean-reverts",
                "paper_pnl_usd": 0,
                "note": "No inventory is opened. A spike is not booked as profit.",
            },
        ],
        "label": "Scenario sketch only. Not a price forecast and not evidence of profit.",
    }
