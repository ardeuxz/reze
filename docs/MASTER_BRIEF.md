PROJECT MASTER BRIEF: AI CLIPPING AGENT

Project Objective

Design and build a powerful, AI-assisted short-form video clipping and production system.

This is not intended to be another basic AI clipping tool that automatically finds interesting sentences, adds generic subtitles, and exports videos.

The goal is to create an intelligent production system that can understand campaign requirements, analyze different types of raw footage, identify compelling moments, make editorial decisions, produce professionally edited short-form content, verify campaign compliance, and learn from actual performance data.

The product must initially serve as a personal production tool for maximizing clipping efficiency and campaign earnings, but its architecture must support eventual commercialization as a subscription-based platform.

Development philosophy: Personal tool first. Commercial product later.

1. Project Requirements and Constraints

User and environment

- Primary business model: Sponsored clipping campaigns through Whop and similar networks.
- Target platforms: TikTok, Instagram Reels, Facebook Reels, and YouTube Shorts.
- Hardware: Windows gaming laptop.
- GPU: NVIDIA RTX 4050.
- RAM: 16GB.
- Storage: 512GB SSD.
- Operating environment: Windows.
- Existing editing software: CapCut Pro.
- Available AI development tools: Claude, ChatGPT, and Codex.

The initial system should operate locally on the laptop wherever practical.

Avoid unnecessary cloud infrastructure, expensive subscriptions, and paid APIs during V1.

Design integrations so that external AI providers can be added or replaced without rewriting the core application.

Important: Do not assume that a ChatGPT or Claude subscription includes API credits. Keep API integrations optional and configurable.

Creative direction

Creative freedom: HYBRID.

The system should combine:

- Clean professional editing.
- Intelligent pacing.
- Dynamic captions.
- Selective kinetic typography.
- Subtle zooms and reframing.
- Contextual B-roll.
- Appropriate sound design.
- Creative visual storytelling.

Avoid excessive transitions, unnecessary effects, generic templates, and over-animated captions.

The final result should feel intentionally edited by a competent human editor, not mechanically generated.

Supported footage

The system must be designed for mixed source material:

1. Talking-head videos.
2. Podcasts and interviews.
3. Gaming footage.
4. Documentaries.
5. Entertainment and commentary.
6. Educational content.
7. Multi-speaker conversations.
8. Other general video formats.

Do not hardcode the system around podcast footage or talking-head videos.

Instead, implement content-aware editing profiles that can be selected or recommended based on source analysis.

---

2. Proposed System Architecture

Build a modular local-first application with separate processing, intelligence, rendering, and data layers.

Architecture overview

RAW VIDEO + CAMPAIGN BRIEF
|
v

1. INGESTION ENGINE
   |
   v
2. MEDIA ANALYSIS ENGINE
   |
   +--> Audio analysis
   +--> Speech transcription
   +--> Scene detection
   +--> Visual analysis
   +--> Speaker detection
   |
   v
3. EDITORIAL INTELLIGENCE ENGINE
   |
   +--> Content understanding
   +--> Moment discovery
   +--> Hook evaluation
   +--> Context validation
   +--> Clip scoring
   |
   v
4. EDITING ENGINE
   |
   +--> Clip extraction
   +--> Smart reframing
   +--> Caption generation
   +--> Motion graphics
   +--> Audio processing
   +--> B-roll placement
   |
   v
5. COMPLIANCE AND QUALITY ENGINE
   |
   +--> Campaign validation
   +--> Platform checks
   +--> Audio checks
   +--> Caption checks
   +--> Visual inspection
   |
   v
6. EXPORT ENGINE
   |
   v
   FINISHED VIDEO + REPORT + PROJECT METADATA
   |
   v
7. PERFORMANCE INTELLIGENCE
   |
   +--> Analytics collection
   +--> Historical comparisons
   +--> Creative feedback
   +--> Improved recommendations

All modules must communicate through defined data schemas rather than tightly coupled prompts or scripts.

3. Recommended Technology Stack

Use the following stack as the initial technical baseline.

Backend and orchestration

- Python 3.12 or another compatible, supported version.
- FastAPI for the local application backend.
- Pydantic for structured data validation.
- SQLite for persistent metadata.
- SQLAlchemy for database access.
- Python subprocess interfaces for external media-processing tools.

