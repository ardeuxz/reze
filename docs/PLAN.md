# AI Clipping Agent: Technical Implementation Plan

Nov 29, 2026

The four-week V1 is feasible on your laptop only if several parts of the brief are simplified or deferred, and every one is listed with a reason and target at the end. Nothing was removed silently. The plan below is complete for all twelve deliverables and waits for your approval before any code is written.

## Summary

**Technical conflicts found**

- **No API credits.** The brief wants LLM-driven scoring, but you may have none. The plan adds a no-model heuristic mode and a paste-in bridge that uses your ChatGPT or Claude chat.
- **6 GB of VRAM.** Whisper, local models and renders cannot overlap. A resource lock allows one heavy task at a time.
- **Remotion license.** Free for individuals and very small teams, but likely a paid license for a commercial product. It stays, behind a swappable renderer interface, with a faster FFmpeg and ASS fallback for drafts.
- **PaddleOCR and pyannote.** Both are risky on Windows and heavy on VRAM. They are deferred, with lighter replacements named.
- **PyMuPDF** is AGPL, so PDF reading uses pypdf and pdfplumber.
- **Separate `intelligence/` package.** It adds install friction for no benefit, so it moves inside `backend/`.

**Simplifications.** No Celery or Redis. No Docker or installer. Analytics stay descriptive until there is enough data. Gaming and documentary profiles are config-only in V1.

**Not done yet.** I could not inspect your laptop from this workspace. Section 12 has a short PowerShell script, and Week 0 replaces my resource estimates with measured numbers.

## Revision 1: changes from your review

Status: architecture and simplifications approved. This revision awaits your review, then Week 0 runs. No implementation has started.

Your seven refinements add an audit layer, a time-series performance model, language-aware transcription and an evaluation module. The V1 engines and the four-week target are unchanged. Sections 1 to 12 stand unless this section says it replaces something.

### R1. Where each request lands

| # | Request | Main effect | Sections affected |
| --- | --- | --- | --- |
| 1 | Real gaming and documentary samples | Added to the golden set, with a smoke suite | 11 extended |
| 2 | Editorial decision audit trail | Append-only event log, immutable clip revisions, config snapshots | 5, 6, 8 extended |
| 3 | Performance data from day one | `performance_records` replaced by publications, snapshots and outcomes | 5 replaced, 7 extended |
| 4 | English, Taglish, Cebuano | Language modes, ASR evaluation, review flags | 2, 5, Week 0 extended |
| 5 | Manual evaluation scorecard | New evaluation module and tables | 5, 11 extended |
| 6 | Commercial architecture | Register R6 and three low-cost design rules | 3 extended |
| 7 | Scope discipline | Priorities, cut order, exit gates | 9 replaced by R5 and R7 |

### R2. Architecture changes

1. **Audit layer.** Every write to candidates, clips, transcripts, requirements and compliance goes through one repository layer. It appends a `decision_events` row in the same database transaction. No code path edits history. Actors are `ai`, `heuristic`, `human` and `system`.
2. **Immutable clip revisions.** A clip's edit decisions are saved as numbered revisions. Rendering, compliance and publishing point at a specific revision, never at "the clip".
3. **Config snapshots.** Profiles, styles, prompts, transcription settings and the campaign rules in force are stored by content hash when used. Editing a YAML file later never rewrites how an old clip was made.
4. **Run records.** Each pipeline run stores the app commit, FFmpeg version, Whisper model, and AI provider and model, so a result can be reproduced or explained.
5. **Transcription configuration.** Each source has a language mode: `en`, `tl`, `auto`, or `taglish-prompted` (a prompt with sample Taglish vocabulary). Campaign terms are passed as hotwords so sponsor names are heard correctly. Low-probability words are flagged for review. No default is chosen until Week 0 data exists. The mention checks in compliance use fuzzy matching and warn when transcript confidence around a required term is low.
6. **Cebuano.** To my knowledge Whisper does not list Cebuano as a supported language, so I expect poor results. Week 0 tests it directly. Fallbacks, in order: import a transcript or SRT you corrected, run Tagalog mode and correct by hand, or evaluate another model after checking its license (see R6).
7. **Evaluation module.** `engines/evaluation/` with a scorecard page, a CSV export and a Markdown report in `docs/evaluations/`.
8. **Low-cost commercial hygiene.** UUIDv7 keys, a `workspace_id` column defaulting to `local`, a `StorageBackend` interface storing relative paths, and money in minor units. The shared Data box in the diagram now says audit trail.

**API additions:** `GET /candidates/{id}/audit`, `GET /clips/{id}/audit`, `POST /clips/{id}/revisions` (replaces editing in place), `PATCH /transcripts/{id}/words` (corrections become events), `GET and PUT /sources/{id}/transcription-config`, `POST /publications`, `POST /publications/{id}/snapshots`, `POST /publications/{id}/outcome`, `POST /time-logs`, and `POST and GET /evaluations` with reference-moment, item and report endpoints. The audit export joins the export bundle.

### R3. Database changes

The `performance_records` table in section 5 is removed and replaced by three tables. A wide row cannot hold the 24-hour, 72-hour and 7-day readings plus corrections, so readings are now one row per snapshot.

