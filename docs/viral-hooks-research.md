# Viral on-screen hooks and framing: research notes (2026-12-05)

What Reze's hook writer (`backend/engines/intelligence/hook_writer.py`) and niche presets
(`backend/engines/intelligence/niche.py`) are built on. The sources are mostly creator-tool vendors and marketing
blogs, so treat them as practitioner consensus, not measured results. Reze's own performance tracking should replace
the fixed weights once there is data.

## What the sources agree on

- **Add context; don't echo.** On-screen text that repeats the audio hooks less. The gap between what viewers read
  and what they hear creates the curiosity. Generic openers ("in this clip…", "today we talk about…") hurt.
- **Short and early.** Keep text hooks to about 3 to 8 words and show them in the first 1 to 2 s. Keep them in the
  upper-middle area, clear of the platform's top tabs, right-side buttons and bottom caption area.
- **Formats that recur most:**
  - contrarian claim ("Most people get X wrong")
  - mistake warning
  - list tease ("#6…")
  - curiosity gap ("Nobody tells you this about X")
  - regret or confession ("I wish I knew this sooner")
  - story tease
  - the speaker's own short question
  - "wait for it" for visual payoffs
- **Never overpromise.** A hook that implies something the clip doesn't deliver hurts retention and trust. Reze
  fires a pattern only when the clip's own words support it, and it records the evidence words.

## Creator-native look (money, motivation)

These come from frames of TJR's top YouTube Shorts and clipper edits of him (2026-12-05):

- one sentence-case title pinned at the top for the whole clip, white with a thin outline
- small phrase captions, or none
- no all-caps word-pop and no colour highlight

## Per-niche lean (multipliers in `NICHE_BIAS`)

| Niche | Leans on |
|---|---|
| Business / money | list tease, mistake, regret, contrarian |
| Motivation | contrarian, "nobody tells you", regret |
| Podcast | story tease, truth, question |
| Comedy | story tease, wait for it |
| Gaming / sports | wait for it, story |
| Education / tech | truth, question, list |
| Fitness | mistake, contrarian |

## Gaming framing

- **Fill vertical** (crop): best when there is one subject or one action.
- **Keep original frame** (whole 16:9 frame centred on a blurred copy of itself): best when the surroundings explain
  the play, e.g. a map, a HUD or a multi-enemy fight. A centre crop can cut out what made the moment impressive.

Reze offers both under the "Frame" option. In "keep original frame" mode the title goes above the picture and the
captions go below it.

## Sources

- https://reach.cat/blog/tiktok-hooks-viral-clipping-content/
- https://vexub.com/blog/viral-short-form-video-hooks
- https://www.socialync.io/blog/text-hooks-stop-the-scroll-2026
- https://www.conbersa.ai/learn/podcast-clip-hook-formula
- https://klap.app/blog/hook-examples
- https://blog.eklipse.gg/basic-knowledge/smart-reframing-vs-center-crop-gaming-clips.html
- https://blog.eklipse.gg/basic-knowledge/common-vertical-video-mistakes-streamers-fix.html
