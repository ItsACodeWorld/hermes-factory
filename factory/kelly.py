"""Fractional Kelly sizing for a binary prediction-market contract.

The contract pays 1 if the chosen side resolves true and 0 otherwise.
A YES token priced at m costs m and pays 1, so the net odds are (1-m)/m.
Full Kelly for a positive YES edge (p - m) is (p - m) / (1 - m).
Full Kelly for the NO side is (m - p) / m.
"""

from __future__ import annotations


def _clamp_prob(value: float) -> float:
    return min(max(float(value), 1e-6), 1.0 - 1e-6)


def binary_edge(estimated_p: float, market_p: float) -> dict:
    """Return the side with positive edge and the full-Kelly bankroll fraction."""
    p = _clamp_prob(estimated_p)
    m = _clamp_prob(market_p)
    edge_yes = p - m
    if edge_yes > 0:
        return {
            "side": "YES",
            "edge": edge_yes,
            "full_kelly": edge_yes / (1.0 - m),
            "price": m,
        }
    if edge_yes < 0:
        edge_no = -edge_yes
        return {
            "side": "NO",
            "edge": edge_no,
            "full_kelly": edge_no / m,
            "price": 1.0 - m,
        }
    return {"side": "FLAT", "edge": 0.0, "full_kelly": 0.0, "price": m}


def recommend_size(
    estimated_p: float,
    market_p: float,
    kelly_fraction: float,
    max_position_fraction: float,
    max_daily_loss_fraction: float,
) -> dict:
    """Size a paper stake. Never exceeds the position cap or the daily-loss cap.

    `kelly_fraction` is the fraction of full Kelly (0.25 is quarter-Kelly).
    Values above 0.5 are rejected by the security gate; this function also
    refuses them so a caller cannot size a reckless bet by skipping the gate.
    """
    if not (0 < kelly_fraction <= 0.5):
        raise ValueError("kelly_fraction must be in (0, 0.5]")
    if not (0 < max_position_fraction <= 1):
        raise ValueError("max_position_fraction must be in (0, 1]")
    if not (0 < max_daily_loss_fraction <= 1):
        raise ValueError("max_daily_loss_fraction must be in (0, 1]")

    edge = binary_edge(estimated_p, market_p)
    raw = kelly_fraction * edge["full_kelly"]
    size = min(raw, max_position_fraction, max_daily_loss_fraction)
    capped_by = []
    if edge["side"] == "FLAT":
        size = 0.0
        capped_by.append("no_edge")
    else:
        if raw > max_position_fraction + 1e-12:
            capped_by.append("max_position_fraction")
        if raw > max_daily_loss_fraction + 1e-12:
            capped_by.append("max_daily_loss_fraction")
        if not capped_by:
            capped_by.append("fractional_kelly")
    return {
        **edge,
        "kelly_fraction": kelly_fraction,
        "raw_fraction": raw,
        "size_fraction": size,
        "capped_by": capped_by,
    }
