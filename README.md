# eco-media-event-ledger

An append-only SQLite event ledger for media assets and their production lifecycle. Every validated
event is assigned a sequence number and linked to its predecessor with a SHA-256 digest.

## Install and run

Requires Python 3.11 or newer.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m eco_media_event_ledger --db media.sqlite --asset film-42
```

The CLI appends a sample ingest event and verifies the complete ledger. Library users construct a
`MediaEvent` with a unique event ID, asset ID, supported lifecycle event type, timezone-aware ISO
8601 timestamp, actor, and JSON-object payload, then call `MediaEventLedger.append(event)`.
`events(asset_id=...)` reads entries in global sequence order; `verify()` checks SQLite integrity,
sequence continuity, event validity, and the complete digest chain.

Supported event types are `asset_created`, `asset_ingested`, `metadata_updated`, `review_requested`,
`approved`, `published`, and `archived`. The database prevents updates and deletions at the SQL
level; duplicate event IDs are rejected.

## Development

```powershell
python -m unittest discover -s tests -v
ruff check .
python -m compileall -q src tests
python -m pip wheel --no-deps . -w dist
```

See [architecture](docs/architecture.md) for validation, persistence, and integrity guarantees.
