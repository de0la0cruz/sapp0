#!/usr/bin/env python3
"""Private, incremental Sapp0 iCloud mirror. Copies files; never publishes them."""
import argparse
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile

APP = Path(__file__).resolve().parents[2]
HOME = Path.home()
DEFAULT_DEST = HOME / 'Library/Mobile Documents/com~apple~CloudDocs/AGNG2/Sapp0 Studio'
PRIVATE = HOME / 'Library/Application Support/Sapp0/private'
VOICE = HOME / 'Library/Application Support/Sapp0/podcast-runtime/upmc'
MODEL_STORE = HOME / 'Library/Application Support/agng2 Studio/ollama/models'
STATE = APP / 'Contents/Resources/var/icloud-mirror-receipt.json'
MODEL_NAMES = ('gemma4:12b', 'qwen3.5:latest', 'llama3.2:3b')
SECRET = re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----|\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{25,}|\bgh[pousr]_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{35,}')
TEXT_SUFFIXES = {'.json', '.jsonl', '.md', '.txt', '.log', '.py', '.js', '.ts', '.html', '.csv', '.tsv', '.toml', '.yaml', '.yml', '.sh', '.command', '.plist'}


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for b in iter(lambda: stream.read(4 * 1024 * 1024), b''):
            h.update(b)
    return h.hexdigest()


def stat_id(path):
    s = path.stat()
    return [s.st_size, s.st_mtime_ns]


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.saving-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(value, f, ensure_ascii=False, indent=2)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def excluded(relative):
    parts = relative.parts
    n = relative.name.lower()
    if any(p in {'.git', '__pycache__', '.pytest_cache', 'node_modules'} for p in parts):
        return 'repository metadata or rebuildable cache'
    if n.endswith(('.log', '.lock', '.pid', '-wal', '-shm', '.tmp', '.part')) or n.startswith(('.saving-', '.download-', '.worker', '.supervisor', '.icloud-')):
        return 'active or temporary process state'
    if n in {'icloud-mirror-receipt.json', '.ds_store'}:
        return 'mirror bookkeeping or Finder cache'
    if n.startswith('.env') or n in {'node_key.json', 'priv_validator_key.json', 'id_rsa', 'id_ed25519', 'credentials.json', 'token.json'} or n.endswith(('.pem', '.p12', '.pfx', '.key')):
        return 'credentials or signing key filename'
    return None


def has_secret(path):
    # Only high-confidence literal key patterns; never emit matching contents.
    if path.suffix.lower() not in TEXT_SUFFIXES and path.name not in {'MODEL_CARD'}:
        return False
    with path.open('rb') as f:
        tail = b''
        for block in iter(lambda: f.read(1024 * 1024), b''):
            if SECRET.search(tail + block):
                return True
            tail = block[-256:]
    return False


def walk_files(source, prefix):
    for folder, dirs, files in os.walk(source, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not excluded((Path(folder)/d).relative_to(source)))
        for name in sorted(files):
            p = Path(folder) / name
            rel = p.relative_to(source)
            reason = excluded(rel)
            if prefix == Path('Sapp0.app') and rel.parts[:3] == ('Contents', 'Resources', 'library') and rel.suffix == '.log':
                reason = None  # Library logs are preserved original archive artifacts.
            yield p, prefix / rel, reason, None


def inventory():
    yield from walk_files(APP, Path('Sapp0.app'))
    for area in ('history', 'governance'):
        if not (PRIVATE / area).is_dir():
            raise FileNotFoundError('Required private archive absent: ' + str(PRIVATE / area))
        yield from walk_files(PRIVATE / area, Path('Private') / area)
    yield from walk_files(VOICE, Path('Runtime/podcast-runtime/upmc'))
    seen_blobs = set()
    for model in MODEL_NAMES:
        name, tag = model.split(':', 1)
        relative = Path('manifests/registry.ollama.ai/library') / name / tag
        manifest = MODEL_STORE / relative
        data = json.loads(manifest.read_text())
        yield manifest, Path('Runtime/ollama/models') / relative, None, None
        for layer in [data['config']] + data['layers']:
            digest = layer['digest']
            if not re.fullmatch(r'sha256:[a-f0-9]{64}', digest):
                raise ValueError('Invalid model digest')
            if digest in seen_blobs:
                continue
            seen_blobs.add(digest)
            relative = Path('blobs') / digest.replace(':', '-')
            yield MODEL_STORE / relative, Path('Runtime/ollama/models') / relative, None, digest.split(':')[1]


