# Week 0 report (draft for owner approval)

Date: 2026-11-29. Machine: the development laptop (RTX 4050, 16 GB RAM). All numbers measured on this laptop; nothing taken from the plan's
earlier estimates. Single runs unless stated, so treat timings as ±10-20%. Raw data: `week0/results/`.

**Status: Week 0 exit gate NOT fully met.** Missing: scored accuracy (WER) against references, a 16:9 US English
talking-head or podcast sample, Cebuano (dropped by owner), the full Whisper model matrix. See "Not tested".

## 1. Environment findings

| Item | Finding |
| --- | --- |
| GPU | RTX 4050 Laptop, 6141 MiB VRAM, plus Intel UHD (hybrid). Driver updated during Week 0: 581.60 → 621.40 |
| CPU / RAM | i5-13420H 8C/12T, 15.6 GB RAM |
| Everyday memory load | **11.6-12.6 GB in use before any benchmark** (Claude app ~2.3 GB, ChatGPT ~1.3 GB, Notion ~1.2 GB, MCP node servers ~0.8 GB, Windows). Only ~3-4 GB free in normal use |
| Disk | C: 86 GB free |
| Python | None installed at start (Store stub only). Installed 3.12.10 (user scope, winget) |
| Node / Git | Node 26.13.1, npm 11.20, Git 2.56.1 |
| FFmpeg | First on PATH is raea's minimal build (`~\.raea\bin`): no GPL, x264, libass or NVENC. Full builds exist at `%USERPROFILE%\Tools\ffmpeg-9.0.2-essentials_build` (used) and `C:\ffmpeg\ffmpeg-master-latest-win64-gpl` |
| NVENC | Needs driver 610+ (NVENC API 13.1) with both full FFmpeg builds. Works after the driver update |
| Long paths | Was disabled; owner enabled it |
| Power plan | Balanced scheme (Windows power mode setting not verified from here) |

Windows compatibility problems found: PATH order (wrong FFmpeg), no Python, driver too old for NVENC,
long paths off, PowerShell 5.1 writes JSON with a BOM, faster-whisper 1.2.1 incompatible with PyAV 19
(see section 6).

## 2. Benchmark results

### Whisper (faster-whisper 1.2.1, CTranslate2 4.9.1, CUDA, large-v3-turbo, int8_float16)

Settings: beam 5, VAD on, word timestamps, condition_on_previous_text off, auto language, first 3 min of each sample.
Model load: 61.7 s first time (includes download), 4.4 s cached. GPU memory for the model: 777-969 MB above baseline.
Host RAM ~1.6 GB.

| Sample | Audio s | Speed (x realtime) | Words | Avg word prob | Detected |
| --- | --- | --- | --- | --- | --- |
| vertical_en_01 (US storytime) | 180 | 38.3 | 565 | 0.975 | en |
| podcast_edit_01 (US podcast, edited) | 30.4 | 19.8 | 143 | 0.969 | en |
| gaming_en_01 (US commentary) | 14.5 | 19.4 | 47 | 0.957 | en |
| documentary_en_01 (AI narration + music) | 180 | 22.9 | 502 | 0.987 | en |
| podcast_en_01 (Filipino students, English) | 180 | 49.2 | 300 | 0.959 | en |
| podcast_taglish_01 | 111.5 | 28.3 | 300 | 0.963 | tl |
| podcast_taglish_01 + Taglish prompt | 111.5 | 26.7 | 300 | 0.966 | tl |

No repeated-segment loops on any sample, including the music-bed documentary. Tagalog is in the model's language list;
Cebuano is not.

