# 0001 Week 0 settings (approved 2026-11-29)

Source: `docs/week0-report.md`, approved by the owner on 2026-11-29.

| Setting | Value |
| --- | --- |
| Whisper | faster-whisper 1.2.1, large-v3-turbo, int8_float16, CUDA. Audio is decoded by our FFmpeg and passed as a NumPy array (faster-whisper's PyAV path breaks on PyAV 19) |
| Language modes | `en`, `tl`, `auto`, `taglish-prompted`. Taglish output defaults to review-every-line until scored. Cebuano out of scope |
| Audience | US first. English results drive defaults |
| Draft renderer | FFmpeg + ASS. Remotion only for final renders of premium styles (0.46x realtime at 4 workers) |
| Remotion workers | 4 |
| Encoders | NVENC for drafts and proxies, x264 for finals. Requires NVIDIA driver 610+ |
| Heavy-job gate | One heavy GPU/render job at a time. Free-RAM check per job type: transcription needs 3 GB free (Whisper ~1.6 GB), other heavy steps such as renders need 5 GB (Remotion ~3.9 GB). Everyday baseline ~12 GB of 15.6 GB in use. *Revised 2026-11-29 by the owner: was a single 5 GB limit, which blocked transcription at ~3.6 GB free.* |
| Face tracking | MediaPipe face detector. Manual crop override is a core feature (16:9 multi-person not proven) |
| FFmpeg | Explicit path in settings, validated at start-up for libx264, libass and loudnorm. PATH is not trusted (raea's minimal build shadows it) |
| Clip length targets | "punchline" 10-20 s and "segment" 60-120 s (see `editing-style-research.md`) |
