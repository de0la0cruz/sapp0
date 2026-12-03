# Original-series social preparation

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
