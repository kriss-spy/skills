# Auditions and resumable takes

Use `scripts/audition.py` to package local assets, append takes, save choices and promote selected masters. It does not call TTS, separate vocals, or approve pronunciation. Requires Python 3.11+ via `uv`, FFmpeg and Linux/Unix for file locking/detached serving. Use absolute script paths; media paths resolve relative to the ledger.

## Ledger

Start from `assets/audition.example.json`. Keep `project_id`, line IDs and take IDs stable. Canonical `text` belongs to the line; take-specific `tts_text` can contain phonetic spellings without rewriting it. Record voice ID, model, language, request/result files, provider task ID, raw path, artistic style, candidate/repair kind and listening issues. A submitted take may omit `raw` until recovery. Keep pronunciation tests keyed to **voice + model/configuration + target language**, with glossary entries for canonical terms, tested TTS spellings and observed outcomes. A passed pilot does not certify every later line.

Save request/attempt before dispatch; immediately save result/task ID before downloads. A timeout after submission is ambiguous. Discover the provider's task recovery schema and recover results; never blindly repeat a charged request. `fish_mcp.py` saves an attempt sidecar and refuses existing attempt/result paths. If a task ID was not returned, investigate provider history/status before deciding whether another generation is necessary.

```sh
uv run /absolute/path/story-voiceover/scripts/audition.py validate takes.json
uv run /absolute/path/story-voiceover/scripts/audition.py record takes.json --line character-01 --input take-A.json
uv run /absolute/path/story-voiceover/scripts/audition.py recover takes.json --take character-01-A --input results/character-01-A.json --download
```

`record` appends a new ID or fills recovery metadata on an existing take. Existing media/identity/task fields cannot be replaced; make a new ID for a new attempt. `recover` attaches an existing Fish `structuredContent.task_id/audio_url` result (or text JSON equivalent), saves the task before downloading, decodes the downloaded file, and reuses an existing raw download. For expired URLs, retrieve a fresh URL for the **same task**. It never generates. Result JSON can contain expiring asset URLs; keep it local. Never store authorization secrets in a ledger/library.

## Pilot, then alternatives

For an unproven voice/model/language configuration, use a short representative pilot, including difficult names/terms where relevant. Listen for target-language pronunciation, accent, artifacts and acting. ASR disagreement is a listening flag; matching ASR is not acceptance. If a defect recurs, make **one targeted repair** (spelling, language direction or configuration within the [model selection requirements](fish-audio.md#model-selection)) and expose unresolved issues before expanding. Do not generate four variations of the same persistent defect.

For this user's Blue Archive character clones, compare each character's pilot against original Japanese recordings before generating the batch. Record the reference, pilot take ID, voice ID, generation model, reviewer, and separate pronunciation and likeness outcomes. A trained clone, successful decoding, or matching ASR does not establish likeness. If listening is unavailable or likeness remains uncertain, deliver one focused pilot audition for human review and continue visual preparation. Expand that character's configuration only after a listening comparison establishes usable likeness and pronunciation. Reuse documented acceptance for the same voice/model/language configuration.

Once usable, default to **four candidates per line** within the requested scope/budget. Reuse a suitable pilot as A; label B–D as artistic alternatives. Keep failed repair attempts labeled separately rather than counting them as useful alternatives. Quote the planned candidate count/spend; existing generation authorization covers ordinary scoped calls without another approval loop. For long scripts or tight budgets, audition representative scenes first and expand selectively. New scope or spend beyond a stated budget needs a new decision.

## Player and reliable delivery

```sh
uv run /absolute/path/story-voiceover/scripts/audition.py build takes.json --out delivery/audition
uv run /absolute/path/story-voiceover/scripts/audition.py start takes.json --out delivery/audition
uv run /absolute/path/story-voiceover/scripts/audition.py status takes.json --out delivery/audition
uv run /absolute/path/story-voiceover/scripts/audition.py stop takes.json --out delivery/audition
```

The player embeds its manifest and uses relative local assets, so `index.html` works offline without a server. It displays canonical text/issues, per-line A–D (and later E–H) candidates, one-at-a-time playback, looping, browser-persisted picks and JSON export/import. “More takes” exports a targeted line request; it does not start paid generation. Append candidates with new IDs/labels and rebuild the **same directory/project_id** to keep picks. The browser's Export choices produces `{project_id, choices:{line_id:take_id}}`; import it into the authoritative ledger with:

```sh
uv run /absolute/path/story-voiceover/scripts/audition.py choose takes.json --input voice-choices.json
```

Include each matching original Japanese line when available. `references.isolated` is the default-open original-vocal panel; use isolated vocals when available/useful and `references.mix` for the optional original mix. If only a mixed source exists, label it clearly; do not imply it is isolated. Record source URL, intervals and processing in its provenance. Separation comparison can use additional named reference panels, including the character-only unprocessed collection. This packages alternatives without presuming a separator is better.

Preview WAVs have comparable loudness (-16 LUFS/-2 dBTP target), requested silence trims and natural speed. Original bytes are copied under `raw/`; preview gain is never applied to raw assets or promoted automatically. Content hashes reuse existing previews across rebuilds. Keep reviewed masters separate from previews.

`start` launches a detached loopback-only server and returns its verified URL, PID and server ID. Closing the command/chat does not stop it; `status` verifies identity, and `stop` stops only the matching healthy instance. This is not reboot persistence. After a machine restart use `start` again. Deliver the offline folder alongside the link, test page and representative audio responses, and test a stop/start cycle. If background processes are restricted, the offline copy is the immediate fallback. When serving, choices are locked/atomically saved to the ledger; offline choices stay in that browser until exported. Do not run two servers for one output folder.

## Promote and rebuild

```sh
uv run /absolute/path/story-voiceover/scripts/audition.py promote takes.json --manifest story.json
uv run /absolute/path/story-voiceover/scripts/story.py build story.json
```

Promotion requires an existing separately reviewed `master` per chosen take and maps each stable line ID to one story cue ID. It validates all choices, updates selected voice paths only, resets old block trims for the standalone master, retains cue offset/gain and writes choice history/promotion metadata. Inspect slot duration before rebuilding; story validation rejects overflow. Preview files are never promoted as masters. Atomic replacement protects each file; a multi-file crash can be repaired by rerunning promotion. The derived status guide uses ledger `current_edit` and `perceptual_review`; use it as the project guide's status pointer so version prose does not drift. No completed production export is rewritten by these commands unless selected as the build destination.

Story video clips and cue voice assets are content-addressed; unchanged cue media are reused, and the final stems/mix/export are rebuilt as dependent outputs. Keep project manifests authoritative. Record full audiovisual review separately from decode/ASR/editor checks; if listening is unavailable, expose one clear final human playback stage.

Optional later work: a searchable cross-project character library, richer separator comparisons, blind preference trials and adjacent-scene previews. Current handoff metadata, glossary, reference panels and immutable take IDs provide groundwork without automatically creating hosted voices or a larger production service.
