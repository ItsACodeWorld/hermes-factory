"""Single entry point for the paper factory."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from factory import __version__
from factory.pipeline import Factory, sensitive_env_names
from factory.security import redact_secrets
from factory.store import IllegalTransition, PipelineError, Store


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "hermes":
        from factory.hermes_sync import sync

        return sync(apply=args.apply, root=Path.cwd())
    try:
        store = Store(args.db)
    except OSError as exc:
        print(f"factory: cannot open the pipeline database: {exc}", file=sys.stderr)
        return 2
    factory = Factory(store)
    _warn_sensitive_env()
    try:
        return args.func(factory, args)
    except (PipelineError, IllegalTransition) as exc:
        print(f"factory: {exc}", file=sys.stderr)
        return 1
    finally:
        store.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="factory",
        description=(
            "Paper-mode factory for meme-coin concepts and prediction-market research. "
            "The security gate is mandatory. This process does not deploy tokens or place orders."
        ),
    )
    parser.add_argument("--version", action="version", version=f"factory {__version__}")
    parser.add_argument("--db", help="SQLite path. Defaults to $FACTORY_DB or data/factory.db")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Run one department stage")
    run_sub = run.add_subparsers(dest="stage", required=True)
    research = run_sub.add_parser("research", help="Collect public signals and open design records")
    _paper_flags(research)
    research.set_defaults(func=cmd_research)

    design = sub.add_parser("design", help="Turn research into paper design packages")
    design.add_argument("--id", dest="design_id")
    design.set_defaults(func=cmd_design)

    review = sub.add_parser("review", help="Run the mandatory security gate")
    review.add_argument("--id", dest="design_id")
    review.add_argument("--all", action="store_true")
    review.add_argument("--file", type=Path, help="Import a design JSON file, then review it")
    review.set_defaults(func=cmd_review)

    status = sub.add_parser("status", help="Show pipeline state")
    status.add_argument("--id", dest="design_id")
    status.add_argument("--json", action="store_true")
    status.set_defaults(func=cmd_status)

    approve = sub.add_parser("approve", help="Record a human approval after a security pass")
    approve.add_argument("--id", dest="design_id", required=True)
    approve.add_argument("--file", type=Path, help="Approval file whose first line is 'APPROVE <id>'")
    approve.add_argument("--statement", help="Exact statement 'APPROVE <id>'")
    approve.add_argument("--approver", default="owner")
    approve.set_defaults(func=cmd_approve)

    live = sub.add_parser("live", help="Release an unsigned handoff. Does not sign or broadcast.")
    live.add_argument("--id", dest="design_id", required=True)
    live.add_argument("--live", action="store_true", help="Required together with FACTORY_LIVE=1")
    live.set_defaults(func=cmd_live)

    revise = sub.add_parser("revise", help="Send an approved design back to R&D and clear approval")
    revise.add_argument("--id", dest="design_id", required=True)
    revise.set_defaults(func=cmd_revise)

    pipeline = sub.add_parser("pipeline", help="Research, design, and security-review in paper mode")
    _paper_flags(pipeline)
    pipeline.add_argument("--out", type=Path, help="Write a redacted JSON report")
    pipeline.set_defaults(func=cmd_pipeline)

    hermes = sub.add_parser("hermes", help="Hermes profile wiring")
    hermes_sub = hermes.add_subparsers(dest="hermes_command", required=True)
    sync = hermes_sub.add_parser("sync", help="Validate templates and optionally copy them into ~/.hermes")
    sync.add_argument("--apply", action="store_true", help="Create Hermes profiles when the hermes CLI is installed")
    sync.set_defaults(func=None)
    return parser


def _paper_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--offline", action="store_true", help="Use the bundled fixture instead of public APIs")
    parser.add_argument("--limit", type=int, default=8, help="How many Solana boosts to read")


def cmd_research(factory: Factory, args: argparse.Namespace) -> int:
    result = factory.research(offline=args.offline, limit=args.limit)
    bundle = result["bundle"]
    print(f"research {result['run_id']}  offline={bool(bundle.get('offline'))}")
    for source in bundle.get("sources") or []:
        if source.get("ok"):
            print(f"  source {source.get('name')}: ok count={source.get('count')}")
        else:
            print(f"  source {source.get('name')}: unavailable ({source.get('error')})")
    themes = ", ".join(row["theme"] for row in (bundle.get("themes") or [])[:5]) or "none"
    print(f"  themes: {themes}")
    if bundle.get("hygiene"):
        print(f"  source blurbs held back: {len(bundle['hygiene'])}")
    for row in result["designs"]:
        print(f"  opened {row['id']}  {row['kind']}  status={row['status']}")
    print("next: factory design")
    return 0


def cmd_design(factory: Factory, args: argparse.Namespace) -> int:
    rows = factory.draft(args.design_id)
    for row in rows:
        print(f"design {row['id']}  {row['kind']}  status={row['status']}  {row['title']}")
    print("next: factory review --all")
    return 0


def cmd_review(factory: Factory, args: argparse.Namespace) -> int:
    if args.file:
        payload = json.loads(args.file.read_text(encoding="utf-8"))
        rows = [factory.ingest_and_review(payload)]
    elif args.all:
        rows = factory.review_all()
    elif args.design_id:
        rows = [factory.review(args.design_id)]
    else:
        print("factory: pass --id, --all, or --file", file=sys.stderr)
        return 2
    failed = 0
    for row in rows:
        report = row.get("security_report") or {}
        verdict = "PASS" if report.get("passed") else "FAIL"
        if not report.get("passed"):
            failed += 1
        print(f"review {row['id']}  {verdict}  status={row['status']}  revision={row['revision']}")
        for finding in report.get("findings") or []:
            print(f"  {finding['code']}: {finding['message']}")
    return 1 if failed else 0


def cmd_status(factory: Factory, args: argparse.Namespace) -> int:
    if args.design_id:
        row = factory.store.get(args.design_id)
        payload = {"design": row, "events": factory.store.events(row["id"])}
        text = json.dumps(payload, indent=2, default=str)
        print(redact_secrets(text) if not args.json else redact_secrets(text))
        return 0
    rows = factory.store.list_designs()
    if args.json:
        print(redact_secrets(json.dumps(rows, indent=2, default=str)))
        return 0
    if not rows:
        print("no designs. Run `factory pipeline` or `factory run research`.")
        return 0
    print(f"{'id':<14} {'kind':<20} {'status':<18} {'rev':>3}  title")
    for row in rows:
        report = row.get("security_report") or {}
        verdict = ""
        if report:
            verdict = " pass" if report.get("passed") else " fail"
        print(
            f"{row['id']:<14} {row['kind']:<20} {row['status'] + verdict:<18} {row['revision']:>3}  {row['title']}"
        )
    return 0


def cmd_approve(factory: Factory, args: argparse.Namespace) -> int:
    if args.file:
        statement, approver = _read_approval_file(args.file, args.design_id, args.approver)
        source = "file"
    elif args.statement:
        statement = args.statement
        approver = args.approver
        source = "statement"
    elif sys.stdin.isatty():
        print(f"Type APPROVE {args.design_id} to record human approval.")
        statement = input("> ")
        approver = args.approver
        source = "prompt"
    else:
        print(
            "factory: non-interactive approval needs --file or --statement 'APPROVE <id>'",
            file=sys.stderr,
        )
        return 2
    row = factory.approve(args.design_id, statement, approver, source)
    print(f"approved {row['id']}  status={row['status']}  by {row['human_approval']['approver']}")
    print("This is not a live order. `factory live` still refuses unless FACTORY_LIVE=1 and --live are both set.")
    return 0


def cmd_live(factory: Factory, args: argparse.Namespace) -> int:
    row = factory.release_live(args.design_id, live_flag=args.live)
    print(f"handoff {row['id']}  status={row['status']}  mode={row['live_handoff']['mode']}")
    print(row["live_handoff"]["note"])
    return 0


def cmd_revise(factory: Factory, args: argparse.Namespace) -> int:
    row = factory.revise(args.design_id)
    print(f"revise {row['id']}  status={row['status']}  approval cleared")
    return 0


def cmd_pipeline(factory: Factory, args: argparse.Namespace) -> int:
    result = factory.run_paper(offline=args.offline, limit=args.limit)
    print(f"pipeline {result['run_id']}  paper mode")
    for source in result["bundle"].get("sources") or []:
        state = "ok" if source.get("ok") else "unavailable"
        detail = source.get("count") if source.get("ok") else source.get("error")
        print(f"  source {source.get('name')}: {state} {detail}")
    failed = 0
    for row in result["designs"]:
        report = row.get("security_report") or {}
        verdict = "PASS" if report.get("passed") else "FAIL"
        if not report.get("passed"):
            failed += 1
        print(f"  {row['id']}  {row['kind']}  {verdict}  status={row['status']}")
        print(f"    {row['title']}")
        _print_design_brief(row)
        for finding in report.get("findings") or []:
            print(f"    {finding['code']}: {finding['message']}")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        report = {
            "run_id": result["run_id"],
            "offline": bool(result["bundle"].get("offline")),
            "themes": result["bundle"].get("themes"),
            "sources": result["bundle"].get("sources"),
            "hygiene": result["bundle"].get("hygiene"),
            "designs": result["designs"],
        }
        args.out.write_text(redact_secrets(json.dumps(report, indent=2, default=str)) + "\n", encoding="utf-8")
        print(f"wrote {args.out}")
    if failed:
        print("security gate failed at least one design. Those records are back in design for R&D.")
        return 1
    print("security gate passed. Status is approved, which is still paper. Human approval is a separate step.")
    return 0


def _print_design_brief(row: dict) -> None:
    payload = row.get("payload") or {}
    if row["kind"] == "meme_coin":
        token = payload.get("token") or {}
        print(
            f"    ticker={payload.get('ticker')} supply={token.get('supply')} "
            f"mint={token.get('mint_authority')} freeze={token.get('freeze_authority')} "
            f"submit={payload.get('launch', {}).get('submit')}"
        )
        return
    strategy = payload.get("strategy") or {}
    print(
        f"    side={strategy.get('side')} size={strategy.get('size_fraction')} "
        f"kelly={strategy.get('kelly_fraction')} market={strategy.get('market_probability')} "
        f"estimate={strategy.get('estimated_probability')}"
    )


def _read_approval_file(path: Path, design_id: str, default_approver: str) -> tuple[str, str]:
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not lines:
        raise PipelineError(f"approval file {path} is empty")
    approver = default_approver
    for line in lines[1:]:
        if line.lower().startswith("approver:"):
            approver = line.split(":", 1)[1].strip() or approver
    return lines[0], approver


def _warn_sensitive_env() -> None:
    names = sensitive_env_names()
    if names:
        print(
            "factory: warning: "
            + ", ".join(names)
            + " is set. Values were not read. This factory will not use them, and live handoff will refuse until they are unset.",
            file=sys.stderr,
        )