| Change | Table | Columns and purpose |
| --- | --- | --- |
| New | `decision_events` | id, run\_id, entity\_type, entity\_id, event\_type, actor, actor\_detail, before, after, reason, created\_at. Append-only, with a trigger that blocks updates and deletes. |
| New | `clip_revisions` | id, clip\_id, revision\_no, parent\_revision\_id, edit\_decisions, profile\_snapshot\_ids, style\_snapshot\_id, hook\_text, hook\_source, created\_by, created\_at. Immutable. |
| New | `config_snapshots` | sha256, kind (profile, style, prompt, campaign\_rules, transcription), content, created\_at |
| New | `runs` | id, kind, app\_commit, ffmpeg\_version, whisper\_model, ai\_provider, ai\_model, params, started\_at |
| New | `candidate_evidence` | candidate\_id, transcript\_id, word\_start\_idx, word\_end\_idx, quote, role (hook, payoff, context) |
| New | `hook_options` | id, candidate\_id, text, hook\_type, source, score, chosen, chosen\_by. Replaces the JSON column. |
| New | `publications` | id, clip\_revision\_id, campaign\_id, platform, account\_label, post\_url, published\_at, posted\_caption, hashtags, variant\_group\_id |
| New | `performance_snapshots` | id, publication\_id, window (24h, 72h, 7d, other), observed\_at, views, avg\_watch\_s, avg\_pct\_viewed, completion\_rate, shares, saves, comments, source, import\_batch\_id. Unique on publication, window, source. |
| New | `publication_outcomes` | publication\_id, eligible\_views, earnings\_minor, currency, payout\_status, rejected, rejection\_reason, recorded\_at |
| New | `import_batches` | id, source\_file\_hash, kind, row\_count, imported\_at. Importing the same file twice does nothing. |
| New | `time_logs` | id, clip\_id, stage (review, edit, caption\_fix, render, manual\_capcut\_baseline), actor (human, machine), seconds, source (app\_timer, manual\_entry) |
| New | `evaluation_sessions` | id, name, source\_ids, protocol\_version, created\_at |
| New | `human_reference_moments` | id, session\_id, source\_id, start\_s, end\_s, label, entered\_before\_ai\_results |
| New | `evaluation_items` | id, session\_id, subject\_type, subject\_id, verdict (accept, modify, reject), framing, caption\_legibility, pacing, polish, defects, would\_publish, compared\_to\_capcut, notes |
| New | `asr_evaluations` | id, source\_id, language\_mode, model, reference\_path, wer, cer, keyword\_accuracy, avg\_word\_prob, config\_snapshot\_id, evaluated\_at |
| Changed | `transcripts` | Adds language\_mode, detected\_language, initial\_prompt\_hash, hotwords, avg\_word\_prob, review\_status (unreviewed, corrected) |
| Changed | `candidates` | Adds selection\_rationale, feature\_scores, run\_id, config\_snapshot\_ids, chosen\_hook\_id. Drops the hook\_options JSON. |
| Changed | `clips` | Adds current\_revision\_id. Edit decisions move into `clip_revisions`. |
| Changed | `compliance_reports` | Adds clip\_revision\_id, so a report always describes one revision |
| Changed | `source_videos` | Adds suggested\_category, confirmed\_category, rights\_note, is\_test\_sample |
| Changed | All top-level tables | Adds workspace\_id (default local). Primary keys become UUIDv7. |
| Removed | `performance_records` | Replaced by `publications`, `performance_snapshots` and `publication_outcomes` |

The descriptive analytics from your point 3 stay in V1: averages by profile, hook type, style and campaign, each with its sample size and a suppressed ranking below the minimum. Predictive modeling stays deferred. The stored fields are what a future model would need.

## Week 0 runbook and sample checklist

Status: Revision 1 approved. The Week 0 kit is built and tested for syntax. FFmpeg, ASS burn-in and report generation ran in my sandbox. Nothing has run on your laptop yet, so there are no hardware results. I could not reach your Windows machine from here, so you run the kit and send back the summary. Week 1 does not start until you approve the Week 0 report.

### Phases

