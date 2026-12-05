---
name: factory-orchestrator
description: Coordinate factory departments in paper mode
version: 1.0.0
metadata:
  hermes:
    tags: [factory, orchestrator, paper]
    category: factory
    config:
      - key: factory.root
        description: Absolute path to this factory repository
        default: "."
---

# Factory orchestrator

Use this when the owner wants a research pass, a design, a security review, or the status of the factory.

The repository CLI is the system of record. Do not invent a status.

## Steps

1. Work from `factory.root` (the checkout that contains `pyproject.toml`).
2. Paper pass, end to end: `factory pipeline`. Add `--offline` only when public APIs are unreachable.
3. Or one stage at a time:
   - `factory run research`
   - `factory design`
   - `factory review --all`
   - `factory status`
4. To fan out with Hermes, call `delegate_task` once per department. Set `profile` to `factory-research`, `factory-rnd`, or `factory-security`. Put the absolute repo path, the design id, and the CLI command in `context`. Subagents do not see this chat.
5. Read `factory status` after each stage. A design is approved only when its status is `approved`.

## Pitfalls

- Do not write an approval file and do not type `APPROVE <id>`. That sentence is the owner's.
- Do not set `FACTORY_LIVE`, and do not pass `--live`.
- Do not skip `factory-security`. `delegate_task` to R&D is not a review.
- If `delegation.backend` is `profile_routes` and the advanced-delegation plugin is missing, Hermes returns a tool error. Install it, or run the CLI stages in order.
- A failed review leaves the design in `design`. Send it back to `factory-rnd` with the finding codes. Do not patch the SQLite row.

## Verification

`factory status` shows one meme design and one prediction-market design at `approved` after a clean paper pipeline. Neither status is `live`.
