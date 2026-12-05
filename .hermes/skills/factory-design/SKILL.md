---
name: factory-design
description: Turn research briefs into paper-mode designs
version: 1.0.0
metadata:
  hermes:
    tags: [factory, design, paper]
    category: factory
---

# Factory design

Use this when a research row should become a meme concept or a prediction-market strategy.

## Steps

1. Run `factory design` for every row in `research`, or `factory design --id <id>` for one row.
2. Read the package with `factory status --id <id>`.
3. A meme package needs an original name and ticker, lore, fixed SPL supply, revoked mint and freeze authorities, zero sell tax, and `launch.submit: false`.
4. A prediction package needs a thesis, a probability, a market price, a Kelly fraction at or below 0.5, a size inside the risk limits, an entry rule, and an exit rule.
5. If security sends the row back, change the package by running `factory design --id <id>` again. Do not hand-edit the database.

## Pitfalls

- Do not copy a listed token's name, ticker, or promotional text.
- Do not describe the paper simulation as proof of profit. It is an illustration under stated assumptions.
- Do not set `execution.submit`, `signing`, or `broadcast` to true.
- The paper stake on a prediction strategy is a simulation size, not an order.

## Verification

The row status is `design`, and `factory review --id <id>` is the next command. You do not run review unless the owner asked this department to do both.
