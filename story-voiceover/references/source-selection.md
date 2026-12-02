# Source selection and coverage

Start with the story title in each localization, character, scenario ID, server and chosen branch. Search compilations as well as individual episodes. Inspect the full target interval rather than judging from a thumbnail or opening frame. Sources with an added chapter bar can obscure dialogue even when no creator logo is present.

Use `yt-dlp -F URL` to inspect formats. Select a real available format; platform labels and page metadata do not prove effective image resolution. For a clean global recording, 1080p or better is preferred and 720p is the minimum for this user's HD request. Keep the source's native frame rate. A 1280×576 stream labeled “720p” is still 576 image rows. Upscaling does not make a recording native HD.

Download a selected section with the installed yt-dlp and FFmpeg, for example:

```bash
yt-dlp -f FORMAT_ID --download-sections '*00:05:31-00:09:25' -o 'sources/recording.%(ext)s' 'SOURCE_URL'
ffprobe -v error -show_streams -show_format -of json sources/recording.mp4
```

Replace example URL, format and times from the inspected source. Use an existing signed-in downloader context when necessary; avoid exporting cookies or printing signed media URLs into user-visible output. A video-only source is sufficient if music and speech are sourced separately. If stream-copy cutting includes keyframe preroll, validate **decoded local timestamps** before mapping cues; compilation time is not necessarily local file time zero.

Inspect full-frame contact sheets every few seconds, then every dialogue transition. Specifically check opening/closing chapters, source watermark corners, chapter bars, borders, device status bars, tap effects, black-screen messages and final narration. Document where you looked; “no visible watermark in inspected interval” is more defensible than an unverified blanket claim.

Record candidates in a small table: URL/creator, server, exact chapter interval, downloadable dimensions/FPS, effective game viewport, overlays, completeness and selected/rejected reason. Choose a clean native recording first. A crop may remove the top HUD where the user accepts that; verify the entire dialogue rectangle stays visible. If the only available crop cuts text or the dialogue panel, stop that fallback and obtain a different recording or an in-game capture. Source inadequacy is not permission to reconstruct the scene.

For the script, preserve the canonical extracted Japanese text plus a provenance URL/snapshot. Compare the recording's opening, distinctive middle lines, choices and final messages against it. A dataset can contain a Japanese-named field filled with machine translation. The Momoi project encountered exactly that; the verified reference was HePudding's client-text corpus instead.

Give every story beat a stable ID. Keep a coverage list of all expected IDs and explicit exclusions for alternate branches. Include silent beats, review text, choices, epilogue and narration. A whole selected path need not include mutually exclusive alternatives. Original on-screen localization may differ from the JP script; preserve the actual game text and offer sidecar translation instead of replacing the UI.

Reference: [yt-dlp format selection and section downloads](https://github.com/yt-dlp/yt-dlp#usage-and-options).
