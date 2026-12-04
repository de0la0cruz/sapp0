# ElevenLabs Chrome narration intake

This local pipeline never calls ElevenLabs, synthesizes audio, opens Chrome, stores credentials, purchases credits, or posts media. An owner-designated Chrome operator performs generation and download. The original web download is retained byte-for-byte. The current shared `../narration_policy.py` is authoritative for prospective provider selection.

Use explicit assignments. There is no mapping from historical Arbor/Vale/Piper voices to an ElevenLabs ID. The same source can have independent original/podcast, English/French, female/male editions. An edition key is `(series, work_id, use, language, gender)`. A new attempt is a new directory. GEN333 requires `series: "gen333"`, `work_id: "056"`, `seq: 56`; nonseries namespaces such as `catch-the-sky` have no `seq`. Namespace support does not authorize a generation.

## Commands

Run using Python 3.10 or newer, with FFmpeg and FFprobe on PATH. Paths below are examples; replace them with actual pinned files.

```sh
python3 intake.py prepare --request REQUEST.json --out /absolute/new/attempt
python3 intake.py ingest --plan /absolute/new/attempt/PLAN.json --plan-sha256 SHA --download /absolute/download.mp3 --download-sha256 SHA --web-receipt /absolute/WEB.json --web-receipt-sha256 SHA
python3 intake.py record-playback --import-receipt /absolute/new/attempt/IMPORTED.json --import-sha256 SHA --observation /absolute/PLAYBACK.json --observation-sha256 SHA
python3 intake.py accept --attempt /absolute/new/attempt --review /absolute/INDEPENDENT_REVIEW.json --review-sha256 SHA
python3 intake.py verify --attempt /absolute/new/attempt
python3 render.py --attempt /absolute/new/attempt --output /absolute/new/render --encoder libx264
```

Every command emits JSON, never source text or decoder output. Input references have exactly `path` (absolute), `sha256` (lowercase 64 hex), and `bytes` (integer). An exact repeated prepare/import/playback/accept returns the existing receipt; changed inputs conflict. Interrupted writes retain their durable stage claim and partial files. Use a new attempt that binds the same actual download; never regenerate automatically. Files and directories are private, create-once, nonsymlink, with a 5 GiB free-space floor. Receipt sidecars and every copied dependency are verified. Completed attempts verify after moving the bundle; historical external paths are descriptive provenance, not a substitute for the internally copied bytes.

Preparing a local plan after an actual browser action is allowed. There is no invented requirement that local preparation precede the generation. Exact script, voice and download identities still must match.

## Request and browser evidence

See `examples/request.json`, `web-observation.json` and `playback-observation.json`. Their zero hashes are placeholders and do not pass verification.

The request pins the original source, the exact approved spoken script, and its approval receipt. Preparation checks transport identity; it does not infer the semantic validity of an arbitrary approval document. Independent content review is required later.

The browser observation must record the actually observed Creator plan, remaining usage, exact voice ID/name, language/gender selection, exact script hash, completed generation and clicked download. `available_characters` is the historical field name; `usage_unit: "credits"` records a credits display truthfully. Use the actual pre-generation observation, not an assumed account balance. Evidence references must point to sanitized local observations/screenshots; do not include passwords, emails, API keys, cookies, account fingerprints or payment information. The page URL must be an ElevenLabs HTTPS URL without tokens/query/fragment. No account fingerprint is required. Voice identity is an observed browser selection, not an acoustic inference.

The importer performs a full audio decode, bounded finite-sample signal analysis and duration checks (maximum 30 minutes). The original download is unchanged; the resampled PCM hash exists only for analysis. A nonzero waveform does not establish script correspondence or actual playback.

## Actual playback

A playback observation binds the exact audio hash and explicitly measured played intervals. `observation_method` is either `DIRECT_LISTENING` or `INSTRUMENTED_OUTPUT_WITH_ASR`. Both require actual output evidence and `output_signal_observed: true`. Direct listening records `audible_audio_observed: true`; instrumented output records it as `false` and must bind the player/output-bus capture/recognition evidence. Seeing elapsed UI time alone does not establish audible output. The code does not claim someone listened to the full recording from a sampled observation.

## Independent source and caption review

`accept` consumes a separately authored `sapp0-independent-narration-review-v1` review with:

