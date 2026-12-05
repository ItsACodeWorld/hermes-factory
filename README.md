# Hermes meme and prediction-market factory

A paper-only factory that sits on top of [Hermes Agent](https://github.com/NousResearch/hermes-agent). Four Hermes profiles share one pipeline: research scouts public data, R&D writes a design, security has to pass it, and only then can a person release an unsigned handoff.

The factory does not deploy tokens, place orders, or sign transactions. A design that fails the security gate goes back to R&D. Status lives in SQLite, not in the model's reply.

This is not a way to make money. Meme coins usually go to zero. A prediction-market stake can be lost in full. The paper model below is a sizing sketch, not an edge.

## Layout

```mermaid
flowchart TD
  owner[Owner]
  orch["factory-orchestrator profile"]
  research["factory-research profile"]
  rnd["factory-rnd profile"]
  security["factory-security profile"]
  cli["factory CLI"]
  db[("SQLite pipeline")]
  owner --> orch
  orch -->|"delegate_task profile route"| research
  orch -->|"delegate_task profile route"| rnd
  orch -->|"delegate_task profile route"| security
  research --> cli
  rnd --> cli
  security --> cli
  cli --> db
  db -->|"fail: status returns to design"| rnd
  db -->|"pass: status approved"| human[Human approval file or prompt]
  human -->|"FACTORY_LIVE=1 and --live"| handoff[Unsigned handoff]
```

Hermes profiles are the departments. Each one has its own `SOUL.md`, skill, and config overlay. The CLI is the system of record. A profile that only talks about a design has not changed its status.

| Stage | Status | Who moves it |
| --- | --- | --- |
| Brief opened | `research` | `factory run research` |
| Package written | `design` | `factory design` |
| Gate running | `security_review` | `factory review` |
| Gate failed | `design` (revision + 1) | the same review, back to R&D |
| Gate passed | `approved` | the same review |
| Person signed the exact line | `human_approved` | `factory approve` |
| Person released a handoff | `live` | `factory live --live` with `FACTORY_LIVE=1` |

`live` means the owner released the paper package for their own next step. The process still does not sign or broadcast. There is no code path that sets `signing` or `broadcast` to true.

## Run the paper pipeline

Python 3.11 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
python -m factory pipeline --out examples/paper-run.json
python -m factory status
```

`factory` is also installed as a console script. If your shell does not see it, use `python -m factory`.

Useful commands:

```bash
factory run research          # public sources, opens design rows
factory design                # meme concept and prediction strategy
factory review --all          # mandatory gate
factory review --id <id>
factory status
factory status --id <id>
factory pipeline --offline    # bundled fixture, no network
factory hermes sync           # check Hermes templates
```

Public reads do not need keys. DexScreener boosts, Polymarket Gamma, and Kalshi's public market API are called directly. If a source fails, the run records that and continues. `--offline` uses `factory/fixtures/offline_bundle.json`.

Copy `.env.example` to `.env` only if you want to override paths or caps. `.env` is gitignored. Do not put a wallet private key in it.

## What the paper run produced

A live paper run on 5 December 2026 (`examples/paper-run.json`) passed the security gate for both designs. Status stopped at `approved`.

**Meme concept `mc-895de1a0`.** Theme word from DexScreener profiles: `christmas`. The package does not reuse a listed name. It is an original paper character, Cedar Fable (`CEFA`), fixed supply 1,000,000,000, mint and freeze authorities `revoked`, sell tax 0, `initial_buy_sol` 0, `launch.submit` false. The paper scenario buys nothing, so its paper PnL is 0.

**Prediction strategy `pm-72fa0a1b`.** Polymarket market "Will Bitcoin dip to $35,000 by December 31, 2026?" at a yes price of about 0.2875 ([market](https://polymarket.com/event/what-price-will-bitcoin-hit-before-2027)). The paper hypothesis moves that price 15% of the way toward 0.5 (estimate about 0.319). Quarter-Kelly, then the 2% position cap and 3% daily-loss cap, sizes a YES stake of about 1.12% of a $1,000 paper bankroll. Entry and exit rules are in the package. The order is not sent.

The same run's one-week price path shows a paper mark-to-market of about +$103. That path bought YES at the first print (about 4.25 cents) and the yes price later printed about 28.75 cents. One market, one week, no fees, no missed fill. It is not a track record. The Monte Carlo in which the market price is the true probability has a mean near zero: a fair bet still loses the stake on most draws. Do not treat either number as a reason to trade.

`factory live --id <id> --live` without `FACTORY_LIVE=1` exits with an error and does not change status.

## Install Hermes and point it at the departments

Hermes is the agent shell. The paper pipeline runs without it. Install and configuration follow the current docs, not a frozen guess:

- Install: [Getting started](https://hermes-agent.nousresearch.com/docs/getting-started/installation)
- Config: [Configuration](https://hermes-agent.nousresearch.com/docs/user-guide/configuration) (`~/.hermes/config.yaml` for settings, `~/.hermes/.env` for secrets)
- Profiles: [Profiles](https://hermes-agent.nousresearch.com/docs/user-guide/profiles)
- Skills: [Skills](https://hermes-agent.nousresearch.com/docs/user-guide/features/skills) (project skills live in `.hermes/skills/`; overlays also set `skills.external_dirs`)
- Delegation: [Subagent delegation](https://hermes-agent.nousresearch.com/docs/user-guide/features/delegation) and the [`advanced-delegation` plugin](https://hermes-agent.nousresearch.com/docs/user-guide/features/delegation) (`delegation.backend: profile_routes`, Hermes 0.22.5 or newer)
- Cron: [Scheduled tasks](https://hermes-agent.nousresearch.com/docs/user-guide/features/cron)

```bash
curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash
```

Pick a provider before creating profiles. Profile create copies the current profile's model and provider keys (messaging-bot tokens are not copied).

Nous Portal:

```bash
hermes setup --portal
hermes chat --provider nous
```

OpenRouter (the key is stored in `~/.hermes/.env`, not in this repo):

```bash
hermes config set OPENROUTER_API_KEY "paste-your-key"
hermes chat --provider openrouter
```

Wire the four departments:

```bash
factory hermes sync
factory hermes sync --apply
```

`--apply` needs `hermes` on `PATH`. It creates `factory-orchestrator`, `factory-research`, `factory-rnd`, and `factory-security`, copies each `SOUL.md`, and writes `factory-overlay.yaml` next to that profile's `config.yaml`. It does not overwrite `config.yaml`. Merge the overlay in (terminal cwd, skill auto-load, external skill dir, delegation). Replace every `__FACTORY_ROOT__` with the absolute path of this checkout. `sync --apply` does that replacement in the copies it writes.

On the orchestrator only:

```bash
hermes -p factory-orchestrator plugins install advanced-delegation
```

Until that plugin is installed, set `delegation.backend: default` in the orchestrator config. `delegate_task` will error if `profile_routes` is selected and the plugin is missing. The departments can still be driven as separate profiles, and the CLI pipeline does not need them.

Skills in this repo:

| Skill | Profile | Job |
| --- | --- | --- |
| `factory-orchestrator` | `factory-orchestrator` | Run the stages in order. Do not approve and do not go live. |
| `factory-research` | `factory-research` | `factory run research`. Do not invent prices. |
| `factory-design` | `factory-rnd` | `factory design`. Original names only. |
| `factory-security` | `factory-security` | `factory review`. The command is the decision. |

A subagent starts with an empty conversation. The orchestrator skill tells the model to pass the repo path, the design id, and the CLI command in `delegate_task`'s `goal` and `context`. Leaf profiles set `delegation.max_spawn_depth: 1` so they do not spawn further agents. The orchestrator sets `max_spawn_depth: 2` so it can.

## Security gate

`factory review` calls `review_design` in `factory/security.py`. The model does not get a vote. A pass is the only transition into `approved`, and the store rejects that transition without a report whose `passed` field is true.

The gate fails a design when any of these are true:

- Mint authority or freeze authority is still set. `revoked`, `disabled`, `none`, or null pass.
- Sell tax, a blacklist, a hidden mint, disabled sells, a trading-pause authority, or a transfer hook.
- `risk_limits.max_position_fraction` or `max_daily_loss_fraction` is missing, not a positive number, or above the cap (`FACTORY_MAX_POSITION_FRACTION`, default 0.05; `FACTORY_MAX_DAILY_LOSS_FRACTION`, default 0.10).
- Kelly fraction is missing or above 0.5, or the stake does not match quarter-Kelly after those caps.
- The payload contains a key-shaped string, a private-key block, a long Solana secret, or a raw keypair byte array. The report names the pattern. It does not copy the secret. `factory status` redacts the same patterns.
- The text matches a pump-and-dump, rug pull, wash trade, spoof, coordinated buying, misleading promotion, or a guaranteed or risk-free return.
- `execution.mode` is not `paper`, or the design asks to submit, sign, or broadcast.

Source blurbs from DexScreener are stored on the research run. They are not copied into the design. If a blurb matches the same language list, the research record keeps a hygiene note and the design does not inherit the sentence.

R&D gets the row back at `design` with `revision` incremented. Fix it with `factory design --id <id>` and review again. `factory revise --id <id>` clears a pass and any human approval and returns the row to `design`.

## From paper to a live handoff

Stay on paper unless you mean the following steps, in this order.

1. Read `factory status --id <id>`. Security status must already be `approved`.
2. Write an approval file whose first line is exactly `APPROVE <id>`:

   ```text
   APPROVE mc-895de1a0
   approver: your-name
   ```

   Then `factory approve --id mc-895de1a0 --file approvals/mc-895de1a0.txt`. On a terminal you can type that line at the prompt instead. The factory will not write this file for you. A Hermes profile is instructed not to either.
3. In a shell that does **not** have `SOLANA_PRIVATE_KEY`, `WALLET_PRIVATE_KEY`, `MNEMONIC`, `SEED_PHRASE`, or `PRIVATE_KEY` set:

   ```bash
   FACTORY_LIVE=1 factory live --id mc-895de1a0 --live
   ```

   Both the variable and the flag are required. The status becomes `live`. The handoff record is `manual_unsigned` with `signing: false` and `broadcast: false`.

After that, anything that moves money happens in your own wallet or the exchange's own client. This repository has no signer.

## Scheduled run

See `hermes/cron/factory-paper-daily.md`. The job to install is a no-agent script so a schedule does not spend model tokens and cannot flip the live switch. Create it paused:

```bash
hermes -p factory-orchestrator cron create "0 13 * * 1-5" \
  --no-agent \
  --script factory-paper-pipeline.py \
  --name factory-paper-daily \
  --deliver local \
  --paused \
  --paused-reason "Read one manual factory pipeline report first"
```

`factory hermes sync --apply` copies `hermes/scripts/factory-paper-pipeline.py` into the orchestrator profile's `scripts/` directory, which is the only place Hermes will run a no-agent script. The script sets `FACTORY_LIVE=0` and never passes `--live`. The gateway must be up for an agent briefing; the script job still runs from `hermes cron tick`. `jobs.example.json` is an illustration. Create the real job with `hermes cron create`.

## What you need if you want to act outside this factory

| Need | Where it goes | Used by this repo? |
| --- | --- | --- |
| Hermes install | your machine | Only if you want the department profiles |
| Nous Portal login or an OpenRouter key | `~/.hermes/.env` via `hermes config set` | No. The CLI pipeline is deterministic |
| `X_BEARER_TOKEN` | environment or `.env` | Optional. Without it, X is profile links only |
| Solana wallet | your wallet, not this process | No. Do not export the private key into the shell |
| Polymarket wallet and USDC | Polymarket's own client | No |
| Kalshi account and API credentials | Kalshi's own client | No. Public market reads are unauthenticated |
| A lawyer, if you launch a token or offer a bet | your counsel | The security gate is not a legal opinion |

pump.fun's current developer API is authenticated social data, not a keyless coin list. Launch-shaped signals are DexScreener profiles whose mint addresses end in `pump`.

## Tests

```bash
pytest
```

`tests/test_security.py` checks the gate: retained mint authority, retained freeze authority, a sell tax, missing risk limits, a hardcoded key (and that the report does not contain the key), a raw keypair, manipulation language, and a limit above the cap all fail. A clean meme design and a clean prediction strategy pass. A third-party blurb that says "pump and dump" is kept out of the design.

`tests/test_pipeline.py` checks the transitions: research cannot jump to approved, a paper run walks `research -> design -> security_review -> approved`, a failed review returns to `design` with the revision bumped, human approval requires the exact `APPROVE <id>` line, live mode requires that approval plus `FACTORY_LIVE=1` and `--live`, and a handoff with `signing: true` is rejected.

## Limitations

- The gate reviews the design JSON. It does not audit bytecode, a Token-2022 program, or a transaction you build later.
- DexScreener "top boosts" are paid boosts, not a neutral trend rank.
- X trends are absent unless you set `X_BEARER_TOKEN` or a Hermes web tool actually returns posts.
- The probability model shrinks the market price toward one half. That is a paper hypothesis about sizing. It is not a forecast and not a license to trade.
- The price-path illustration is one series. It can look profitable because the yes price rose after the first print. Fees, partial fills, and resolution risk are not in that number.
- Kelly sizing assumes you know the probability. You do not. The cap exists because the estimate is wrong.
- Editing `data/factory.db` by hand can fake a status. The CLI is the supported path.
- Token launches and prediction markets are restricted in many places. A pass from this gate does not make a launch or a bet legal.
- Nothing here is financial, legal, or tax advice. You can lose money.
