# Reference

## State and truth

| State | Meaning |
|---|---|
| pending | Requested work awaits execution |
| active | Work has an assigned current objective |
| held | An observed dependency or review issue blocks this item |
| verified | An operator checked supporting evidence |
| superseded | A later recorded decision replaces this instruction |
| historical | Context from a prior scope whose current completion has not been asserted |

A local intake state describes its recorded task. Episode playback, platform publication, feed approval and blockchain confirmation have separate evidence. A durable event has a private SQLite row, a Markdown projection and a pending or acknowledged outbox commitment.

## Program interfaces

Use Python 3.9 or newer. The classifier and SQLite writer use the standard library.

- `plan(text, kind="instruction", overrides=None)` returns seven boolean impact decisions.
- `record(text, kind=..., task_id=..., event_id=..., state=..., actor=..., evidence=..., overrides=..., data_dir=...)` detects retried or conflicting events, writes a SQLite entry and outbox, and renders private decision views. All arguments after text are keywords.
- `intake.py classify` proposes decisions. `--include area` and `--exclude area` apply an explicit reviewer ruling.
- `intake.py outbox` returns local event IDs and content-free commitment payloads. Run `ledger_sync.py` to drain pending events. It submits only the commitment digest and independently validates inclusion before recording each receipt. On externally confirmed inclusion, use `intake.py ack --event-id ID --tx-hash HASH`.
- `archive_chat.py --thread UUID` creates a permission-restricted local visible-message export and checksummed metadata. The operator may specify a matching rollout with `--source`.
- `archive_actions.py --thread UUID` builds a separate checksummed private index of tool-invocation metadata. Each row includes the operation name, review flags and whether a tool return was observed. The index digest is recorded as a durable outbox commitment.

The default private directory on this Mac is `~/Library/Application Support/Sapp0/private/governance/`. Use `SAPP0_GOVERNANCE_DIR` or `--data-dir` for separate testing. Private Markdown views regenerate from the SQLite database. The snapshot directory is its sibling `history/`. Original Codex transcript files stay in place.

## History coverage

The private archive contains locally available user messages and user-facing assistant commentary and answers as of the recorded snapshot. It excludes tool telemetry, internal instructions, reasoning, ambient browser metadata and credential-bearing material. Scope groups in the baseline master list are editorial summaries. The classifier's historical tags orient review and do not establish that an external action succeeded.
