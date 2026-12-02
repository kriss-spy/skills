# Manifest and reusable commands

`scripts/story.py` assembles a single recorded chapter and selected voice takes. It requires FFmpeg/FFprobe and uses `uv` for inline NumPy/Pillow dependencies. Source discovery, script verification, Fish generation, precise boundary selection and listening remain agent tasks; the helper does not pretend to automate those judgments.

Create a new project with `sources/`, `audio/`, `review/`, and a manifest. For example:

```bash
uv run /path/to/story-voiceover/scripts/story.py init story.json
uv run /path/to/story-voiceover/scripts/story.py validate story.json
uv run /path/to/story-voiceover/scripts/story.py build story.json
uv run /path/to/story-voiceover/scripts/story.py verify story.json --decode
uv run /path/to/story-voiceover/scripts/story.py contacts story.json
```

`init` copies a small example to edit; its example file paths and times must be replaced. Paths in a manifest are relative to **the manifest's folder**, regardless of shell working directory. Fractional frame rates use strings such as `"30000/1001"`. The helper expects constant-frame-rate, square-pixel source footage. Normalize VFR deliberately first, record that intermediate, and map its decoded timestamps.

## Fields

| Field | Meaning |
|---|---|
| `version` | Schema version 1 |
| `title`, `story_id` | Production title and verified scenario/chapter |
| `screen_language`, `voice_language` | Separate language codes for visible text and speech |
| `voiced_characters` | Exact allowed speaker names; every voiced cue must match |
| `fps` | Output frame rate, normally native source FPS |
| `source.path`, `source.url`, `source.fps` | Local recording, provenance and decoded FPS |
| `source.crop` | `null` for full frame; otherwise even `x,y,width,height` |
| `source.crop_authorized`, `source.dialogue_preserved` | Required true for a crop, backed by recorded visual evidence |
| `music` | `null`, or `{path, gain_db, loop}` for a verified music-only bed |
| `output_dir` | Distinct build directory for this version |
| `coverage.expected_ids` | Every selected-path script/beat ID plus documented alternate IDs |
| `coverage.excluded` | Map of omitted IDs to meaningful reasons |
| `cues` | Ordered beats, detailed below |

Cue fields: unique `id`, `script_ids` list, `speaker`, canonical `text`, optional `screen_text`, `source_in`, `source_out`, output `frames`, and `voice` or null. Source bounds are integer frames at **source FPS**, end-exclusive; output duration is `frames / output FPS`. Adjacent source intervals should touch. A deliberate gap or overlap needs `discontinuity_reason` on the following cue.

Voice fields: `path`, `in`/`out` in seconds at the original audio speed, `offset` within the output cue, and `gain_db`. Omit `out` to use the file's end. Provide reviewed PCM masters when possible. The helper rejects speech longer than its slot; it never time-stretches or truncates speech. Canonical text is independent of phonetic spelling used in a Fish request. Silent text/nonverbal cues can have `voice: null`.

The validated Momoi example is in the original project at `edit/reproducible-global-story.json`. It demonstrates master-block trims and all 63 beats. It is not required to use the skill elsewhere.

## Build behavior

Video clips are keyed by source SHA-256, source interval, output frames/FPS, crop and encoder recipe version. A timing or source change gives a new clip key. Partial encoded clips are written to `.part.mp4`, frame-count checked, then renamed. Unused cache files are retained; garbage collection is separate from production. No scaling, padding, overlays, frame interpolation or scene reconstruction is performed. Slower lines retain brief normal-speed lead/tail motion and retime the middle through frame repeat/drop.

Per-cue voice WAVs are keyed by input content, trim, gain, offset and slot sample count under `audio-clips/`. An unchanged selection reuses its cue asset; final stems/mix/export rebuild as dependent outputs. Background gain defaults to 0 dB with no automatic ducking.

Output includes `story.mp4`, `story.kdenlive`, original-motion clips, per-cue voice WAVs, full `voice.wav`, `music.wav`, `mix.wav`, optional SRTs, profile, build metadata and verification. Keep this directory with its media. Project media paths are absolute; moving a build requires relinking or rebuilding from the manifest at the new location. Kdenlive has three tracks: original picture, selected voices, music. The export uses the same video clips and pre-encode PCM mix as those tracks.

`verify --decode` checks coverage, actual dimensions/FPS/frame count, resource existence, unique MLT IDs, manifest/source freshness, pre-encode track/mix equality and a full MP4 decode. It explicitly leaves editor acceptance and complete listening/viewing pending. Contact sheets show each cue's first/last output frames; also inspect the middle of long cues and listen across cuts.

For rehearsal, use a separate temporary build:

```bash
uv run /path/to/story-voiceover/scripts/story.py build story.json --limit 3 --work-dir /tmp/story-rehearsal
uv run /path/to/story-voiceover/scripts/story.py verify story.json --limit 3 --work-dir /tmp/story-rehearsal --decode
```

These builds are explicitly marked partial. For a replacement line, keep existing cue IDs, change the audio reference/trims, then rebuild the same version or a new review version. For another server, copy the manifest, select the new source and source boundaries, keep approved voice takes, and use a separate output directory.

MLT reference: [XML producers, playlists and frame intervals](https://www.mltframework.org/docs/mltxml/). Generated XML needs a real-editor acceptance check on the installed Kdenlive version; format/resource checks are insufficient by themselves.

For an isolated render acceptance test, first inspect `kdenlive --help` for the installed CLI. In the validated 26.08 installation, `QT_QPA_PLATFORM=offscreen kdenlive --config /tmp/story-test.conf --render --render-preset MP4-H264/AAC PROJECT.kdenlive OUTPUT.mp4` rendered a rehearsal without using the user's editor window. Use a separate config and output, a bounded timeout, check the exit status, then probe the rendered file. This confirms Kdenlive can render the project; it still does not replace a complete audiovisual review.
