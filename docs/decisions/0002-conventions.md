# 0002 Data conventions

Status: adopted for Week 1 (plan R2.8, R6).

## Identifiers
- Primary keys are UUIDv7 strings (36 chars, time-ordered). Python 3.12 has no `uuid.uuid7`, so `app.core.ids.uuid7()`
  implements RFC 9562 (48-bit Unix ms timestamp, version 7, variant 10, random tail).
- Stored as `TEXT` in SQLite. No integer autoincrement keys, so rows can later move to Postgres without remapping.

## Workspace
- Every top-level table has `workspace_id TEXT NOT NULL DEFAULT 'local'`. V1 never sets anything else.

## Paths
- The database stores paths **relative to a storage root**, never absolute paths, through a `StorageBackend`
  interface (`LocalStorage` in V1).
- Source footage is the exception: it stays where the owner keeps it and is referenced read-only by absolute path in
  `source_videos.original_path`, together with its SHA-256. The app never writes to it. A changed hash on re-ingest
  means a new source, not an update.
- Code uses `pathlib` only. Paths with spaces are tested.

## Time and money
- Timestamps are UTC ISO-8601 strings with a `Z` suffix. Media times are float seconds.
- Money is an integer in minor units plus an ISO 4217 currency code.

## JSON columns
- Every JSON document stored in a column or file carries `schema_version` and is parsed by its Pydantic model on read
  and write.

## SQLAlchemy only
- No SQLite-specific SQL in application code. The one exception is the audit trigger in the migration (see 0003),
  which has a Postgres equivalent noted there.
