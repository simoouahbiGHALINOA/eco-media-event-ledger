"""Validated, append-only SQLite ledger for media production events."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

EventType = Literal[
    "asset_created",
    "asset_ingested",
    "metadata_updated",
    "review_requested",
    "approved",
    "published",
    "archived",
]
_EVENT_TYPES = {
    "asset_created",
    "asset_ingested",
    "metadata_updated",
    "review_requested",
    "approved",
    "published",
    "archived",
}
_GENESIS_DIGEST = "0" * 64


@dataclass(frozen=True)
class MediaEvent:
    """A validated event in an asset's production and publication lifecycle."""

    event_id: str
    asset_id: str
    event_type: EventType
    occurred_at: str
    actor: str
    payload: dict[str, object]

    def __post_init__(self) -> None:
        for field_name in ("event_id", "asset_id", "actor"):
            value = getattr(self, field_name)
            if not isinstance(value, str):
                raise TypeError(f"{field_name} must be a string")
            if not value.strip():
                raise ValueError(f"{field_name} must not be empty")
        if self.event_type not in _EVENT_TYPES:
            raise ValueError(f"unsupported event_type: {self.event_type}")
        object.__setattr__(self, "occurred_at", _normalize_timestamp(self.occurred_at))
        if not isinstance(self.payload, dict):
            raise TypeError("payload must be a JSON object")
        if any(not isinstance(key, str) for key in self.payload):
            raise ValueError("payload keys must be strings")
        try:
            json.dumps(self.payload, sort_keys=True, allow_nan=False)
        except (TypeError, ValueError) as error:
            raise ValueError("payload must contain only finite JSON values") from error

    def to_dict(self) -> dict[str, object]:
        return {
            "event_id": self.event_id,
            "asset_id": self.asset_id,
            "event_type": self.event_type,
            "occurred_at": self.occurred_at,
            "actor": self.actor,
            "payload": self.payload,
        }


@dataclass(frozen=True)
class LedgerEntry:
    sequence: int
    event: MediaEvent
    previous_digest: str
    digest: str


class MediaEventLedger:
    """Persistent append-only event ledger with a verifiable SHA-256 chain."""

    def __init__(self, database: str | Path) -> None:
        self.database = str(database)
        with closing(self._connect()) as connection, connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS events (
                    sequence INTEGER PRIMARY KEY,
                    event_id TEXT NOT NULL UNIQUE,
                    asset_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    previous_digest TEXT NOT NULL,
                    digest TEXT NOT NULL UNIQUE
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS events_by_asset ON events(asset_id, sequence)"
            )
            connection.execute(
                """
                CREATE TRIGGER IF NOT EXISTS events_no_update
                BEFORE UPDATE ON events
                BEGIN SELECT RAISE(ABORT, 'ledger events are append-only'); END
                """
            )
            connection.execute(
                """
                CREATE TRIGGER IF NOT EXISTS events_no_delete
                BEFORE DELETE ON events
                BEGIN SELECT RAISE(ABORT, 'ledger events are append-only'); END
                """
            )

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    def append(self, event: MediaEvent) -> LedgerEntry:
        """Validate and append an event atomically, assigning its sequence and digest."""
        if not isinstance(event, MediaEvent):
            raise TypeError("event must be a MediaEvent")
        encoded = _canonical_json(event.to_dict())
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            latest = connection.execute(
                "SELECT sequence, digest FROM events ORDER BY sequence DESC LIMIT 1"
            ).fetchone()
            sequence = 1 if latest is None else int(latest["sequence"]) + 1
            previous_digest = _GENESIS_DIGEST if latest is None else latest["digest"]
            digest = _event_digest(sequence, previous_digest, encoded)
            connection.execute(
                """
                INSERT INTO events
                    (sequence, event_id, asset_id, event_type, occurred_at, actor,
                     payload, previous_digest, digest)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sequence,
                    event.event_id,
                    event.asset_id,
                    event.event_type,
                    event.occurred_at,
                    event.actor,
                    _canonical_json(event.payload),
                    previous_digest,
                    digest,
                ),
            )
        return LedgerEntry(sequence, event, previous_digest, digest)

    def events(self, asset_id: str | None = None) -> list[LedgerEntry]:
        """Read entries in sequence order, optionally restricted to one asset."""
        with closing(self._connect()) as connection, connection:
            if asset_id is None:
                rows = connection.execute("SELECT * FROM events ORDER BY sequence").fetchall()
            else:
                rows = connection.execute(
                    "SELECT * FROM events WHERE asset_id = ? ORDER BY sequence", (asset_id,)
                ).fetchall()
        return [_entry_from_row(row) for row in rows]

    def verify(self) -> bool:
        """Validate SQLite structure and recompute every ordered event digest."""
        try:
            with closing(self._connect()) as connection, connection:
                integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
                if integrity != "ok":
                    return False
                rows = connection.execute("SELECT * FROM events ORDER BY sequence").fetchall()
            previous_digest = _GENESIS_DIGEST
            for expected_sequence, row in enumerate(rows, start=1):
                if row["sequence"] != expected_sequence:
                    return False
                if row["previous_digest"] != previous_digest:
                    return False
                event_data = {
                    "event_id": row["event_id"],
                    "asset_id": row["asset_id"],
                    "event_type": row["event_type"],
                    "occurred_at": row["occurred_at"],
                    "actor": row["actor"],
                    "payload": json.loads(row["payload"]),
                }
                event = MediaEvent(**event_data)
                encoded = _canonical_json(event.to_dict())
                if row["occurred_at"] != event.occurred_at:
                    return False
                calculated = _event_digest(expected_sequence, previous_digest, encoded)
                if row["digest"] != calculated:
                    return False
                previous_digest = calculated
            return True
        except (KeyError, TypeError, ValueError, json.JSONDecodeError, sqlite3.Error):
            return False


def _normalize_timestamp(value: str) -> str:
    if not isinstance(value, str):
        raise TypeError("occurred_at must be an ISO 8601 timestamp string")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as error:
        raise ValueError("occurred_at must be an ISO 8601 timestamp") from error
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("occurred_at must include a timezone")
    return parsed.astimezone(UTC).isoformat(timespec="microseconds")


def _canonical_json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False)


def _event_digest(sequence: int, previous_digest: str, encoded_event: str) -> str:
    message = f"{sequence}:{previous_digest}:{encoded_event}".encode()
    return hashlib.sha256(message).hexdigest()


def _entry_from_row(row: sqlite3.Row) -> LedgerEntry:
    event = MediaEvent(
        event_id=row["event_id"],
        asset_id=row["asset_id"],
        event_type=row["event_type"],
        occurred_at=row["occurred_at"],
        actor=row["actor"],
        payload=json.loads(row["payload"]),
    )
    return LedgerEntry(row["sequence"], event, row["previous_digest"], row["digest"])


__all__ = ["EventType", "LedgerEntry", "MediaEvent", "MediaEventLedger"]
