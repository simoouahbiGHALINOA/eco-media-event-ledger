import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from eco_media_event_ledger import MediaEvent, MediaEventLedger


class MediaEventLedgerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.database = Path(self.directory.name) / "media.sqlite"
        self.ledger = MediaEventLedger(self.database)

    def tearDown(self) -> None:
        self.directory.cleanup()

    def event(self, event_id: str, event_type: str = "asset_created") -> MediaEvent:
        return MediaEvent(
            event_id=event_id,
            asset_id="asset-17",
            event_type=event_type,
            occurred_at="2025-03-01T10:30:00+02:00",
            actor="editor@example.test",
            payload={"title": "Short film", "labels": ["festival", "draft"]},
        )

    def test_append_persists_ordered_hash_chain(self) -> None:
        first = self.ledger.append(self.event("evt-1"))
        second = self.ledger.append(self.event("evt-2", "review_requested"))
        reopened = MediaEventLedger(self.database)
        entries = reopened.events()
        self.assertEqual([1, 2], [entry.sequence for entry in entries])
        self.assertEqual(first.digest, second.previous_digest)
        self.assertEqual("2025-03-01T08:30:00.000000+00:00", entries[0].event.occurred_at)
        self.assertTrue(reopened.verify())

    def test_asset_filter_preserves_ledger_order(self) -> None:
        self.ledger.append(self.event("evt-1"))
        self.ledger.append(
            MediaEvent("evt-other", "asset-2", "asset_ingested",
                       "2025-03-01T08:30:00Z", "ingest-bot", {})
        )
        self.ledger.append(self.event("evt-3", "published"))
        self.assertEqual([1, 3], [entry.sequence for entry in self.ledger.events("asset-17")])

    def test_validation_rejects_bad_lifecycle_fields_and_timestamps(self) -> None:
        with self.assertRaises(ValueError):
            MediaEvent("", "asset-1", "published", "2025-03-01T00:00:00Z", "editor", {})
        with self.assertRaises(ValueError):
            MediaEvent("evt", "asset-1", "unknown", "2025-03-01T00:00:00Z", "editor", {})
        with self.assertRaises(ValueError):
            MediaEvent("evt", "asset-1", "published", "2025-03-01T00:00:00", "editor", {})
        with self.assertRaises(ValueError):
            MediaEvent("evt", "asset-1", "published", "not-a-date", "editor", {})
        with self.assertRaises(ValueError):
            MediaEvent("evt", "asset-1", "published", "2025-03-01T00:00:00Z", "editor", {"x": float("nan")})

    def test_database_triggers_reject_mutation_and_verifier_detects_tampering(self) -> None:
        self.ledger.append(self.event("evt-1"))
        with closing(sqlite3.connect(self.database)) as connection, connection:
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("UPDATE events SET actor = 'intruder'")
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("DELETE FROM events")
            connection.execute("DROP TRIGGER events_no_update")
            connection.execute("UPDATE events SET payload = '{}'")
        self.assertFalse(self.ledger.verify())

    def test_duplicate_event_ids_do_not_append(self) -> None:
        self.ledger.append(self.event("evt-1"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.ledger.append(self.event("evt-1", "published"))
        self.assertEqual(1, len(self.ledger.events()))
        self.assertTrue(self.ledger.verify())


if __name__ == "__main__":
    unittest.main()
