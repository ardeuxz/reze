# Reze architecture

How the code is organised today. Planned work is marked as planned. For the reasons behind each choice see
`docs/PLAN.md` and `docs/decisions/`.

## Shape

One local process tree on one Windows machine:

- **Backend**: Python 3.12, FastAPI on `127.0.0.1:8765` (`backend/app/main.py`). It also serves the built UI.
- **Frontend**: React 19 + Vite + Tailwind (`frontend/`), a single-page app that only talks to the backend API.
- **Companion**: a small tkinter window (`backend/app/companion.py`) that polls the backend and shows the mascot's pose
  for the current job state.
- **Launcher**: `scripts/clipper.ps1` starts the backend (only one instance), rebuilds the UI when its source changed,
  starts the companion and opens the app window. It stops all of them, including any FFmpeg child processes.

Nothing listens on a public interface, and no cloud AI service is called.

```mermaid
flowchart LR
  UI[React UI] -->|HTTP /api/v1| API[FastAPI routers<br/>app/api]
  Comp[tkinter companion] -->|/companion/status| API
  API --> Audit[audit layer<br/>app/db/audit.py]
  Audit --> DB[(SQLite<br/>data/clipper.db)]
  API -->|enqueue| Jobs[(jobs table)]
  Runner[Job runner<br/>1 worker thread] --> Jobs
  Runner --> Ingest[engines/ingest<br/>ffprobe, FFmpeg]
  Runner --> ASR[engines/analysis<br/>faster-whisper, CUDA]
  Runner --> Intel[engines/intelligence<br/>moments, hooks, niche]
  Runner --> Edit[engines/editing<br/>crop, captions, burned text]
  Runner --> Render[app/jobs/render.py<br/>FFmpeg + ASS]
  Runner --> DL[yt-dlp<br/>one pasted URL]
  API --> Brief[app/operator<br/>brief PDF + Windows OCR]
  API -.optional.-> Ollama[Ollama on localhost]
  API -.copy/paste.-> Bridge[paste-in AI bridge]
```

## Backend layout

| Path | Role |
|---|---|
| `app/api/` | HTTP routers: projects and sources (`routes.py`), clips, revisions, renders and compliance (`clips.py`), `autopilot.py`, `operator.py`, `research.py`, `workspace.py`, `mascot.py` |
| `app/core/` | settings (`config.py`), storage paths, RAM checks (`resources.py`), `nvidia-smi` readings (`gpu.py`), single-instance lock (`instance.py`), external tool paths |
| `app/db/` | SQLAlchemy models, Alembic migrations (`migrations/versions/0001`–`0007`), the audited write path (`audit.py`) |
| `app/jobs/` | job runner, pipeline definitions (`pipelines.py`), render job (`render.py`) |
| `app/operator/` | campaign brief analysis, OCR, local chat planner, Markdown memory notes, editing preferences, skill registry, link downloads |
| `engines/ingest` | probe, audio extraction, proxy commands |
| `engines/analysis` | Whisper transcription with word timestamps and low-confidence flags |
| `engines/intelligence` | moment scoring, hook writing, niche detection and presets, scoring profiles |
| `engines/editing` | face-aware crop, ASS captions, burned-in text detection |
| `engines/ai` | paste-in bridge: prompt builder and validator for replies |
| `engines/evaluation` | selection hit rate against reference picks you make before seeing results |

## Jobs

`app/jobs/runner.py` runs **one worker thread** over a `jobs` table in SQLite. A job is a list of named steps.
Each pass the worker runs one step of the highest-priority, oldest job that can move forward, so steps are resumable
and a crash loses at most one step.

- Steps marked `heavy` (transcription, renders) hold a single lock, so Whisper and FFmpeg encodes never run together.
- Before a heavy step the runner checks free RAM (`transcribe_min_free_ram_gb` = 3, `ffmpeg_render_min_free_ram_gb`
  = 1.5, default `min_free_ram_gb` = 5). Without enough RAM the job goes to `waiting`, not `failed`, and continues by
  itself later.
- Transcription runs in 10-minute chunks with checkpoints, and pauses if RAM falls below 1 GB.
- Jobs run at below-normal CPU priority. Cancel kills the whole FFmpeg process tree.

Pipelines (`app/jobs/pipelines.py`):

| Pipeline | Steps |
|---|---|
| `analyze` | probe → audio → proxy → transcribe (heavy) → discover |
| `discover` | discover only (re-score with a new profile) |
| `prepare_drafts` | `analyze` → prepare_drafts → one heavy draft render per clip (up to 10) |
| `fetch_link` | download one pasted URL with yt-dlp, register it as a source, queue `prepare_drafts` |
| render (`render.py`) | frame (face crop, cached) → render (heavy) → check (ffprobe + EBU R128 loudness) |

