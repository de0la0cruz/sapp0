# Owner play card

Open Sapp0 from the Desktop or run this Terminal command.

```sh
open "$HOME/Desktop/Sapp0.app"
```

Find an episode by sequence number or title in the local dashboard. Check the original video, French editions, public receipts and any platform hold separately. A playable local file confirms a media delivery. A live destination link confirms a public release.

Open your task register and the project baseline.

```sh
open "$HOME/Library/Application Support/Sapp0/private/governance/MASTER_TASK_LIST.md"
open "$HOME/Desktop/Sapp0.app/Contents/Resources/governance/MASTER_TASK_LIST.md"
```

To see where a new request would go before filing it, run the following command, type the request and press Control-D.

```sh
python3 "$HOME/Desktop/Sapp0.app/Contents/Resources/governance/intake.py" classify --stdin
```

To file the request, use the same command with `record` in place of `classify`. A successful filing returns a private task ID and event ID. Keep these IDs when you ask the operator to act or check status.
