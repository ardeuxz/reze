# Reze: Whop campaign research and performance

Reze's source context is sponsored clipping campaigns from Whop and similar networks. The current social outputs are
TikTok, Instagram Reels and Facebook Reels; YouTube Shorts is excluded by the owner. Public references are discovery
leads. Your own campaign exports are the performance evidence.

## Shipped foundation

- Campaign Research uses a local Reze project as the Whop campaign identity. It builds a platform-scoped Google query
  and opens it in the user's browser with U.S./English search preferences.
- Reze makes no search API call, incurs no search API fee, and does not fetch, display, or store result pages. The
  phrase the user enters goes directly to Google after they click; keep private campaign details out of the query.
- Search results are leads to inspect manually. Search rank and public post counters are not proof of campaign success
  or U.S. audience fit; inspect the original post yourself.
- CSV performance imports are campaign- and platform-scoped. They can include total and U.S. 7-day views, watch
  metrics, shares, saves and comments. Each row can link to the exact immutable clip revision. The data stays local.
- Summary medians are descriptive only. There is no confidence percentage, viral odds, publishing action, scraping, or
  source-media download in this workflow.

## Access limits that shape the design

- TikTok's Research Tools are limited to approved non-commercial research; creators, advertisers and commercial users
  are not eligible. Reze therefore does not use them for public competitor discovery.
- Meta Insights APIs report on Instagram professional accounts and Facebook Pages/assets that the user manages; they
  are not a general public database of competitors' U.S. audience analytics.
- Public web search does not expose authoritative U.S. audience performance for other creators. Reze does not scrape
  those pages or use search results as training data.
- Use official exports or manual reporting from the creator's own accounts for U.S. audience outcomes. Whop campaign
  eligibility, payout rules and campaign budgets remain distinct from a platform's public view counts.

## Next implementation steps

1. **Campaign reference notes.** Add a user-authored note form for manually observed broad traits (hook shape, setup,
   pacing, payoff and CTA) after the user opens a reference. Store only the user's notes and campaign context; do not
   save third-party snippets or turn a reference into a copy template.
2. **Normalize performance windows.** Add 24-hour, 72-hour and 7-day readings and provenance while preserving the
   platform and country dimensions. Show missing data explicitly and never infer U.S. views from public totals.
3. **Link decisions to outcomes.** Require the clip revision, hook choice and candidate decision to be traceable for a
   labeled result. Record the user's verdict confidence separately from transcript/evidence confidence.
4. **Benchmark before prediction.** Compare candidates only with similar clips from the same campaign/platform and
   show sample count, U.S. metrics and uncertainty. Abstain when data is sparse or conflicting.
5. **Validate before showing odds.** Use chronological held-out evaluations, check calibration and errors by platform,
   and set thresholds from evidence. If the user's verdict is low-confidence, Reze can recommend a better-supported
   alternative with reasons; it must not silently override an explicit rejection.
6. **Improve under review.** Propose ranking changes and compare them offline against the current scorer. Require the
   user to accept a validated profile before it changes live scoring.

## Claude Code handoff for the next implementation

```text
Continue Reze's Whop campaign work from docs/research-roadmap.md. Inspect git status and current diffs before editing.
Preserve clipping, rendering, audit and compliance behavior. Implement the next smallest complete increment: user-
authored campaign reference notes for TikTok, Instagram Reels and Facebook Reels, storing only manual observations and
the notes the user explicitly saves. Do not store third-party search snippets or metrics, scrape sites, download source
clips, add YouTube Shorts, publish content, add OAuth, train a model, or show audience probabilities. Add a migration,
API validation, UI, tests and docs. Run backend and frontend verification. Keep the research path API-free and zero-cost.
```
