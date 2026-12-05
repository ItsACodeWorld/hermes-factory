# Scheduled paper run

Hermes cron runs inside the gateway. Schedules below are examples, not installed jobs. Create them on the orchestrator profile after `factory hermes sync --apply`, and keep the first one paused until you have read a manual `factory pipeline` report.

Docs: [Scheduled tasks](https://hermes-agent.nousresearch.com/docs/user-guide/features/cron).

The gateway must be up for an agent job (`hermes gateway start` or `hermes gateway install`). A no-agent script still runs from `hermes cron tick` when the gateway is down. Cron sessions cannot create more cron jobs.

## No-agent paper pipeline (no model spend)

This is the job to install. It shells the factory CLI, forces `FACTORY_LIVE=0`, and does not sign.

```bash
hermes -p factory-orchestrator cron create "0 13 * * 1-5" \
  --no-agent \
  --script factory-paper-pipeline.py \
  --name factory-paper-daily \
  --deliver local \
  --paused \
  --paused-reason "Read one manual factory pipeline report first"
```

`factory-paper-pipeline.py` must sit in `~/.hermes/profiles/factory-orchestrator/scripts/`. `factory hermes sync --apply` copies it there. Hermes rejects scripts outside that profile's `scripts/` directory.

Resume when you want the weekday 13:00 fire (profile timezone):

```bash
hermes -p factory-orchestrator cron resume factory-paper-daily
```

## Agent briefing (optional, spends model tokens)

Use this when you want a prose summary on top of the CLI. The prompt has to stand alone. Attach the orchestrator skill and point `--workdir` at the checkout so project context loads. Trust is unnecessary if `skills.external_dirs` in the overlay already points at `.hermes/skills`.

```bash
hermes -p factory-orchestrator cron create "30 13 * * 1-5" \
  "From the factory repository, run factory status. Do not deploy tokens, place orders, sign, set FACTORY_LIVE, or write an approval file. Summarize designs at approved and any security failures. If nothing new is approved, say so." \
  --skill factory-orchestrator \
  --workdir "__FACTORY_ROOT__" \
  --name factory-paper-briefing \
  --deliver local \
  --paused \
  --paused-reason "Enable only after the no-agent job has produced a report you have read"
```

Replace `__FACTORY_ROOT__` with the absolute checkout path. `--workdir` must be an absolute directory that exists.

A paused example record lives in `jobs.example.json`. Do not copy it into `~/.hermes/cron/jobs.json` by hand. Create jobs with `hermes cron create` so the scheduler fills runtime fields.

## Chain (optional)

Hermes can prepend another job's latest output with `context_from`. A no-agent pipeline job can feed the briefing:

```text
hermes -p factory-orchestrator cron edit factory-paper-briefing --context-from factory-paper-daily
```

The briefing then sees the pipeline stdout. It still must not approve or go live.