The backend should orchestrate jobs, manage project state, and communicate with the editing engine.

Video and audio processing

FFmpeg

- Video extraction.
- Cutting and concatenation.
- Scaling and cropping.
- Audio normalization.
- Encoding.
- Final rendering and export.

faster-whisper

- Speech transcription.
- Word-level timestamps.
- Optional voice activity detection.
- Multilingual transcription where supported.

PySceneDetect

- Scene change detection.
- Shot segmentation.
- Visual indexing.

OpenCV

- Frame analysis.
- Image processing.
- Object and motion tracking where necessary.

MediaPipe

- Face detection.
- Facial landmarks.
- Speaker framing assistance.

librosa

- Audio analysis.
- BPM detection.
- Beat tracking.
- Audio feature extraction.

PaddleOCR

- Detection of existing text within source footage.
- Identification of embedded subtitles or visual text when needed.

Rendering and motion graphics

Remotion

- React-based video compositions.
- Animated captions.
- Kinetic typography.
- Custom transitions.
- Reusable visual components.
- Branded templates.

Use FFmpeg for media operations and Remotion for sophisticated visual compositions.

Do not force every editing operation through Remotion.

Frontend

Use React with TypeScript.

Recommended UI approach:

- Vite.
- Tailwind CSS.
- A component-based interface.
- A local project dashboard.
- Job progress indicators.
- Candidate selection and preview.
- Editing configuration.
- Compliance reports.
- Export management.

The interface should be clean, professional, and practical rather than overloaded with controls.

AI layer

Create a provider-independent AI adapter.

Support configurable integrations for:

- Claude.
- OpenAI-compatible APIs.
- Other compatible language models in the future.

The AI layer should handle:

- Campaign brief interpretation.
- Transcript understanding.
- Editorial decisions.
- Hook generation and evaluation.
- Clip candidate ranking.
- Context verification.
- Compliance reasoning.
- Performance analysis.

Use structured JSON outputs validated through Pydantic.

Never let the LLM directly execute arbitrary FFmpeg commands or unrestricted shell instructions.

---

4. Folder Structure

Create a clean, scalable repository structure.

clipper-agent/
|
|-- backend/
|   |-- app/
|   |   |-- api/
|   |   |-- core/
|   |   |-- database/
|   |   |-- models/
|   |   |-- schemas/
|   |   |-- services/
|   |   |-- workers/
|   |   |-- main.py
|   |
|   |-- requirements.txt
|
|-- frontend/
|   |-- src/
|   |   |-- components/
|   |   |-- pages/
|   |   |-- features/
|   |   |-- hooks/
|   |   |-- services/
|   |   |-- types/
|   |   |-- App.tsx
|   |
|   |-- package.json
|
|-- renderer/
|   |-- src/
|   |   |-- compositions/
|   |   |-- captions/
|   |   |-- typography/
|   |   |-- transitions/
|   |   |-- effects/
|   |   |-- templates/
|
|-- intelligence/
|   |-- campaign_parser/
|   |-- transcription/
|   |-- media_analysis/
|   |-- moment_detection/
|   |-- editorial_scoring/
|   |-- compliance/
|   |-- performance/
|   |-- ai_providers/
|
|-- profiles/
|   |-- talking_head/
|   |-- podcast/
|   |-- gaming/
|   |-- documentary/
|   |-- entertainment/
|   |-- educational/
|
|-- knowledge_base/
|   |-- platform_rules/
|   |-- editing_principles/
|   |-- campaign_playbooks/
|   |-- house_style/
|   |-- research/
|
|-- data/
|   |-- projects/
|   |-- campaigns/
|   |-- raw_videos/
|   |-- transcripts/
|   |-- candidates/
|   |-- renders/
|   |-- analytics/
|   |-- database/
|
|-- tests/
|   |-- unit/
|   |-- integration/
|   |-- rendering/
|   |-- compliance/
|   |-- golden_samples/
|
|-- docs/
|   |-- architecture/
|   |-- schemas/
|   |-- development/
|   |-- decisions/
|
|-- scripts/
|-- config/
|-- .env.example
|-- README.md

