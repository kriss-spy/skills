# Fish MCP generation and line repair

Prefer connected Fish MCP tools. Discover the live schema before calling; plan, model names and tool names can change. Endpoint: `https://api.fish.audio/mcp`, OAuth, streamable HTTP. Speech uses the connected web-account credits, separate from developer API billing. See [official MCP documentation](https://docs.fish.audio/overview/mcp).

If setup is requested, inspect existing `fish-audio` configuration before adding a duplicate. Supported CLI commands are `codex mcp add fish-audio --url https://api.fish.audio/mcp`, `codex mcp login fish-audio`, and `codex mcp list`. Authentication needs the user to sign in; do not automate it through their tabs. In this production Codex 0.145.0 discarded OAuth's `iss` callback parameter, even though the user supplied a valid callback. A temporary 0.147.0 login fixed it. Treat that as a diagnosed historical client bug, not a universal version pin or a server fault. Inspect the installed client and current fixes if it recurs; preserve existing configuration and keep credentials out of artifacts.

## Character voice setup

For this user's Blue Archive workflow, use an approved owned character clone, or create a private **Instant Voice Clone** from that character's original JP sample pack. Public-model search and Voice Design require an explicit user choice; neither is a fallback for a blocked cloning step.

1. Inspect `search_voices(self=true)` and verify any reusable ID with `get_voice`. Distinguish owned models, public candidates, prepared references and generated takes when reporting status.
2. For a missing voice, prepare complete single-speaker samples with `bluearchive-voice-samples`. Discover the live `get_upload_url` and `create_voice_clone` schemas, upload the actual sample bytes and retain the source/processing provenance. An uploaded file is still only a reference, not a created voice.
3. `create_voice_clone` currently requires `confirm_voice_rights=true` and explicitly requires asking the user before setting it. Obtain that confirmation for the intended samples; never infer ownership or speaker permission from a request to dub a character. Follow quality-warning and speaker-verification instructions. If confirmation, verification or creation cannot be completed, report the specific blocker and continue unrelated preparation without substituting a public model or spending on its TTS.
4. Save the successful creation result and resulting ID, and verify the voice appears in the user's workspace with the intended character and private visibility. Only then quote/generate the pronunciation/timbre pilot and expand accepted configurations. Reference packs, a public model with the character's name and new TTS tasks do not prove this step occurred.

The owner/visibility and creation provenance must be explicit before listening approval: approving a sample's sound does not retroactively approve an undisclosed public-model substitution. A timbre/depth rejection calls for checking the voice source and clone quality before further acting/model variations.

## Managed authentication recovery

An OAuth access token's `expires_in=3600` is a lifetime from issuance, not an inactivity timeout. The presence of a refresh token does not establish whether renewal succeeded or failed. Keep refresh and rotated-credential persistence with **one Codex connection owner**. Do not extract a fixed bearer token or independently refresh/write Codex's shared keyring.

Prefer connected tools. First distinguish a provider authentication problem from a missing **local client bridge**. A 401 or a missing proxy socket is not sufficient reason to start another login. Keep auth marked unverified until `get_credit_balance` or `get_voice` succeeds through the connection that will generate.

### Diagnose the actual connection owner

```sh
uv run /absolute/path/story-voiceover/scripts/fish_mcp.py doctor
```

`doctor` reports the shell CLI version, running app-server executable/version and transport, the presence of the known daemon control socket, and a safe category/timestamp for the latest recorded Fish startup error. It does not read keyring tokens, connect to arbitrary sockets, refresh OAuth, start a daemon, or call Fish. `read_only_fish_verified` remains false: successful diagnostic execution and passing offline tests are not production-authentication checks. Recorded log errors are historical evidence, not proof that the current session still fails after recovery.

The [app-server protocol](https://learn.chatgpt.com/docs/app-server) supports `config/mcpServer/reload`, `mcpServerStatus/list` and `mcpServer/tool/call`. Their availability does **not** mean a desktop session exposes a daemon control socket. `config/mcpServer/reload` queues refresh; it is not a synchronous OAuth-refresh request. Do not confuse ChatGPT account token refresh with Fish MCP OAuth.

On the verified Linux desktop installation (28 October 2026), the shell CLI was `0.145.0`, the desktop bundled `0.164.0-alpha.11.1`, and the running desktop owner used stdio. The daemon endpoint `~/.codex/app-server-control/app-server-control.sock` was absent. `codex app-server proxy` therefore could not attach to that owner. Updater/IPC sockets are different services: do not guess their protocols, write into the desktop's stdio pipes, start another app-server sharing its credentials, or bootstrap/restart a daemon to manufacture a bridge.

### Recover through the desktop when no daemon bridge exists

Read the actual startup diagnostic before choosing a login. In this installation, the desktop log explicitly reported:

> OAuth refresh credentials for server fish-audio are missing an authorization server issuer; authorization required: OAuth authorization required

Read-only credential metadata inspection corroborated a legacy stored refresh credential without issuer metadata. The modern client refuses that credential locally; this does **not** establish that Fish rejected a refresh request. Do not patch the issuer into the keyring manually or use the older CLI to create another legacy login.

For this diagnosed condition, one user action is necessary: click **Reconnect** in the desktop's **Reconnect MCP server “fish-audio”** prompt and finish that single sign-in; if the prompt is absent and **Authenticate** is available, use **Settings → MCP servers → Local → fish-audio → Authenticate**. These buttons start interactive OAuth, not silent connection reload. Complete one active flow, not concurrent desktop and CLI logins. If neither control is available, report that exact UI limitation instead of prescribing another CLI login.

The installed desktop's reconnect handler uses its own `mcpServer/oauth/login` and queues `config/mcpServer/reload` after successful completion. Verify native `get_credit_balance`/`get_voice` after the callback and the next active turn. If tools remain absent or authentication still fails, keep the batch blocked and inspect the new startup failure; do not assume callback success refreshed every transport. The Settings MCP **Restart** button in this build restarts the desktop app; it is not a server-only reconnect and must not be used when app restart is prohibited. [Official MCP setup documentation](https://learn.chatgpt.com/docs/extend/mcp) describes the Settings authentication surface; installed UI behavior determines whether a button is a full-app restart.

Resolution of the verified case: after one desktop reauthorization on 28 October 2026, native Fish tools returned and `get_credit_balance` succeeded at 22:17 Asia/Shanghai. A read-only field-presence check confirmed the new saved credential had both issuer metadata and a refresh token. The missing-issuer condition was repaired without starting a daemon or copying credentials. The daemon socket remained absent. A full automatic refresh cycle after expiry was not observed; retain that distinction when reporting auth readiness. Old startup-log errors remain historical evidence and must not trigger another sign-in after a successful current read-only call.

### Optional helper for an existing managed daemon

Only when a **known existing** app-server daemon endpoint is available, the helper can proxy to that owner using an existing chat ID. This is conditional support, not a general desktop fallback. Use a compatible CLI with `--codex` if needed; changing executable alone cannot create a missing endpoint.

```sh
uv run /absolute/path/story-voiceover/scripts/fish_mcp.py list --thread EXISTING_CHAT_ID --output review/fish-tools.json --socket VERIFIED_CONTROL_SOCKET
uv run /absolute/path/story-voiceover/scripts/fish_mcp.py call get_voice --thread EXISTING_CHAT_ID --arguments review/voice-request.json --output review/voice-result.json --socket VERIFIED_CONTROL_SOCKET
```

`--thread` defaults to `CODEX_THREAD_ID`; without `--socket` only the standard daemon endpoint is checked. The helper refuses a missing/non-socket endpoint **before** spawning a proxy or writing an attempt marker. It never launches a second credential manager, performs OAuth itself, or changes configuration. `--credential`, `FISH_MCP_ACCESS_TOKEN` and the old `token()` API remain removed. Historical project snapshots may contain those paths; retain them as records, not current connection instructions.

The daemon helper retries discovery once after managed reload. Only its explicit read-only allowlist (`get_voice`, `get_credit_balance`) may retry once after transport failure; other calls never auto-replay. It saves tool errors/results for inspection. Attempt sidecars protect dispatched calls against overwrite; failed bridge initialization creates no ambiguous paid-call marker. Recover generation task/results and existing downloads before another paid call. Neither reload nor login establishes whether an earlier generation completed.

## Model selection

For this user's Blue Archive productions, `drama-3` is required for new speech, pilots, auditions, and repairs. Set `model: "drama-3"` explicitly and verify the returned model before using generated audio. A saved voice ID and the speech generation model are separate settings; reusing the correct clone ID does not establish the correct generation model.

Use another model only when the user explicitly requests that model or a model comparison. A request to fix artifacts, improve likeness, or regenerate a line does not authorize a model change. Keep requested comparisons separate from production selections until the user selects a take. Preserve accepted historical audio and its actual model metadata.

Discover the live schema to verify that the requested model is available. If Drama 3 is unavailable or rejected, report the exact blocker and continue unrelated draft work. Do not substitute `s2.1-pro`, an API default, or another engine based on cost or an assumed stability benefit. For other productions, retain the user's selected model and verify it through the live schema.

## Generation sequence

1. Resolve the user-selected voice ID with `get_voice`, check requested language and `get_credit_balance`. Avoid substituting Voice Design or another character when the user selected a model.
2. Follow the [pilot and audition requirements](auditions.md#pilot-then-alternatives) before expanding an unproven voice/model/language configuration. Save a request JSON per line/block. Use `text_to_speech` with the selected voice ID and the explicit model required above. A `dry_run: true` quote is useful before a batch.
3. Generate only the permitted character(s). Keep canonical script, TTS spelling, emotional direction, voice ID, model and take number in the take ledger. Short coherent blocks give acting continuity; per-line takes make repairs easier. Choose based on the scene rather than sending an entire chapter without inspectable line boundaries.
4. Save the structured result, task ID and audio URL, then download the raw file. A failed download is not a failed generation: retry downloading the existing URL, not TTS. For an ambiguous mutating-call timeout, recover the task/result before retrying. The fallback client deliberately does not auto-replay generations.
5. Keep alternatives and failed repairs distinct; deliver the reusable audition player and saved line choices. Listen to the complete take and compare against the script. ASR can suggest boundaries and missing words, but it will often transcribe through audible glitches. Retain raw audio, trimmed/normalized master, exact trims, and the decision. A useful starting voice normalization is `loudnorm=I=-16:TP=-2:LRA=8` to stereo 48 kHz PCM; measure and adjust across the actual set. Do not normalize an already approved master again by accident.

Repair a distorted word by regenerating the complete affected line, not by deleting apparent silence or cutting inside a syllable. Listen at natural speed. For the Momoi apology, canonical `一人で` was rendered as `ひとりで` in the TTS prompt to remove pronunciation ambiguity. The successful prompt was `[sad] ごめん、先生。勝手にひとりで怒って、先生に八つ当たりして……。` with voice `2311819652cc47a98ccfdd177c1aabb8`.

Trim only verified silence, retain the speech at original speed, and fit it into the existing slot if it fits naturally. Otherwise extend that picture cue and shift downstream timing from the manifest. Replace only this line's voice reference. Check unchanged downstream samples when timing is preserved. For another server version, share the approved masters rather than generating the same performance again.
