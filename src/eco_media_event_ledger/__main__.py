"""Run a synthetic publication ledger example."""

import gc
import os
from tempfile import mkstemp

from . import EcoMediaEventLedgerStore


def main() -> None:
    descriptor, database = mkstemp(suffix=".sqlite")
    os.close(descriptor)
    try:
        store = EcoMediaEventLedgerStore(database)
        record = store.append({"kind": "publication", "status": "active"})
        print(record)
        print(f"verified={store.verify()}")
    finally:
        gc.collect()
        if os.path.exists(database):
            os.unlink(database)


if __name__ == "__main__":
    main()
