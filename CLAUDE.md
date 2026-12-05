# Clipper Agent: project instructions for Claude Code

Target machine: Windows laptop, RTX 4050 (6 GB VRAM), 16 GB RAM, 512 GB SSD.
Goal: a local-first AI short-form clipping and production tool for sponsored campaigns (Whop and similar),
personal tool first, commercial product later. Full detail: `docs/MASTER_BRIEF.md` (original brief) and
`docs/PLAN.md` (approved implementation plan with Revision 1). The plan wins where it differs from the brief.

## Current status

- Plan and Revision 1: approved.
- Week 0: report approved 2026-11-29 (`docs/week0-report.md`, settings in `docs/decisions/0001-week0-settings.md`).
  The Week 0 kit lives in `C:\clipper-week0`, outside this repo.
- **Week 1 (foundation) is in progress** in this repository. Week 2 work waits for the Week 1 exit gate (plan R5).
- Audience: US first. English results drive defaults; Taglish is a secondary check; Cebuano is out of scope.

## Week 0 task (completed, kept for reference)

1. Read `docs/PLAN.md` sections "Week 0 runbook and sample checklist" and "Revision 1" (R4, R5, R7).
2. Run `week0/inspect_env.ps1` and report the GPU, VRAM, RAM, disk, Python, Node, FFmpeg, NVENC and Git findings.
   Fix nothing silently: list every Windows compatibility problem you find (CUDA libraries, Python version, long paths, PATH).
3. Run `week0/run_week0.ps1` (quick pass first). Check each benchmark's output for errors, not only the summary.
   If a script has a bug, fix it, say what you changed, and rerun.
4. Do not assume the earlier hardware estimates in the plan. Use only measured results.
5. Help the owner prepare samples (`week0/samples/README.txt`) and run `week0/score_wer.py` on references.
6. Write the Phase 4 report (see below) and stop. Wait for approval.

### Phase 4 report must contain
Actual environment findings, benchmark results, recommended model sizes and configurations (using the decision rules
in the plan), dependency installation plan, known limitations, and any architecture or schedule changes.
State measured numbers with units and sample sizes. Say what was not tested.

## Approved decisions

1. `intelligence/` lives inside the backend Python package (`backend/engines/...`), one Python environment.
2. Job runner: worker threads plus a `jobs` table in SQLite, with a resource lock (one heavy GPU task at a time). No Celery or Redis.
3. AI default: heuristic mode and the paste-in bridge. Anthropic and OpenAI-compatible providers are optional and configurable. Never assume API credits.
4. Remotion stays behind a `render_composition(spec)` interface, with an FFmpeg and ASS fallback renderer for drafts.
5. Deferred: OCR, speaker diarization, gameplay event detection, automatic B-roll, automatic SFX, beat sync, learned scoring.
6. The four-week target stays, but working, tested functionality comes before the calendar. Each week has an exit gate. Week 4 takes no new features.
7. Preserve: audit trail, performance tracking from day one, compliance gate, mixed-footage testing (real gaming and documentary samples).

Central priority: a reliable end-to-end workflow: import footage, discover moments, review and edit candidates,
render a polished vertical clip, export it. Everything else supports that.

## Engineering rules (mandatory)

- Never overwrite or modify source footage. Keep raw media out of Git. Never commit API keys, campaign credentials, private footage or analytics.
- The AI never runs shell or FFmpeg commands. It returns data validated by Pydantic. Fixed code builds commands.
- Separate AI reasoning from deterministic media processing. Validate all AI output. Retry twice, then flag for a human.
- Jobs are resumable and cached by input hash. Log failures. Track time and resource use. Generate drafts before expensive final renders.
- Never fabricate campaign requirements or performance statistics. Unknown requirements are flagged, not invented.
- Never publish to or interact with platform accounts. No scraping or crawling. Exception (owner, 2026-12-05):
  Autopilot may download the single video the owner pastes, via yt-dlp, no login, no playlists. Performance data comes from manual entry, CSV and official exports.
- A critical compliance issue blocks export until a human decides. The editorial score never overrides compliance.
- Audit trail: append-only `decision_events`, immutable `clip_revisions`, config snapshots by content hash. See Revision 1 R2 and R3.
- Do not run Whisper, renders and other heavy GPU tasks at the same time. Respect 6 GB VRAM and 16 GB RAM.
- Simple and reliable beats clever. Do not create empty modules.
- Document licensing for each major dependency. Note anything that could block commercial use (plan section R6).
- Keep a development log in `docs/dev-log.md`. Test every major module.
- Say plainly what you did not verify. Do not claim success without running the command and reading the output.

## Windows notes

Use `pathlib`, test paths with spaces, keep the project outside OneDrive, kill process trees on job cancel,
run benchmarks on AC power in the high-performance mode. Python 3.12 is the target (mediapipe wheel support).

## Working style for this owner

Direct and practical. Short summaries, no padding. Ask before big architectural commitments. Report problems early.
