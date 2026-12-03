"""Commit or independently verify a SHA-256 action digest on the private Sapp0 chain."""
import argparse
import base64
import contextlib
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

RUNTIME = Path(__file__).resolve().parent
CHAIN = "sapp0-audit-1"
RPC_URL = "http://127.0.0.1:37657"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def state_dir():
    custom = os.environ.get("SAPP0_LEDGER_HOME")
    if custom:
        return Path(custom).expanduser().resolve()
    if os.name == "nt":
        return Path(os.environ["LOCALAPPDATA"]) / "Sapp0" / "cosmos"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Sapp0" / "cosmos"
    return Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state")) / "sapp0" / "cosmos"


def node_binary():
    plat = {"darwin": "darwin", "win32": "windows", "linux": "linux"}[sys.platform]
    arch = {"arm64": "arm64", "aarch64": "arm64", "amd64": "amd64", "x86_64": "amd64"}[platform.machine().lower()]
    binary = RUNTIME / "bin" / ("sapp0-ledger-" + plat + "-" + arch + (".exe" if plat == "windows" else ""))
    if not binary.is_file():
        raise RuntimeError(f"Build the runtime for this platform using runtime/README.md: {binary.name}")
    return binary


def rpc(method, **params):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    request = urllib.request.Request(RPC_URL, data=body, headers={"Content-Type": "application/json"})
    with OPENER.open(request, timeout=4) as response:
        record = json.load(response)
    if "error" in record:
        err = record["error"]
        raise RuntimeError(f"{method}: {err.get('message')}: {err.get('data')}")
    return record["result"]


def status(home):
    result = rpc("status")
    genesis = json.loads((home / "config" / "genesis.json").read_text())
    validator = genesis["validators"][0]["address"].upper()
    if result["node_info"]["network"] != CHAIN or result["validator_info"]["address"].upper() != validator:
        raise RuntimeError("An unrelated node occupies the local RPC port.")
    return {"chain_id": CHAIN, "height": int(result["sync_info"]["latest_block_height"]),
            "validator": validator, "rpc": RPC_URL, "home": str(home), "state": "running"}


@contextlib.contextmanager
def startup_lock(home):
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (home / "startup.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            if lock.tell() == 0:
                lock.write(b"0")
                lock.flush()
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if os.name == "nt":
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(lock, fcntl.LOCK_UN)


def ensure_node(home):
    with startup_lock(home):
        try:
            return status(home)
        except urllib.error.URLError:
            pass
        with (home / "node.log").open("ab") as log:
            options = {"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
            proc = subprocess.Popen([str(node_binary()), "serve", str(home)], stdin=subprocess.DEVNULL,
                                    stdout=log, stderr=log, **options)
        (home / "node.pid").write_text(str(proc.pid) + "\n")
        for _ in range(150):
            if proc.poll() is not None:
                raise RuntimeError(f"Node exited with {proc.returncode}. Inspect {home / 'node.log'}")
            try:
                return status(home)
            except urllib.error.URLError:
                time.sleep(0.1)
        raise RuntimeError(f"Node startup timed out. Inspect {home / 'node.log'}")


def verify(home, digest):
    checked = subprocess.run([str(node_binary()), "proof", str(home), digest],
                             capture_output=True, text=True, timeout=12)
    if checked.returncode:
        raise RuntimeError(checked.stderr.strip())
    receipt = json.loads(checked.stdout)
    # A nested write + rename makes a crash incapable of truncating a prior receipt.
    folder = home / "receipts"
    folder.mkdir(mode=0o700, exist_ok=True)
    target = folder / (digest + ".json")
    if target.exists():
        if json.loads(target.read_text()) != receipt:
            raise RuntimeError("Previously recorded receipt differs from the verified chain.")
        return receipt
    fd, name = tempfile.mkstemp(dir=folder)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(receipt, f, indent=2, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, target)
    finally:
        if os.path.exists(name):
            os.unlink(name)
    return receipt


def submit(home, digest):
    tx = digest.encode("ascii")
    tx_hash = hashlib.sha256(tx).digest()
    def indexed():
        try:
            rpc("tx", hash=base64.b64encode(tx_hash).decode(), prove=False)
            return True
        except RuntimeError as err:
            if "not found" in str(err).lower():
                return False
            raise
    if not indexed():
        try:
            result = rpc("broadcast_tx_sync", tx=base64.b64encode(tx).decode())
            if result["code"] not in (0, 2):
                raise RuntimeError("Consensus rejected the digest: " + result.get("log", ""))
        except RuntimeError as err:
            if "cache" not in str(err).lower():
                raise
    for _ in range(100):
        if indexed():
            return verify(home, digest)
        time.sleep(0.15)
    raise RuntimeError("Timed out awaiting indexed commitment; retry the same digest.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("start", "status", "submit", "verify"))
    parser.add_argument("digest", nargs="?")
    args = parser.parse_args()
    if args.command in ("submit", "verify") and not re.fullmatch("[0-9a-f]{64}", args.digest or ""):
        parser.error("requires one lowercase 64-character SHA-256 hex digest")
    home = state_dir()
    result = status(home) if args.command == "status" else ensure_node(home)
    if args.command == "submit":
        result = submit(home, args.digest)
    elif args.command == "verify":
        result = verify(home, args.digest)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print("Ledger error: " + str(exc), file=sys.stderr)
        sys.exit(1)
