# Reze

Reze is a local-first AI clipping studio for short-form video (repository: clipper-agent). You give it a long
video (a file or one pasted link). It transcribes the video on your GPU, finds moments that work as standalone clips,
explains why it picked each one, and renders vertical 9:16 drafts with captions and hooks. You review and edit them
before you export. A campaign compliance gate blocks export when a clip breaks the campaign's rules.

It runs entirely on your machine. No API key is needed and no cloud AI service is called.

Status: personal tool in active development (first commit 2026-11-29). Windows only for now.

## What it does

- **Import**: local files (drag and drop) or one pasted video link, downloaded with yt-dlp (no login, no playlists).
  Source footage is only read, never modified.
- **Transcribe**: faster-whisper `large-v3-turbo` on CUDA, word timestamps, low-confidence words flagged.
- **Find moments**: a deterministic, explainable scorer (hook, completeness, payoff, dead air…) with weights in
  `profiles/default.yaml`. Each candidate shows its rationale and the words it is based on.
- **Hooks and style**: on-screen curiosity hooks written from the clip's own words, and per-niche caption styles.
- **Edit and render**: face-aware 9:16 crop, word-by-word captions (swear words masked on screen), avoidance of text
  already burned into the footage, optional campaign logo, loudness-checked 1080×1920 MP4.
- **Autopilot**: paste a link and get several ready-to-review drafts in one action.
- **Campaign compliance**: read the brief from a PDF or screenshots (local Windows OCR), review the extracted rules, and
  get export blocked when a clip breaks a critical one.
- **Audit trail**: every decision is logged append-only; clip revisions are immutable.
- **Optional AI**: a paste-in bridge for any chat assistant (Reze validates the JSON you paste back), and plain-language
  edit requests through a local Ollama model.
- **Desktop companion**: a small floating mascot that shows what Reze is doing.

How it fits together: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Requirements

- Windows 10/11
- Python 3.12 (3.13 is not supported yet: mediapipe wheels)
- Node 20+
- An FFmpeg build with libx264, libass and loudnorm
- An NVIDIA GPU with CUDA for Whisper (developed on an RTX 4050, 6 GB VRAM, 16 GB RAM)
- Optional: [Ollama](https://ollama.com) for the operator chat

## Setup

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
cd ..\frontend
npm install
```

Tell Reze where FFmpeg is. It does not search `PATH`; the default is `C:\ffmpeg\bin\ffmpeg.exe` (and `ffprobe.exe`).
For any other location:

```powershell
$env:CLIPPER_FFMPEG_PATH  = "C:\path\to\ffmpeg.exe"
$env:CLIPPER_FFPROBE_PATH = "C:\path\to\ffprobe.exe"
```

or put `ffmpeg_path` and `ffprobe_path` in `config/settings.yaml` (git-ignored).

## Run

Daily use: create the desktop and Start-menu shortcuts once, then double-click **Reze**.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install-shortcuts.ps1
```

The launcher (`scripts\clipper.ps1 start`) starts the backend if it is not already running, rebuilds the UI if its
source changed, starts the companion, and opens the app in its own window. Closing the window does not stop
processing; **Stop Reze** stops the backend, the companion and any FFmpeg it started (it asks first if jobs are active;
they resume on the next start).

Development, with hot reload:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\dev.ps1
```

UI: http://127.0.0.1:5173 · API docs: http://127.0.0.1:8765/docs

Data (database, transcripts, proxies, renders) goes to `data/`, which is git-ignored. Logs: `data\logs\backend.log`
(also on the Activity page). The database is backed up to `data\backups\` before a new migration is applied.

Heavy jobs wait instead of failing when free RAM is low (transcription needs 3 GB free, renders 1.5 GB; see
`config.py`), and continue by themselves when memory frees up.

## Optional AI

- **Paste-in bridge**: Reze builds a ranking prompt; paste it into any chat assistant and paste the JSON reply back.
  Reze validates it and only accepts scores, rationale and hooks for the candidates it sent.
- **Operator chat**: start Ollama and pull a small model (default `qwen2.5:3b`). Change it with
  `REZE_LOCAL_LLM_MODEL`; `REZE_LOCAL_LLM_URL` must point at localhost.

## Campaign research

The Research page opens a platform-scoped Google search in your browser. Reze does not call a search API, fetch
results or scrape platforms. Performance data comes only from CSV exports you import. Reze never posts to any account.

## Tests

```powershell
cd backend
.\.venv\Scripts\python -m pytest -m "not media and not gpu"   # fast: no GPU or footage needed
.\.venv\Scripts\python -m pytest                              # everything, including a real FFmpeg + Whisper run
cd ..\frontend; npx tsc -b
```

## Layout

```
backend/app        API, settings, database (models, Alembic migrations, audit layer), job runner, operator tools,
                   desktop companion
backend/engines    ingest (FFmpeg), analysis (Whisper), intelligence (moments, hooks, niches), editing (crop,
                   captions, burned-in text), ai (paste-in bridge), evaluation (hit rate)
frontend/          React UI
profiles/          scoring profiles (YAML data)
scripts/           launcher, dev runner, shortcuts
docs/              architecture, plan, decisions, research, dev log
```

## Licence

Copyright 2026 ardeuxz. Licensed under the [Apache License, Version 2.0](LICENSE).

## Licences of major dependencies

FFmpeg/x264 are GPL and are called as an external program, never bundled. yt-dlp is Unlicense. faster-whisper,
FastAPI, React and the other libraries are MIT, BSD or Apache 2.0. Remotion (company licence for paid products) is not
used yet. Details: `docs/PLAN.md`, section R6. Mascot art slots: `assets/mascot/README.md`.