| Phase | Status | Output |
| --- | --- | --- |
| 1. Environment inspection | Ready to run (`inspect_env.ps1`) | `env.json` with GPU, VRAM, RAM, disk, power, tool versions, and warnings for missing or incompatible items |
| 2. Benchmarks | Ready to run (`run_week0.ps1`) | Whisper, Remotion, MediaPipe and FFmpeg timings, peak RAM and VRAM, errors |
| 3. Sample preparation | Checklist below | Files in `samples\` |
| 4. Final Week 0 report | Waits for your results | Findings, recommended configuration, install plan, limitations, schedule changes |

### What the kit measures

- **Environment:** NVIDIA driver and CUDA version, VRAM, whether Windows also lists an integrated GPU, RAM, free disk, AC power and power plan, Python versions, Node, Git, FFmpeg build flags (GPL, x264, libass), NVENC encoders, and long-path support.
- **FFmpeg:** x264 and NVENC speed for a 9:16 crop, ASS caption burn-in (proves the fallback renderer works), and a loudness pass.
- **MediaPipe:** speed and face-detection hit rate on your real clips, plus how many faces appear per frame.
- **Whisper:** model load time, speed as a multiple of real time, peak RAM and VRAM, word confidence, repeated-segment counts, detected language, and whether this build lists Tagalog and Cebuano as supported. The full run compares models and language modes (English, Tagalog, auto, Taglish prompt).
- **Remotion:** a 1080x1920, 30 fps caption render over a video layer at 1, 2 and 4 workers, with peak memory.

The kit saves raw transcripts so you can score them. `score_wer.py` computes word and character error rates against your own reference.

### How I will choose settings

These rules are fixed before I see the numbers. The thresholds are my proposals, so change them now if you disagree.

| Decision | Rule |
| --- | --- |
| Whisper model and precision | Highest accuracy on your Taglish and English samples among configurations that keep GPU memory use under about 4 GB, so Windows and other tasks keep headroom on a 6 GB card, and run faster than about 5 times real time |
| Taglish and Cebuano mode | Lowest measured error. If no mode is clearly better, the app defaults to review-every-line for those languages. |
| Remotion workers | Highest frames per second where peak system memory stays under about 11 GB of 16 GB |
| Renderer plan | If Remotion renders slower than about 0.5 times real time at the best worker count, drafts use ASS and Remotion is reserved for final renders of the premium styles |
| Face tracking | Face found in at least 90% of frames on talking-head and podcast samples. Below that, the manual crop override becomes a core feature. |
| NVENC or x264 | NVENC for drafts if present. x264 for finals unless the quality gap is not visible to you. |

### Sample checklist

Name files `<category>_<lang>_<number>.<ext>` with `lang` one of `en`, `taglish`, `ceb`. Keep the original files, with no re-encoding, at 3 to 10 minutes each. Everything stays on your laptop. Footage is not uploaded by the kit.

| # | File name | Language | Footage requirements | Why it is needed |
| --- | --- | --- | --- | --- |
| 1 | `talking_en_01` | English | One person to camera, clean audio, 16:9 | Baseline for face tracking and transcription |
| 2 | `podcast_en_01` | English | 2 or more speakers, faces visible, at least one question and answer and one interruption | Multi-speaker framing and context checks |
| 3 | `talking_taglish_01` | Taglish | One person, natural English and Tagalog mixing | Language-mode comparison |
| 4 | `podcast_taglish_01` | Taglish | 2 speakers | Code-switching with overlapping speech |
| 5 | `talking_ceb_01` | Cebuano | One person, 3 to 5 minutes | Separate validation target |
| 6 | `gaming_en_01` | English | Gameplay with voice or facecam, visible HUD, at least 3 high-action moments, preferably 60 fps | Mixed-footage suite and UI-safe zones |
| 7 | `documentary_en_01` | English | Narration, B-roll and background music, with some stretches of no speech | Sparse speech and music-bed tests |
| 8 | `vertical_en_01` | English | Already 9:16 (for example 1080x1920), a person speaking, 2 to 3 minutes | The no-crop path |
| 9 | Any one of the above | Any | At 720p or 4K, different from the rest | Resolution coverage |

Also add `RIGHTS.csv` in `samples\` with `filename`, `where_it_came_from`, `ok_to_keep_as_test_file` (yes or no) and `campaign_restrictions`. Files you may not keep stay out of the permanent test suite.

For the accuracy check, plan on about 20 to 30 minutes to type a reference for 2 to 3 minutes of each Taglish and Cebuano clip. For Taglish and Cebuano, type it while listening instead of only fixing the model's output.

### R4. Testing strategy changes

These are added to section 11.

| Addition | What it checks | Gate |
| --- | --- | --- |
| Mixed-footage smoke suite | Real samples: talking head, podcast, Taglish, gaming, documentary. Each must complete ingest, analysis, candidates, draft render, final render, compliance and audit logging with no unhandled error. Gaming: the crop never lands on a user-defined UI-safe zone, and face-aware crop switches off when no face exists. Documentary: sparse speech returns low-confidence candidates or "not enough speech evidence", never a crash, and background music does not produce looping fake transcript. Failures that remain are written to a known-limitations file, not hidden. | Blocks merges that touch the pipeline |
| Audit completeness | Every candidate has a rationale, at least one transcript evidence reference and hook options. Every human edit creates an event with before and after. Clip revisions cannot be changed. A replay test rebuilds a clip's history from the database alone and matches the render's settings hash. | Blocks |
| Config snapshot | Edit a profile or style file after a render, and the old clip's audit still shows the original content | Blocks |
| Performance data | Importing the same CSV twice creates no duplicates. Snapshots link to the exact clip revision that was published. Comparisons show the sample size and hide any ranking below the minimum (default 10 per group, a setting). Money is stored in minor units with a currency. | Blocks |
| ASR evaluation harness | Scripts compute word error rate, character error rate and keyword accuracy against your corrected references, per language mode and model. Needs 3 to 5 minutes of continuous speech per sample as my working estimate. | Report only. No pass or fail until baselines exist. |
| Evaluation tooling | Overlap and hit-rate maths on fixed examples. The blind protocol is enforced: candidates stay hidden until your own picks are saved. | Blocks |
| Migrations | Alembic upgrade from empty and from the previous revision. A test confirms `decision_events` rejects updates and deletes. | Blocks |

### R5. Evaluation scorecard and revised acceptance criteria

The scorecard compares AI-selected candidates and rendered clips with your own judgment and your CapCut edits.

| Metric | Definition |
| --- | --- |
| Selection hit rate | Share of the moments you picked yourself that an AI candidate in the top 5 overlaps by at least half (setting). Also reported for the top 10, plus precision at 5: the share of top-5 candidates you rate accept or modify. |
| Editing time saved | Your manual CapCut minutes for comparable clips minus your active minutes in this app (review and edits). Machine time is reported separately. |
| Caption accuracy | Word error rate of the raw captions against your corrected text, taken from correction events, plus median caption timing offset in milliseconds |
| Visual quality | Your 1 to 5 ratings for framing, caption legibility, pacing and polish, a defect checklist, and "would publish without changes" yes or no. Shown blind against your CapCut version when you have one. |
| Revision count | Human revisions per clip before approval, split into timestamps, captions, crop, style and hook |

**Protocol.** You mark your own picks before the AI results are shown. Results are reported per footage type as counts (for example 4 of 7), not only percentages. Under about 10 clips per type, the result is anecdotal and the report says so. The run is Week 1 for selection only, Week 2 adding render quality, and Week 4 in full on at least 10 rendered clips across at least four footage types. Those targets are my proposal.

**Acceptance criteria.** These replace the acceptance column in section 9.

| Stage | Revised acceptance criteria |
| --- | --- |
| Week 0 | Environment output reviewed. Samples collected. Whisper language-mode matrix run on English, Taglish and Cebuano samples, with measured error rates recorded and no default chosen before you review them. Remotion and MediaPipe spikes measured. Conventions (UUIDv7, `workspace_id`, relative paths) and the audit migration drafted in `docs/decisions/`. Exit: you approve model sizes and render settings. |
| Week 1 | A raw video gives a transcript with word timestamps and low-confidence flags, then at least 5 editable candidates, each with rationale, evidence references and hook options. Every edit is logged. The gaming and documentary samples finish ingest, analysis and candidate generation without a crash. Hit rate measured on the first 3 sources. Everything runs with no API key. |
| Week 2 | A candidate becomes a 1080x1920 clip with synced captions in all three styles, on the talking-head, podcast, gaming and documentary samples. Render checks pass: resolution, frame rate, duration, loudness, captions within 100 ms of speech. Clip revisions are immutable. Time logs record. The renderer choice is made from measured render times. |
| Week 3 | Campaign parsed with source passages. Scoring with breakdown. All compliance fixtures pass, and each report is tied to one clip revision. Publications, snapshots and outcomes can be entered, CSV import is repeatable, and the comparison table shows sample size. The audit replay test passes. |
| Week 4 | Stabilization only. A real campaign goes from footage to approved export with reproducible output. Scorecard complete on at least 10 clips across at least 4 footage types. Mixed-footage suite green. English, Taglish and Cebuano results documented with their limits. Every gate in R4 passes. Dev log, known-limitations file and release tag. |

### R6. Commercial-readiness register

Personal use stays the priority. These items cost almost nothing to handle now and are expensive to discover later. None changes V1 scope.

| Item | Why it could hurt a commercial product | V1 handling | Decide before charging users |
| --- | --- | --- | --- |
| Remotion license | Source-available, not open source. A company license is likely required for a paid product. | Renderer behind one interface, with an ASS/FFmpeg fallback | Pay for the license or move captions to the fallback renderer |
| FFmpeg and x264 | GPL parts apply when you distribute a desktop app. A hosted service does not distribute the binary. | Called as an external program, never bundled | Choose hosted, or an LGPL build, or comply with the GPL |
| Cebuano or other ASR models | Some multilingual models carry non-commercial licenses. I believe Meta's MMS is one, so check it. | Not used unless Week 0 shows a need | Verify each model's license before shipping it |
| Paste-in bridge | Works through your own chat subscription. Terms of consumer chat products generally do not allow reselling that use. | Manual copy and paste, personal use only | Replace with licensed API access for customers |
| Third-party footage | Customers will upload footage they may not have rights to. | `rights_note` field, compliance warnings, no auto-publishing | Terms of service, takedown process, advice from a lawyer |
| Personal data in transcripts | Transcripts and audit logs hold other people's speech and your analytics. The Philippine Data Privacy Act may apply. | Everything stays local. Retention setting. | Privacy policy, deletion tools, legal advice |
| SQLite and local files | One user, one machine. | SQLAlchemy only, no SQLite-specific features, UUIDv7 keys, `workspace_id` column, a `StorageBackend` interface with relative paths | Move to Postgres and object storage |
| Job runner | Threads in one process do not scale across users. | Behind a `JobRunner` interface | Swap in a real queue and GPU workers |
| Platform terms | Scraping or auto-posting can get accounts banned and breaks platform terms. | Manual entry and official exports only | Apply for official API access if needed |
| Music, SFX, fonts, templates | Licenses must allow redistribution inside a product. | Per-asset license field, no bundled music, OFL fonts | Licensed asset library |
| Compliance claims | A checker that says "approved" creates liability. | Wording is "no issues found by these checks", human sign-off recorded | Disclaimer and scope of what is checked |
| Name and branding | `clipper-agent` is a working title. | None | Trademark and domain search |

### R7. Scope discipline

The four-week target stays, but each week has an exit gate and the gate beats the date.

**Priority order.** 1. A reliable end-to-end run on real footage. 2. Audit trail and performance data model. 3. The test suite. 4. The compliance gate. 5. Breadth of styles and profiles. 6. Extras.

**Never cut:** tests, the audit trail, resumable jobs, source-file immutability, the compliance gate, the performance schema, the mixed-footage smoke suite.

**Cut in this order if behind:**

1. Variant generation (the schema stays)
2. Educational profile
3. Dynamic High-Energy style
4. Two-speaker podcast framing (use one crop)
5. Hook generation beyond the heuristic
6. Analytics display beyond plain tables
7. Scorecard UI polish (a form and a CSV export are enough)

**Rules.** A failing golden-sample test blocks the next week's work. Week 4 receives no new features. If a gate is not met on day 5, unfinished work moves forward, the cut list is applied, and I tell you what slipped. Worst case, V1 lands about a week late and tested, not on time and untested.

### Samples I need from you for Week 0

- English: one talking-head or solo clip and one podcast or interview clip
- Taglish: two clips with natural English and Tagalog mixing
- Cebuano: one or two clips, spoken as in real campaign footage
- Gaming: one real clip, ideally with a facecam or voice commentary, and visible game UI
- Documentary: one real clip with narration, B-roll and background music
- Each about 3 to 10 minutes, with a note on where it came from and whether you may keep it as a test file. They stay out of Git.

## 1. Architecture diagram

&#91;embedded content: architecture · 7 engines, 4 shared services\]

Read top to bottom: each engine hands a validated data object to the next, never a prompt or a script. The AI adapter, highlighted, can only return data that Pydantic checks. Fixed code then builds the FFmpeg and Remotion commands. Grey text under each engine marks its limits and what is deferred beyond V1, and the dashed line returns results to scoring.

## 2. Technology stack

The brief's stack holds, with the changes marked in the last column. Everything runs locally and no paid API is required.

| Layer | Choice | Why | Vs. brief |
| --- | --- | --- | --- |
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, SQLite (WAL mode) | One process, one database file, typed schemas shared by every module. Alembic keeps your data when the schema changes. | Alembic added |
| Job runner | Worker threads inside the backend, a `jobs` table in SQLite, and a lock for GPU and render slots | Resumable jobs and "one heavy task at a time" without Celery or Redis. | Changed: no queue server |
| Media tools | FFmpeg and ffprobe as external programs, driven by a fixed set of command builders | Keeps the rule that the AI never writes shell commands. x264 for final renders, NVENC for previews. | As brief |
| Transcription | faster-whisper: large-v3-turbo (int8\_float16) default, distil-large-v3 for English-only, medium as fallback, built-in VAD | The RTX 4050 has 6 GB of VRAM, so full-precision large-v3 is too tight. Model size is a setting. | Sizes chosen |
| Scenes and vision | PySceneDetect (adaptive detector), OpenCV headless, MediaPipe Tasks API for faces | Cheap and enough for face-aware cropping. Active speaker = mouth movement + voice activity, a heuristic. | As brief |
| Audio | librosa for energy and onsets, FFmpeg loudnorm for loudness | Beat and BPM tracking only matters once music sync exists. | BPM deferred |
| On-screen text | Deferred. RapidOCR (ONNX) when added | PaddleOCR pulls in paddlepaddle, which often clashes with the CUDA libraries Whisper uses on Windows. | Changed |
| Speaker labels | Deferred. pyannote.audio later | Needs a gated Hugging Face model, a token, and VRAM alongside Whisper. | Deferred |
| Rendering | Remotion renders the full composition with the source clip as a layer. `@remotion/player` gives live preview in the Clip Editor. FFmpeg does everything else. | Captions and templates live in reusable React components. Hidden behind one `render_composition(spec)` function so it can be swapped. | As brief, license caveat |
| Draft preview | FFmpeg + ASS subtitles at low resolution | Seconds instead of minutes, so you check timing before an expensive render. | Added |
| Frontend | React, TypeScript, Vite, Tailwind, TanStack Query, React Router | Plain and well known. No state library until one is needed. | As brief |
| AI layer | One adapter interface, four providers: heuristic (no model), paste-in bridge, Anthropic, OpenAI-compatible (also covers Ollama and LM Studio) | Works with zero API credits. Output is JSON validated by Pydantic, retried twice, then flagged for a human. | Two free modes added |
| Campaign documents | pypdf and pdfplumber | PyMuPDF is AGPL, which would complicate a commercial release. | Library choice |

**Heuristic mode** scores moments from transcript and audio features: complete sentences, question and answer pairs, pauses, energy peaks, numbers, strong-opinion words. It is free, deterministic and weaker than an LLM.

**Paste-in bridge** writes the prompt and transcript to a text block. You paste it into your ChatGPT or Claude chat, then paste the JSON reply back. The app validates it exactly like an API response. This uses your existing subscriptions with no API credits.

No Docker, Electron or installer in V1. A single `scripts/dev.ps1` starts the backend, frontend and renderer.

## 3. Dependency and licensing assessment

Only Remotion and the FFmpeg build need a decision before you charge subscriptions. Licenses below are from my knowledge, not checked against each project today, so confirm them before any commercial release. CI will generate a third-party license file with `pip-licenses` and `license-checker`.

| Dependency | License | Personal use | Commercial concern |
| --- | --- | --- | --- |
| Remotion | Source-available company license, not OSI open source | Free for individuals and very small companies | Likely needs a paid company license once you sell a product. Confirm current terms at remotion.dev/license. Mitigation: the renderer sits behind one interface. |
| FFmpeg | LGPL or GPL depending on the build. x264 is GPL | Fine | Calling it as a separate program is fine. If you ever bundle it, use an LGPL build (NVENC only) or comply with the GPL. |
| faster-whisper, CTranslate2 | MIT | Fine | None |
| Whisper model weights | MIT | Fine | None |
| PySceneDetect | BSD-3 | Fine | None |
| OpenCV | Apache 2.0 | Fine | None |
| MediaPipe | Apache 2.0 | Fine | None |
| librosa | ISC | Fine | None |
| FastAPI, Pydantic, SQLAlchemy, Alembic | MIT | Fine | None |
| React, Vite, Tailwind, TanStack Query | MIT | Fine | None |
| pypdf, pdfplumber | BSD, MIT | Fine | None |
| PyMuPDF | AGPL | Avoided | Would force open-sourcing a hosted product |
| RapidOCR, PaddleOCR (deferred) | Apache 2.0 | Fine | None |
| pyannote.audio (deferred) | MIT code, gated model with terms to accept | Fine with a token | Check model terms for paid use |
| Inter, Manrope, Space Grotesk | SIL Open Font License | Fine | Embedding allowed. Do not sell the fonts alone. |
| Music, SFX, B-roll | Per asset | Your responsibility | Each asset gets a `license` field. A clip using an asset with an unknown license gets a compliance warning. |
| LLM providers | Provider terms | Your account's terms | Check output-use terms before reselling AI-generated analysis |

Campaign permission to use footage is separate from platform monetization eligibility. The compliance engine tracks them as two fields.

## 4. Repository structure

Changed from the brief: `intelligence/` becomes a package inside `backend/`, so there is one Python environment and no cross-package install step. Modules still talk only through Pydantic schemas. Folders appear when their first file does, so nothing is empty.

```text
clipper-agent/
  backend/
    app/
      api/            # FastAPI routers, one file per resource
      core/           # config, logging, resource lock, paths
      db/             # SQLAlchemy models, Alembic migrations
      schemas/        # Pydantic models: the contract between modules
      jobs/           # job table, worker loop, resumable steps
    engines/
      ingest/         # ffprobe, hashing, proxy creation
      analysis/       # transcription, scenes, audio, faces
      intelligence/   # campaign parser, moment finder, scoring, hooks
      ai/             # provider adapter + heuristic + paste-in bridge
      editing/        # reframe, EDL compiler, FFmpeg command builders
      compliance/     # rule checks, platform specs, quality checks
      export/         # presets, final render, report, CapCut handoff
      performance/    # analytics import and comparisons
    tests/
    pyproject.toml
  frontend/           # React + Vite + Tailwind
    src/{components,pages,features,hooks,services,types}
  renderer/           # Remotion project
    src/{compositions,captions,templates}
  profiles/           # YAML: talking_head, podcast, gaming, ... (data, not code)
  styles/             # YAML: editorial_premium, dynamic_high_energy, clean_educational
  knowledge_base/     # platform_rules, playbooks, editing principles (dated Markdown/YAML)
  data/               # git-ignored: raw_videos, proxies, transcripts, renders, analytics, db
  tests/golden_samples/   # short test clips and expected outputs
  docs/{architecture,decisions,dev-log.md}
  scripts/            # dev.ps1, inspect_env.ps1, cleanup.ps1
  config/             # settings.example.yaml
  .env.example
  README.md
