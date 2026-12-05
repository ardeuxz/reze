# Desktop UI: assessment and plan (for approval)

Date: 2026-11-29. Status: **approved by the owner** (with 9:16 first, bundled OFL fonts, manual B-roll only).
Stages 0, 2, 5 and a basic 4 are done (see `dev-log.md`). Next: Activity polish, 3a (compare), editable settings,
then 3b with the Week 2 backend.

## Status update — 2026-12-01

The plan below is a historical assessment from Nov 29. Since then, the Week 2 clip/revision/render backend landed, and
the editor, render list, campaign checks, export package, editing preferences, and first explicit video-clipping skill
were added. The `short_form_editor` skill definition is also registered in Operator; its prompt is exposed there for
review. See the latest entry in `dev-log.md` for current verification and remaining limitations.

## 1. Assessment of the existing application

| Area | What exists now |
| --- | --- |
| Backend | One FastAPI app (`backend/app/main.py`) on 127.0.0.1:8765, started by uvicorn. On Windows it shows as two python processes (venv launcher + interpreter); it is one backend. |
| Frontend | React 19 + TypeScript + Vite + Tailwind 4 + TanStack Query + React Router, dev server on 127.0.0.1:5173 proxying `/api`. Four pages: Projects, Project (add footage, jobs), Review (player, candidates, times, hooks, evidence, history, paste-in bridge), Evaluation (blind picks, hit rate). No sidebar, no design system beyond a few CSS classes. |
| API | 26 endpoints under `/api/v1`: system status, projects, sources (add, analyze, proxy video, transcript, transcription config), discover, candidates (list, edit, hooks, audit), jobs (list, get, cancel, resume, prioritize), paste-in bridge, evaluations. Error shape `{code, message, detail}`. OpenAPI at `/docs`. |
| Jobs | One worker thread in the backend process; step-by-step scheduling, priorities, wait-for-RAM, chunked checkpointed transcription, resumable after restart. Job types: `analyze`, `discover`. |
| Database | One SQLite file `data/clipper.db` (WAL), Alembic migrations 0001-0002. Tables: projects, source_videos, transcripts, transcript_segments, candidates, candidate_evidence, hook_options, decision_events (append-only), config_snapshots, runs, ai_calls, evaluation_sessions, human_reference_moments, jobs. |
| Rendering | **None yet.** Only proxies (720p preview MP4). No clips, clip revisions, captions, crop, renders or exports: these are Week 2-3 in the approved plan. |
| Launch | `scripts/dev.ps1` (two console windows, Enter to stop). Not yet run by the owner. No desktop shortcut. |
| Running now | Backend and Vite dev server, started from this session for testing. No active jobs (0 queued/running/waiting). Two projects in the database. |
| Uncommitted | The RAM-aware scheduler (migration 0002, runner, chunking, UI tweaks). Should be committed before UI work starts. |

## 2. Proposed UI architecture

Extend the existing frontend; no new framework, no second backend, no second database.

- **App shell:** persistent left sidebar (sections below) + main workspace + a slim activity strip at the bottom of the
  sidebar showing the current job (step, progress only when the backend reports it, "waiting for RAM" reason).
- **Design system:** a small set of tokens and components in `frontend/src/ui/` (Button, IconButton, Input, Select,
  Dialog, Tooltip, Table, Badge, EmptyState, ErrorState, Skeleton, Timeline). Dark charcoal surfaces, 1px neutral
  borders, one restrained accent (amber, already in use), 13-14 px base text, tight 4/8 px spacing scale, small radii.
  Icons: `lucide-react` (one dependency, ~tree-shaken, MIT).
- **Data:** TanStack Query for all server state (already used). No client-side copies of business logic: scores,
  candidates, renders all come from the backend.
- **"Desktop" without Tauri yet:** for daily use the backend serves the **built** frontend (`frontend/dist`) as static
  files, so only one process runs (no Node, saves ~150-250 MB RAM). The launcher opens it in Microsoft Edge
  **app mode** (`msedge --app=http://127.0.0.1:8765`): its own window and taskbar icon, no browser tabs or address bar.
  Vite stays for development only. Tauri can wrap the same build later.
- **Single instance:** the launcher checks `/api/v1/system/health` and a lock file before starting the backend, so a
  second backend (and a second job worker) can never start.
