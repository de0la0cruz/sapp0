# Sapp0 private audit ledger

Sapp0 runs a single-validator Cosmos blockchain using CometBFT v0.38.26 and a small digest-only ABCI application. An action transaction contains the 64 lowercase ASCII characters of its SHA-256 digest. Keep the original record, canonical serialization and action ID in the app archive so a user can recompute it. Distinct occurrences should have distinct stable event IDs. Repeated submissions of one event produce the same receipt. Edits to an existing action should create a new event.

The validator runs on the owner’s computer. Its node accepts RPC on 127.0.0.1 port 37657 and P2P on 127.0.0.1 port 37656. Peer discovery and inbound and outbound peer slots are disabled. The chain has no fees. The same operator controls both the ledger and its backups. Proofs establish inclusion under that operator’s validator key. They do not establish external publication or independent third-party consensus. Treat publishing-platform permalinks as separate evidence.

## Play card

On the Mac, run these commands in Terminal.

```sh
cd "$HOME/Desktop/Sapp0.app/Contents/Resources/runtime"
python3 ledger.py start
python3 ledger.py status
digest=$(shasum -a 256 "/path/to/private/action.json" | awk '{print $1}')
python3 ledger.py submit "$digest"
python3 ledger.py verify "$digest"
```

Submit and verify both start the node on demand. Status reads the existing node. The client returns a single JSON result and exits successfully only when the requested operation succeeds. A submit timeout can be retried with the same digest. The node rejects arbitrary text transactions. If the designated port belongs to another process, resolve the port conflict and restart.

The receipt contains the chain ID, action digest, transaction hash, height, block hash, UTC block time, validator address and proof type. Verification checks the transaction Merkle proof against the signed header and verifies the signed commit against the validator listed in the original local genesis. Receipt JSON is saved by digest in the private state directory. Chain state and the validator keys must stay outside a publicly shared app or Git repository.

## Private state and backup

The macOS state directory is `~/Library/Application Support/Sapp0/cosmos`. On Windows it is `%LOCALAPPDATA%\Sapp0\cosmos`. `SAPP0_LEDGER_HOME` overrides it. The directory contains `config/genesis.json`, private validator and node keys, databases, a node log, and `receipts/*.json`. Restrict backup access to the owner and keep the original genesis. For a consistent backup, stop the node cleanly, then copy this whole directory with its permissions. Verify that the PID in `node.pid` still belongs to the executable for this chain before stopping it. The blocking node command is `sapp0-ledger-darwin-arm64 serve <private-state-directory>`. Ctrl+C shuts down a foreground node cleanly. Bring up only one copy of a validator key at a time.

## Windows launcher

Copy the complete Sapp0.app directory to Windows x64. Install Python 3.9 or newer with the Python launcher or add Python to PATH. The dashboard’s optional local model functions also need Ollama and a pulled model. Start `run.exe` alongside the Contents folder. The launcher starts the adjacent Python server, inherits its console and forwards command-line arguments. Run `.\run.exe --headless` to suppress opening the UI. A Windows ledger node is bundled under `Contents\Resources\runtime\bin`. A fresh install on another computer creates its own validator and history unless it restores the original private backup.

## Rebuild

Go 1.25 or later and the checked-in module files are required. The module proxy and Go checksum database verify dependencies during the first download. From the runtime directory on macOS or Linux:

```sh
cd source
go mod verify
CGO_ENABLED=0 go test ./cmd/sapp0-ledger
CGO_ENABLED=0 GOOS=darwin GOARCH=arm64 go build -trimpath -ldflags='-s -w' -o ../bin/sapp0-ledger-darwin-arm64 ./cmd/sapp0-ledger
CGO_ENABLED=0 GOOS=windows GOARCH=amd64 go build -trimpath -ldflags='-s -w' -o ../bin/sapp0-ledger-windows-amd64.exe ./cmd/sapp0-ledger
CGO_ENABLED=0 GOOS=windows GOARCH=amd64 go build -trimpath -ldflags='-s -w' -o ../../../../run.exe ./cmd/run
```

The node is built from the pinned CometBFT library and the included Sapp0 source. The Go module graph and checksums are in `source/go.mod` and `source/go.sum`. The Apache 2.0 license for CometBFT is included. [CometBFT documentation](https://docs.cosmos.network/cometbft/latest/docs/README) · [Upstream v0.38.26 source](https://github.com/cometbft/cometbft/tree/v0.38.26)

## Installed-build verification

`ARTIFACTS.sha256` lists the included launcher, runtime binaries, client and build sources using paths relative to the app root. `INSTALLATION-RECEIPT.json` records the SHA-256 digest of that exact manifest on the Studio’s local chain. From runtime, run:

```sh
(cd ../../.. && shasum -a 256 -c Contents/Resources/runtime/ARTIFACTS.sha256)
python3 ledger.py verify "$(shasum -a 256 ARTIFACTS.sha256 | awk '{print $1}')"
```