```

Rules enforced by `.gitignore` and a pre-commit check: `data/`, `.env`, API keys, campaign credentials and analytics exports never enter Git. Original footage is copied or referenced read-only and never rewritten. `transitions/`, `typography/` and `effects/` renderer folders are skipped until a composition needs them.

## 5. Database schema

SQLite holds metadata and small JSON documents. Big artifacts (word-level transcripts, proxies, renders) stay on disk and the database stores their paths and hashes. Every JSON column carries a `schema_version` and is validated by Pydantic on read and write.

| Table | Key columns | Notes |
| --- | --- | --- |
| `projects` | id, name, platform\_target, profile\_ids (JSON), status, created\_at | One project per source batch or campaign task |
| `source_videos` | id, project\_id, path, sha256, duration\_s, width, height, fps, audio\_tracks, proxy\_path, language | Original is read-only. Hash detects changes. |
| `analyses` | id, source\_id, kind (audio, scenes, faces, profile\_suggestion), data\_path, model, params, created\_at | Cache key = source hash + params, so re-runs are skipped |
| `transcripts` | id, source\_id, model, language, words\_path, segment\_count | Words (start, end, text, probability) live in a JSON file |
| `transcript_segments` | id, transcript\_id, idx, start\_s, end\_s, text, speaker? | Indexed for search and candidate building |
| `campaigns` | id, name, sponsor, current\_version\_id |  |
| `campaign_versions` | id, campaign\_id, version, source\_kind (pdf, url\_text, manual), raw\_text, created\_at | Rules are versioned. A clip records which version it was checked against. |
| `requirements` | id, version\_id, type (mention, cta, prohibited, duration, disclosure, footage, audience, eligibility), value, source\_passage, status (confirmed, unknown, user\_added) | Every row keeps its supporting passage. Unknowns are flagged, never guessed. |
| `candidates` | id, project\_id, source\_id, start\_s, end\_s, adjusted\_start\_s, adjusted\_end\_s, hook\_options (JSON), topic, structure, score\_total, score\_breakdown (JSON), strengths, weaknesses, confidence, status | Machine values and your edits are kept separately |
| `clips` | id, candidate\_id, edit\_decisions (JSON), style\_id, profile\_ids, variant\_group\_id, status | `edit_decisions` is the editable edit list the renderer reads |
| `variants` | id, group\_id, clip\_id, changed\_fields (JSON diff), note | Records exactly what differs between versions |
| `renders` | id, clip\_id, kind (draft, final), path, preset, duration\_s, size\_mb, render\_seconds, settings\_hash | Same clip and settings = reproducible output |
| `compliance_reports` | id, clip\_id, campaign\_version\_id, status (pass, review, blocked), created\_at | Separate from the editorial score |
| `compliance_issues` | id, report\_id, severity (critical, warning, info), rule, evidence, requirement\_id, resolution, approved\_by\_human | Critical issues need a recorded human decision |
| `assets` | id, kind (music, sfx, broll, font), path, license, license\_note, source | Unknown license triggers a warning |
| `performance_records` | id, clip\_id, platform, published\_at, views\_24h, views\_72h, views\_7d, avg\_watch\_s, avg\_pct\_viewed, completion\_rate, shares, saves, comments, eligible\_views, earnings, rejected, rejection\_reason, source (manual, csv, official\_export) | Nullable columns, because platforms differ. No scraping. |
| `jobs` | id, type, target\_id, status, progress, attempt, error, resource (gpu, render, cpu), started\_at, finished\_at, peak\_vram\_mb, peak\_ram\_mb | Drives resume, retry and the progress bar |
| `ai_calls` | id, provider, model, purpose, prompt\_hash, tokens\_in, tokens\_out, valid\_json, retries, created\_at | Cost and quality log. Prompts and replies saved to files. |
| `settings` | key, value | Model sizes, storage cap, default preset |

Two rules the schema enforces: nothing links a clip to a published post automatically, and `editorial_score` and compliance status are never combined into one column.

**Revised in Revision 1 (R3):** `performance_records` is replaced, and audit, evaluation and language tables are added. Where this section and R3 differ, R3 applies.

## 6. API endpoint specification

Local REST API under `/api/v1`, JSON in and out, bound to `127.0.0.1` only. Long work returns a `job_id` immediately. The UI follows progress over Server-Sent Events at `/jobs/{id}/events`, with plain polling as fallback. There is no login in V1, since it is single-user and local.

| Method and path | Purpose |
| --- | --- |
| `GET /system/status` | GPU, VRAM, RAM, disk free, tool versions (ffmpeg, node), queue state |
| `GET, PUT /settings` | Model sizes, storage cap, default presets, AI provider config |
| `POST /projects` / `GET /projects` / `GET /projects/{id}` | Create and list projects |
| `POST /projects/{id}/sources` | Register a source file by path (or upload). Starts ingest job |
| `GET /sources/{id}` | Metadata, proxy, analysis status |
| `POST /sources/{id}/analyze` | Transcribe, detect scenes, audio and faces. Options choose which steps |
| `GET /sources/{id}/transcript` | Segments, or words for a time range |
| `GET /sources/{id}/profile-suggestions` | Recommended editing profiles with reasons |
| `POST /campaigns` | Create from pasted text, PDF upload, or manual requirements |
| `POST /campaigns/{id}/versions` | New version after an edit |
| `GET /campaigns/{id}/requirements` | Requirements with source passages and unknowns |
| `PATCH /requirements/{id}` | Confirm, correct or add a requirement |
| `POST /projects/{id}/discover` | Generate candidate moments. Body picks AI provider and campaign |
| `GET /projects/{id}/candidates` | List with scores and explanations |
| `PATCH /candidates/{id}` | Adjust timestamps, hook choice, status |
| `POST /ai/bridge/prompt` and `POST /ai/bridge/response` | Paste-in mode: get the prompt, submit the reply |
| `POST /candidates/{id}/clip` | Create an editable clip from a candidate |
| `GET, PATCH /clips/{id}` | Edit decisions: captions, crop, style, zooms, audio |
| `POST /clips/{id}/variants` | Make a controlled variant with a recorded diff |
| `POST /clips/{id}/render` | Body: `kind` = draft or final, `preset` |
| `GET /clips/{id}/renders` | Render history and file links |
| `POST /clips/{id}/compliance` | Run all checks, returns a report |
| `GET /compliance-reports/{id}` | Issues by severity |
| `POST /compliance-issues/{id}/approve` | Human sign-off with a note. Allowed for warnings. For critical issues the clip must change, or you must record an override reason. |
| `POST /clips/{id}/export` | Final export. Refused while any critical issue is unresolved. |
| `GET /exports/{id}/bundle` | Video, report, caption file, project metadata |
| `POST /performance` and `POST /performance/import-csv` | Manual entry and CSV import |
| `GET /analytics/summary` | Earnings, eligible views, by profile and hook type. Shows sample size and confidence. |
| `GET /jobs`, `GET /jobs/{id}`, `POST /jobs/{id}/cancel`, `POST /jobs/{id}/resume` | Job control |
| `POST /maintenance/cleanup` | Delete proxies and drafts older than the retention setting |

Errors share one shape: `{code, message, detail, job_id?}`. Every write endpoint is idempotent where practical, so retrying a failed request cannot duplicate work.

## 7. Agent skill definitions

Each skill is a Python module with one entry function, a Pydantic input and a Pydantic output. Skills never call each other directly. The job runner passes outputs between them.

| Skill | Input | Output | V1 delivers | Deferred |
| --- | --- | --- | --- | --- |
| A. Campaign Intelligence | Campaign PDF, pasted text, manual rules | `CampaignConfig`: sponsor, mentions, CTAs, prohibited claims, duration, disclosure, footage limits, each with source passage and a confirmed or unknown flag | Pasted text, PDF text, manual entry. LLM or paste-in extraction. Review screen where you confirm each rule. | Fetching a campaign from a URL (paste the text instead) |
| B. Media Understanding | Source video | `MediaAnalysisReport`: technical specs, words with timestamps, scenes, loudness and energy curve, face tracks, profile suggestions | All of it, with Whisper, PySceneDetect, MediaPipe and ffprobe | Speaker labels, on-screen text OCR, game event detection |
| C. Moment Discovery | Transcript, analysis report, campaign config, profile | A list of `CandidateMoment` with start and end, transcript, hook options, topic, structure, why interesting, weaknesses, duration, score, confidence | Sliding windows snapped to sentence and pause boundaries, then ranked by the AI adapter. A context check reads 30 seconds before and after each candidate. Timestamps are editable. | Visual-only moments for footage with little speech |
| D. Editorial Intelligence | Candidate, profile or profiles, style | `EditIntent`: cut list, pause removal, zoom points, crop path, caption emphasis, audio plan. A deterministic compiler turns it into the edit list. | Profiles as YAML. Pause trimming, subtle zooms, face-aware crop, keyword emphasis | Auto B-roll, automatic SFX placement, diagrams |
| E. Caption and Typography | Words, style, platform | `CaptionTrack`: lines, timings, emphasis marks, safe-area layout. Rendered by Remotion. | Three styles, word-level sync, line wrapping, safe areas, selective emphasis, editable text | Custom per-campaign styles beyond editing the YAML |
| F. Compliance Auditor | Clip, edit list, transcript, campaign version | `ComplianceReport` with critical, warning and info issues | Required mentions and CTA present, prohibited phrases absent, duration, disclosure on screen or in caption, platform specs, loudness, caption timing, unknown music license. Anything it cannot verify becomes a warning. | Automated copyright matching and policy interpretation. Platform rules are your dated notes. |
| G. Performance Intelligence | Manual entries, CSV exports | `PerformanceRecord` and comparison tables | Entry form, CSV import, per-profile and per-hook-type averages with sample size | Any learned model. Recommendations stay descriptive until there are enough clips per category. |

### Editing profiles

A profile is a YAML file with framing rules, pacing rules, caption defaults, moment-scoring weights and enabled features. A clip can use several. They merge in priority order, and later profiles override earlier ones for the same key.

| Profile | V1 status |
| --- | --- |
| Talking head | Full: face-aware crop, pause removal, subtle zooms |
| Podcast | Full minus speaker labels: question and answer continuity, two-speaker framing from mouth movement and voice activity |
| Educational | Full: readable captions, concept emphasis, slower pacing |
| Entertainment | Config and punch-in zooms. Comedic pause detection from audio and transcript. SFX later. |
| Gaming | Config only: voice and gameplay sync, layout presets for gameplay plus facecam, user-defined UI-safe crop zones. Event detection deferred. |
| Documentary | Config only: narrative continuity and pacing. Contextual B-roll deferred. |

I would start real-footage testing with the types you clip most. Tell me which and I will move that profile to "full" first.

## 8. Data flow between modules

The AI only ever produces data. Deterministic code turns that data into FFmpeg and Remotion commands. This is where the rule "the LLM never runs shell commands" is enforced.

| Step | Producer | Artifact (Pydantic schema) | Consumer |
| --- | --- | --- | --- |
| 1 | Ingest | `SourceAsset` (path, hash, specs, proxy) | Analysis |
| 2 | Analysis | `MediaAnalysisReport`, `Transcript` | Moment discovery, profile suggestion |
| 3 | Campaign parser | `CampaignConfig` (versioned requirements) | Scoring, compliance |
| 4 | Moment discovery | `CandidateMoment[]` | UI (you adjust timestamps), editing |
| 5 | AI adapter | `EditIntent` (JSON, validated, never commands) | Edit compiler |
| 6 | Edit compiler | `EditDecisionList`: cuts, crop path, zoom keyframes, caption track, audio plan | Clip Editor, renderer |
| 7 | Renderer | `RenderResult` (draft or final file, settings hash, timings) | Compliance, export |
| 8 | Compliance | `ComplianceReport` | UI approval gate, export |
| 9 | Export | `ExportBundle`: video, report, SRT, metadata JSON, CapCut handoff files | You |
| 10 | You, manually | `PerformanceRecord` | Analytics, scoring feedback |

Three controls apply at every handoff:

- **Validation.** Each artifact is parsed by its schema. A failed parse stops the job with a readable error and keeps the raw output for debugging.
- **Idempotence.** Each step caches on input hash, so re-running a project skips finished work and a crashed job resumes at its last completed step.
- **Gate.** Step 9 refuses to run if step 8 holds an unresolved critical issue. The editorial score is not an input to that check.

The CapCut handoff is a small addition: a captionless trimmed clip plus an SRT and a notes file, so you can finish a difficult clip in CapCut Pro when the automated render is not good enough.

## 9. Four-week implementation breakdown

Four weeks is tight for the full brief, and realistic only with the deferrals in this plan. A short Week 0 comes first, because three things must be measured on your laptop before they are committed: Whisper speed and VRAM, a Remotion render, and MediaPipe on Windows.

| Week | Build | Acceptance test | Cut or deferred |
| --- | --- | --- | --- |
| 0 (2 days) | Run `inspect_env.ps1`. Install Python, Node, FFmpeg. Three spikes: Whisper large-v3-turbo on a 10-minute file, a 45-second Remotion render, MediaPipe face tracking on a talking-head clip. Write the numbers into `docs/decisions/`. | Spike results recorded. Model size and render concurrency chosen from measurements. | Nothing |
| 1: Foundation | Repo, FastAPI, SQLite + Alembic, job runner with resource lock, ingest, transcription, campaign and candidate schemas, heuristic moment finder, paste-in bridge, candidate list UI with timestamp editing | A raw video gives a timestamped transcript and 5 or more editable candidates, with no API key | Scene detection and audio curves can slip to Week 2 |
| 2: Editing engine | Clip extraction, 9:16 conversion, MediaPipe face-aware crop, caption builder, ASS draft preview, Remotion compositions for all three styles, `@remotion/player` preview, x264 export presets | A selected candidate becomes a 1080x1920 clip with synced captions in any of the three styles | Active-speaker framing is basic. Custom per-campaign styles are YAML edits only. |
| 3: Intelligence and compliance | Campaign parser with review screen, requirement checklist, 100-point scoring with breakdown, hook options, context check, talking-head, podcast and educational profiles, compliance rules, loudness and caption checks, report page | For a sample campaign: parse rules, recommend clips, render one, and flag a missing mention and a prohibited phrase | Gaming and documentary profiles are config only. Visual quality checks are basic: black frames, face cut-off, caption overflow. |
| 4: Test and harden | Test on 5 footage types and different resolutions, compare against your manual CapCut edits, fix caption and render bugs, performance entry and CSV import, variant diffs, docs, release tag | A real campaign goes from footage to approved export with a reproducible result and a dev log | Analytics dashboards beyond simple tables. Anything that failed testing moves to the deferred list. |

Each week ends with a demo against the golden samples and an updated `docs/dev-log.md`. If a week slips, the next week's lowest-priority item is cut, not the testing.

**Revised in Revision 1 (R5, R7):** the acceptance criteria above are replaced by the stage criteria in R5, and the cut order and exit gates in R7 apply.

## 10. Initial risk assessment

Likelihood and impact are my judgment, not measurements.

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| Scope: the brief is a multi-month product squeezed into four weeks | High | High | Deferred list, weekly cuts, vertical slice first (one footage type end to end) |
| Remotion renders too slowly on the laptop, or its license blocks commercial use | Medium | Medium | Week 0 benchmark. ASS/FFmpeg fallback renderer behind the same interface. Check license before charging users. |
| Whisper plus a render exceed 6 GB VRAM or 16 GB RAM | Medium | High | Resource lock allows one GPU task at a time. Smaller model setting. Render uses CPU for Remotion. |
| Candidate quality is poor in heuristic mode | High | Medium | Use paste-in bridge or an API for ranking. Keep heuristic as the free baseline. Compare against your manual picks in Week 4. |
| LLM returns invalid JSON or invents campaign rules | Medium | High | Schema validation, two retries, every rule must quote its source passage, unknowns flagged |
| Compliance gives false confidence | Medium | High | Status wording is "no issues found by these checks", never "approved". Unverifiable items are warnings. Human sign-off is required. |
| Face tracking and crop fail on gaming, multi-person or fast-motion footage | High | Medium | Manual crop override in the editor. Per-profile crop settings. Fallback to center crop. |
| Platform policies change | High | Medium | Rules live in dated files in `knowledge_base/platform_rules` with a last-verified date and a staleness warning |
| Dependency trouble on Windows (CUDA libraries, mediapipe, long paths) | Medium | Medium | Pin versions in a lockfile. `scripts/inspect_env.ps1` checks everything. Document install in README. |
| Disk fills up | Medium | Medium | Storage cap setting, proxy and draft cleanup, warning before ingest |
| Rejected clips or lost earnings from relying on automated checks | Medium | High | You review every clip. No auto-publishing. Rejection reasons are recorded to improve rules. |
| Copyright and music licensing | Medium | High | No bundled music. Asset license field. Unknown license is a warning. |

## 11. Testing strategy

Media output is checked with measurements, not by eye alone, and AI output is checked against a fixed set of labeled examples.

| Layer | What is tested | How |
| --- | --- | --- |
| Unit (pytest, Vitest) | Schema validation, score math, timestamp snapping, caption line wrapping, requirement extraction on fixed text, FFmpeg command builders (string output only) | Fast, no GPU, runs on every commit |
| AI contract | Valid JSON, retry behavior, rejection of invented rules | Recorded provider responses plus deliberately broken ones. No live API calls in CI. |
| Integration | Ingest to transcript to candidates to render to compliance, on a 60-second clip | Real FFmpeg and Whisper (`tiny` model for speed) |
| Rendering | Output resolution, fps, duration, codec, loudness (about -14 LUFS target, set in the preset), caption start within 100 ms of the spoken word, no text outside safe areas | `ffprobe` and `ebur128` assertions, plus frame extraction at fixed times compared to approved stills with a tolerance |
| Compliance | Each rule has one passing and one failing fixture, including a missing mention, a banned phrase, wrong duration, missing disclosure | Fixture campaigns in `tests/compliance` |
| Golden samples | One short licensed or self-owned clip for each footage type (talking head, podcast, gaming, documentary, entertainment, educational), different resolutions and aspect ratios | Stored in `tests/golden_samples` with expected outputs. Large files stay out of Git. |
| Quality of picks | Do the top 5 candidates include the moments you would pick by hand? | You label good moments in about 5 sources. Track hit rate per profile and per AI mode. This is the main measure of whether the tool is useful. |
| Resource | Peak VRAM, RAM, disk and time for each job | Logged in the `jobs` table. A regression test fails if a job type exceeds its stored budget by a set margin. |
| Manual acceptance | Week 4: compare AI-generated clips against your manual CapCut edits on the same moments | A short written scorecard: editing time saved, quality gaps, bugs |

No test depends on a platform account, and nothing in the suite uploads or scrapes anything.

**Extended in Revision 1 (R4):** adds the mixed-footage smoke suite, audit, config-snapshot, performance-data, ASR evaluation and migration tests.

## 12. Hardware and resource estimates

These are planning estimates from general experience with similar hardware. Week 0 replaces them with measured numbers. The laptop has an RTX 4050 (6 GB VRAM), 16 GB RAM and a 512 GB SSD.

| Task | VRAM | RAM | Rough speed | Rule |
| --- | --- | --- | --- | --- |
| Whisper large-v3-turbo, int8\_float16 | about 2 to 3 GB | 2 to 3 GB | Several times faster than real time | Never alongside another GPU task |
| Scene detection, audio analysis | none | under 1 GB | Faster than real time on CPU | Can run beside other CPU work |
| MediaPipe face tracking | none or small | under 1 GB | Faster than real time at reduced fps | Sample every 2 to 3 frames, interpolate |
| Remotion render, 1080x1920, 30 fps | none (CPU, headless Chromium) | 2 to 4 GB per worker | Slower than real time, likely minutes per clip | Concurrency 1 by default, raise after the Week 0 test |
| FFmpeg x264 final encode | none | under 1 GB | Near real time or faster | Final renders only |
| FFmpeg NVENC | small | under 1 GB | Much faster than real time | Drafts and proxies |
| Local LLM (Ollama, optional) | 4 to 6 GB for a 7 to 8B model | 2 to 4 GB | Slow and weaker | Not run during Whisper or render. Off by default. |
| Backend, browser UI, Windows | none | about 5 to 7 GB combined | n/a | Leaves roughly 9 GB for jobs |

**Storage budget (512 GB SSD).** Default cap for `data/` is 150 GB. A one-hour 1080p source is typically a few GB, a proxy is a fraction of that, and a finished 45-second 1080x1920 clip is typically tens of MB. Drafts and proxies are deleted after a configurable number of days. The app warns before ingest if free space falls below the cap.

**Windows notes.** Keep the project on the SSD and not under OneDrive. Use `pathlib` everywhere and test with spaces in paths. Kill whole process trees when a job is cancelled, so no orphaned FFmpeg or Chromium keeps using RAM. Render while plugged in, on the high-performance power plan, because laptop thermals throttle long jobs.

**Environment inspection.** I could not inspect your laptop from here. Run this in PowerShell and paste me the output, and I will fill in the real numbers:

```powershell
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
python --version; node --version; npm --version; git --version
ffmpeg -version | Select-Object -First 1
ffmpeg -hide_banner -encoders | Select-String nvenc
(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB
Get-PSDrive C | Select-Object Used, Free
Get-ComputerInfo | Select-Object OsName, OsVersion
```

## Deferred features and approval checklist

Nothing from the brief is dropped. These items move out of V1, each with a reason and a target.

| Deferred item | Why | Target |
| --- | --- | --- |
| Speaker labels (pyannote) | Gated model, extra VRAM, large setup cost | V1.5 |
| Real active-speaker detection | Needs a heavy vision model. V1 uses a mouth-movement heuristic. | V1.5 |
| On-screen text OCR (RapidOCR) | Windows and CUDA dependency risk, low value until burned-in captions are a real problem | V1.5 |
| Gameplay event detection and UI-aware framing | Needs per-game vision work. V1 uses manual UI-safe zones. | V2 |
| Automatic contextual B-roll | Needs a licensed source and relevance matching. V1 accepts your own B-roll folder. | V2 |
| Automatic sound-effect placement | V1 allows manual SFX from your own library | V1.5 |
| Beat and BPM sync | Only needed once music sync exists | V2 |
| Custom campaign styles beyond YAML | UI for style editing is not essential for V1 | V1.5 |
| Campaign URL fetching | Pasted text works and avoids scraping and login problems | V1.5 |
| Learned scoring from performance data | Needs enough clips per category before it means anything | After about 100 tracked clips |
| Automated copyright and music matching | Cannot be done reliably offline | Not planned. Manual license field. |
| Packaged installer, accounts, billing, cloud | Commercial infrastructure is premature | After V1 proves itself |

### Decisions I need from you

- [ ] Merge `intelligence/` into `backend/` as one Python package (section 4)
- [ ] Use a threads-and-SQLite job runner instead of a queue server (section 2)
- [ ] Default AI to heuristic plus paste-in bridge, with API providers as optional extras (section 2)
- [ ] Keep Remotion, and check its license terms before any paid release (section 3)
- [ ] Defer OCR, speaker labels and game-event detection as listed above
- [ ] Accept the profile scope in section 7 (three full, one partial, two config-only)
- [ ] Run the environment script and paste the output (section 12)
- [ ] Tell me which footage types and spoken languages (English, Taglish, other) you clip most, so I set the Whisper model and the first full profile

Once you approve or change these, Week 0 starts with the spikes and the environment check. I will not commit to a major architectural choice before that.
