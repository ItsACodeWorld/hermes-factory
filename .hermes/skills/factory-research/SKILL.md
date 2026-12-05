---
name: factory-research
description: Scout public meme and prediction-market signals
version: 1.0.0
metadata:
  hermes:
    tags: [factory, research, markets]
    category: factory
---

# Factory research

Use this when the owner wants a fresh brief on meme narratives or prediction-market odds.

## Steps

1. Run `factory run research` from the factory repository. That writes the brief and opens design rows in `research`.
2. Optional web reads, only to explain the rows the command already stored:
   - DexScreener boosts: `https://api.dexscreener.com/token-boosts/top/v1`
   - Polymarket Gamma: `https://gamma-api.polymarket.com/markets`
   - Kalshi public markets: `https://api.elections.kalshi.com/trade-api/v2/markets`
3. Treat a DexScreener boost as paid attention. Treat an address ending in `pump` as a pump.fun-style mint, not as a full coin list. The official pump.fun API is keyed social data and is not required.
4. X/Twitter counts exist only when `X_BEARER_TOKEN` is set or when a web tool actually returns posts. Otherwise report profile links as links.
5. If a source blurb matches a rug, a wash, or a guaranteed return, leave it in the research run. Do not paste it into a design.

## Pitfalls

- Do not invent a price, a volume, or a follower count when a source failed.
- Do not recommend a trade or a launch.
- Do not move a design to `design`. That is R&D.

## Verification

`factory status` shows new rows at `research`, and the command printed a source line for DexScreener, Polymarket, and Kalshi (ok or unavailable).
