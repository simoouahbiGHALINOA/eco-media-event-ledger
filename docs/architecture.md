# Architecture

## Domain and validation

`MediaEvent` is an immutable event envelope for an asset lifecycle. Required identity and actor
fields cannot be blank; event types are restricted to the documented media lifecycle; timestamps
must include a timezone and are normalized to UTC; payloads must be JSON objects containing only
finite JSON values. Event IDs are unique.

## Persistence and integrity

`MediaEventLedger` stores canonical JSON in SQLite. An atomic `BEGIN IMMEDIATE` transaction assigns
a monotonically increasing sequence and computes SHA-256 over the sequence, prior digest, and event
body. Database triggers reject all updates and deletes. The public `verify()` operation runs
SQLite's integrity check and validates event shape, UTC timestamps, contiguous sequence numbers,
predecessor links, and every digest. Ledger entries can be read globally or filtered by asset while
retaining global sequence numbers.

## Boundaries

The implementation depends only on Python's standard library and SQLite. It is intended for a local
or single-writer service; it does not claim distributed consensus, encryption at rest, key
management, or protection from an operator who can alter the database schema and rewrite the chain.
The static Pages site contains documentation only.
