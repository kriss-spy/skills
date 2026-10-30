---
name: favorite-tts
description: Generate voice assets with Fish Audio MCP for creative work such as video explainers, narrated demos, and animations. Excludes ChatGPT Voice, read-aloud, built-in TTS, and explicitly selected alternative providers.
---

# Favorite TTS

Prefer Fish Audio MCP when a creative deliverable needs generated narration or dialogue. A script-only or silent-video request does not imply audio generation.

## Favorite voice

Read [preferences.json](preferences.json) before choosing a voice.

- If missing or `onboarding_status` is `not_started`, ask: “What’s your favorite Fish Audio voice? Send its name, link, or voice ID. I can help you choose, or you can skip for now.” Wait for the answer before choosing a voice or generating speech; continue independent preparation meanwhile.
- Resolve the answer through Fish MCP and verify with `get_voice`. Disambiguate matching names. If help is requested, offer a short selection, checking owned voices with `search_voices(self=true)` first.
- Save the verified selection as `favorite_voice: {"voice_id": "…", "display_name": "…"}` and set `onboarding_status` to `completed`. On an explicit skip, save `skipped` with `favorite_voice: null`.
- Repeat onboarding only when the user asks. Change the saved favorite only at their request; report any failure to save.

Choose the current request's explicit voice, then the project's approved voice, then the saved favorite. If none exists after skipped onboarding, choose a suitable narrator or curated language default. Verify selected IDs; resolve unavailable or unsuitable favorites without overwriting them. Record the voice actually used with the project.

## Generate and deliver

Use the connected Fish MCP tools and their live schemas. Check credits and quote with `text_to_speech(dry_run=true)` before generating within the requested scope; follow provider-required approvals. Use `text_to_speech` for ordinary narration. Call `studio_help` first if an editable Story Studio project is needed.

Keep canonical script text separate from pronunciation spellings and delivery tags. For unfamiliar voices or difficult terms, use a short pilot before expanding. Split long scripts at natural boundaries within tool limits. Generate one take by default; add alternatives when requested or needed for a specific repair.

Save requests, returned results, and raw audio so completed takes can be reused. Recover existing results before resubmitting an ambiguous failed generation; a failed download does not require new speech generation.

Check pronunciation, completeness, joins, and measured duration. Listen when possible and disclose when listening was unavailable. Deliver playable audio and integrate it into the creative project when requested, retaining originals alongside edited masters.

## Specialized workflows

- For game-story voiceovers and replacement PV/CM dubs, use [story-voiceover](../story-voiceover/SKILL.md), including its character-voice and production requirements.
- For Blue Archive character reference packs, use [bluearchive-voice-samples](../bluearchive-voice-samples/SKILL.md) and its cloning handoff. Samples are not a created voice; follow live provider requirements for rights confirmation and verification.
- For Fish authentication failures, use the [managed connection guidance](../story-voiceover/references/fish-audio.md#managed-authentication-recovery) when available; keep credentials with the managed connection.
