# French podcast editions

Each of the 333 essays gets a French-language female and male edition of the same complete script. The 39 source essays written in French retain the original body exactly. The remaining 294 use the verified English readings as their translation sources.

## Current generation policy — 3 December 2026

All future video and podcast narration uses ElevenLabs Creator through Chrome, with the explicitly assigned female or male voice and English or French language. Verify the signed-in account, Creator entitlement, remaining usage and exact voice ID/name before generation. No silent provider fallback, persisted credentials, unapproved purchase or overage is allowed. Existing recordings, failed takes, receipts and scheduled posts remain intact with their actual historical provider labels.

Use the owner-designated Chrome operator and the provider-aware intake in `../narration/`. A policy file is not proof of a paid plan or available credits; those require current account evidence. Do not map historical Arbor, Vale, Jessica or Pierre labels to an ElevenLabs voice automatically.

The former `run.command`, `produce.py`, `supervise.py` and `setup.py` routes are blocked for new local Piper generation. The `com.edgar.sapp0.french-podcasts` login job is disabled on this host. Do not re-enable it as an ElevenLabs workflow. Existing scripts, MP3s, model files, historical receipts and listening/audit commands remain available. The historical process below describes the provenance of those retained files, not the provider for future work.

## Listen

```sh
open "$HOME/Desktop/Sapp0.app/Contents/Resources/podcasts/episodes/028/female.mp3"
open "$HOME/Desktop/Sapp0.app/Contents/Resources/podcasts/episodes/028/male.mp3"
```

Episode 028 is Betty Davis, *Ce que le grain accroche*. Episode 036 is Bob Marley, *Une porte à contretemps*. Both contain canonical French text.

## Sources and review

The source ledger is `READINESS_001_333.v4.json` in the Studio verification folder. Its SHA-256 is `60864ebfd79d76a4fb0584d8e17fc70e81b0a059c1b6b77e7f7027c17153cc06`. Each `script.json` links its precise source receipt, Markdown essay and spoken text with SHA-256 digests. The French opening identifies the episode, subject and title. Closing credits include the image source and a French no-endorsement statement. URLs and the full original photo attribution are preserved in the audio metadata and receipts.

Gemma translates complete essays locally through Ollama. Qwen separately checks each paragraph against its source. An automated second pass revises flagged translations and repeats the review. The source and translation alignments live beside the audio. Model reports live in `revisions/`. A cleared automated review is recorded explicitly. An outstanding reviewer finding is shown separately and excludes that script from automatic publication. Native French bodies can be verified directly against their source digests.

The first-pass OPUS-MT drafts are archived in `archive/first-pass/`. Use the active `episodes/` paths in the dashboard and feed. Keep working files, absolute paths, model reports and archived drafts private.

## Verification and publication

Each episode directory contains `french.txt`, `script.json`, the two MP3s and their receipts. The audio encoding is 96 kbit/s MP3, 44.1 kHz mono. The worker verifies the complete decoder run, number and format of streams, duration and mean level. Each edition records its speaker, its exact script hash and its own audio hash. Renaming a partial file into place happens only after successful verification.

For distribution, verify both MP3 hashes against their edition receipts, require both receipts to match the same script hash, and require `script.json.publication_ready` or the historical `canonical French` mode for episode 028. A file's existence does not establish that a platform published it. The account operator records live platform links separately. The public description should include the full episode-specific credit, the model voice attribution below and the source URLs.

## Independent catalog audit

Run `python3 -B audit_catalog.py` from this directory for a complete secondary audit. It loads every frozen source, checks paragraph coverage and the pairing of text and voice, rehashes and decodes every MP3, and records per-episode duration and release eligibility. Scope the same verifier to the native French essays with `--scope native`. Full-speech recognition samples and catalog evidence live in `evidence/` or next to their episodes.

## Independent spoken-text audit

An additional local recognizer can transcribe every complete recording and compare it with the episode script. It resumes from existing, hash-bound results and runs one copy at a time.

```sh
"$HOME/Library/Application Support/Sapp0/podcast-runtime/asr-venv/bin/python" -B "$HOME/Desktop/Sapp0.app/Contents/Resources/podcasts/audit_spoken_catalog.py"
```

The running count is in `~/Library/Application Support/Sapp0/podcast-runtime/spoken-catalog-progress.json`. The final ranked report is `evidence/spoken-catalog-complete.json`. The cross-check in `review_spoken_coverage.py` binds all 666 observations to the current release. It records its screened cases and any remaining issues in `evidence/spoken-coverage-review.json`. Word differences can include proper names, abbreviations and how a recognizer writes numbers. The report gives access to each timed recognition for listening review. Editorial changes preserve earlier renders in `archive/editorial-corrections-20261203/` and use `revisions/source-checked-corrections-v1.json` to reproduce corrected scripts.

## Credits

Jessica and Pierre are French neural speech profiles from the UPMC / ISIR French corpora, recorded by Jessica Durand and Pierre Chauvin. Piper renders these recordings as synthetic narration, and the cast does not participate in the essays. The model card identifies the corpus license as Creative Commons Attribution-ShareAlike 4.0. [Voice model and card](https://huggingface.co/rhasspy/piper-voices/tree/9642c3d66c983be64ac78d7c95eaa30aee17f638/fr/fr_FR/upmc/medium) · [Jessica corpus](https://github.com/marytts/upmc-jessica-data) · [Pierre corpus](https://github.com/marytts/upmc-pierre-data) · [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)

Archived first-pass machine translations used Helsinki-NLP’s OPUS-MT English–French model and Playto’s CTranslate2 conversion under CC BY 4.0. [Original translation model](https://huggingface.co/Helsinki-NLP/opus-mt-tc-big-en-fr) · [Conversion](https://huggingface.co/playto-mt/opus-mt-tc-big-en-fr-ct2)
