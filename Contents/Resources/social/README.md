# Original-series social distribution

## Current operation — 3 December 2026

The owner authorized public hosting of verified original MP4s on `de0la0cruz/apple-feeds`. `release_originals.py` uses the separate `sapp0-333-original-videos-v1` release, content-addressed names and canonical SHA-256/size checks against GitHub's server digest. It preserves originals and canonical indexes. `var/original-release.json.by_seq` supplies verified public original URLs.

`original_host_worker.py` is the resumable low-priority host worker. Its lock prevents simultaneous full-index passes; after each pass it waits ten minutes and includes newly indexed originals. It never schedules social posts. `original-host-worker.stop` stops it at the next checkpoint.

Official Metricool provider receipts confirm [Instagram 002](https://www.instagram.com/reel/DgfzfnuhM95/), [YouTube 003](https://www.youtube.com/watch?v=VxiR5tm4uNk), and [Instagram 003](https://www.instagram.com/reel/Dgf3IMCzsCC/) are published. Later placements remain scheduled until a provider publication response supplies a canonical destination URL. Exact connected destinations are Instagram **edgar.dela.cruz**, YouTube **UCu8m4hZOpTtpmazTa3WffRg**, and Bluesky **edgarinthemoment.bsky.social**. Read the current derived progress file for subsequent receipts.

`metricool_ops.py prepare --seq N --network instagram|youtube` validates the frozen caption/media and writes a durable ATTEMPTED guard. Submit its exact payload with the official Metricool create tool once, save the actual response and run `receipt --seq N --network NETWORK --response PATH`. Do not repeat uncertain submissions. Run `reconcile --response PATH` on a saved actual planner response; absence never proves success. Atomic operational updates preserve other editions and cannot downgrade a LIVE receipt. Spacing is 32 minutes for Instagram and 150 minutes for YouTube, below conservative documented daily limits. `refresh_progress.py` writes the current derived counts and links to `var/original-social-progress.json` without publishing.

Native Chrome access recovered and is shared by explicit handoff with the narration lane. Episode 043 is independently verified LIVE on [pure_atheologist](https://www.instagram.com/pure_atheologist/reel/Dgf4v2XMHj4/) and [AntiGod NotGod](https://www.facebook.com/reel/1993985088711125/), with the actual account, caption and video observed. The old background reel URL was not used. X **@pornotheologist** still requires its authorized native route and prior ambiguous submissions must be reconciled. The differently connected Facebook identity is not used.

For Bluesky, `prepare_bluesky_thread.py --seq N` makes consecutive copy-codec segments within 60 seconds/50 MB. Every encoded video/audio packet must match the complete original in per-stream order. The entire frozen caption is preserved across <=300-character parts, with the full original link. `host_bluesky_thread.py` fully decodes each part and verifies its remote digest. These scripts do not schedule; a remote draft must retain complete media and parent/child thread relationships before activation. Format constraints are tracked separately from actual account rate limits.

The first five-part episode 002 thread initially failed at its root with an outbound `application/octet-stream` MIME error and zero published parts. GitHub Releases asset metadata says `video/mp4`, but its final download response is `application/octet-stream`. The owner approved a narrow GitHub Pages MIME test for this single thread. `pages_git_media.py` adds only immutable, hash-addressed media paths through a non-force Git push and rebases over concurrent feed commits; `verify_pages_media.py` verifies each full HTTP download, MIME type, size and SHA-256. The existing thread was repaired, with its UUID preserved.

The [complete episode 002 thread](https://bsky.app/profile/edgarinthemoment.bsky.social/post/3n3s2oy2wk72f) is now verified LIVE with all five attached videos. `verify_bluesky_public_thread.py --seq 2` independently reads the public Bluesky thread and checks the exact authorized actor, every caption, reply root/parent links, video embeds and complete HLS durations against the source parts. Metricool still returned PENDING for its children after they were publicly visible. The reconciler preserves the separately hashed public verification proof instead of downgrading the whole thread on that lagging observation. See `public-thread-verification.json`, `thread-receipt.json`, `mime-rca.json` and `var/original-route-status.json` for the evidence. Episode 002 remains a bounded pilot; do not bulk-copy the full library into Pages. A scalable first-party media transport is being checked separately.

The documented binary upload transaction route requires authenticated API access, which the [official API guide](https://help.metricool.com/basic-guide-for-api-integration-r97af) lists for Advanced/Custom plans. The current MCP has no binary-upload tool. One bounded transport test retained episode 003 part 1 as an unpublished draft with auto-publish disabled; its imported bytes and HTTP video/mp4 type match, but the response returns `saveExternalMediaFiles=false` despite the requested true setting. This does not establish a working outbound MIME fix. Reuse its recorded draft ID rather than creating another. A documented [device upload in the planner](https://help.metricool.com/how-to-add-images-and-videos-to-your-posts-in-metricool-b26gi) remains the next single-media test when native Chrome is available. No upgrade or new paid service is authorized by this workflow.

Run `python3 -B social/audit_schedule.py` to check accepted publication times, duplicate episode/network requests, shared remote IDs, minimum spacing and rolling 24-hour counts. It writes only `var/social-schedule-audit.json`; it never substitutes requested times for missing accepted times, changes a request or contacts a platform.

An unresolved shared-media failure can be retained in `metricool/NNN-media-transport-hold.json` with state `HOLD`. Both candidate selection and request preparation skip that episode until the evidence resolves the hold. Existing uncertain request guards remain separate and must never be deleted to force a retry. A failed provider import does not establish a platform quota or an invalid source file.

The native planner showed **10 of 20 monthly posts used** for this exact account. That is the provider's published-post counter, separate from the **165 accepted pending December placements** recorded at the initial capacity audit. The [official Free-plan FAQ](https://help.metricool.com/main-differences-between-free-and-paid-plans-bl0v9) says the counter measures actual publications, excludes unpublished drafts, and resets on the first of each calendar month; scheduling more than the allowance does not ensure publication. The precise reset clock/timezone is not stated. Current counts are derived in `var/metricool-capacity.json`.

`metricool_capacity.py` implements our separate local policy: reserve accepted placements and uncertain attempts, then subtract them from fresh observed allowance. It preserves provider evidence and its SHA-256, avoids counting baseline LIVE receipts twice, and conservatively accounts for subsequent LIVE receipts. The 24-hour evidence freshness limit is a local safety rule, not a provider restriction. The `MONTHLY_ENTITLEMENT` mode in `metricool/global-submission-hold.json` reevaluates the current and actual target month before preparing a request. It is not a permanent December hold.

Run `python3 -B social/metricool_capacity.py status --write-status` for a read-only local assessment. After observing the actual exact-account planner counter, save its genuine observation with `brand_id`, `user_id`, timezone-aware `observed_at`, `method`, `url`, `exact_statement`, `used`, and `monthly_allowance`, then run `python3 -B social/metricool_capacity.py record --evidence PATH --write-status`. This registers supplied evidence; it does not authenticate or verify the remote counter itself. A fresh January observation can admit only the remaining January allowance after existing January reservations. Missing, stale or changed evidence fails closed. The next documented reset/review date is **2027-01-01**, with fresh counter review required rather than an assumed automatic zero.

Existing schedules are preserved and LIVE receipts continue to be ingested while new creates are held. Old failed or uncertain jobs are not automatically retried or moved to a new month; reconcile their actual provider state first. Hosting and local preparation continue. The observation and local policy are separately retained in `var/limits.json`, `var/RATE_LIMITS.csv` and scoped evidence. No paid upgrade was made.

Run the meaningful guard tests with `python3 -B -m unittest discover -s social -p 'test_*.py' -v`. They cover unknown submissions, absent planner results, canonical permalink validation, preservation of other editions and verified LIVE rows, partial thread outcomes, parent-chain integrity, and accepted schedule audits. Tests do not publish or contact a browser.

Official references: [daily limits](https://help.metricool.com/daily-posting-limits-on-social-media-sh58j), [media requirements](https://help.metricool.com/publishing-requirements-for-images-and-videos-from-metricool-vfc8n), [thread scheduling](https://help.metricool.com/how-to-schedule-threads-in-metricool-qq3fr), and [API schema](https://app.metricool.com/api/swagger.json).

## Earlier local preparation record

The following records describe the initial preparation before public hosting was authorized. Current operational receipts above supersede its delivery and browser blockers.

The current batch is prepared locally, not scheduled or newly published. `next-batch.json` binds seven exact original videos to 18 proposed placements (three for each destination). The seven captions in `captions/` are exact copies of existing caption packets. No original was edited, trimmed, re-voiced or uploaded by this preparation.

`prepare_next_batch.py` verifies video and essay hashes, packet checksum sidecars, the referenced delivery-review hash and successful review result, indexed byte counts and probed duration. It reuses those prior reviews; it does not claim a new listening review or full remote playback audit. It preserves all existing distribution entries and adds only missing local pending rows.

To refresh the local preparation:

```sh
python3 -B '/Users/edgardelacruz/Desktop/Sapp0.app/Contents/Resources/social/prepare_next_batch.py'
```

The command performs no network calls, uploads, schedules or browser actions. Reconcile any previous submission or uncertain saved draft before another upload. Episode 001 on X has an existing post with an editorial issue, and episode 006 on Facebook has a submitted crosspost without verification; neither was placed in this upload batch. Historical Bluesky 001 and YouTube 002 limit/draft outcomes remain deferred for reconciliation.

## Destination checks on 3 December 2026

| Destination | Current route |
| --- | --- |
| Instagram · Edgar | Metricool brand 7769084 matches `edgar.dela.cruz`. Supported media delivery is still needed. |
| Facebook | Configured destination is AntiGod NotGod. Metricool reports `edgar.dela.cruz`, ID 1283123351561262. Do not substitute this page. |
| Instagram · Pure | `pure_atheologist` is absent from this Metricool brand. The existing first-party browser route is required. |
| X | `@pornotheologist` is absent from this Metricool brand. Preserve its existing authorized browser route. |
| Bluesky | Account matches `edgarinthemoment.bsky.social`. These full originals and captions need a supported format decision; no abridgement was made. |
| YouTube | Exact channel ID `UCu8m4hZOpTtpmazTa3WffRg` matches the prior authorized account. Existing title and adult/general-audience metadata is retained. Supported media delivery is still needed. |

Native Chrome returned `cgWindowNotFound` during this check. The connected Metricool tools expose scheduling but no local-media upload operation. Its [public API schema](https://app.metricool.com/api/swagger.json) documents first-party upload transactions at `/v2/media/s3/upload-transactions`. No Metricool credential reference was found in the supported project configurations or current process environment checked here; no browser secret extraction or keychain enumeration was performed.

Metricool's [media guide](https://help.metricool.com/how-to-add-images-and-videos-to-your-posts-in-metricool-b26gi) documents upload from the device through its planner or import from a public direct media URL. Its [MCP guide for different network times](https://help.metricool.com/how-to-schedule-a-post-at-different-times-on-each-network-using-metricools-mcp-8tmhd) also requires direct media access. No existing public original MP4 URL was found in Sapp0's distribution/var/publication records, and no files were placed on an unrelated host.

The [Metricool publishing requirements](https://help.metricool.com/publishing-requirements-for-images-and-videos-from-metricool-vfc8n) and connector's Bluesky 300-character requirement must be checked for the chosen delivery route before submission. A successful schedule belongs in a scheduled state; `LIVE` requires a verified destination permalink. The 83 existing LIVE placements in the source catalog are historical receipts, not new publications from this work.