Adjust this structure if implementation evidence supports a better design. Avoid creating empty modules merely to make the architecture look sophisticated.

Keep raw media separate from application source code.

Never commit API keys, campaign credentials, private footage, or personal analytics to Git.

---

5. Core Agent Skills

Implement these as independent capabilities with clear inputs and outputs.

Skill A: Campaign Intelligence

Input:

- Campaign PDF.
- Campaign URL or copied campaign instructions.
- Manually supplied requirements.

Responsibilities:

- Extract campaign objectives.
- Identify sponsor name.
- Identify required mentions.
- Identify required CTAs.
- Identify prohibited statements.
- Extract target audience and geography.
- Extract duration requirements.
- Identify monetization and eligibility conditions.
- Identify disclosure requirements.
- Identify source footage restrictions.

Output:
A structured campaign configuration.

Every extracted requirement must retain its source or supporting passage.

Unknown requirements must be flagged rather than invented.

Skill B: Media Understanding

Responsibilities:

- Inspect source resolution and frame rate.
- Analyze audio.
- Generate transcripts.
- Detect scene changes.
- Identify speakers where feasible.
- Identify visual subjects and important events.
- Detect embedded captions and text.
- Determine suitable editing profiles.

The system must recognize that gaming footage, documentaries, and podcasts require different editorial approaches.

Output:
A media analysis report containing timestamps and structured observations.

Skill C: Moment Discovery

This is one of the most important components.

Identify potential clips based on:

- Strong opening statements.
- Unexpected revelations.
- Interesting explanations.
- Conflicts and disagreements.
- Questions and answers.
- Humor.
- Emotional changes.
- Surprising events.
- Complete stories.
- Useful information.
- Strong conclusions.

Preserve context.

Do not select a sentence simply because it sounds interesting if the surrounding conversation changes its meaning.

The system should generate multiple candidate segments from the same source video.

For each candidate, provide:

- Start and end timestamps.
- Transcript.
- Suggested hook.
- Main topic.
- Narrative structure.
- Why it may be interesting.
- Potential weaknesses.
- Estimated duration.
- Editorial score.
- Confidence level.

The user must be able to adjust timestamps before rendering.

Skill D: Editorial Intelligence

Create content-aware editing profiles.

Talking-head profile

- Face-aware vertical reframing.
- Intelligent pauses removal.
- Subtle zooms.
- Natural pacing.
- Synchronized captions.

Podcast profile

- Speaker detection.
- Active-speaker framing.
- Multi-speaker layouts.
- Question-and-answer continuity.
- Conversational context preservation.

Gaming profile

- Gameplay event awareness.
- Voice and gameplay synchronization.
- Important action detection where technically feasible.
- Reaction-focused moments.
- Appropriate gameplay framing.
- Avoid covering important game UI.

Documentary profile

- Narrative continuity.
- Contextual B-roll.
- Important event preservation.
- Visual variety.
- Information hierarchy.
- Appropriate cinematic pacing.

Entertainment profile

- Reaction timing.
- Comedic pauses.
- Visual punch-ins.
- Sound design.
- Contextual captions.
- Appropriate fast-cut editing.

Educational profile

- Clear explanations.
- Highlighted concepts.
- Supporting graphics.
- Diagrams where useful.
- Controlled pacing.
- Readability.

Profiles should be composable. A clip can use multiple profiles simultaneously.

Skill E: Caption and Typography Engine

Implement:

- Word-level timestamps.
- Accurate transcription.
- Intelligent sentence segmentation.
- Automatic line wrapping.
- Keyword emphasis.
- Multiple animation presets.
- Font selection.
- Safe-area positioning.
- Platform-specific layout configurations.

Create three initial visual styles:

1. Editorial Premium.
2. Dynamic High-Energy.
3. Clean Educational.

Allow custom campaign-specific styles.

Do not apply animation to every word indiscriminately.

Skill F: Compliance Auditor

Maintain separate checks for:

- Campaign requirements.
- Platform policies.
- Copyright and source permissions.
- Music licensing.
- Sponsored-content disclosures.
- Misleading claims.
- Missing sponsor mentions.
- CTA accuracy.
- Duration requirements.