Unscored observation: US English transcripts read clean. podcast_en_01 has obvious errors on accented speech
("you said you are supreme ... glasses suspended" for what sounds like "your house was submerged ... classes
suspended") while average word probability stays at 0.959. **Word probability is not a usable accuracy proxy.**
The Taglish prompt mainly merged segments into longer ones; no visible accuracy change.

### MediaPipe face detection (MediaPipe 1.2.3, frames downscaled to 640 px wide, every 3rd frame, first 2 min)

| Sample | Frames | Detector x realtime | Face found % | Landmarker face % |
| --- | --- | --- | --- | --- |
| podcast_taglish_01 (vertical, 1 person) | 1114 | 22.7 | 100.0 | 96.5 |
| vertical_en_01 (vertical, 1 person) | 1200 | 16.1 | 99.2 | 98.9 |
| podcast_edit_01 (vertical, 2 people) | 305 | 19.2 | 98.0 | 86.2 |
| podcast_en_01 (16:9, 3 people, 1024x576) | 1198 | 25.8 | 52.0 | 11.0 |
| gaming_en_01 (split screen facecam) | 146 | 15.7 | 40.4 | 7.5 |
| documentary_en_01 (B-roll) | 1200 | 25.6 | 10.3 | 5.6 |

### FFmpeg (Gyan 9.0.2, 45 s from documentary_en_01 → 1080x1920)

| Test | Wall s | Output MB |
| --- | --- | --- |
| x264 veryfast crf20 | 7.87 | 31.2 |
| x264 medium crf18 | 19.84 | 43.5 |
| NVENC p5 cq23 | 5.18 | 48.0 (+214 MB VRAM) |
| ASS caption burn-in (x264 veryfast) | 8.00 | 31.3 |
| loudnorm measure | 1.88 | |

On the synthetic source NVENC was no faster than x264 veryfast (5.17 vs 5.06 s); on real footage it was 1.5x faster.

### Remotion 4.0.547 (synthetic source, 450 frames 1080x1920 30 fps, caption over video)

| Workers | fps | x realtime | Remotion peak RSS |
| --- | --- | --- | --- |
| 1 | 6.53 | 0.22 | 3.65 GB |
| 2 | 10.49 | 0.35 | 3.87 GB |
| 4 | 13.94 | 0.46 | 3.86 GB |

## 3. Recommended configuration (applying the plan's fixed rules)

| Decision | Rule | Measured | Recommendation |
| --- | --- | --- | --- |
| Whisper model | Best accuracy under ~4 GB GPU and >5x realtime | large-v3-turbo int8_float16: <1 GB GPU, 19-49x | **large-v3-turbo int8_float16 as default.** It passes both limits by a wide margin. Whether large-v3 is more accurate is untested (full matrix) |
| Taglish / Cebuano mode | Lowest measured error, else review-every-line | No WER yet | **Review-every-line for Taglish** until scored. Cebuano: not supported by the model, out of scope per owner |
| Remotion workers | Highest fps with system memory under ~11 GB | Baseline alone is ~12 GB; Remotion adds ~3.9 GB at any worker count | **Rule cannot be met as written.** Proposed: 4 workers, and the job runner refuses heavy jobs when free RAM < 5 GB. Needs owner approval |
| Renderer plan | Remotion < 0.5x realtime → ASS for drafts | 0.46x at 4 workers | **Drafts use FFmpeg + ASS. Remotion only for final renders of premium styles** |
| Face tracking | ≥90% on talking-head and podcast | 98-100% on vertical single/dual speaker; 52% on the low-res 3-person wide shot | **Pass for vertical/close shots. Not proven for 16:9 multi-person podcasts**: keep the manual crop override as a core feature until a real US 16:9 podcast is tested |
| NVENC or x264 | NVENC drafts if present; x264 finals unless no visible gap | NVENC 1.5x faster on real footage, larger files | **NVENC for drafts, x264 veryfast/medium for finals.** Owner has not compared quality yet |

## 4. Dependency installation plan

- Python 3.12 (python.org via winget), one venv in the backend.
- Pin `faster-whisper==1.2.1` and `ctranslate2==4.9.1` with `nvidia-cublas-cu12` and `nvidia-cudnn-cu12` wheels; add the
  wheel `bin` folders to the DLL search path at start-up (already done in `common.add_nvidia_dll_dirs`). Pass audio
  as a NumPy array decoded by our FFmpeg, never through faster-whisper's PyAV path, or pin `av<15`.
- `mediapipe==1.2.3` (Tasks API), `opencv-python-headless`.
- FFmpeg: the app takes an explicit FFmpeg path in settings (do not rely on PATH; raea's build shadows it). Require
  libx264, libass, loudnorm; NVENC optional. Requires NVIDIA driver 610+ for NVENC with current builds.
- Node 26 + Remotion 4.0.547 behind `render_composition(spec)`; works with long paths enabled.
- Licences: unchanged from plan R6. Remotion needs a company licence for a paid product.

## 5. Known limitations

- Sample set is small and mostly third-party TikTok downloads (re-encoded, watermarked, mostly vertical, 576-1280 px).
  None are campaign source footage. All marked "do not keep" in `RIGHTS.csv`.
- Only one 16:9 talking sample with real speakers, and it is Philippine-accented English, not US.
- The gaming sample is 14.5 s; documentary narration is AI-generated.
- Accuracy is unscored. Confidence scores did not reveal visible errors.
- RAM headroom is the tightest constraint on this machine, more than VRAM (Whisper uses <1 GB of 6 GB).
- Remotion numbers are from a synthetic source.

## 6. Kit fixes made during Week 0

1. `run_week0.ps1`: pip error check read `pip freeze`'s exit code. Fixed.
2. `run_week0.ps1`: added `-FfmpegDir` and a warning for FFmpeg builds without x264/libass/NVENC.
3. `make_report.py`: read env.json as `utf-8-sig` (PowerShell BOM); env section was silently missing.
4. `common.py`: failed commands report the first stderr line naming the error.
5. `common.py` / `make_report.py`: record system memory in use before each test.
6. `bench_whisper.py`: every transcription failed with `TypeError: open() got an unexpected keyword argument
   'metadata_errors'` (faster-whisper 1.2.1 vs PyAV 19). Now feeds a NumPy array from the FFmpeg-extracted WAV.

## 7. Architecture and schedule changes proposed

- Job runner: add a free-RAM check before heavy jobs (Whisper, final renders), not only the GPU lock. Rationale: ~12 GB
  everyday baseline.
- FFmpeg path is a setting, validated at start-up, not taken from PATH.
- Clip lengths: offer a "punchline" target (10-20 s) and a "segment" target (60-120 s); see `editing-style-research.md`.
- Gaming: split-screen layout with a user-drawn facecam rectangle, rather than face-aware crop.
- Owner direction: US audience first. English results drive defaults; Taglish is a secondary check; Cebuano dropped.
- Schedule: Week 1 can start once the owner approves this report; WER scoring and a US 16:9 sample can run in parallel
  in Week 1 without blocking it, if the owner accepts that.

## 8. Not tested

Full Whisper matrix (large-v3, distil-large-v3, medium, float16) · WER/CER against typed references · Cebuano ·
16:9 US podcast or talking head · Remotion on real footage · 60 fps gaming · 4K or 720p 16:9 source ·
NVENC vs x264 visual quality · thermals and sustained runs.
