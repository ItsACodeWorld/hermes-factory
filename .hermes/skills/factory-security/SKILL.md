---
name: factory-security
description: Run the mandatory factory security gate
version: 1.0.0
metadata:
  hermes:
    tags: [factory, security, gate]
    category: factory
---

# Factory security gate

Use this before any design is called approved. The gate is `factory review`. A written opinion is not a pass.

## Steps

1. Run `factory review --id <id>` or `factory review --all`.
2. If the command prints `PASS` and the status is `approved`, report the id and stop.
3. If the command prints `FAIL`, quote each finding code and message. The row is already back in `design` with the revision incremented. Tell the orchestrator to return it to R&D.
4. Do not continue to `factory approve` or `factory live`.

## What fails

- Mint authority or freeze authority still set.
- Sell tax, blacklist, hidden mint, sell disable, pause authority, or a transfer hook.
- Missing `max_position_fraction` or `max_daily_loss_fraction`, or a limit above the configured cap.
- Kelly fraction above 0.5, or a size that does not match the capped fractional-Kelly result.
- A hardcoded key, a private-key block, or a raw keypair array.
- Text that describes a pump-and-dump, rug pull, wash trade, spoof, coordinated buying, misleading promotion, or a guaranteed return.
- `execution.submit`, signing, or broadcasting.

## Pitfalls

- Do not edit the design in place to make the next review pass. R&D owns the draft.
- Do not echo secret material from a finding. The gate report does not include the secret value; do not dig it out of the database and paste it into chat.
- A pass is not human approval and not a live trade.

## Verification

`factory status --id <id>` shows `approved` after a pass, or `design` with a higher revision after a fail.
