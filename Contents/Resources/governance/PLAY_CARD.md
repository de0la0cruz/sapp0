# Operator play card

Open Terminal and set the path once.

```sh
gov="$HOME/Desktop/Sapp0.app/Contents/Resources/governance"
python3 "$gov/intake.py" --help
python3 "$gov/intake.py" classify --kind instruction --text "Audit the captions of the next French episode"
```

Record a real action only after it occurs. Replace the placeholders with its stable local IDs and actual evidence. Supply the description on standard input. Avoid credentials.

```sh
python3 "$gov/intake.py" record --kind action --actor operator --event-id EVENT_ID --task TASK_ID --state active --evidence EVIDENCE_REFERENCE --stdin
```

Type the description and press Control-D. Use the same event ID for a retry. For a new state or correction, use a new event ID on the same task. The reviewer may add `--include sop` or `--exclude soul` where the words alone are ambiguous.

```sh
python3 "$gov/intake.py" render
python3 "$gov/intake.py" outbox
python3 "$gov/ledger_sync.py"
open "$HOME/Library/Application Support/Sapp0/private/governance/MASTER_TASK_LIST.md"
```

Archive this chat from the matching local Codex rollout. The command prints counts, a timestamp and digest. It leaves the original intact.

```sh
python3 "$gov/archive_chat.py" --thread 01a1879a-feaf-7da3-9064-eb2e9567d668
python3 "$gov/archive_actions.py" --thread 01a1879a-feaf-7da3-9064-eb2e9567d668
```
