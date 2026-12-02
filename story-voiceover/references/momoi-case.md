# Verified Momoi example and lessons

Original project: `/home/krisspy/Studio/Videos/BA/AI-voice/What Makes a Good Story`.

Story: Momoi relationship story 2, bond rank 3; scenario `1301103`; English “What Makes a Good Story,” Japanese “良いシナリオの条件.” The initial user called it an event story; source identification corrected that. Do not carry this chapter/voice into unrelated stories automatically.

## Current accepted paths

Global/YouTube: `delivery/momoi-jp-global-youtube.mp4`, `edit/momoi-jp-global-youtube.kdenlive`. Source is Shoul's [story compilation](https://www.youtube.com/watch?v=mD7CWAb0mi4), episode 2 at 05:31–09:25, downloaded `sources/global-en-shoul-1080p60.mp4`, H.264 format 299, 1920×1080/60 fps. Local decoded interval 1.5–234.05 seconds excludes the previous chapter. Complete native English UI remains in full frame, no visible creator watermark in inspected footage. Final duration 15754 frames / 60 fps = 262.5667 seconds.

CN/Bilibili: `delivery/momoi-jp-full-original-cropped.mp4`, `edit/momoi-jp-full-original-cropped.kdenlive`. Original [小稚白sama recording](https://www.bilibili.com/video/BV1Qz4y1L7TL/), 1920×960/30 fps, chapter extract `sources/cn-original-1080-fast.mp4`. Authorized crop x24/y144/w1872/h768 removes top watermark/HUD and retains the full dialogue area. 7877 frames / 30 fps, same performance/timing. The CN export stays separate from global.

Script: [HePudding client-text corpus](https://github.com/HePudding/ba-storybook), saved in `sources/jp-script.md`. 47 numbered Momoi script entries, with 30/37/39 alternative duplicates of 29/36/38. Question/ellipsis beats 36/38 are silent. Three epilogue messages are spoken. 63 timeline beats total; 42 voiced cue groups, 21 silent beats. Other characters, Sensei, comments and narration have no generated voice.

Approved audio masters: `audio/full-opening-master.wav`, `audio/full-middle-master.wav`, `audio/full-ending-master-apology-regenerated.wav`; music `audio/full-story-music.wav`. Canonical global timing `edit/global-youtube-story-timeline.json`; coverage `edit/full-story-plan.json`. `edit/reproducible-global-story.json` adapts these resources to the new helper. It does not overwrite existing projects or exports.

Selected Fish voice `2311819652cc47a98ccfdd177c1aabb8` (Saiba Momoi), Japanese. The line containing `一人で` was distorted. A pause-only edit did not solve it. Fresh full-line generation via MCP with `ひとりで`, then silence trim 0.11–7.04 seconds, fit the original 208-frame/30fps slot at natural speed. Later ending-master samples stayed identical. Current delivery audio PCM hash: `39bddc73454e1f0095f2c45c209f0e97e8882a8ddc3e8bc734b37799d85b052e`.

## Failures this skill prevents

| Observed failure | Reusable correction |
|---|---|
| Generated CN speech when JP was wanted | Separate server/screen language from voice language |
| Short excerpt presented as whole story | Enumerate full script and epilogue before generation |
| “Clean” source had poor effective resolution or a chapter bar over dialogue | Inspect actual downloadable pixels throughout chapter |
| Arbitrary ratio, opaque dialogue panels and recreated frames | Preserve the recording and native UI; make an honest crop only when authorized |
| Background patches used to hide watermark | Find clean footage or use the authorized crop fallback |
| Rough source times showed next text while previous JP continued | Measure reset frames and inspect cue ends |
| An audible glitch treated as a pause | Regenerate affected line; listen rather than trusting ASR |
| Browser Fish workflow stalled; OAuth error misattributed | Use MCP; diagnose client/server evidence before blaming either |
| Cached filename reused after edits | Content-address render inputs and recipe |
| README and coverage report described superseded drafts as current | Maintain one current index; preserve history with explicit labels |
| Technical checks implied publication readiness | Record full listening/viewing and real-editor acceptance separately |

The music bed came from a verified unvoiced CN source, normalized quietly and looped. It is not retimed original global game audio, so source sound effects/scene-specific music timing are not reproduced. Recheck loop continuity by listening. A complete final listening pass and native Kdenlive UI acceptance were not recorded in the earlier technical reports; don't retroactively claim them.