- **Closing the window does not stop jobs:** the backend keeps running; a "Stop Clipper Agent" shortcut stops it
  cleanly (process tree, so no orphaned FFmpeg). Jobs are resumable either way.

## 3. Navigation and pages

| Sidebar | Page | Contents |
| --- | --- | --- |
| Dashboard | `/` | Recent projects, counts (sources, candidates, accepted, exports), active jobs, recent activity from `decision_events`, quick actions (new project, add footage). |
| Projects | `/projects`, `/projects/:id` | List (search, lazy loading), create, rename, archive. Project: sources with metadata, job status per source, processing history, "Do first", resume. |
| Discovery | `/projects/:id/sources/:sid` | Today's Review page, restyled: candidate list with hook, times, duration, excerpt, reasoning, score, confidence, compliance badge ("not checked" until Week 3); approve/reject; edit times; compare two candidates side by side; "original recommendation" view (machine values vs edits); history. |
| Editor | `/clips/:id` | Week 2: preview, timeline with in/out handles, aspect (9:16 first), captions (text, style preset, position), crop/framing with manual override, audio (gain, loudness target), undo/redo backed by clip revisions. |
| Renders | `/renders` | Week 2: render queue, progress, previews, presets (TikTok, Instagram Reels, Facebook Reels), output folder, previous renders, errors and retry. |
| Activity | `/activity` | Current job and step, engine/model, CPU/RAM/GPU, warnings, errors, job history, cancel/resume/prioritize, backend log tail. |
| Settings | `/settings` | Whisper model and compute, language default, chunk size, RAM limits, CPU priority, FFmpeg path check, storage location and disk use, AI provider (paste-in now; API providers later, keys write-only), appearance, diagnostics. |
| Evaluation | `/evaluations/:id` | Existing blind protocol page, kept (needed for the Week 1 gate and the R5 scorecard). |

Keyboard shortcuts (review and editor): J/K previous/next candidate, Space play/pause, A approve, R reject,
I/O set in/out, Ctrl+Z/Ctrl+Shift+Z undo/redo (editor). Confirmation dialogs for reject-all, delete, archive.

## 4. Mapping: existing API → UI

| UI feature | Endpoint | State |
| --- | --- | --- |
| Project list, create, detail | `GET/POST /projects`, `GET /projects/{id}` | exists |
| Import footage, metadata | `POST /projects/{id}/sources`, `GET /sources/{id}` | exists |
| Start/re-run analysis | `POST /sources/{id}/analyze`, `POST /projects/{id}/discover` | exists |
| Language and hotwords per source | `PUT /sources/{id}/transcription-config` | exists |
| Preview video | `GET /sources/{id}/proxy` | exists (needs HTTP range check for seeking, see section 7) |
| Transcript excerpt | `GET /sources/{id}/transcript?start&end` | exists |
| Candidates, approve/reject, times, hook | `GET /projects/{id}/candidates`, `PATCH /candidates/{id}`, `POST /candidates/{id}/hooks` | exists |
| Original recommendation and history | `GET /candidates/{id}/audit` (+ machine `start_s/end_s` kept on the row) | exists |
| Jobs: list, cancel, resume, prioritize | `/jobs...` | exists |
| RAM, disk, FFmpeg, queue | `GET /system/status` | exists (no CPU/GPU utilisation yet) |
| Paste-in re-ranking | `/ai/bridge/prompt`, `/ai/bridge/response` | exists |
| Blind evaluation, hit rate | `/evaluations...` | exists |

## 5. Missing backend capabilities

Small (Stage 2-4, can be built now):
1. `GET /dashboard` with real counts and recent activity (from existing tables; no placeholders).
2. `PATCH /projects/{id}` (rename, archive). Archive instead of delete; source files are never touched.
3. Project history: events for a project's sources and candidates (`decision_events` + `jobs`).
4. `GET /system/metrics`: CPU %, RAM, GPU utilisation and memory (psutil + nvidia-smi), sampled on request.
5. `GET /system/logs?tail=` from a rotating log file (backend currently logs to the console only), with secrets
   redacted.
6. `GET/PUT /settings` for a whitelisted set of keys, stored in `config/settings.yaml`; API keys write-only in `.env`,
   never returned to the UI or logged.
