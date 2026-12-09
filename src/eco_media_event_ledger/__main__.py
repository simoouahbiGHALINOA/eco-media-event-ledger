"""Append a sample media lifecycle event and verify the ledger."""

import argparse
import json
import uuid
from datetime import UTC, datetime

from . import MediaEvent, MediaEventLedger


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="media-events.sqlite", help="SQLite database path")
    parser.add_argument("--asset", default="demo-film", help="asset identifier")
    args = parser.parse_args()

    ledger = MediaEventLedger(args.db)
    entry = ledger.append(
        MediaEvent(
            event_id=f"demo-{uuid.uuid4()}",
            asset_id=args.asset,
            event_type="asset_ingested",
            occurred_at=datetime.now(UTC).isoformat(),
            actor="demo-cli",
            payload={"source": "local sample", "format": "video"},
        )
    )
    print(json.dumps(
        {"sequence": entry.sequence, "event_id": entry.event.event_id,
         "digest": entry.digest, "verified": ledger.verify()},
        indent=2,
    ))


if __name__ == "__main__":
    main()
