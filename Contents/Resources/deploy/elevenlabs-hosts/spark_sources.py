"""Locate the same captured SPARK source after iCloud library reorganization."""
from pathlib import Path
import hashlib

CLOUD = Path.home()/'Library/Mobile Documents/com~apple~CloudDocs'


def locate(old, expected):
    old = Path(old)
    relative = old.relative_to(CLOUD)
    options = [old, CLOUD/'11 Practice/AGNG Writing'/relative]
    for option in options:
        if option.is_file():
            if hashlib.sha256(option.read_bytes()).hexdigest() != expected:
                raise ValueError('Source checksum differs: '+str(option))
            return option
    raise FileNotFoundError('Original source is unavailable at '+', '.join(str(p) for p in options))


def archived_entry(stage):
    """Serve an existing immutable package or route a new edition to the current intake."""
    import json
    import sys
    if sys.argv[1:2] == ['--new-edition']:
        import host_voice
        sys.argv[1:2] = ['stage']
        host_voice.main()
        raise SystemExit(0)
    manifest = stage/'package-manifest.json'
    if manifest.is_file():
        print(json.dumps({'stage':'ARCHIVED_RELEASE','manifest':str(manifest),
                          'manifest_sha256':hashlib.sha256(manifest.read_bytes()).hexdigest(),
                          'new_edition_command':'--new-edition --language en|fr --source ORIGINAL --script REVIEWED_SCRIPT --edition NAME'}))
        raise SystemExit(0)