- Identity: `series`, `work_id`, optional GEN333 `seq`, `use`, `reviewer`, timezone-bearing `reviewed_at`, `provider: "elevenlabs"`, `route: "chrome_ui"`.
- Decision: `ACCEPT_SOURCE_BOUND_NARRATION`; exact `plan_sha256`, `source_sha256`, `script_sha256`, `audio_sha256`, `playback_sha256` (the intake's PLAYBACK.json).
- Explicit reviewed predicates: `source_correspondence_complete`, `voice_selection_verified`, `all_script_sections_verified`, all true. These are the independent reviewer's conclusions, not importer inferences.
- `evidence_refs`: actual local source/recognition/review proofs. `qualifications`: an array of `{script_range:[start,end], reason, evidence_index}`. Every exception is retained and must remain inside one caption cue; no silent generic homophone policy.
- For video: `display_ref`, `caption_ref`, `render_spec_ref`, `caption_text_and_timing_verified: true`, `render_assets_verified: true`; French video also requires `english_display_ref`.

Display files contain the exact approved unexpanded text. Caption JSON schema is `sapp0-reviewed-caption-alignment-v1`, with audio/script/display hashes, optional English display hash, actual `evidence_refs`, `timing_basis` (`ASR_WORD_TIMES_WITH_INDEPENDENT_REVIEW`, `FORCED_ALIGNMENT_WITH_INDEPENDENT_REVIEW`, or `MEASURED_PLAYBACK_WITH_INDEPENDENT_REVIEW`), and `cues`. Every caption timing evidence reference must also appear exactly in the independent review evidence list, whose bytes are verified and copied. Each cue has `start`, `end` in seconds plus half-open Unicode codepoint `script_range`, `display_range`, and French `english_range`. Every nonwhitespace character of each stream must appear exactly once in order. Cues must use measured audio timing, remain within audio, last 0.3–20 seconds, and contain at most 360 folded characters and 42 characters/second. No timestamps are invented by this importer or renderer.

Render assets schema is `sapp0-reviewed-render-assets-v1`: `source_sha256`, `title`, `title_english`, exact `credit_line`, exact `no_endorsement_line`, `image_ref`, `image_approval_ref`, and `credit_display_range` covering exactly the credit + newline + disclaimer in the display text. The reviewer checks image permissions/source attribution and exact displayed text. The final eight-second credit card cannot hide a body cue.

GEN333 original videos require both caption and image review before acceptance. Nonseries/audio-only users may omit them and receive `ACCEPTED_AUDIO`; this does not grant video rendering or publication. Other application policies still apply.

## Verified state and integration

`verify` returns identity/provider/voice/language/gender plus `stage`, `content_approved`, `render_ready` and `publication_ready` (always false here). Imported state adds absolute copied `audio_ref`, historical `original_download_ref`, `import_ref`, `web_observation_ref`, duration and media checks. Played state adds `playback_ref`, `playback_observation_ref`, actual intervals, observation method and whether listening was claimed. Accepted state adds `acceptance_ref`, `content_review_ref` and retained qualifications.

Stages are `PLANNED`, `IMPORTED_AWAITING_PLAYBACK_AND_CONTENT_REVIEW`, `PLAYBACK_OBSERVED_AWAITING_CONTENT_REVIEW`, `ACCEPTED_AUDIO`, and `READY_FOR_RENDER`. Do not equate a downloaded, decoded or played recording with an accepted original. The app queue should key source edition independently from attempts and never auto-generate on polling.

The macOS renderer uses the preserved, pinned AppKit text-overlay helper and Arial Unicode font, FFmpeg and FFprobe. Intake/review is portable stdlib Python; actual Windows validation and a Windows text renderer are separate requirements. A missing platform renderer fails closed. Render output is 1920×1080 H.264/AAC with aspect-preserved image, exact measured caption overlays/SRTs, a source credit card, full decode and tool/input pins. `MEDIA_RECEIPT.json` remains `ENCODED_AWAITING_INDEPENDENT_MEDIA_REVIEW`; a separate actual encoded-media review and canonical delivery are required. No new-provider receipt pretends to be a ChatGPT capture, and this module does not rewrite historical media/index rows.

## Validation

`python3 -B -m unittest -v test_intake.py` uses synthetic local fixtures only. It tests input/copy/hash mutation, create-once retries, namespaced identity, prohibited metadata, observed quota, voice/script binding, honest playback, independent review bindings, caption coverage/readability, and portable copied evidence. The separate synthetic end-to-end render exercises the same actual encoder and full decoder without authorizing any production source.

## Derived native compositions

When independently authorized, a new attempt can combine exact native PCM bands from separately proven ElevenLabs web downloads. Prepare its exact approved script normally, then run:

```sh
python3 compose.py --plan /absolute/derived/PLAN.json --plan-sha256 SHA --composition /absolute/COMPOSITION.json --composition-sha256 SHA
python3 intake.py record-playback --import-receipt /absolute/derived/DERIVED.json --import-sha256 SHA --observation /absolute/PLAYBACK.json --observation-sha256 SHA
```

The `sapp0-native-provider-composition-v1` map pins the script and candidate audio, each parent's original import and web/model evidence, native and output frame intervals, script intervals, sample rate/channels, and measured join diagnostics. Only the same source/edition/observed voice with identical native audio format is allowed. Every output float sample is independently decoded and compared against the selected parent intervals. Resampling, gain changes, crossfades, synthetic silence and a claim that the composite is an original download are rejected. Separate model labels must match the actual archived web download evidence. The caller's source-range map and acoustic suitability still require independent review; exact PCM identity alone does not approve the content or joins.

The attempt includes portable copies of both parent import bundles. `verify` returns `provenance_kind: DERIVED_EXACT_PCM`, `import_ref` pointing to `DERIVED.json`, the derived `audio_ref`, and `parent_downloads` containing actual model labels, parent imports, web observations and original downloads. It deliberately omits a top-level `original_download_ref`. The stage is `DERIVED_AWAITING_PLAYBACK_AND_CONTENT_REVIEW` until actual playback and independent content/caption acceptance. Existing callers should use the returned `audio_ref`, not infer a filename from the original download.

## Canonical original delivery

`register.py` supports only accepted GEN333 originals. It requires a separate `sapp0-independent-encoded-media-review-v1` report with decision `CHECKED_NO_FINDINGS`, exact identity/media/video/caption refs, explicit full-decode/caption/frame checks and pinned evidence. It never performs or grants publication.

```sh
python3 register.py --attempt /absolute/attempt --render-receipt /absolute/render/MEDIA_RECEIPT.json --render-sha256 SHA --review /absolute/INDEPENDENT_ENCODED_MEDIA_REVIEW.json --review-sha256 SHA --canonical-root /absolute/GEN_333.v1 --originals-root /absolute/Sapp0.app/Contents/Resources/originals
```

The single writer takes an exclusive claim, verifies prior index sidecars and sequence sets, stages private copies, and exposes new files without overwriting existing destinations. Successor AUDIO/VIDEOS indexes preserve all prior rows; audio extensions are retained and the actual provider/voice replaces no historical source metadata. Narration, assembly and transport receipts use new provider schemas, retaining actual source, script, playback, independent review and derived parent provenance. All delivered bytes and sidecars are rechecked. A failed delivery retains its claim and partial evidence for explicit recovery; it does not blindly retry or discard files. A delivered private MP4 is distinct from a verified public URL or posted item.

Run the focused predicates with `python3 -B -m unittest -v test_intake.IntakeTests test_compose.CompositionTests test_register.TransportTests`. Fixtures are local and synthetic; production source approval comes only from the separately pinned reviews.

## Observed language override

For a future web generation, explicitly inspect the editor's language override for that take. A shared editor can retain a previous job's setting. Newly prepared plans pin `web_language_selection_required: true`, so their web imports require `WEB.language_override`. Older plans without the flag remain readable without it. This object records the contemporaneous observation:

```json
{"status":"SELECTED","language":"en","evidence_refs":[{"path":"/absolute/selection.json","sha256":"…","bytes":123}]}
```

Its language must equal the assigned request (`en` or `fr`); an explicitly observed conflict is rejected. If the UI explicitly uses automatic detection, record `status: "AUTO"`; if that model has no override control, use `status: "UNAVAILABLE"`. Both use `language: null`, the auto-mode or UI-absence evidence refs, plus `actual_language: "en"` (or `fr`) and `actual_language_evidence_refs` pointing to actual downloaded-audio recognition. All nested references must also appear in the main web `evidence_refs` list so their exact bytes are copied and portable. A selected override may also include actual-language recognition; any explicit recognition conflict is rejected. Transport checks the bound observation, while independent source review still evaluates the actual speech.

Older web receipts without this object remain readable and report `language_override_status: HISTORICALLY_UNRECORDED`. No later UI observation is backdated into a previous take; the original receipt, independent recognition and playback evidence remain unchanged.

## Parallel original-language display on an English-spoken edition

Spoken language and displayed source language are separate. An approved English companion script can be prepared and generated while its new-audio timing is pending. Timing and bilingual review are required before render acceptance, not before source preparation.

For an English-spoken edition retaining a different original-language display, the independent review and caption JSON must both declare the same `display_language` (for example `es`, `de`, `pt`, `it`, `el`, `la`, or `fr`). The review pins `display_ref` to the exact original-language stream and `english_display_ref` to the approved English stream. The caption map pins both hashes and the new actual audio/script hashes. Each measured cue supplies all three ranges: spoken `script_range`, original-language `display_range`, and `english_range`. Full character coverage is verified independently for both display files; a missing English mapping, altered display hash, unrelated audio hash or unreviewed language declaration is rejected.

The renderer emits `<display_language>.srt`, `en.srt`, and `bilingual.srt`, with the paired display on the actual video even though its spoken language is English. Title and source credit remain exact; a different English credit/closing is also displayed from its pinned paired range. The credit section must begin at a mapped cue boundary. Actual font layout and independent encoded-media checks remain required. Render receipts expose `language` (spoken), `display_language`, and `caption_languages` separately. If no new display-language field is declared, previous English-only and French/English behavior is preserved.

`python3 -B -m unittest -v test_parallel_captions.ParallelCaptionTests` covers exact paired coverage, changed/missing evidence and historical defaults. On macOS it also creates and fully decodes a synthetic English-audio/French-display video, checks all three real subtitle files and retains the distinction between a fixture encode and accepted source production.

For a derived plan whose `input_refs.source_ref` is a portable `source.txt` copy, use the preserved successor `register_v2.py` with the same CLI. It resolves only a uniquely matching canonical essay revision for that exact sequence, SHA and byte count, then retains both the portable input ref and canonical source ref. A missing, changed or ambiguous canonical revision is rejected. The original `register.py` and its 056 delivery evidence are preserved. Seven transport fixtures include exact copied-source resolution, ambiguous/mutated copies, prior-row preservation and no-clobber behavior.