def copy_verified(source, target, prior=None, incremental=False, expected=None):
    source = source.resolve(strict=True)
    before = stat_id(source)
    database = source.suffix in {'.sqlite', '.sqlite3', '.db'}
    if incremental and not database and prior and prior.get('source_stat') == before and target.is_file() and prior.get('destination_stat') == stat_id(target):
        return dict(prior, verification='CACHED_PREVIOUS_SHA256_CHECK'), False
    if has_secret(source):
        raise ValueError('High-confidence credential literal detected; file withheld')
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.icloud-', dir=target.parent)
    os.close(fd)
    os.unlink(temporary)
    temp = Path(temporary)
    method = 'APFS_CLONE'
    try:
        if database:
            with sqlite3.connect('file:' + str(source) + '?mode=ro', uri=True, timeout=20) as src:
                with sqlite3.connect(temp) as dst:
                    src.backup(dst)
                    if dst.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                        raise ValueError('SQLite backup integrity check failed')
            actual = sha(temp)
            method = 'SQLITE_ONLINE_BACKUP'
        else:
            cp = subprocess.run(['/bin/cp', '-c', '-p', str(source), str(temp)], capture_output=True)
            if cp.returncode:
                if temp.exists():
                    temp.unlink()
                shutil.copy2(source, temp)
                method = 'ATOMIC_FILE_COPY'
            actual = sha(temp)
            original = sha(source)
            if actual != original or stat_id(source) != before:
                raise RuntimeError('Source changed during snapshot or copy digest mismatch')
            if expected and actual != expected:
                raise ValueError('Pinned model blob hash differs from manifest')
        # Atomic replacement prevents consumers from seeing partial files.
        os.replace(temp, target)
        return {'sha256': actual, 'bytes': target.stat().st_size, 'source_stat': before,
                'destination_stat': stat_id(target), 'method': method,
                'verification': 'SHA256_VERIFIED' if method != 'SQLITE_ONLINE_BACKUP' else 'SQLITE_BACKUP_QUICK_CHECK_AND_SHA256'}, True
    finally:
        if temp.exists():
            temp.unlink()


def git_bundle(destination):
    head = subprocess.check_output(['git', '-C', str(APP), 'rev-parse', 'HEAD'], text=True).strip()
    bundle = destination / 'Sapp0.git.bundle'
    old = destination / 'GIT-BUNDLE-RECEIPT.json'
    if old.exists() and bundle.exists():
        info = json.loads(old.read_text())
        if info.get('head') == head and info.get('sha256') == sha(bundle):
            return info
    temp = destination / '.icloud-git.bundle'
    try:
        subprocess.run(['git', '-C', str(APP), 'bundle', 'create', str(temp), '--all'], capture_output=True, text=True, check=True)
        subprocess.run(['git', '-C', str(APP), 'bundle', 'verify', str(temp)], capture_output=True, text=True, check=True)
        info = {'head': head, 'sha256': sha(temp), 'bytes': temp.stat().st_size,
                'created_at': now(), 'history_modified': False}
        os.replace(temp, bundle)
        atomic_json(old, info)
        return info
    finally:
        if temp.exists():
            temp.unlink()


