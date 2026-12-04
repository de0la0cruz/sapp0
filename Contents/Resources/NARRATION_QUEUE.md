# ElevenLabs work register

Open `http://127.0.0.1:48133/?view=narration`. Search by episode or name and filter
by edition, en/fr language, assigned gender, or progress. The current SOP and
provider policy are linked in the interface. The library also displays the
future-provider notice.

The queue contains all 333 hash-bound readiness records and three saved edition
assignments per source: one original-video assignment, plus the established
female and male French podcast assignments. Existing verified archive media is
preserved. Its presence does not authorize a paid retrospective re-generation.
The separate sequential French podcast is displayed separately and excluded
from these 999 assignments and their completion counts.

Original-video gender is the source record's explicit narration_voice. English
and French originals retain their language. Other-language originals point to
the exact canonical English companion already pinned by the readiness approval.
They can advance to preparation and generation; fresh measured English and
original-language caption alignment is a downstream requirement before final
video delivery, not a generation gate. No historical subtitle timing is reused.
The approved corrected-source revisions in readiness v4 take precedence over
older essay-index copies. A source whose approved origin actually changed since
its frozen review remains held. Historical voice names are
provenance only; they never become guessed ElevenLabs IDs.

The queue reads `governance/narrators.v1.json` for the owner-verified en/fr,
female/male catalog choices and offers the matching ID to copy. An explicitly
named assignment takes precedence, including when its ID is not yet known;
the recorded voice of an existing take also precedes a generic catalog choice.
The interface distinguishes catalog verification from an actual generated take.
It never substitutes a new directory voice into preserved audio.

`var/narration-queue.sqlite3` stores assignments, progress, distinct provider
attempts, diagnostic references and append-only action history. Source refreshes
preserve reservations and attempts. Same-row reservation repeats are idempotent;
only one preparation or unresolved attempt holds the operator slot. A stale
assignment, held source, or preserved archive cannot be reserved. An unused
preparation can be released; an attempted generation cannot. The queue has no
browser or network generation function.

Commands run from Contents/Resources:

```sh
python3 -B narration_queue.py sync
python3 -B narration_queue.py reconcile
python3 -B narration_queue.py status
python3 -B narration_queue.py reserve --id ITEM_ID --basis CURRENT_BASIS
python3 -B narration_queue.py mark-attempt --id ITEM_ID --token RESERVATION_TOKEN
python3 -B narration_queue.py link-intake --id ITEM_ID --path ABSOLUTE_ATTEMPT_FOLDER
python3 -B narration_queue.py diagnostic --id ITEM_ID --path SOURCE_DIAGNOSTIC_JSON
```

Reserve is only a preparation action. Prepare a real source-bound plan through
`narration/intake.py`, reconcile it, and record the generation attempt immediately
before the designated operator clicks Generate speech. A crash then leaves a
durable unresolved attempt; it is never automatically retried. Reconcile uses
the independent intake verifier over `var/narration-intake/gen333`, retaining
download, playback and acceptance distinctions. A plan cannot reset an attempted
generation. Different corrected takes are retained separately and held; only a
typed independently accepted content receipt can select a corrected take. No UI
success flag can approve content, rendering or publication.

Before each Generate speech action, the operator verifies the actual voice ID,
selected model and exact edition language. Where the ElevenLabs model exposes
Language override, explicitly match it to English or French for that assignment;
recheck after switching editions. If the model has no such control, verify the
available voice/language settings and record the missing control in the web
observation. An observed setting for a new pickup does not prove the settings of
an older recording. Preserve unknown historical settings as unknown.

Each Eve take is linked from its actual Chrome evidence and validated local
intake. Pinned source diagnostics retain earlier word/credit findings separately
from later corrections and acceptance. Generation completed and playback
observed do not mean full content acceptance.

After canonical delivery or a changed source inventory, run sync. After a new
intake/review receipt, use Refresh saved intake receipts or the reconcile
command. Existing social publication and archive workers are separate and
unchanged. The SQLite database is included in the existing private iCloud mirror
through its SQLite online-backup path; local copying is not confirmed upload.
