"""SQLite pipeline. Status changes go through transition() so stages cannot be skipped."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

TRANSITIONS = {
    "research": {"design"},
    "design": {"security_review"},
    "security_review": {"approved", "design"},
    "approved": {"human_approved", "design"},
    "human_approved": {"live", "design"},
    "live": set(),
}


class PipelineError(Exception):
    pass


class IllegalTransition(PipelineError):
    pass


def default_db_path() -> Path:
    return Path(os.environ.get("FACTORY_DB", "data/factory.db"))


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Store:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else default_db_path()
        if self.path.parent and not self.path.parent.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path)
        self._conn.row_factory = sqlite3.Row
        self._init()

    def close(self) -> None:
        self._conn.close()

    def _init(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS research_runs (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                offline INTEGER NOT NULL,
                payload_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS designs (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                title TEXT NOT NULL,
                status TEXT NOT NULL,
                revision INTEGER NOT NULL,
                research_run_id TEXT,
                payload_json TEXT,
                security_report_json TEXT,
                human_approval_json TEXT,
                live_handoff_json TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                design_id TEXT NOT NULL,
                from_status TEXT,
                to_status TEXT NOT NULL,
                note TEXT,
                created_at TEXT NOT NULL
            );
            """
        )
        self._conn.commit()

    def save_research(self, bundle: dict) -> str:
        run_id = "rs-" + uuid4().hex[:8]
        self._conn.execute(
            "INSERT INTO research_runs (id, created_at, offline, payload_json) VALUES (?, ?, ?, ?)",
            (run_id, _now(), 1 if bundle.get("offline") else 0, json.dumps(bundle)),
        )
        self._conn.commit()
        return run_id

    def get_research(self, run_id: str) -> dict | None:
        row = self._conn.execute("SELECT * FROM research_runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        payload = json.loads(row["payload_json"])
        payload["id"] = row["id"]
        return payload

    def latest_research(self) -> dict | None:
        row = self._conn.execute(
            "SELECT id FROM research_runs ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        return self.get_research(row["id"])

    def create(self, *, kind: str, title: str, research_run_id: str | None) -> dict:
        design_id = ("mc-" if kind == "meme_coin" else "pm-") + uuid4().hex[:8]
        now = _now()
        self._conn.execute(
            """
            INSERT INTO designs (
                id, kind, title, status, revision, research_run_id, payload_json,
                security_report_json, human_approval_json, live_handoff_json, created_at, updated_at
            ) VALUES (?, ?, ?, 'research', 0, ?, NULL, NULL, NULL, NULL, ?, ?)
            """,
            (design_id, kind, title, research_run_id, now, now),
        )
        self._event(design_id, None, "research", "opened from research")
        self._conn.commit()
        return self.get(design_id)

    def get(self, design_id: str) -> dict:
        row = self._conn.execute("SELECT * FROM designs WHERE id = ?", (design_id,)).fetchone()
        if row is None:
            raise PipelineError(f"unknown design {design_id}")
        return self._row(row)

    def list_designs(self, status: str | None = None) -> list[dict]:
        if status:
            rows = self._conn.execute(
                "SELECT * FROM designs WHERE status = ? ORDER BY created_at", (status,)
            ).fetchall()
        else:
            rows = self._conn.execute("SELECT * FROM designs ORDER BY created_at").fetchall()
        return [self._row(row) for row in rows]

    def events(self, design_id: str) -> list[dict]:
        rows = self._conn.execute(
            "SELECT * FROM events WHERE design_id = ? ORDER BY id", (design_id,)
        ).fetchall()
        return [dict(row) for row in rows]

    def update_payload(self, design_id: str, payload: dict, title: str | None = None) -> dict:
        current = self.get(design_id)
        if current["status"] not in {"research", "design"}:
            raise IllegalTransition("payload edits are only allowed in research or design")
        self._conn.execute(
            "UPDATE designs SET payload_json = ?, title = ?, updated_at = ? WHERE id = ?",
            (json.dumps(payload), title or payload.get("title") or current["title"], _now(), design_id),
        )
        self._conn.commit()
        return self.get(design_id)

    def transition(
        self,
        design_id: str,
        to_status: str,
        *,
        note: str = "",
        security_report: dict | None = None,
        human_approval: dict | None = None,
        live_handoff: dict | None = None,
        bump_revision: bool = False,
    ) -> dict:
        current = self.get(design_id)
        allowed = TRANSITIONS.get(current["status"], set())
        if to_status not in allowed:
            raise IllegalTransition(f"cannot move {current['status']} -> {to_status}")
        if to_status == "approved":
            if not security_report or not security_report.get("passed"):
                raise IllegalTransition("approved requires a passing security report")
        if to_status == "human_approved":
            statement = (human_approval or {}).get("statement")
            if statement != f"APPROVE {design_id}":
                raise IllegalTransition("human approval statement does not match this design")
        if to_status == "live":
            if not current.get("human_approval"):
                raise IllegalTransition("live requires a recorded human approval")
            if not live_handoff or live_handoff.get("signing") or live_handoff.get("broadcast"):
                raise IllegalTransition("live handoff cannot sign or broadcast")
            if live_handoff.get("mode") != "manual_unsigned":
                raise IllegalTransition("live handoff mode must be manual_unsigned")
        revision = current["revision"] + (1 if bump_revision else 0)
        report_json = json.dumps(security_report) if security_report is not None else None
        approval_json = json.dumps(human_approval) if human_approval is not None else None
        handoff_json = json.dumps(live_handoff) if live_handoff is not None else None
        assignments = ["status = ?", "revision = ?", "updated_at = ?"]
        values: list = [to_status, revision, _now()]
        if security_report is not None:
            assignments.append("security_report_json = ?")
            values.append(report_json)
        if to_status == "design" and current["status"] in {"approved", "human_approved"}:
            assignments.append("security_report_json = NULL")
            assignments.append("human_approval_json = NULL")
            assignments.append("live_handoff_json = NULL")
        if human_approval is not None:
            assignments.append("human_approval_json = ?")
            values.append(approval_json)
        if live_handoff is not None:
            assignments.append("live_handoff_json = ?")
            values.append(handoff_json)
        values.append(design_id)
        self._conn.execute(
            f"UPDATE designs SET {', '.join(assignments)} WHERE id = ?",
            values,
        )
        self._event(design_id, current["status"], to_status, note)
        self._conn.commit()
        return self.get(design_id)

    def _event(self, design_id: str, from_status: str | None, to_status: str, note: str) -> None:
        self._conn.execute(
            "INSERT INTO events (design_id, from_status, to_status, note, created_at) VALUES (?, ?, ?, ?, ?)",
            (design_id, from_status, to_status, note, _now()),
        )

    def _row(self, row: sqlite3.Row) -> dict:
        def load(key: str):
            raw = row[key]
            return json.loads(raw) if raw else None

        return {
            "id": row["id"],
            "kind": row["kind"],
            "title": row["title"],
            "status": row["status"],
            "revision": row["revision"],
            "research_run_id": row["research_run_id"],
            "payload": load("payload_json"),
            "security_report": load("security_report_json"),
            "human_approval": load("human_approval_json"),
            "live_handoff": load("live_handoff_json"),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