def cloud_status(destination, relatives):
    # Foundation reports the OS's upload state. Unknown is never treated as uploaded.
    code = '''import Foundation
let base = URL(fileURLWithPath: CommandLine.arguments[1])
let paths = try JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[2]))) as! [String]
var uploaded=0, pending=0, unknown=0, errors=0
var errorCounts: [String:Int] = [:]
var errorMessages: [String:String] = [:]
for path in paths {
 do {
  let values = try base.appendingPathComponent(path).resourceValues(forKeys: [.isUbiquitousItemKey, .ubiquitousItemIsUploadedKey, .ubiquitousItemIsUploadingKey, .ubiquitousItemUploadingErrorKey])
  if let error = values.ubiquitousItemUploadingError {
   errors += 1
   let key = error.domain + ":" + String(error.code)
   errorCounts[key, default:0] += 1
   errorMessages[key] = error.localizedDescription
  }
  if values.ubiquitousItemIsUploaded == true { uploaded += 1 }
  else if values.ubiquitousItemIsUploaded == false || values.ubiquitousItemIsUploading == true { pending += 1 }
  else { unknown += 1 }
 } catch { unknown += 1 }
}
let result: [String:Any] = ["checked_files":paths.count,"os_reported_uploaded":uploaded,"pending":pending,"unknown":unknown,"upload_errors":errors,"error_counts":errorCounts,"error_messages":errorMessages]
print(String(data:try JSONSerialization.data(withJSONObject:result,options:[.sortedKeys]),encoding:.utf8)!)
'''
    try:
        with tempfile.TemporaryDirectory(prefix='sapp0-icloud-status-') as directory:
            root = Path(directory)
            (root/'status.swift').write_text(code)
            (root/'paths.json').write_text(json.dumps(relatives))
            result = subprocess.run(['/usr/bin/swift', str(root/'status.swift'), str(destination), str(root/'paths.json')], capture_output=True, text=True, timeout=60)
            if result.returncode:
                return {'state': 'UNKNOWN', 'reason': 'Foundation upload metadata query unavailable', 'checked_files': 0}
            data = json.loads(result.stdout)
            data['checked_at'] = now()
            data['state'] = 'OS_REPORTS_PAYLOAD_UPLOADED' if data['os_reported_uploaded'] == len(relatives) and not data['upload_errors'] else 'UPLOAD_NOT_CONFIRMED'
            data['scope'] = 'Payload files only; generated mirror receipts may still be syncing. No independent remote download verification.'
            return data
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return {'state': 'UNKNOWN', 'reason': 'Cloud metadata unavailable within bounded check', 'checked_files': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--destination', type=Path, default=DEFAULT_DEST)
    parser.add_argument('--incremental', action='store_true', help='Reuse previous digest verification only when both file size/mtime fingerprints still match.')
    parser.add_argument('--git-bundle', action='store_true', help='Export existing committed refs without changing history.')
    parser.add_argument('--skip-cloud-status', action='store_true')
    args = parser.parse_args()
    destination = args.destination.expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (destination/'.mirror.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps({'state': 'BUSY', 'message': 'Another mirror holds the lock.'}))
            return
        manifest_path = destination/'MIRROR-MANIFEST.json'
        prior = json.loads(manifest_path.read_text()).get('files', {}) if manifest_path.exists() else {}
        first = not (destination/'Sapp0.app').exists()
        stage = destination/'.Sapp0.app.incomplete' if first else destination/'Sapp0.app'
        records, omitted, errors = {}, [], []
        copied = reused = 0
        started = now()
        for source, relative, reason, expected in inventory():
            key = relative.as_posix()
            if reason:
                omitted.append({'path': key, 'reason': reason})
                continue
            if source.is_symlink():
                allowed = APP/'Contents/Resources/podcasts/status.json'
                internal_governance = (source.parent == APP and source.resolve().parent == APP/'Contents/Resources/governance')
                if source != allowed and not internal_governance:
                    errors.append({'path': key, 'error': 'Unexpected symlink requires explicit portability review'})
                    continue
            target = stage.joinpath(*relative.parts[1:]) if relative.parts[0] == 'Sapp0.app' else destination/relative
            try:
                record, changed = copy_verified(source, target, prior.get(key), args.incremental, expected)
                records[key] = record
                copied += int(changed)
                reused += int(not changed)
            except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
                errors.append({'path': key, 'error': str(exc)})
            if len(records) % 250 == 0:
                print(json.dumps({'progress_files': len(records), 'verified_bytes': sum(r['bytes'] for r in records.values()), 'errors': len(errors)}), flush=True)
        if first and not errors:
            os.replace(stage, destination/'Sapp0.app')
        bundle = None
        if args.git_bundle:
            try:
                bundle = git_bundle(destination)
            except (OSError, subprocess.CalledProcessError) as exc:
                errors.append({'path': 'Sapp0.git.bundle', 'error': 'Git export/verification failed: ' + str(exc)})
        guide = destination/'RESTORE.md'
        guide.write_text('''# Private Sapp0 Studio archive

This folder is private. It contains the playable app, original video library, generated podcast editions, redacted operator history and governance, model assets, and a Git bundle of existing committed refs. It contains no Cosmos signing keys. Do not publish or share this folder as a public website.

Copy Sapp0.app out of iCloud before running production workers on a second host. On this Studio, open its macOS app launcher. The included Windows run.exe needs Python 3.9 or newer. Dashboard playback uses the bundled media. All future video and podcast narration requires ElevenLabs Creator through the owner-designated Chrome operator, with the assigned English/French language and female/male voice. The old local podcast generator and login supervisor are disabled; read Contents/Resources/runtime/NARRATION.md and the current policy before initiating new narration. The package is not a self-contained operating-system image.

Restore Runtime/podcast-runtime/upmc to ~/Library/Application Support/Sapp0/podcast-runtime/upmc. Restore Runtime/ollama/models to ~/Library/Application Support/agng2 Studio/ollama/models, preserving its manifests and blobs. The three included models are gemma4:12b, qwen3.5:latest and llama3.2:3b. These retained local models describe historical production and optional text analysis; they are not a fallback for future narration. Host-absolute Python virtual environments are deliberately not copied. The old podcasts/setup.py refuses new legacy setup under the current owner policy. Verify ElevenLabs account, Creator entitlement, selected voice and usage through Chrome; do not restore or store credentials in this archive and do not incur unapproved charges.

Private/history and Private/governance are snapshots of the selected redacted private directories. The governance database uses SQLite online backup. Restore these only to the owner's private Sapp0 application-support directory. A new machine creates a new Cosmos validator identity; the old signing key and full Cosmos state are intentionally absent.

To restore committed code history, use git clone Sapp0.git.bundle Sapp0-code. Generated media and private archives are kept beside the Git bundle rather than inserted into Git. GIT-BUNDLE-RECEIPT.json identifies the exact exported commit. Source history was not rewritten.

MIRROR-MANIFEST.json lists SHA-256 and byte counts for payload files. Initial/changed files are freshly checked against their source (SQLite snapshots instead receive a database integrity check). Incremental unchanged files reuse a prior verified hash only while both source and destination size/mtime match. Re-run icloud.py without --incremental for a fresh full digest comparison.

MIRROR-RECEIPT.json distinguishes local copying from iCloud upload. OS-reported uploaded metadata is not an independent remote download test. Pending or unknown means remote completion is not confirmed. Original files remain untouched. Active logs, locks, temporary files, .git internals, credentials and signing-key filenames are excluded. Other user files in this folder are not deleted by incremental mirroring.
''')
        records['RESTORE.md'] = {'sha256': sha(guide), 'bytes': guide.stat().st_size,
                                 'destination_stat': stat_id(guide), 'method': 'GENERATED_RESTORE_GUIDE',
                                 'verification': 'SHA256_RECORDED'}
        manifest = {'schema': 'sapp0-private-mirror-v1', 'started_at': started, 'completed_at': now(),
                    'source': str(APP), 'destination': str(destination), 'files': records,
                    'omitted': omitted, 'errors': errors, 'git_bundle': bundle}
        atomic_json(manifest_path, manifest)
        check_paths = list(records)
        if bundle:
            check_paths.append('Sapp0.git.bundle')
        cloud = {'state': 'NOT_CHECKED'} if args.skip_cloud_status or errors else cloud_status(destination, check_paths)
        receipt = {'schema': 'sapp0-private-mirror-receipt-v1', 'started_at': started, 'completed_at': now(),
                   'local_state': 'VERIFIED_LOCAL_MIRROR' if not errors else 'INCOMPLETE_REVIEW_ERRORS',
                   'destination': str(destination), 'files': len(records), 'bytes': sum(r['bytes'] for r in records.values()),
                   'fresh_verified_files': copied, 'unchanged_previously_verified_files': reused,
                   'manifest_sha256': sha(manifest_path), 'errors': errors, 'omitted_count': len(omitted),
                   'cloud': cloud, 'git_bundle': bundle, 'originals_modified': False,
                   'private_keys_copied': False, 'external_upload_api_called': False,
                   'runtime': {'bundled_ledger_binaries': True, 'voice_assets': True, 'ollama_models': list(MODEL_NAMES),
                               'host_prerequisites': ['Python 3.9+ for dashboard', 'ffmpeg/ffprobe for media review', 'Chrome with verified ElevenLabs Creator entitlement for future narration'],
                               'narration_policy': 'ElevenLabs Creator through Chrome only for future narration; historical media and models preserved.',
                               'python_virtual_environments': 'Host-absolute virtualenv links are not portable; legacy podcasts/setup.py is blocked by the owner provider policy.'}}
        atomic_json(destination/'MIRROR-RECEIPT.json', receipt)
        atomic_json(STATE, receipt)
        print(json.dumps(receipt), flush=True)
        if errors:
            sys.exit(1)


if __name__ == '__main__':
    main()
