# Local sources, separation and reference packs

A local catalog can describe WAV/audio or a video recording containing one audio stream. Source paths resolve relative to the catalog. Source URLs are provenance for local recordings, not download URLs. For an online catalog, `source` must instead be the direct audio download URL.

```json
{
  "page": "https://example.org/verified-pv-page",
  "clips": [
    {"id": "character-01", "local_path": "sources/pv.mp4",
     "source": "https://example.org/verified-pv-page",
     "start_seconds": 15.62, "end_seconds": 19.34,
     "text": "Verified transcript when available",
     "interval_basis": "Character identification and whole-line boundaries checked",
     "processed_path": "processed/character-01.wav",
     "processing": "Separator/model/settings; same interval, no timing change"},
    {"id": "character-02", "local_path": "sources/pv.mp4",
     "source": "https://example.org/verified-pv-page",
     "start_seconds": 22.5, "end_seconds": 24.85,
     "interval_basis": "Complete second character line"}
  ]
}
```

`processed_path` and `processing` are optional together. Supply a processed clip for the exact same interval at natural speed; durations must agree within 0.1 seconds. The helper does not run separation. Retain processing recipe and full original recording; do not stack denoising/filtering without checking speech preservation. Preserve lead/tail context in the selected interval; a tighter audition trim can remain separate. State whether the collection covers all known character material or only a selected subset; “complete” means all selected intervals, not proof that a source search found every line.

For each selection clip provide `id`, a unique lowercase `label`, and `reason`. Optional `packs` replaces the single `starter_ids` assembly:

```json
{
  "name": "character", "character": "Verified character", "variant": "base",
  "language": "Japanese", "identity_notes": "Record variant substitutions here",
  "clips": [
    {"id": "character-01", "label": "first", "reason": "Everyday speech"},
    {"id": "character-02", "label": "second", "reason": "Expressive delivery"}
  ],
  "packs": [
    {"name": "neutral", "purpose": "conversational clone reference", "ids": ["character-01"], "format": "wav"},
    {"name": "expressive", "purpose": "action performance reference", "ids": ["character-02"], "gap_seconds": 0.1},
    {"name": "broad", "purpose": "broader delivery coverage", "ids": ["character-01", "character-02"], "target_seconds": 30}
  ]
}
```

A target is a stopping threshold, not an exact-length requirement. With 12s and 14s complete clips plus a 0.15s gap, a 30s target produces 26.15s if those are the only clips. `pad_to_target: true` adds 3.85s silence, still only 26s of source clip content. Longer candidates can overshoot. Never describe padding or repeated/overlapping source material as additional voiced evidence.

The package includes byte-preserved originals/full recordings, interval WAVs, an unprocessed collection of every selected interval, any cleaned subset, requested packs and `sources.json`. Processed coverage can be shorter than unprocessed coverage; disclose that difference. Assembly `segments` map each interval into output time; encoding can add MP3 container padding, so segment times describe pre-encode PCM and `duration_seconds` measures the delivered file.

`fish` in `sources.json` starts with `voice_id: null`, `identity_verified: false`, and an empty `target_language_tests`. Append verified metadata later, for example `{language, model, pilot_take_id, review, issues, reviewed_at}`. Verification should establish character/variant and account availability, not just that an ID has valid syntax. A future persistent library may index these handoffs; hosted cloning remains an explicit separate action.
