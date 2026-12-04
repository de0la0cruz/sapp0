# ElevenLabs narration on the Studio, Mini, Air and Linux Box

Run **Install narration.command** inside this release to install the local runtime and update compatible Catch the Sky and SPARK callers on this Mac. The installer preserves earlier source by digest under `~/Library/Application Support/Sapp0/Narration Runtime/originals/` and writes a machine-specific receipt under `receipts/`. The installer's output identifies each discovered, unchanged, updated or missing app. Run it again with the same package to verify installed callers. For an inspection without installation, run the printed Python command without `--apply`.

Catch the Sky's launcher opens its own local address at `http://127.0.0.1:48357`. Play formats the source and writes a stable narration request. English is the existing aphorism track. The script preserves each spoken phrase and its source separately. Select the language explicitly for a separately authored edition. The current provider policy permits French and English. Historical bilingual batches retain their original files and require an approved edition in those languages for new speech.

The macOS installer requires Python 3.9 or later. The intake requires Python 3.10 or later and can use a macOS system, Homebrew or uv installation. Set `SAPP0_INTAKE_PYTHON` to a supported interpreter if needed.

A pending request displays its full path in the app. The operator prepares the exact scripts using an approved voice selection and the actual JSON review of the scripts. For example, substitute the recorded paths and voice values below.

```sh
R="$HOME/Library/Application Support/Sapp0/Narration Runtime/current"
python3 "$R/deploy/elevenlabs-hosts/host_voice.py" prepare \
  --request "/path/to/REQUEST.json" --gender female \
  --voice-id "observed-voice-id" --voice-name "observed-voice-name" \
  --approval "/path/to/actual-script-approval.json"
```

Each phrase produces a canonical PLAN in its own attempt directory. A single authorized operator uses ElevenLabs Creator in Chrome and records the downloaded audio and provider observations through `narration/intake.py`. Keep the Mini and Air free for local file processing when Studio holds Chrome. Use the same intake to check playback and accept source correspondence. Reviewing and importing a file does not spend credits. The release contains no account key.

After the phrase attempts pass canonical source review, use Catch the Sky's original resume command to assemble its original line-timed track. The final image, video and posting approval steps continue through its existing pipeline.

```sh
cd "$HOME/Desktop/agng2/apps/AGNG_Play_Catch_the_Sky"
python3 pipeline.py resume "/absolute/path/to/aphorism-run" --from tts
```

Existing podcasts, completed videos, captions, hashes, social posts, publishing lanes and frozen release packages remain available. If an application has an unrecognized local revision, the installer preserves it and records the path for integration review.

## New English and French SPARK editions

To create new speech from an archived SPARK source, stage the edition separately. The edition script is preserved byte for byte in UTF-8. Give male and female editions different names so their requests and recordings can coexist.

```sh
R="$HOME/Library/Application Support/Sapp0/Narration Runtime/current"
python3 "$R/deploy/elevenlabs-hosts/host_voice.py" stage \
  --series spark-editions --edition french-female --language fr \
  --source "/path/to/original-source.txt" --script "/path/to/reviewed-French-script.txt"
```

Use the returned request path with `prepare`. Once review is complete, get its original accepted audio and the separate playback and source-review receipts using the following command. The attempt directory contains the original downloaded audio.

```sh
python3 "$R/deploy/elevenlabs-hosts/host_voice.py" verify --request "/path/to/REQUEST.json"
```

For a French Catch the Sky run, set `CTS_NARRATION_LANGUAGE=fr` when starting its server or resuming the TTS step for the first time. The language is recorded with the run and reused on subsequent attempts. Supply a reviewed French script for a French edition.

The font and native rendering tools are checked again by `narration/render.py`. The bundled rendering binary is for Apple Silicon macOS. On each Mac the installer writes a receipt after checking actual local app files. A copy that has synced through iCloud can be installed independently on the Mini or Air.

## Weekly AI Updates

The Studio copy of Weekly AI Updates has an existing bilingual TSV with Russian originals in the first column and English text in the second. Its three older entry points use ElevenLabs for new narration. Choose English explicitly to create a new edition from the existing English column. Use `--language fr --french-script FILE` for a French script with one reviewed line per source row. The first invocation prints the stored phrase request. Rerunning it after source review assembles the accepted media into separate, edition-specific audio paths. Historical arguments that named a synth voice have no effect on the observed ElevenLabs voice selection.

```sh
cd "$HOME/workspace/russian-ai-updates-ep1-tts"
python3 script/tts_slow.py --language en --edition english-female
```

## Linux Box

Install from the **Linux** release using `bash install-linux.sh`. The portable runtime is placed in `${XDG_DATA_HOME:-$HOME/.local/share}/sapp0/narration/current`. Its queue uses `${XDG_STATE_HOME:-$HOME/.local/state}/sapp0/External Narration`. This release supports script preparation, import, playback evidence, source review, and the Weekly AI Updates callers if their recognized source is present. Use the Apple Silicon release for the AppKit title and caption renderer. `ffmpeg` and `ffprobe` are required for audio verification. Chrome remains on the designated Studio operator's host.

The A0001 doorway art generator also uses the Catch the Sky intake. Its new video, source, voice and audio receipts go under a versioned `elevenlabs-…` directory beside the historical A0001 package.

## Narrator selection

The portable runtime includes the Studio's verified English and French directory in `governance/narrators.v1.json`. To look up a catalog entry, provide its assigned language and gender.

```sh
python3 "$R/deploy/elevenlabs-hosts/host_voice.py" voice --language fr --gender female
python3 "$R/deploy/elevenlabs-hosts/host_voice.py" prepare \
  --request "/path/to/REQUEST.json" --gender female --catalog \
  --approval "/path/to/actual-script-approval.json"
```

An explicitly named voice in the assignment takes precedence. Pass its ID and exact display name to `prepare`. A repeat request preserves the edition's saved choice. Confirm that ElevenLabs displays the selected voice before generating and record its ID in the provider evidence.

The optional `bin/agng-narration` command exposes the same `stage`, `prepare`, `voice` and `verify` functions on both platforms. Run `"$R/bin/agng-narration" --help` or copy that single launcher into the `bin` directory of another shared Studio checkout. The launcher finds the current local runtime on its host.

When source review admits a composition assembled from original ElevenLabs recordings, the phrase manifest identifies the exact native composition and the parent downloads. Each unedited original keeps its own download and Chrome observation. For local macOS playback, the complete source, comparison and ASR registration commands are in `playback/README.md`.
