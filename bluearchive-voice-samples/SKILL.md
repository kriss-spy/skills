---
name: bluearchive-voice-samples
description: Prepare Blue Archive character voice references from online galleries or explicit local recording/PV/CM intervals, with original media, whole-line WAV packs and source provenance.
---

# Blue Archive Voice Samples

Prepare local references. A standalone sample request ends with local files unless cloning is also requested. In this user's Blue Archive production workflow, a missing character voice continues through `story-voiceover` to a private Fish Instant Voice Clone made from these samples; a public voice search does not complete that handoff. Verify character, variant and sample language, and record any base-character substitution explicitly.

## Select for purpose

Use the supplied page or locate `https://bluearchive.wiki/wiki/<Student>/audio`. Inspect with the helper; its curl path can work when a web reader returns 403. Adapt catalog discovery for other gallery structures using verified media URLs.

Default to complete conversational lines from lobby, café, relationship, birthday and introduction dialogue. Prefer clean, varied everyday delivery. For an action scene, offer a separate expressive pack when clean material exists. Avoid duplicates, overlapping speakers and intrusive music/effects; emphatic delivery is not a universal exclusion. Twenty to thirty seconds is a useful starter range, not a provider requirement. Report actual usable material when shorter.

When there is no usable gallery, inspect a small set of plausible local recordings or verified PV/CM sources, then use explicit character-only intervals. Read [local sources and pack schema](references/reference-packs.md) for this branch, separation, or multiple packs. Keep the complete source recording for context/reprocessing. When separation is used, retain the complete selected character-only **unprocessed** collection alongside the cleaned candidate. Full recording, character collection and cleaned reference are distinct deliverables.

## Build

Requires Node.js 18+, curl, ffmpeg, ffprobe and zip. Catalog and plan paths can be anywhere; local media paths resolve relative to the catalog. Output must be a new directory.

```sh
node /absolute/path/bluearchive-voice-samples/scripts/samples.cjs inspect \
  --url https://bluearchive.wiki/wiki/Momoi/audio --out work/catalog.json
node /absolute/path/bluearchive-voice-samples/scripts/samples.cjs build \
  --catalog work/catalog.json --selection work/selection.json --out outputs/momoi-samples
```

Use catalog IDs in the selection:

```json
{
  "name": "momoi", "character": "Momoi", "variant": "base", "language": "Japanese",
  "clips": [{"id": "Momoi_Lobby_1", "label": "gaming_question", "reason": "Conversational dialogue"}],
  "starter_ids": ["Momoi_Lobby_1"],
  "assembly": {"format": "wav", "target_seconds": 30, "gap_seconds": 0.15, "pad_to_target": false}
}
```

WAV is the default; MP3 is optional. The helper adds complete lines in the chosen order until the target is reached or material runs out. It preserves natural speed and may exceed the target; it never cuts speech to fit. Padding is opt-in. Content duration includes internal silence and is not measured voiced-speech duration. Report content, joins, padding and actual file duration separately.

Original media bytes survive; extracted intervals and assemblies are separate. `sources.json` records transcripts when available, selection reasons, source/output intervals, identity/variant/language, processing, review state and optional Fish identity/language-test fields. Multiple packs disclose overlapping clip IDs; overlapping intervals/packs do not add unique speech. No hosted clone is created.

## Deliver and hand off

Listen when possible for consonant/timbre loss, clipping, cut words and joins. Technical decoding does not certify clean sound. Deliver the WAV pack, ZIP, provenance and, for separated sources, the unprocessed character collection plus cleaned reference. State actual duration and listening status.

Keep attribution; make no ownership/consent claims for the user. Check current provider documentation before stating Fish requirements. For a requested clone, hand the actual sample files and provenance to the [Fish clone setup workflow](../story-voiceover/references/fish-audio.md#character-voice-setup). A manually created clone can also be supplied by the user. Verify the resulting character/variant and owned voice ID with connected tools, then append its creation provenance and target-language pilot result; never infer mappings from upload order or treat reference packs/TTS takes as proof of cloning. The handoff can be reused in a character library without storing credentials.

Run `node /absolute/path/bluearchive-voice-samples/scripts/test-samples.cjs` for offline media tests.