Classify issues as:

- Critical: export approval blocked.
- Warning: human review required.
- Informational: no immediate action required.

Do not assume that a campaign's permission to use footage automatically establishes platform monetization eligibility.

Skill G: Performance Intelligence

Store:

- Campaign ID.
- Clip ID.
- Platform.
- Publishing date.
- Views at 24h, 72h, and 7d.
- Average watch time.
- Average percentage viewed.
- Completion rate where available.
- Shares.
- Saves.
- Comments.
- Eligible views.
- Earnings.
- Rejection status.
- Rejection reasons.

Use available official analytics, authorized exports, and manual reporting.

Do not scrape platforms or bypass their terms.

The system should compare editing decisions against actual results and gradually improve recommendations.

---

6. Clip Potential Scoring

Implement an initial 100-point editorial scoring system.

Suggested initial weighting:

- Hook strength: 20.
- Narrative completeness: 15.
- Curiosity and tension: 15.
- Emotional impact: 10.
- Clarity and context: 10.
- Payoff strength: 10.
- Visual interest: 10.
- Campaign relevance: 10.

This is a heuristic, not a statistically validated prediction.

The system must separately calculate compliance status.

Never allow a high editorial score to override a critical compliance failure.

Display:

- Editorial score.
- Score breakdown.
- Strengths.
- Weaknesses.
- Compliance status.
- Prediction confidence.
- Explanation of the recommendation.

Do not claim that a clip has a particular probability of going viral without sufficient historical data and a validated predictive model.

---

7. House Style and Creative Differentiation

Build a reusable creative design system.

Initial direction:

Editorial Premium

- Charcoal.
- Off-white.
- Selective amber accents.
- Modern sans-serif typography.
- Controlled zooms.
- Minimal sound design.

Dynamic High-Energy

- Large typography.
- Selective color emphasis.
- Faster pacing.
- Carefully timed sound effects.
- More visual interruptions.

Clean Educational

- Light or neutral backgrounds where appropriate.
- Clear typography.
- Supporting diagrams.
- Highlighted concepts.
- Minimal distractions.

Recommended font candidates:

- Inter.
- Manrope.
- Space Grotesk.

Allow fonts, colors, caption placement, animation speed, and typography to be configured through style profiles.

Create reusable Remotion compositions instead of individually coding each clip.

Implement a variant-generation system that can produce alternative:

- Hooks.
- Caption styles.
- Pacing configurations.
- Visual treatments.

Keep variant comparisons controlled and record the differences.

Do not automatically publish duplicate or near-identical versions.

---

8. User Interface

The application should provide the following main sections.

Dashboard

- Recent projects.
- Active processing jobs.
- Completed clips.
- Campaign overview.
- Basic productivity statistics.

New Project

- Import source videos.
- Import campaign requirements.
- Choose target platform.
- Choose editing profile.
- Configure output duration.

Analysis

- Transcription progress.
- Media analysis.
- Candidate moments.
- Editorial scoring.
- Suggested editing styles.

Clip Editor

- Preview video.
- Adjust start and end timestamps.
- Edit captions.
- Change typography.
- Modify crop and framing.
- Adjust music and sound effects.
- Select visual presets.

Compliance

- Campaign requirements checklist.
- Detected violations.
- Missing disclosures.
- Unverified claims.
- Human approval.

Export

- Resolution.
- Frame rate.
- Codec.
- Bitrate.
- Output format.
- Export progress.
- Final quality report.

Analytics

- Historical clip performance.
- Campaign comparisons.
- Editing time.
- Eligible views.
- Earnings.
- Performance by hook type and editing profile.

Do not overbuild the analytics interface before actual performance data exists.

---

9. V1 Implementation Scope

Build a functional first version within approximately four weeks of focused development.

Week 1: Foundation

Tasks:

1. Inspect the development environment.
2. Initialize the repository.
3. Establish Python and Node environments.
4. Install and verify FFmpeg.
5. Set up FastAPI.
6. Set up SQLite.
7. Create campaign and clip schemas.
8. Implement video ingestion.
9. Implement transcription.
10. Generate candidate moments from transcripts.
11. Implement manual timestamp editing.

