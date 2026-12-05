# Short-form editing style research (TikTok, 2026-11-29)

Method: browsed TikTok signed out in Claude's built-in browser. Hashtag pages #podcastclips, #podcastph,
#streamerclips, #valorantclips, #gamingclips, #documentary, #storytime, #facecam, plus the Explore page.
About 20 clips looked at closely (frames, length, engagement). Engagement is likes/shares as shown on the
video page; view counts are not visible signed out. **Small, non-random sample: treat as observations,
not statistics.** Hashtag pages favour recent and popular posts, which is a selection bias.

## What the high-engagement clips have in common

| Pattern | Seen on | Notes for the product |
| --- | --- | --- |
| **Captions 1 to 4 words at a time, mid-frame** (about 55 to 65% down), not at the bottom | Almost every podcast clip | Bottom 20% is covered by TikTok's own UI (caption, username). Default caption Y should be mid-lower, inside a safe zone. |
| **Bold uppercase sans with heavy outline**, white base, **one keyword per line coloured** (pink, yellow, green) | Joe Rogan clip (75.4K likes), betterEveryday, Theo Von (1.7M likes, plain white only) | Word-level timing from Whisper is required. "Highlight keyword" is a style option, not the default: the biggest clip seen used plain white. |
| **Emoji pop-ins** next to the caption word | Humanity Talks, Bare It All | Cheap to add; low priority. |
| **Big headline card on screen** (2 to 4 lines, yellow or white, above or over the subject) stating the takeaway | Life Loading (77.8K likes), Mel Robbins, History Anatomy | This is the "hook" rendered as text. Supports the plan's hook-options feature; needs a title-card layer separate from word captions. |
| **Tight single-face crop with the mic in frame** | Nearly all podcast clips | Face-aware crop matters more than two-speaker framing. Supports R7 cut #4 (two-speaker framing) if behind. |
| **Split screen for gaming: facecam top ~40%, gameplay bottom, caption at the seam** | sayuiusv horror clip (1.6M likes, 479.4K shares, 14.7 s), zbutzy | Gaming needs a split layout with a manual facecam rectangle, not face-aware crop of the whole frame. |
| **White "tweet-style" context box** at the top explaining the moment | #streamerclips (flzsh, Marlon) | A text-box overlay style; low cost. |
| **Music bed under speech** (slowed songs, instrumental) | Humanity Talks, Life Loading | Background music is common in clips; "no bundled music" (R6) still stands. Ducking under speech is useful. |
| **Channel watermark / logo** in a corner | Most clip accounts | Per-profile logo overlay. |
| **Edited in CapCut** (TikTok shows the "CapCut" tag) | Life Loading, History Anatomy, sayuiusv, zbutzy | Confirms CapCut is the comparison baseline in R5. |

## Lengths

| Type | Lengths seen | Example |
| --- | --- | --- |
| Viral reaction / gaming | 9 to 15 s | jaybvfx 9.3 s (286.4K likes), sayuiusv 14.7 s (1.6M likes), Theo Von 12.1 s (1.7M likes) |
| Podcast wisdom clips | 1 to 2 min | Rogan 1:08, Bare It All 1:31 and 1:52 |
| Storytime / long talk | 6 to 10 min | natalie 6:29 (1.6M likes), History Anatomy 10:01, Jericho O Morales 10:11 |

Two very different winning lengths: ultra-short punchline clips and long storytime. The clip generator should
offer both a "punchline" target (10 to 20 s) and a "segment" target (60 to 120 s), not one fixed length.

## Philippine / Taglish podcast scene

Dominated by Bare It All Podcast (Dani Barretto), Life Loading, Podcast PH, Epic Podcast, From The Heart.
Style differs from US clips: **sentence-case lines on a small white box**, Taglish captions written as spoken,
an emoji at the end, placed just above the mic. Comments are in Tagalog and English. Caption styling for
the Taglish profile should support this "boxed sentence" style, not only the uppercase word-pop style.

## Formats seen that are out of scope

- Faceless AI-voiced Reddit stories over slime, food or parkour footage (#storytime). Big genre, but it is not clipping.
- Music-only gameplay montages (#valorantclips). No speech, so nothing for Whisper; beat sync is deferred.
- Videos labelled "Contains AI-generated media" (History Anatomy): AI narration is common in documentary-style accounts.

## Not checked

View counts, retention, posting time, audio trends, anything requiring sign-in. No clip was downloaded.
