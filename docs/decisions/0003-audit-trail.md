# 0003 Audit trail

Status: adopted for Week 1 (plan R2.1-R2.4, R3).

## decision_events (append-only)
Columns: `id, workspace_id, run_id, entity_type, entity_id, event_type, actor, actor_detail, before, after, reason,
created_at`. `actor` is one of `ai`, `heuristic`, `human`, `system`. `before`/`after` are JSON snapshots of the
changed fields only.

Enforcement, in the migration:

```sql
CREATE TRIGGER decision_events_no_update BEFORE UPDATE ON decision_events
BEGIN SELECT RAISE(ABORT, 'decision_events is append-only'); END;
CREATE TRIGGER decision_events_no_delete BEFORE DELETE ON decision_events
BEGIN SELECT RAISE(ABORT, 'decision_events is append-only'); END;
```

Postgres equivalent later: a `BEFORE UPDATE OR DELETE` trigger function that raises, or revoking UPDATE/DELETE.

## One write path
All writes to audited entities (transcripts, candidates, hook options, evidence, reference moments; clips and
compliance from Week 2-3) go through `app.db.audit.AuditedSession` helpers that insert the row change and the event in
the **same transaction**. A test scans for direct `session.add`/attribute writes on audited models outside that module.

## Runs and config snapshots
- `runs`: one row per pipeline run with app commit, FFmpeg version, Whisper model, AI provider/model and params.
- `config_snapshots`: content stored by SHA-256 (`kind`: profile, style, prompt, campaign_rules, transcription).
  Inserting an existing hash is a no-op. Entities reference snapshot hashes, so editing a YAML file later never
  rewrites how an old result was made.

## Clip revisions (Week 2)
Immutable numbered revisions; renders, compliance and publications point at a revision. Table created when the first
clip code lands, not earlier.

## Replay test
A test rebuilds a candidate's history from `decision_events` alone and checks it equals the current row.