Acceptance criteria:

Given a raw video, the application can produce a timestamped transcript and multiple editable candidate moments.

Week 2: Editing Engine

Tasks:

1. Implement clip extraction.
2. Implement vertical conversion.
3. Integrate MediaPipe.
4. Implement basic face-aware framing.
5. Generate synchronized captions.
6. Implement caption styles.
7. Integrate Remotion.
8. Implement FFmpeg export.
9. Add export presets.

Acceptance criteria:

A selected candidate can be converted into a properly formatted vertical video with synchronized captions and configurable visual styling.

Week 3: Intelligence and Compliance

Tasks:

1. Implement campaign parsing.
2. Implement structured campaign requirements.
3. Build editorial scoring.
4. Implement hook analysis.
5. Implement narrative completeness checks.
6. Add editing profiles.
7. Implement campaign compliance validation.
8. Implement audio and visual quality checks.
9. Generate reports.

Acceptance criteria:

The agent can analyze a campaign, recommend candidate clips, produce a finished video, and identify compliance issues.

Week 4: Testing and Refinement

Tasks:

1. Test multiple source footage categories.
2. Test different aspect ratios and source resolutions.
3. Compare AI-generated clips against manual edits.
4. Fix rendering and caption issues.
5. Build analytics input.
6. Implement performance records.
7. Add variant comparisons.
8. Create documentation.
9. Prepare the first stable release.

Acceptance criteria:

The system can process real campaign footage through the complete workflow with human approval and reproducible results.

---

10. Engineering Rules

These rules are mandatory.

1. Prefer simple, reliable implementations over unnecessary abstractions.
2. Separate AI reasoning from deterministic media processing.
3. Validate all AI-generated structured data.
4. Keep campaign rules versioned.
5. Preserve original source files.
6. Never overwrite source footage.
7. Keep processing jobs resumable where practical.
8. Implement meaningful error handling.
9. Log processing failures.
10. Track processing time and resource usage.
11. Avoid unnecessary GPU memory consumption.
12. Generate previews before expensive final renders.
13. Keep the application modular.
14. Include unit and integration tests.
15. Never fabricate campaign requirements or performance statistics.
16. Never automatically publish or interact with platform accounts in V1.
17. Require human approval for critical compliance issues.
18. Document licensing obligations for every major dependency.
19. Keep secrets outside source control.
20. Design for eventual commercial use without prematurely building SaaS infrastructure.

Hardware optimization

The system must account for:

- NVIDIA RTX 4050.
- 16GB system RAM.
- Limited SSD storage.
- Windows process management.

Prioritize local processing.

Use configurable model sizes and batch limits.

Avoid running transcription, multiple video renders, and other heavy GPU tasks concurrently without resource checks.

Implement temporary-file cleanup and configurable storage limits.

---

11. What I Expect From You Before Development

Do not immediately generate the entire codebase.

First, inspect the available environment and produce a technical implementation plan.

I want the following deliverables:

1. Architecture diagram.
2. Final technology stack with reasons for each choice.
3. Dependency and licensing assessment.
4. Complete repository structure.
5. Database schema.
6. API endpoint specification.
7. Agent skill definitions.
8. Data flow between modules.
9. Four-week implementation breakdown.
10. Initial risk assessment.
11. Testing strategy.
12. Estimated hardware and resource requirements.

Identify technical conflicts before implementation.

If a proposed component is unnecessarily complicated, suggest a simpler alternative.

If an important capability cannot reasonably fit into V1, explicitly defer it.

Do not silently remove requirements.

After presenting the architecture, wait for approval before making major architectural commitments.

Once approved, implement incrementally, test every major module, and maintain an updated development log.

Final Product Standard

I want an AI clipping system that:

- Understands different types of footage.
- Finds genuinely interesting moments.
- Preserves context and narrative.
- Makes intelligent editing decisions.
- Produces distinctive, professional short-form videos.
- Understands campaign requirements.
- Detects compliance problems.
- Learns from actual performance.
- Saves meaningful editing time.
- Can eventually become a commercial product.

The priority is not maximum automation.

The priority is maximum useful output, consistent quality, and measurable improvement.

Build a production system, not an impressive-looking prototype.