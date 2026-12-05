"""Orchestrates research -> design -> security review -> human approval -> unsigned handoff."""

from __future__ import annotations

import os
from datetime import datetime, timezone

from factory.design import build_market_design, build_meme_design
from factory.research import collect
from factory.security import review_design
from factory.store import IllegalTransition, PipelineError, Store

SENSITIVE_ENV = (
    "SOLANA_PRIVATE_KEY",
    "WALLET_PRIVATE_KEY",
    "MNEMONIC",
    "SEED_PHRASE",
    "PRIVATE_KEY",
)


def sensitive_env_names() -> list[str]:
    return [name for name in SENSITIVE_ENV if os.environ.get(name)]


class Factory:
    def __init__(self, store: Store):
        self.store = store

    def research(self, *, offline: bool = False, limit: int = 8) -> dict:
        bundle = collect(offline=offline, limit=limit)
        run_id = self.store.save_research(bundle)
        theme = (bundle.get("themes") or [{"theme": "unspecified"}])[0]["theme"]
        created = [
            self.store.create(
                kind="meme_coin",
                title=f"Meme concept for theme '{theme}'",
                research_run_id=run_id,
            )
        ]
        if bundle.get("candidates"):
            created.append(
                self.store.create(
                    kind="prediction_market",
                    title="Prediction-market paper strategy",
                    research_run_id=run_id,
                )
            )
        return {"run_id": run_id, "designs": created, "bundle": bundle}

    def draft(self, design_id: str | None = None) -> list[dict]:
        if design_id:
            targets = [self.store.get(design_id)]
        else:
            targets = [
                row
                for row in self.store.list_designs()
                if row["status"] in {"research", "design"} and row["research_run_id"]
            ]
        if not targets:
            raise PipelineError("nothing to design. Run `factory run research` first.")
        drafted = []
        for row in targets:
            bundle = self.store.get_research(row["research_run_id"])
            if bundle is None:
                raise PipelineError(f"{row['id']} has no research run")
            if row["kind"] == "meme_coin":
                payload = build_meme_design(bundle)
            elif row["kind"] == "prediction_market":
                payload = build_market_design(bundle)
                if payload is None:
                    raise PipelineError("no prediction market was inside the paper band (price 0.15 to 0.85, spread <= 0.05)")
            else:
                raise PipelineError(f"unknown kind {row['kind']}")
            self.store.update_payload(row["id"], payload, title=payload["title"])
            if row["status"] == "research":
                drafted.append(
                    self.store.transition(row["id"], "design", note="R&D wrote the paper package")
                )
            else:
                drafted.append(self.store.get(row["id"]))
        return drafted

    def review(self, design_id: str) -> dict:
        row = self.store.get(design_id)
        if row["status"] != "design":
            raise IllegalTransition(
                f"{design_id} is {row['status']}. Security review runs from design, and a pass is the only way to approved."
            )
        if not row.get("payload"):
            raise PipelineError(f"{design_id} has no design payload")
        self.store.transition(design_id, "security_review", note="security gate started")
        report = review_design(row["payload"])
        if report["passed"]:
            return self.store.transition(
                design_id,
                "approved",
                security_report=report,
                note="security gate passed",
            )
        return self.store.transition(
            design_id,
            "design",
            security_report=report,
            note="security gate failed; returned to R&D",
            bump_revision=True,
        )

    def review_all(self) -> list[dict]:
        pending = [row for row in self.store.list_designs("design") if row.get("payload")]
        if not pending:
            raise PipelineError("no designs are waiting for security review")
        return [self.review(row["id"]) for row in pending]

    def ingest_and_review(self, payload: dict) -> dict:
        kind = payload.get("kind")
        if kind not in {"meme_coin", "prediction_market"}:
            raise PipelineError("imported file needs kind meme_coin or prediction_market")
        run_id = self.store.save_research(
            {
                "offline": True,
                "source": "import",
                "themes": [],
                "markets": [],
                "meme_signals": [],
                "notes": ["Design file imported by the operator. Research stage recorded as an import."],
                "sources": [],
            }
        )
        created = self.store.create(
            kind=kind,
            title=str(payload.get("title") or kind),
            research_run_id=run_id,
        )
        self.store.update_payload(created["id"], payload, title=str(payload.get("title") or kind))
        self.store.transition(created["id"], "design", note="imported design file")
        return self.review(created["id"])

    def approve(self, design_id: str, statement: str, approver: str, source: str) -> dict:
        row = self.store.get(design_id)
        if row["status"] != "approved":
            raise IllegalTransition("human approval is only available after the security gate passes")
        expected = f"APPROVE {design_id}"
        if statement.strip() != expected:
            raise PipelineError(f"approval statement must be exactly: {expected}")
        if not approver.strip():
            raise PipelineError("approver name is required")
        record = {
            "statement": expected,
            "approver": approver.strip(),
            "source": source,
            "approved_at": _now(),
        }
        return self.store.transition(
            design_id,
            "human_approved",
            human_approval=record,
            note=f"human approval from {source}",
        )

    def release_live(self, design_id: str, *, live_flag: bool) -> dict:
        if sensitive_env_names():
            names = ", ".join(sensitive_env_names())
            raise PipelineError(
                f"refusing live handoff because {names} is set. This factory does not sign. Unset wallet keys in this shell."
            )
        if os.environ.get("FACTORY_LIVE") != "1" or not live_flag:
            raise PipelineError(
                "live handoff requires both FACTORY_LIVE=1 and --live. The default is paper mode, and this process still will not sign or broadcast."
            )
        row = self.store.get(design_id)
        if row["status"] != "human_approved":
            raise IllegalTransition("live handoff requires a recorded human approval")
        handoff = {
            "mode": "manual_unsigned",
            "signing": False,
            "broadcast": False,
            "design_id": design_id,
            "released_at": _now(),
            "note": (
                "The owner released this paper design for their own next step. "
                "This process did not deploy a token, place an order, or sign a transaction."
            ),
        }
        return self.store.transition(
            design_id,
            "live",
            live_handoff=handoff,
            note="unsigned manual handoff",
        )

    def revise(self, design_id: str) -> dict:
        row = self.store.get(design_id)
        if row["status"] not in {"approved", "human_approved"}:
            raise IllegalTransition("revise is for a design that already passed security")
        return self.store.transition(
            design_id,
            "design",
            note="returned to R&D; security pass and human approval were cleared",
        )

    def run_paper(self, *, offline: bool = False, limit: int = 8) -> dict:
        opened = self.research(offline=offline, limit=limit)
        ids = [row["id"] for row in opened["designs"]]
        if len(ids) < 2:
            raise PipelineError(
                "research did not open both a meme concept and a prediction-market strategy. "
                "Check source errors in the research run."
            )
        for design_id in ids:
            self.draft(design_id)
        reviewed = [self.review(design_id) for design_id in ids]
        failed = [row for row in reviewed if row["status"] != "approved"]
        return {
            "run_id": opened["run_id"],
            "bundle": opened["bundle"],
            "designs": reviewed,
            "failed": failed,
        }


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
