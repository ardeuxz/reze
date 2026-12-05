# Dev log

## 2026-12-01: Burned-in text avoidance, commit-before-response fix, companion idle CPU

- `engines/editing/burned_text.py`: finds text already in the footage without OCR (edges joined horizontally into
  line-shaped boxes, per-height occupancy over ~1 frame/s of the crop window, a band counts when text shows in 25% of
  frames). Render places captions at the nearest free height (0.62 preferred) and checks the hook's full wrapped
  height (0.14) before moving it. Placement and "no free spot" are recorded in render checks as a warning.
  `Captions.avoid_burned_text` (default on). RENDER_VERSION 2. Real samples: text found where it is on screen in 5 of
  6 TikTok-sourced samples, none in the documentary B-roll; Taglish captions moved 0.62 -> 0.72, gaming hook moved to
  the top edge. Trade-off seen: the moved hook can cover a facecam (no vertical face avoidance yet).
- Fixed: API sessions committed **after** the response was sent (FastAPI `yield` dependency default). A client's
  next request could miss the write (the "unexplained 404" on a just-created clip, now reproduced and gone) and a failed
  commit still returned 2xx. All 36 uses now `Depends(get_session, scope="function")`; regression test added.
- Companion (Codex's version, behaviour only): idle redraw 110 ms -> 250 ms, measured idle CPU 2.0% -> 0.9% of one
  core (20 s window, visible, idle); sparkles hidden at the faint end of their twinkle, because near-KEY colours are
  not transparent and showed as dark specks.
- Tests: 96.

## 2026-12-01: Week 2 slice 1 - clips, immutable revisions, FFmpeg/ASS render

Owner: skip UI work (Codex handles it), continue the agent. Week 1 gate item still open: hit rate needs the owner's
blind picks. Proceeding on the owner's direction.

- Migration 0003: `clips`, `clip_revisions` (DB triggers reject UPDATE/DELETE), `renders`. DB backed up before it ran.
- `app/schemas/clips.py` EditDecisionList: times, 9:16 crop (face | center | manual x_center), captions (word_pop |
  clean, words per line, y, uppercase, font, size, highlight), hook title, loudness target.
- `engines/editing/crop.py`: MediaPipe face detector on ~2 frames/s, median centre of the largest face, one steady
  crop per clip; under 30% face hit rate falls back to centre. `crop_box` handles 16:9, 9:16 and taller sources.
- `engines/editing/captions.py`: ASS from word timings, 1-3 words per line, breaks at pauses and sentence ends,
  spoken word highlighted, hook as a boxed title; user text cannot inject ASS tags.
- Render job (`app/jobs/render.py`): frame (face, cached) -> render (heavy lock; never beside Whisper; free-RAM 1.5 GB
  via `ffmpeg_render_min_free_ram_gb`) -> check (resolution, duration +-0.15 s, audio, fps, EBU R128 loudness
  +-1.5 LU as a warning). Draft 720x1280 NVENC, final 1080x1920 x264 crf 18, single-pass loudnorm -14 LUFS.
- API: `POST /candidates/{id}/clip` (idempotent), `GET /clips/{id}`, `GET /projects/{id}/clips`,
  `POST /clips/{id}/revisions` (partial changes merged, new immutable revision, 409 when nothing changed),
  `POST /clips/{id}/render` (same revision + kind reuses the render), `GET /renders/{id}/file`.
- Fixed: `uuid7()` now strictly increasing within a millisecond (RFC 9562 counter). The audit replay test was flaky
  because same-millisecond events could sort out of order. A runner test's fake `render` pipeline deleted the real one
  on teardown; renamed.
- Tests: 86, including a real analyze -> clip -> draft and final render -> checks -> file download run.

Real check (podcast_en_01, 14.6 s clip, test project): draft 1.5 s, final 5.3 s (~2.8x realtime), all checks pass,
-14.7 LUFS, face hit rate 0.90. Frames look right (hook box, mid-lower captions, highlight). Limitation seen: the crop
follows the largest face, not the speaker (3-person podcast); active-speaker framing stays V1.5; manual crop works
through a revision. One 404 on the very first render request could not be reproduced afterwards.
Not built: Remotion premium styles (behind `render_composition`, later), clip editor UI (for Codex), export bundle.

Review fixes (same day): rotated phone video now probed at its displayed size (`side_data_list.rotation` /
`tags.rotate`; SourceSpec schema 2 forces a re-probe of older sources); line breaks in hook text can no longer split
the ASS event line; the default hook is the best-scored one (was undefined row order); the loudness check skips
video decoding (`-vn`). Verified with a phone-style file (stored 1024x576 + rotation -90): probed 576x1024, final
render upright and complete, all checks pass (-14.4 LUFS). Seen: Reze captions overlap captions already burned into
TikTok-sourced test footage (OCR deferred; campaign source footage normally has none). 91 tests.

## 2026-11-29: Branding as "Reze", mascot art slots, floating companion

Owner named the app Reze (local-first AI clipping studio). The requested mascot was a chibi version of a copyrighted
character; Claude cannot draw or recreate that, so the app uses an **original** placeholder mascot ("reel sprite":
lavender, green eyes) and **art slots**: `assets/mascot/default/` (original, generated by
`scripts/make-placeholder-mascot.ps1`, committed) and `assets/mascot/custom/` (owner's own files, same names,
git-ignored). Nothing in code depends on the mascot's look. Added to the R6 register: check naming/trademark and art
licences before any commercial release.

- Backend: `GET /mascot/{pose}.png` (custom overrides default), `GET /mascot`, `GET/PATCH /companion` (prefs in
  `data/companion.json`), `GET /companion/status` (pose, title, line and measured progress from real job state;
  never invented progress; no bar while waiting).
- UI: renamed to Reze; lavender/violet accent, muted green "ok"; sidebar logo and status card from the art slots;
  dashboard status card with a subtle glow; Settings > Floating companion (show/hide, when, corner, reset position,
  art preview).
- Companion: `backend/app/companion.py`, tkinter (stdlib), frameless, keyed transparency, always on top,
  WS_EX_NOACTIVATE + WS_EX_TOOLWINDOW (no focus, no taskbar), not click-through, drag to move (saved), collapse,
  hide (explicit, restore in Settings), double-click opens the app, single instance (lock), exits if the backend is
  gone for 2 minutes. Started/stopped by the launcher.
- Shortcuts renamed to "Reze" / "Stop Reze" (old ones removed); icon built from `icon.png` at 16-256 px.
- Tests: 66.

Verified live: start via the Reze shortcut (4 s); companion ~23 MB RAM; window appears at the top-left (16,16,
330x142) when a job starts, with no-activate, tool-window, topmost and transparent-key styles set; foreground stayed
on the owner's app; status moved running -> waiting (RAM gate at 2.9 GB free) and the app and companion showed it.
Not verified: dragging and collapse/hide clicks on the real desktop window (no desktop control in this session);
the keyed-transparency edge quality on light wallpapers (semi-transparent PNG edges blend toward near-black).

## 2026-11-29: Desktop UI, stages 0, 2, 4 (basic), 5 (`docs/desktop-ui-plan.md`, approved)

Owner approved the plan, including 9:16 first, bundled OFL fonts and manual B-roll only.

Backend (no new services, same database):
- `GET /system/health`, `/dashboard` (real counts; exports reported as unavailable, not 0), `/workspace/projects`
  (search, archived filter, paging), `PATCH /projects/{id}` (rename, archive: nothing deleted), `/projects/{id}/history`
  (people-level by default, `?full=true` for every machine step), `/system/metrics` (CPU, RAM, GPU via nvidia-smi),
  `/system/logs` (tail, secrets redacted). `/jobs` now includes source names.
- Single instance: the backend holds an OS lock on `data/backend.lock`; a second backend refuses to start.
- Rotating log file `data/logs/backend.log`; database backup to `data/backups/` before applying a new migration.
- The backend serves the built UI (`frontend/dist`), so daily use runs one process and no Node.
- Tests: 62 (health, dashboard honesty, rename/archive/list, history filter, metrics, log redaction, lock, backup,
  SPA serving with JSON 404s for unknown API paths).

Frontend: design tokens (charcoal, neutral borders, one amber accent), shared components (`src/ui`), sidebar shell
with an activity strip, pages Dashboard, Projects, Project (rename, archive with confirmation, videos, history),
Clip discovery (restyled review; J/K/Space/A/R shortcuts; original recommendation and restore; compliance shown as
"not checked"), Activity (metrics, current task, jobs with do-first/cancel/retry, warnings, log), Settings (read-only),
Evaluation (restyled, lock confirmation). Clip Editor and Renders are visible but disabled ("Week 2"). Icons:
lucide-react (MIT).

Launcher: `scripts/clipper.ps1 start|stop`, `scripts/install-shortcuts.ps1` (desktop + Start menu, generated icon).

Verified: launcher start (6 s), second start reuses the backend, a forced second backend is refused by the lock,
stop leaves no backend or app window, desktop shortcuts start/stop (start ~5 s incl. UI rebuild), every page renders
at 1440x900, video proxy supports range requests (206), keyboard approve, archive dialog cancel, no console errors.
Not verified: the generated icon's appearance on the desktop; the "waiting" state on screen (needs low RAM); Edge
app-window behaviour on a machine without Edge (falls back to the default browser, untested).

## 2026-11-29: RAM-aware step-by-step scheduling (owner request: no paid APIs, never overload RAM)

Committed the Week 1 foundation first (`eb7f865`). Then:
- Runner schedules **one step at a time** across jobs: highest priority, then oldest. One source finishes before the
  next starts heavy work.
- **Wait instead of fail:** a heavy step with too little free RAM puts the job in `waiting` with a reason; it is
  re-checked every pass and continues by itself. Light steps (probe, audio, proxy) of other jobs keep running.
- **Priorities:** `POST /jobs/{id}/prioritize` and a "Do first" button.
- **Chunked transcription:** 10-minute chunks cut at the quietest point near each boundary (middle of the pause),
  each saved as a checkpoint; only the needed audio range is read. Between chunks, if free RAM drops below 1 GB, the
  step stops with NeedRam, unloads the model, and later resumes at the next unsaved chunk. The chunk plan is saved and
  recorded in the run's params.
- **Below-normal CPU priority** for the backend process and FFmpeg.
- Migration 0002: `jobs.priority`, `jobs.waiting_reason`. Removed the old fail-fast RAM check.
- Tests: 50 (runner: wait/continue, light-while-waiting, finish-one-first, priority, mid-step pause, cancel waiting;
  chunking with a fake model: boundaries in silence, offsets, resume without redoing chunks, cached chunks skip the
  model load, language by majority).

Real check, 3-minute chunks forced on two 10-minute samples (then reverted): podcast finished end to end before the
documentary started heavy work; words 1038 vs 1037 and 1649 vs 1646 against single-pass; transcribe 18.1 s and
21.2 s; peak backend RAM 1.6-2.3 GB.
Not verified live: the `waiting` state and "Do first" button in the UI (covered by tests, not seen on screen, since
free RAM was above the limits during the check).

## 2026-11-29: Week 1 foundation (in progress)

Owner approved the Week 0 report. Repo created at `C:\clipper-agent` (local git, branch main, nothing committed or
pushed). Decisions written: `docs/decisions/0001-week0-settings.md`, `0002-conventions.md`, `0003-audit-trail.md`.

Built:
- Backend: FastAPI, SQLite (WAL) + Alembic migration 0001 with append-only triggers on `decision_events`, UUIDv7 keys,
  `workspace_id`, relative storage paths.
- Audit layer: all audited writes go through `app.db.audit`; a flush guard rejects any other write path. Replay test
  rebuilds a candidate from its events. (The replay test caught that `updated_at` changes were not being recorded.)
- Job runner: one worker thread, resumable named steps, heavy-job lock + free-RAM gate, process-tree kill on cancel,
  crash recovery, per-step timings and peak RAM/VRAM.
- Engines: ingest (SHA-256, ffprobe, audio extract, NVENC/x264 proxy), Whisper transcription (array input, language
  modes, hotwords, low-probability flags), heuristic moment finder (profile YAML, punchline 8-25 s and segment
  40-120 s targets, rationale, evidence, hooks, sparse-speech handling), paste-in bridge (strict validation, rejects
  invented ids, 3 attempts then needs_human), hit rate (blind protocol).
- Frontend: projects, add footage, live job progress, candidate review with player, time editing, accept/reject,
  hooks, evidence, history; paste-in bridge panel; blind evaluation page.
- Tests: 36 (DB/audit, jobs, moments, bridge, API, and one real FFmpeg + Whisper tiny end-to-end run that also checks
  the source file is unchanged).

Gate run: six samples added; probe, audio and proxy done for all. Transcription refused on every job by the RAM gate
(3.6 GB free, 5 GB required). Owner approved per-job-type limits: transcription 3 GB, other heavy steps 5 GB
(`Step.ram_setting`, tested). `CLAUDE.md` status updated from "Week 0 in progress".

Gate run results (large-v3-turbo, after the RAM change; one run each):

| Source | Length | Detected | Words | Low-prob words | Transcribe s | Candidates |
| --- | --- | --- | --- | --- | --- | --- |
| vertical_en_01 | 388.6 s | en 1.00 | 1246 | 20 | 16.8-20.3 | 5 |
| podcast_en_01 | 610.9 s | en 0.94 | 1037 | 21 | 16.8-20.3 | 10 |
| documentary_en_01 | 601.0 s | en 0.995 | 1646 | 9 | 16.8-20.3 | 10 |
| podcast_taglish_01 | 111.5 s | tl 0.95 | 300 | 2 | ~5-8 | 7 (review_every_line) |
| podcast_edit_01 | 30.4 s | en 1.00 | 143 | 2 | ~5 | 2 |
| gaming_en_01 | 14.5 s | en 1.00 | 47 | 1 | ~5 | 1 |

(Per-source transcribe times were not joined to sources in this table; the six measured 4.6-20.3 s.) Peak backend RAM
2.4-2.65 GB, peak GPU memory in use 1.3 GB, discovery 0.1-0.5 s per source. Gaming and documentary: no crash.

Quality fixes from reading the real picks: windows no longer start at a pause in the middle of a phrase ("me ask you
two..." where "Let" preceded a pause); "okay/ok/well/anyway" are weak openers; `FINDER_VERSION` is part of the profile
snapshot so a code change recomputes cached candidates (36 old proposals superseded, kept in history).
Observed, not changed: a punchline and a segment can start at the same moment and both rank in the top 5.

Week 1 gate status: transcript, >=5 candidates with rationale/evidence/hooks on all sources over ~2 min, edit logging,
gaming/documentary without crash, no API key: met. Hit rate on 3 sources: not done, needs the owner's blind picks.
Candidate text from these samples has already been shown in chat, so fresh sources give a cleaner blind test.

Not verified: the UI "test sample" checkbox saved false when set by browser automation; needs a manual check.

## 2026-11-29: Week 0 quick pass, first run on the laptop

Kit copied to `C:\clipper-week0` (outside OneDrive). Python 3.12.10 installed with winget (user scope).
Owner enabled Windows long paths (HKLM LongPathsEnabled = 1, confirmed).

### Environment problems found
- `ffmpeg` first on PATH is raea's minimal build (`~\.raea\bin`): no GPL, x264, libass or NVENC.
  The Gyan 9.0.2 essentials build (`%USERPROFILE%\Tools\ffmpeg-9.0.2-essentials_build\bin`) was used for the run.
- NVENC fails on both full FFmpeg builds: they need NVENC API 13.1 (driver 610+); installed driver is 581.60 (API 13.0).
  Needs a driver update. Not a kit bug.
- No Python was installed (only the Microsoft Store stub).
- Power plan was Balanced. System RAM was already ~12 GB used by other apps before benchmarks: memory numbers from
  this pass are not clean.

### Kit fixes
- `run_week0.ps1`: pip error check read `pip freeze`'s exit code instead of `pip install`'s. Fixed.
- `run_week0.ps1`: added `-FfmpegDir` (puts a full FFmpeg first on PATH for this run only) and a warning when the
  FFmpeg on PATH lacks libx264, libass or NVENC.
- `make_report.py`: env.json was reported missing because PowerShell 5.1 writes a UTF-8 BOM. Now reads `utf-8-sig`.
- `common.py`: failed commands now report the first stderr line naming the error instead of a truncated tail fragment.
- `common.py` / `make_report.py`: sampler records system memory in use before each run (`system_used_baseline_gb`).

### Measured (synthetic 45 s 1080p testsrc2, no real samples)
- FFmpeg 9:16 crop to 1080x1920: x264 veryfast 6.3-7.7 s, x264 medium 8.8-9.6 s, ASS burn-in 6.2-6.4 s, loudnorm 1.5 s.
- Remotion 4.0.547 on Node 26.13.1, 450 frames 1080x1920 (single run each): c1 6.44 fps (0.21x realtime),
  c2 10.14 fps (0.34x), c4 13.61 fps (0.45x). Peak system memory ~15 GB of 15.6 GB with ~12 GB baseline from other apps.

### Not tested yet
Whisper and MediaPipe (no samples), NVENC (driver), Remotion with a clean memory baseline, full pass.

## 2026-11-29: samples pass

Six TikTok samples (owner downloaded; renamed by content: two names were swapped). MediaPipe and FFmpeg ran clean.
Whisper failed on every sample: faster-whisper 1.2.1 passes `metadata_errors` to `av.open`, removed in PyAV 19.
Fixed in `bench_whisper.py` by passing a NumPy array from the FFmpeg-extracted WAV; rerun clean (19-49x realtime,
<1 GB GPU). Draft report: `docs/week0-report.md`.

## 2026-11-29: owner direction on audience

Owner: most campaigns require a US audience, so English is the primary target. Taglish stays as a secondary check;
`talking_taglish_01` dropped from the sample set. Cebuano not sampled. For the Whisper decision rule, English
accuracy and speed weigh most; Taglish/Cebuano results are recorded but do not drive the default model.

## 2026-11-29: quick pass rerun after driver update

NVIDIA driver updated to 621.40. NVENC now works on the Gyan 9.0.2 build. Run used `-FfmpegDir`. No errors in any
benchmark. Long paths = 1. Still no samples, so Whisper and MediaPipe were skipped again.

### Measured (synthetic 45 s 1080p source, one run each)
- FFmpeg to 1080x1920: x264 veryfast 5.06 s (16.3 MB), x264 medium 8.05 s (20.5 MB), NVENC p5 cq23 5.17 s (35.6 MB,
  +206 MB VRAM), ASS burn-in 5.2 s, loudnorm 1.09 s. NVENC was not faster than x264 veryfast here: crop/scale runs on
  the CPU in both, so the encoder is not the bottleneck at this size. Quality not compared yet.
- Remotion 450 frames: c1 6.53 fps (0.22x realtime), c2 10.49 fps (0.35x), c4 13.94 fps (0.46x).
  Remotion's own peak RSS 3.65-3.87 GB, nearly flat across worker counts.
- System memory in use before each test: 11.8-12.6 GB of 15.6 GB, with the owner's normal apps closed except
  ChatGPT. Main holders: Claude desktop app ~2.3 GB, ChatGPT ~1.3 GB, Notion ~1.2 GB, MCP server node processes
  ~0.8 GB, svchost ~1.5 GB. No leftover benchmark processes.

### Implication for the decision rules
The "peak system memory under ~11 GB" rule for Remotion workers cannot be met on this machine's everyday baseline
(~12 GB before anything runs). Proposed restatement for owner approval: judge by the renderer's own footprint
(~3.9 GB at c4) against free memory at job start, and have the job runner refuse to start a heavy job when free
memory is below that footprint plus a margin.

## 2026-12-01: animated Reze companion

Added low-cost, state-aware movement to the floating mascot: idle bob and double-blink, work-specific motion, paused sleep marks, a short completion bounce, a brief error shake, and pulsing accent sparkles. Animation runs only while visible and uses Tkinter plus the standard library; no new runtime dependency. Added bounded motion and blink tests.

## 2026-12-01: Whop campaign research foundation (corrected scope)

The first implementation incorrectly centered YouTube. The owner clarified that Reze serves Whop clipping campaigns and
should exclude YouTube Shorts. That slice has been superseded by campaign-scoped web search for TikTok, Instagram Reels
and Facebook Reels, plus imports of the owner's own platform performance exports. Search results remain transient and
are not treated as verified success signals or training data. Campaign outcomes can link to immutable clip revisions.

Verification for the corrected implementation is pending.

## 2026-12-01: frontend review fixes, face-aware caption placement, boxed burned captions

Frontend (behaviour only, no design change): time fields keep what you type and commit on blur/Enter; Space no longer
double-toggles a focused video; the progress bar shows only while a job is active; render RAM warnings use the render
limit (1.5 GB), not the Remotion 5 GB; render jobs show their source name; the companion's "done" line for renders says
the clip is rendered; dashboard feed names clips and clip edits instead of raw table names.

Placement: caption and hook spots now avoid faces as well as burned-in text. When no spot clears both, the text-free
spot covering the least face wins (text always beats face). Text detector now also accepts boxed multi-line caption
blocks (wide, 0.11-0.25 of height), which the line rule missed on the Taglish sample. Placement keeps a 2% gap to
burned-in text, because caption boxes grow by a line now and then (Taglish box reached 0.56 in 13% of frames, 0.60 in
93%). RENDER_VERSION 6, text cache v3.

### Verified
- Backend 101 tests pass; frontend builds; no console errors on Dashboard, Projects, Review, Activity, Settings.
- Final re-render, Taglish: hook at the top (over hair), word captions at 0.52, burned box untouched. Gaming: hook at
  0.38 between facecam caption and game title, captions 0.62, no overlap. Renders ~5-6 s, peak RAM ~0.9 GB.
- False positives on 10-minute scans: documentary 11/20 windows, podcast 19/20 (mostly real bottom captions). A busy
  illustrated map fired broadly; it only moves captions elsewhere on the same image, so it is harmless.

### Not verified
Talking-head footage with no burned captions at all on a long run; OCR would cut the map-type false positives
(RapidOCR noted in the code as the upgrade path).

## 2026-12-01: operator first slice, clip editor, campaign gate, export bundle

- Connected the existing clip revision and render APIs to the UI. Review now opens an editor; the editor saves
  immutable revisions, previews draft/final MP4s, shows QA checks, and links to a project-wide Renders list.
- Export packages contain the rendered MP4, SRT captions, and a JSON render/revision/QA report. Packages are built
  atomically and cached by render plus compliance-decision ID.
- Added project-owned campaign rules (required phrases, prohibited phrases, manual checks). Literal text matching is
  explicitly limited to the selected transcript segment plus hook. Checks and human approve/needs-changes decisions
  are append-only per clip revision. A final render/export requires candidate approval and a current human decision
  when project rules exist; changing rules invalidates prior approvals.
- Added the first registered skill (`video_clipping`) and an Operator page. Task previews list steps and local resource
  use; starting needs an explicit confirmation and reuses an active matching job. It delegates to the existing
  resumable queue and RAM/GPU limits; it does not introduce a second queue or paid provider calls.
- Added editable local editing preferences for crop, caption style/position, word grouping, loudness, and burned-text
  avoidance. They apply when a clip is created; existing immutable revisions are unchanged.
- Face detector model download failure now degrades to centered crop, leaves burned-text avoidance on, and adds a QA
  warning instead of failing offline renders.
- Added Alembic 0004 for project rules and immutable compliance reviews. Dashboard now counts completed renders.

### Verified

- Backend: 104 tests pass, including task confirmation, preference persistence, campaign approval invalidation, direct
  final-download gating, export bundle contents, migration upgrade/downgrade, and a real FFmpeg render using the
  offline centered-crop fallback.
- Frontend: TypeScript check passes and Vite production build succeeds (388.97 kB JS before gzip).
- Render, QA warning, revision, and compliance details are backed by existing Activity/job history plus the new
  immutable compliance rows and render report.

### Not verified

No live desktop-window interaction or real campaign end-to-end review was performed in this session. Literal
phrase-matching is not legal review; campaign requirements and final decisions remain human-owned. The operator has
one skill and two task actions today; general-purpose planning and additional skills remain later work.

## 2026-12-01: Whop campaign research scope and zero-cost correction

- Replaced the initial YouTube-focused discovery slice with campaign-scoped research for TikTok, Instagram Reels and
  Facebook Reels. YouTube Shorts are excluded per the owner's clarification.
- Public reference discovery opens a user-triggered, platform-scoped Google query in the browser. Reze makes no search
  API call, pays no search API fee, and does not fetch or save results. The user-entered phrase goes directly to Google.
  Reze does not scrape or infer U.S. audience performance from public search results.
- Added local campaign performance imports and descriptive summaries, optionally linked to an immutable clip revision.
  U.S. views remain optional and no audience odds are exposed before a later evidence and calibration phase.
- Updated the UI copy, platform options, project platform validation, Claude handoff plan, README and campaign AI prompt.
- Backend: all 108 tests pass, including the SQLite migration path and removal of the paid search endpoint. Frontend:
  TypeScript check and Vite production build pass.

## 2026-12-01: short-form editor skill definition

- Added the registered `short_form_editor` skill and its `skill.md` under `backend/app/operator/skills/`. The Operator
  page exposes the skill, supported tools, approval gates, and prompt definition.
- Adapted the supplied prompt to Reze's actual EDL and render capabilities: one continuous clip range, 9:16 crop,
  captions, hook, and configured loudness. The skill flags unsupported multi-segment edits, music, B-roll, and SFX
  instead of promising them.
- Preserved source media as read-only, immutable edit revisions, explicit campaign approval, no platform access, and no
  publishing. Reze remains focused on Whop clipping for TikTok, Instagram Reels, and Facebook Reels.
- Backend: all 108 tests pass, including the registered prompt and approval-gate checks. Frontend: TypeScript check and
  Vite production build pass. The skill is registered and visible in Operator; automatic AI-driven execution of the
  full editor tool sequence remains a later operator-orchestration step.

## 2026-12-05: Autopilot (paste a link, get ready-to-post clips), niches, burgundy glass UI

- **Autopilot** (`backend/app/api/autopilot.py`, home page `CreatePage.tsx`): one action takes a pasted link or a
  dropped file through download, transcription, moment discovery, niche-aware editing and 1080p renders. It chains the
  existing resumable jobs, so the RAM gate, the one-heavy-task lock and the audit trail still apply.
- **Links:** `fetch_link` uses yt-dlp (Unlicense) for YouTube, TikTok, Twitch, Vimeo and X, plus Codex's direct-file
  downloader. One video per owner-pasted link: playlists and channels are refused before any download, there is a 3 h
  cap, live streams are refused, and the same link is reused. **Owner decision:** this adapts the CLAUDE.md "no
  scraping" rule. Reze downloads only the single video the owner pastes and never crawls, browses feeds or logs in.
  YouTube needs Node as yt-dlp's JS runtime (installed).
- **Niches** (`engines/intelligence/niche.py`): 11 niches detected by keyword evidence in the transcript and title. Each
  sets clip lengths, hook words and a caption preset (word-pop for talk, boxed sentence-case for explainers and news,
  outlined short lines for gaming and sports). The owner's choice of niche always wins.
- **Autonomy and compliance:** with "Ready to post", Autopilot accepts its own picks (audited as
  `auto_approved`, actor `system`). That happens only when the project has no campaign rules. A campaign
  project still renders drafts and waits for a human; draft exports are now blocked by the compliance gate too.
- **Fixes:**
  - Phrase rules match whole words ("ad" no longer matches "had").
  - Adding the same video twice gives a clear message instead of an IntegrityError.
  - The offline face-model warning now reaches render checks.
  - The dashboard export count is correct.
  - A double-click no longer fires a button twice: the shared Button drops repeats within 600 ms, and the API reuses an
    active run for the same link.
- **Paid APIs:** none are used or bypassed. OpusClip-style features run on local equivalents: faster-whisper
  transcription, heuristic moment scoring, MediaPipe face crop and FFmpeg/ASS captions.
- **UI:**
  - Navigation is Create, Clips, Projects, Ask Reze and Settings.
  - Dark frosted glass with a burgundy accent (#c24a6c); no purple left.
- **Verified:**
  - Backend: 134 tests pass, including a real-media Autopilot test on the gaming sample.
  - `tsc` and the Vite build pass.
  - A real Autopilot run on `podcast_en_01` produced 5 final 1080p clips, niche "education", with no QA warnings.
  - yt-dlp downloads of single videos and youtu.be links work, and playlist and channel links are refused.
  - Browser click-through of every page shows no console errors; the double-submit is fixed.
- **Not verified:**
  - A full YouTube-link run end to end through the UI. Download and analysis were each verified separately, but a
    full run needs free RAM.
  - Twitch, X and TikTok downloads.
  - Niche accuracy on real videos beyond one sample.
- **Limits:**
  - The score ranks moments; it does not predict views.
  - Each clip is one continuous range: no silence cuts, B-roll, music or SFX.
  - Ollama is not installed, so the chat uses its fixed paths only.

## 2026-12-05: TJR creator-native style, better hooks, one clip per moment

- References: 3 of TJR's top YouTube Shorts and 3 clipper edits, frames only, kept in a temp folder, not in the repo.
  They share one look: a sentence-case title pinned at the top for the whole clip, white with a thin outline, and
  small phrase captions or none. They use no all-caps word-pop and no colour highlight.
- Money and motivation niches now use this look: hook style `title` (new `Hook.style`, pinned top, face avoidance off,
  footage text still avoided), `clean` captions at size 64, 4 words a line, sentence case, y 0.70.
  The business niche also gained trading keywords.
- Hooks:
  - Hook options now include a complete line: the sentence, or its closing clause when the sentence is too long.
  - Lines that are cut off with "…", contain profanity, or are sign-offs and plugs are skipped.
  - Moment windows never run into a sign-off line (FINDER_VERSION 3).
- Bug: a re-run kept the owner's accepted picks and added the same windows again, so the same moment was rendered
  twice. prepare_drafts now takes one clip per moment (overlap ≤ 50%), and on a tie the newest discovery wins.
- RENDER_VERSION 7. Verified with 138 tests and a real TJR run: 5 distinct final clips with complete titles and no
  QA warnings, and the frames match the reference look. Not checked: TikTok and Instagram references, and how other
  niches look with the new presets.

## 2026-12-05: written curiosity hooks, gaming "keep original frame"

- Research: `docs/viral-hooks-research.md`. Sources are mostly vendor and practitioner pages; their consensus is
  below, not measured data.
  - On-screen text should add curiosity rather than repeat the audio.
  - Keep it to about 3 to 8 words, shown in the first 1 to 2 s.
  - Recurring formats: contrarian, mistake, list tease, "nobody tells you", regret, story tease, the speaker's
    question, and "wait for it".
- `engines/intelligence/hook_writer.py` writes these hooks from the clip's own words.
  - A pattern fires only when the clip carries it, e.g. a list tease needs "number six". The evidence is recorded,
    and the per-niche lean is a multiplier.
  - Written hooks (type `curiosity`) compete with quoted lines on score.
  - Autopilot uses one hook format per batch. When no usable hook exists, it shows no hook rather than a broken one.
  - FINDER_VERSION 4.
- Gaming framing: new crop mode `fit` keeps the whole original frame, centred on a blurred fill, with the title above
  and the captions below.
  - Autopilot's "Frame" option offers Fill vertical or Keep original frame; the clip editor offers it too.
- Verified:
  - 141 tests pass.
  - A real TJR run produced the hooks "Most people get money wrong", "Money lesson #6 most people skip" and
    "The money mistake almost everyone makes".
  - An 8 s fit render from a 16:9 source looks right.
- Not verified:
  - A fit render on real 16:9 gameplay; the only gaming sample is already vertical.
  - Hook performance. The weights are fixed guesses until performance data exists.
  - Wording such as "most people skip" is a curiosity framing, not a fact checked against data.

## 2026-12-05: campaign briefs from screenshots, required hashtags in exports, campaign picker

- Brief upload (project Campaign tab, and Ask Reze) now also accepts screenshots: PNG, JPG, WebP and BMP. You can also
  paste one with Ctrl+V.
  - Text is read by Windows' built-in OCR (`app/operator/ocr.py` and `ocr.ps1`): no install, local, free.
  - Two passes, 2× grey and 3× black-and-white, merged word by word. On the TJR screenshot this recovered every
    line. One slip remains: "UK" read as "IJK".
  - Wrapped lines are re-joined. The owner still reviews the extracted rules before saving.
  - This adds OCR for campaign briefs only. Approved decision 5 deferred OCR of video frames, and that stays
    deferred.
- Brief analyser:
  - Now recognises "cannot", "may not" and "not allowed".
  - Platform, audience, payout, view-manipulation and thumbnail lines go to posting requirements, not to per-clip
    checks.
  - On the TJR brief the clip checks are: must feature TJR, no negative light, no logos, no hate farming.
- Export pack: new `post-caption.txt` holds the hook plus every hashtag the brief requires, and only those
  (e.g. `#TJR`).
- Create page has a Campaign picker. Autopilot then runs inside that project, so its rules apply: drafts plus the
  human compliance check, per CLAUDE.md.
- Created project "TJR" with rules read from the owner's screenshot.
- Verified: 145 tests, including a real Windows OCR pass on a generated dark screenshot.
- Not verified:
  - An Autopilot run inside the TJR project through the compliance check.
  - OCR on low-resolution or phone screenshots.

## 2026-12-05: Broken "Pack" download on campaign drafts; Approve → 1080p

- Bug: on TJR drafts, Pack and MP4 linked to `/renders/{id}/export`. That endpoint returns 409 until a human approves
  the clip and its campaign checks, so Edge saved the JSON error as "export.customization" and failed.
- Fix:
  - `clips.exportable()` reuses the export gate. Render payloads and Autopilot rows carry `exportable`, and download
    links appear only when it is true.
  - Autopilot cards show the newest render of the current revision (the final after approval, else the newest draft).
- New: "Approve → 1080p" on draft cards. It opens a dialog listing the campaign's clip checks, then calls
  `approve-and-render`, which records the human approval and queues the 1080p final. MP4 and Pack (with
  `post-caption.txt`) appear when the final is done.
- Verified:
  - Test `test_renders_say_when_export_is_blocked`.
  - In the app, the 5 TJR drafts show the button and no download links.
  - The dialog lists the 4 TJR checks.
  - Every remaining export link on the page is an exportable render.
- Not verified: an approval clicked end to end. That approval is the owner's compliance decision.

## 2026-12-05: Campaign logo overlay

- Project page, Campaign tab: new "Campaign logo" panel.
  - Upload a PNG, JPG or WEBP logo (5 MiB max, 16-4096 px). It is re-encoded to PNG with its transparency kept and
    stored under `data/uploads/{project}/logos/`, outside Git.
  - Placement settings: top-left or top-right corner, size (12/18/25/35% of the width) and opacity.
  - Stored in `campaign_rules["logo"]`. Saving the requirements keeps it.
- Render: FFmpeg `-loop 1 -i logo.png` with `overlay` in a `filter_complex`. The logo sits 6% from the top and 4%
  from the side, under the captions. The hook moves below the logo (capped at 0.30 of the height). Source video
  untouched.
- Caching and approval:
  - The render cache key includes the logo, so a changed logo makes new renders.
  - `_rules_hash` ignores the logo, so changing it does not void compliance approvals. The owner sees the logo in
    the render they approve.
- Conflict check: when a logo is attached and a rule line mentions logos with a negation ("Logos of any kind are not
  allowed"), Reze adds a failed `logo_conflict` finding and shows a warning in the logo panel and the Approve → 1080p
  dialog.
- Verified:
  - Test `test_campaign_logo_upload_placement_and_render`.
  - A real 4 s 1080x1920 render with a test logo (FFmpeg exit 0, audio kept, logo visible in the frame).
  - The panel shows on the TJR campaign page.
- Not verified:
  - A full render job with a logo through the app.
  - Real campaign logo files.
  - The hook push on a long two-line title.
- No logo was added to TJR, because its brief bans logos.

## 2026-12-05: Approve in Projects → 1080p, hooks that follow the brief, keep-frame on black or white

- Projects review: "Approve → 1080p" opens a dialog with:
  - a Frame choice: fill, or keep frame on black, white or blurred (remembered per project);
  - the campaign checks, with the brief's quoted lines removed because they are hooks, not checks;
  - the logo conflict warning.
- Confirming calls `POST /candidates/{id}/approve-and-render`, which:
  - builds the clip;
  - runs the campaign checks;
  - records the owner's approval;
  - queues the 1080p final, with no draft pass because the owner reviewed the moment and the checks in the dialog;
  - opens the clip.
- The `A` key still only marks a moment approved.
- Shared `_approve()` with the clip-level approve (which still requires a draft).
- Hooks (`pipelines.pick_hook`, used by Autopilot and Projects), in order:
  1. Lines the brief quotes word for word in the video checks, e.g. the Stranger Than Heaven brief's
     "Can't wait to explore 1943 Osaka in STRANGER THAN HEAVEN". They rotate across clips, one per clip.
  2. If a short required phrase is missing from the speech: hype lines containing it.
  3. Gaming: hype reaction lines (`hook_writer.HYPE`), with the campaign name when the project has rules.
  4. Otherwise the clip's own hooks.
- Prohibited phrases are never used. No emoji, because libass draws them as boxes. Silent trailers now get a hook
  when it is a brief or hype line.
- Keep-frame layout: `Crop.background` is blur, black or white.
  - Solid backgrounds use `pad`; the scaled frame is clamped, so vertical sources no longer overflow.
  - The title hook ends just above the frame (`\an2\pos`), as flat text with no outline: white on black, black on
    white.
  - The campaign logo is centred under the frame. Captions go below it.
  - Choice available on Create (Frame), the clip editor (Background) and the Review dialog.
- Verified:
  - 150 tests.
  - The real render step on a copy of the database: black and white 1080x1920 finals with a hook, a test logo and
    captions, checked by eye.
  - The Review dialog on the owner's Stranger Than Heaven project, opened and cancelled; nothing was approved.
- Not verified:
  - A full approve → final job on the STH trailer, which is the owner's approval to give.
  - Hook wrap on very long brief lines.
- Brief parsing note: some lines under the brief's "not allowed" heading read as positive checks
  ("Directly suggesting drug use").

## 2026-12-05: Logo too small under a kept frame

- Cause: the STH logo PNG was 1200x800, but the visible logo was only 494x447. "Medium" (18% of the width) showed
  a logo about 7% wide.
- Fix:
  - Uploads trim transparent padding, so the size setting is the visible logo's size.
  - Under a kept frame the logo is shown 1.8x its corner size (Medium is about 32% of the width), capped at 14% of
    the height so captions still fit.
- The owner's STH logo was re-uploaded through the API to trim it (same placement). The approved clip's 1080p final
  was re-rendered.
- Verified: the logo test now covers trimming; a frame of the new final shows the logo clearly under the video.
