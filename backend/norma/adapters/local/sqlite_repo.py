"""Repository sobre SQLite (`local_data/state.db`).

Tres tablas equivalentes a las de DynamoDB, con los campos serializados en
JSON. Cada operación que en DynamoDB es condicionada o atómica se ejecuta aquí
dentro de una transacción `BEGIN IMMEDIATE`.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from datetime import timedelta

from ...models import CHECK_RUN_TTL_DAYS, CheckRun, Event, Version, WatchSource, iso_now, utcnow

META_ID = "__meta__"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS watch_sources (
    source_id TEXT PRIMARY KEY,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS document_versions (
    source_id TEXT NOT NULL,
    version_ts TEXT NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (source_id, version_ts)
);
CREATE TABLE IF NOT EXISTS compliance_events (
    source_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    created_at TEXT NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (source_id, event_id)
);
CREATE INDEX IF NOT EXISTS status_index ON compliance_events (event_type, created_at);
CREATE TABLE IF NOT EXISTS check_runs (
    run_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS check_runs_started ON check_runs (started_at);
"""


class SqliteRepository:
    service_label = "SQLite"  # Recorrido (Req. 40.3)
    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.path, timeout=30)
        try:
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript(_SCHEMA)
        finally:
            con.close()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        con = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        try:
            con.execute("BEGIN IMMEDIATE")
            try:
                yield con
                con.execute("COMMIT")
            except BaseException:
                con.execute("ROLLBACK")
                raise
        finally:
            con.close()

    # ------------------------------------------------------------------ fuentes
    def _read_source(self, con: sqlite3.Connection, source_id: str) -> dict | None:
        row = con.execute("SELECT data FROM watch_sources WHERE source_id = ?", (source_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def _write_source(self, con: sqlite3.Connection, source_id: str, data: dict) -> None:
        con.execute(
            "INSERT INTO watch_sources (source_id, data) VALUES (?, ?) "
            "ON CONFLICT(source_id) DO UPDATE SET data = excluded.data",
            (source_id, json.dumps(data, ensure_ascii=False)),
        )

    def get_source(self, source_id: str) -> WatchSource | None:
        if source_id == META_ID:
            return None
        with self._tx() as con:
            data = self._read_source(con, source_id)
        return WatchSource.model_validate(data) if data else None

    def put_source(self, s: WatchSource) -> None:
        with self._tx() as con:
            self._write_source(con, s.source_id, s.model_dump(mode="json"))

    def list_sources(self) -> list[WatchSource]:
        with self._tx() as con:
            rows = con.execute(
                "SELECT data FROM watch_sources WHERE source_id != ? ORDER BY source_id", (META_ID,)
            ).fetchall()
        return [WatchSource.model_validate(json.loads(r[0])) for r in rows]

    def update_source_version(
        self,
        source_id: str,
        expected_sha: str | None,
        new_sha: str,
        label: str,
        version_ts: str,
        status: str | None,
    ) -> bool:
        with self._tx() as con:
            data = self._read_source(con, source_id)
            if data is None or data.get("last_sha256") != expected_sha:
                return False
            data.update(
                last_sha256=new_sha,
                latest_version_label=label,
                latest_version_ts=version_ts,
                last_checked_at=iso_now(),
            )
            if status is not None:
                data["current_status"] = status
            self._write_source(con, source_id, data)
            return True

    def set_source_fields(self, source_id: str, patch: dict[str, Any]) -> None:
        with self._tx() as con:
            data = self._read_source(con, source_id)
            if data is None:
                return
            data.update(patch)
            self._write_source(con, source_id, data)

    def claim_manual_check(self, source_id: str, now: str, not_after: str) -> bool:
        """Marca `last_manual_check_at = now` solo si la revisión anterior fue antes de `not_after`."""
        with self._tx() as con:
            data = self._read_source(con, source_id)
            if data is None:
                return True
            last = data.get("last_manual_check_at")
            if last and last >= not_after:
                return False
            data["last_manual_check_at"] = now
            self._write_source(con, source_id, data)
            return True

    def incr_noise(self, source_id: str) -> None:
        with self._tx() as con:
            data = self._read_source(con, source_id)
            if data is None:
                return
            data["noise_discarded_count"] = int(data.get("noise_discarded_count") or 0) + 1
            self._write_source(con, source_id, data)

    def append_checklist(self, source_id: str, item: dict[str, Any]) -> None:
        with self._tx() as con:
            data = self._read_source(con, source_id)
            if data is None:
                return
            data.setdefault("checklist", []).append(item)
            self._write_source(con, source_id, data)

    # ---------------------------------------------------------------- versiones
    def put_version(self, v: Version) -> None:
        with self._tx() as con:
            try:
                con.execute(
                    "INSERT INTO document_versions (source_id, version_ts, data) VALUES (?, ?, ?)",
                    (v.source_id, v.version_ts, v.model_dump_json()),
                )
            except sqlite3.IntegrityError as exc:
                raise FileExistsError(f"La versión {v.source_id}/{v.version_ts} ya existe") from exc

    def update_version_outcome(self, source_id: str, version_ts: str, outcome: str) -> None:
        with self._tx() as con:
            row = con.execute(
                "SELECT data FROM document_versions WHERE source_id = ? AND version_ts = ?",
                (source_id, version_ts),
            ).fetchone()
            if not row:
                return
            data = json.loads(row[0])
            data["pipeline_outcome"] = outcome
            con.execute(
                "UPDATE document_versions SET data = ? WHERE source_id = ? AND version_ts = ?",
                (json.dumps(data, ensure_ascii=False), source_id, version_ts),
            )

    def get_version(self, source_id: str, version_ts: str) -> Version | None:
        with self._tx() as con:
            row = con.execute(
                "SELECT data FROM document_versions WHERE source_id = ? AND version_ts = ?",
                (source_id, version_ts),
            ).fetchone()
        return Version.model_validate_json(row[0]) if row else None

    def find_pending_version(self, source_id: str, sha256: str) -> Version | None:
        with self._tx() as con:
            rows = con.execute(
                "SELECT data FROM document_versions WHERE source_id = ? ORDER BY version_ts DESC",
                (source_id,),
            ).fetchall()
        for (raw,) in rows:
            v = Version.model_validate_json(raw)
            if v.sha256 == sha256 and v.pipeline_outcome == "ANALYSIS_FAILED":
                return v
        return None

    def list_versions(self, source_id: str) -> list[Version]:
        with self._tx() as con:
            rows = con.execute(
                "SELECT data FROM document_versions WHERE source_id = ? ORDER BY version_ts", (source_id,)
            ).fetchall()
        return [Version.model_validate_json(r[0]) for r in rows]

    # ------------------------------------------------------- metadatos/contadores
    def incr_counter(self, key: str) -> int:
        with self._tx() as con:
            data = self._read_source(con, META_ID) or {"source_id": META_ID}
            value = int(data.get(key) or 0) + 1
            data[key] = value
            self._write_source(con, META_ID, data)
            return value

    def get_meta(self, key: str) -> str | None:
        with self._tx() as con:
            data = self._read_source(con, META_ID) or {}
        value = data.get(key)
        return None if value is None else str(value)

    def put_meta(self, key: str, value: str) -> None:
        with self._tx() as con:
            data = self._read_source(con, META_ID) or {"source_id": META_ID}
            data[key] = value
            self._write_source(con, META_ID, data)

    # ------------------------------------------------------------------ eventos
    def put_event(self, e: Event) -> None:
        with self._tx() as con:
            con.execute(
                "INSERT INTO compliance_events (source_id, event_id, event_type, created_at, data) "
                "VALUES (?, ?, ?, ?, ?)",
                (e.source_id, e.event_id, e.event_type, e.created_at, e.model_dump_json()),
            )

    def get_event(self, source_id: str, event_id: str) -> Event | None:
        with self._tx() as con:
            row = con.execute(
                "SELECT data FROM compliance_events WHERE source_id = ? AND event_id = ?",
                (source_id, event_id),
            ).fetchone()
        return Event.model_validate_json(row[0]) if row else None

    def list_events_by_type(self, event_type: str) -> list[Event]:
        with self._tx() as con:
            rows = con.execute(
                "SELECT data FROM compliance_events WHERE event_type = ? "
                "ORDER BY created_at DESC, event_id DESC",
                (event_type,),
            ).fetchall()
        return [Event.model_validate_json(r[0]) for r in rows]

    def list_events_for_source(self, source_id: str) -> list[Event]:
        with self._tx() as con:
            rows = con.execute(
                "SELECT data FROM compliance_events WHERE source_id = ? ORDER BY created_at, event_id",
                (source_id,),
            ).fetchall()
        return [Event.model_validate_json(r[0]) for r in rows]

    def transition_action(
        self,
        source_id: str,
        event_id: str,
        action_id: str,
        to_status: str,
        patch: dict[str, Any],
        expected_status: str = "PENDING_APPROVAL",
    ) -> bool:
        with self._tx() as con:
            row = con.execute(
                "SELECT data FROM compliance_events WHERE source_id = ? AND event_id = ?",
                (source_id, event_id),
            ).fetchone()
            if not row:
                return False
            data = json.loads(row[0])
            for action in data.get("proposed_actions", []):
                if action.get("action_id") == action_id:
                    if action.get("status") != expected_status:
                        return False
                    action.update(patch)
                    action["status"] = to_status
                    con.execute(
                        "UPDATE compliance_events SET data = ? WHERE source_id = ? AND event_id = ?",
                        (json.dumps(data, ensure_ascii=False), source_id, event_id),
                    )
                    return True
            return False

    def set_event_notification(
        self,
        source_id: str,
        event_id: str,
        patch: dict[str, Any],
        expected_status: str,
        expected_attempts: int,
        expected_claimed_at: str | None = None,
    ) -> bool:
        with self._tx() as con:
            row = con.execute(
                "SELECT data FROM compliance_events WHERE source_id = ? AND event_id = ?",
                (source_id, event_id),
            ).fetchone()
            if not row:
                return False
            data = json.loads(row[0])
            current = data.get("notification")
            if not current or current.get("status") != expected_status:
                return False
            if int(current.get("attempts") or 0) != expected_attempts:
                return False
            if expected_claimed_at is not None and current.get("claimed_at") != expected_claimed_at:
                return False
            current.update(patch)
            con.execute(
                "UPDATE compliance_events SET data = ? WHERE source_id = ? AND event_id = ?",
                (json.dumps(data, ensure_ascii=False), source_id, event_id),
            )
            return True

    # --------------------------------------------------------------- revisiones
    def put_check_run(self, run: CheckRun) -> None:
        """Guarda la Revision y borra las de más de 90 días (equivale al TTL de DynamoDB)."""
        cutoff = (utcnow() - timedelta(days=CHECK_RUN_TTL_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self._tx() as con:
            con.execute(
                "INSERT INTO check_runs (run_id, started_at, data) VALUES (?, ?, ?)",
                (run.run_id, run.started_at, run.model_dump_json()),
            )
            con.execute("DELETE FROM check_runs WHERE started_at < ?", (cutoff,))

    def list_check_runs(self, before: str | None = None, limit: int = 200) -> list[CheckRun]:
        """Revisiones de la más reciente a la más antigua, con `started_at` < `before`."""
        with self._tx() as con:
            rows = con.execute(
                "SELECT data FROM check_runs WHERE started_at < ? ORDER BY started_at DESC, run_id DESC LIMIT ?",
                (before or "9999", limit),
            ).fetchall()
        return [CheckRun.model_validate_json(r[0]) for r in rows]

    # ------------------------------------------------------------ reinicio demo
    def delete_source_data(self, source_id: str) -> None:
        with self._tx() as con:
            con.execute("DELETE FROM document_versions WHERE source_id = ?", (source_id,))
            con.execute("DELETE FROM compliance_events WHERE source_id = ?", (source_id,))

    def delete_source(self, source_id: str) -> None:
        """Borra registro, checklist (vive en el registro), versiones y eventos. No toca `__meta__`."""
        if source_id == META_ID:
            raise ValueError("No se puede borrar el registro __meta__")
        with self._tx() as con:
            con.execute("DELETE FROM document_versions WHERE source_id = ?", (source_id,))
            con.execute("DELETE FROM compliance_events WHERE source_id = ?", (source_id,))
            con.execute("DELETE FROM watch_sources WHERE source_id = ?", (source_id,))