## Moment finding (no model)

`engines/intelligence/moments.py` is deterministic:

1. Split the word-timed transcript into sentences (punctuation or a pause ≥ `sentence_gap_s`).
2. Every run of whole sentences that fits a target length (`punchline` 8–25 s, `segment` 40–120 s) is a window.
3. Score each window on 0–1 features (hook, completeness, payoff, Q&A pair, density, specificity, dead air,
   duration fit, campaign fit) weighted by `profiles/default.yaml`.
4. Keep the best non-overlapping windows. Each pick stores a rationale, the word ranges used as evidence and hook
   options. The candidate records the content hash of the profile, so a score can always be traced to its weights.

Speechless gaming trailers use `visual_moments.py` instead. Hooks (`hook_writer.py`) come from templates that fire only
when the clip's own words support them. Niche detection (`niche.py`) counts keywords and picks caption style and
lengths per niche.

## Editing and rendering

- **Crop**: mediapipe face detection on sampled frames; one steady 9:16 crop position per clip from the median face
  centre (no speaker tracking yet).
- **Captions**: ASS subtitles from word timings, 1–3 words at a time with the current word highlighted, swear words
  masked on screen (audio untouched). Style varies by niche.
- **Burned-in text**: an edge-density heuristic (not OCR) finds existing captions so Reze places its own elsewhere.
- **Campaign logo**: optional per-project overlay; a warning appears when the brief bans logos.
- **Output**: x264 MP4, 1080×1920, loudness checked with ffmpeg's EBU R128 filter. Drafts are rendered before finals.

FFmpeg is called as an external program from a configured path. Commands are built by fixed code; no AI output ever
becomes a command.

## Audit trail and data model

`app/db/audit.py` is the only write path for audited tables. Every create or update also appends a
`decision_events` row (actor: `ai`, `heuristic`, `human` or `system`) in the same transaction. A flush guard rejects any
audited write that bypasses it.

Main tables: `projects`, `source_videos`, `transcripts`, `transcript_segments`, `candidates`, `candidate_evidence`,
`hook_options`, `clips`, `clip_revisions` (immutable), `renders`, `compliance_reviews`, `campaign_performance`,
`evaluation_sessions`, `human_reference_moments`, `ai_calls`, `jobs`, `runs`, `config_snapshots`, `decision_events`.
The database is copied to `data/backups/` before any new migration runs.

## Campaign compliance

A project can hold a campaign brief, either a PDF (pypdf) or screenshots read with Windows' built-in OCR
(`app/operator/ocr.ps1`, two passes merged word by word). `campaign_brief.py` pulls rules out of it (platforms,
required hashtags, logo ban, minimum views…). You review the extracted rules before they are saved. A critical
compliance issue blocks export and download until a human decides; the editorial score never overrides it.

## AI, where it exists

- **Paste-in bridge** (`engines/ai/bridge.py`): Reze builds a prompt; you paste it into any chat app and paste the JSON
  reply back. The reply is validated with Pydantic and checked against the candidate ids that were sent. Up to 3
  attempts, then a human decides. It can only change scores, rationale and hooks.
- **Operator chat** (`app/operator/chat.py`): optional. Plain-language edit requests ("tighter crop", "bigger
  captions") go to an Ollama model on localhost (`REZE_LOCAL_LLM_URL`, default `http://127.0.0.1:11434`, model
  `REZE_LOCAL_LLM_MODEL`, default `qwen2.5:3b`). Non-local URLs are refused. The model returns a schema-constrained
  plan that is validated before you apply it.
- Everything else (moments, hooks, niche, crop) is deterministic code.

## Configuration

`backend/app/core/config.py` (pydantic-settings). Environment variables use the `CLIPPER_` prefix (for example
`CLIPPER_DATA_DIR`, `CLIPPER_FFMPEG_PATH`, `CLIPPER_FFPROBE_PATH`, `CLIPPER_MIN_FREE_RAM_GB`), or put the same keys in
the git-ignored `config/settings.yaml`. `PATH` is deliberately not used to find FFmpeg.

## Frontend

`frontend/src/pages/`: Dashboard, Create, Projects, Project, Review, Clip Editor, Renders, Briefs, Research,
Evaluation, Operator, Memory, Activity, Settings. Data fetching uses TanStack Query against `frontend/src/api.ts`.

## Tests

`backend/tests/` (pytest), 20 files. Tests use a temporary data directory whose path contains spaces. Markers:
`media` (needs FFmpeg and footage) and `gpu` (needs CUDA and a Whisper download). Frontend: `npx tsc -b` type check.

## Not built yet

Speaker diarization, speaker-following crop, automatic B-roll and SFX, beat sync, learned scoring, the Remotion
renderer.