7. `GET /system/health` and static serving of `frontend/dist` (for the launcher).

Large (= approved Weeks 2-3; the UI pages for these are built together with them, not before):
8. Clips and immutable `clip_revisions` with an edit decision list (times, crop path, captions, style, audio).
9. Caption track builder (word timing, line wrapping, safe areas, emphasis) and style presets.
10. Face-aware crop (MediaPipe) with manual override; aspect ratio handling.
11. Render jobs: FFmpeg + ASS drafts, x264 finals, Remotion behind `render_composition(spec)`; render queue uses the
    existing job runner and its RAM limits (renders: 5 GB).
12. Export presets and export bundle (video, SRT, report, metadata); output folder setting. No publishing.
13. Assets table (B-roll, fonts, music) with licence field; manual B-roll from the owner's folder only.
14. Compliance reports per clip revision (Week 3); the UI shows "not checked" until then.

Scope differences from the approved plan, needing the owner's decision:
- **Square and landscape output:** the plan is 9:16 only. Proposal: 9:16 in Week 2, the others as extra presets later.
- **Font selection:** proposal: choose among bundled OFL fonts (Inter, Manrope, Space Grotesk) per style, not any
  system font (licensing, R6).
- **B-roll controls:** automatic B-roll is deferred in the plan; manual insertion from your own folder fits Week 2-3.

## 6. Staged implementation plan

| Stage | Work | Depends on | Size |
| --- | --- | --- | --- |
| 0 | Commit the scheduler work. | - | minutes |
| 1 | This document. | - | done |
| 2 | Shell: sidebar, design system, Dashboard (+ `/dashboard`), Projects (rename/archive, history), existing Review and Evaluation pages moved into the shell and restyled. | backend items 1-3 | ~1-2 days |
| 5 (moved up) | Launcher: backend serves the built UI, single-instance check, Edge app-mode window, desktop shortcuts (Start / Stop), startup error page, log file. | item 7 | ~0.5 day |
| 4 | Activity page and sidebar activity strip; metrics and logs. | items 4-5 | ~0.5-1 day |
| 3a | Discovery upgrades on existing data: compare, original recommendation, keyboard shortcuts. | - | ~0.5 day |
| 3b | Editor and Renders/Exports, together with the Week 2 backend (items 8-12). | Week 1 gate | Week 2 |
| Settings | Read-only diagnostics first, then editable whitelisted settings. | item 6 | ~0.5 day |
| 6 | QA: full workflow, error paths, restart with a job running, performance while transcribing. | each stage | ongoing |

Stages 2, 5, 4 and 3a are a reshaping of what already works plus small endpoints. Stage 3b is the real Week 2 work and
follows the plan's exit gates (R7): the Week 1 hit-rate gate is still open and needs the owner's blind picks.

## 7. Risks to the running agent and data

| Risk | Mitigation |
| --- | --- |
| **Two backends at once** would start two job workers that can pick the same job (no row-level claim). | Launcher single-instance check (health endpoint + lock file); the backend refuses to start its worker if the lock is held. Add an atomic claim (`UPDATE ... WHERE status=...`) as a second guard. |
| Restarting the backend during a job | Steps are resumable and transcription is checkpointed per chunk; the in-flight step restarts. Stop via process-tree kill so FFmpeg is not orphaned. Avoid restarts while a job runs; the launcher shows a warning. |
| Migrations run on start-up against the live database | Copy `clipper.db` to `data/backups/` before applying a new migration. |
| UI memory and GPU use | One `<video>` element per page, 720p proxies, unload on navigation; lists paginated; no WebGL, no heavy animation libraries. Edge app mode uses less memory than Electron. |
| Video seeking in previews | Verify the proxy endpoint supports HTTP range requests (needed to scrub); fix if not. |
| Scope creep (editor features, aspect ratios, B-roll) delaying a working end-to-end clip | Build the editor only as far as Week 2's acceptance test needs; extras go to the cut list (R7). |
| Servers started from this Claude session stop when the session ends | The launcher replaces them for daily use. |
| Remotion licence | Unchanged: behind `render_composition`; FFmpeg/ASS drafts first. |

Model note: routine pieces of the work can be delegated to a Sonnet subagent if the owner wants; this session cannot
switch its own model.
