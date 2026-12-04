"""Build an immutable, portable handoff containing only reviewed distributable files."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

HERE = Path(__file__).resolve().parent
RESOURCES = HERE.parents[1]
EXTERNAL_CALLERS = (
    'catch.py', 'catch-server.py', 'catch-launch.command', 'spark-attic.py',
    'spark-spanish.py', 'spark-greek.py', 'spark-gaelic.py', 'narrated-art.py',
    'weekly-chunks.py','weekly-slow.py','weekly-par.py','spark-build-attic.py','spark-build-spanish.py',
)
RESOURCE_FILES = (
    'governance/narration-policy.v1.json', 'governance/narrators.v1.json', 'narration_policy.py', 'narration/intake.py',
    'narration/review.py', 'narration/compose.py', 'narration/render.py', 'narration/render_overlay.swift',
    'narration/render_overlay',
)
EXECUTABLES = ['runtime/bin/agng-narration','runtime/narration/render_overlay']
STUDIO_CLI_SHA = 'f4268318a015334f8d9cc995ae155354660796c3c03da28c90119cc74f88e36d'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def package(destination,platform='Darwin'):
    inputs = {f'runtime/deploy/elevenlabs-hosts/{name}': HERE / name for name in
              ('host_voice.py', 'catch_speech.py', 'weekly_voice.py', 'patch_apps.py', 'callers.json')}
    if platform not in {'Darwin','Linux'}:
        raise ValueError('Unsupported package platform')
    callers = EXTERNAL_CALLERS if platform == 'Darwin' else tuple(n for n in EXTERNAL_CALLERS if n.startswith('weekly-'))
    resource_files = RESOURCE_FILES if platform == 'Darwin' else tuple(n for n in RESOURCE_FILES if not n.startswith('narration/render'))
    executables = EXECUTABLES if platform == 'Darwin' else ['runtime/bin/agng-narration']
    studio_cli = HERE/'studio-agng-narration'
    if digest(studio_cli) != STUDIO_CLI_SHA:
        raise ValueError('Shared Studio CLI differs from its approved upstream commit')
    inputs['runtime/bin/agng-narration'] = studio_cli
    manifest = json.loads((HERE/'callers.json').read_text())
    for name in callers:
        if digest(HERE/'callers'/name) != manifest[Path(name).stem]['hook_sha256']:
            raise ValueError('Caller does not match its recorded digest: '+name)
    inputs.update({f'runtime/deploy/elevenlabs-hosts/callers/{name}': HERE / 'callers' / name
                   for name in callers})
    inputs.update({f'runtime/{name}': RESOURCES / name for name in resource_files})
    if platform == 'Darwin':
        inputs['runtime/deploy/elevenlabs-hosts/spark_sources.py'] = HERE/'spark_sources.py'
        for name in ('observe_output.swift','compare_output.py','register_asr.py','README.md'):
            inputs['runtime/playback/'+name] = RESOURCES/'playback'/name
        inputs['runtime/playback/QUICKSTART.md'] = HERE/'darwin-playback.md'
    for name in ('README.md', 'install.py'):
        inputs[name] = HERE / name
    for name in ('README.md', 'examples/request.json', 'examples/web-observation.json',
                 'examples/playback-observation.json'):
        inputs['runtime/narration/'+name] = RESOURCES/'narration'/name
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination) as staging:
        stage = Path(staging) / 'stage'
        stage.mkdir()
        for name, source in inputs.items():
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            target.chmod(0o755 if name in executables else 0o644)
        hashes = {name: digest(stage / name) for name in sorted(inputs)}
        manifest = stage / 'MANIFEST.json'
        manifest.write_text(json.dumps({
            'schema': 'sapp0-elevenlabs-fleet-v2', 'route': 'chrome_ui', 'files': hashes,
            'executables': executables, 'platform': platform,
        }, sort_keys=True, indent=2) + '\n')
        checksum = digest(manifest)
        release = destination / ('ElevenLabs Narration - ' + platform + ' - ' + checksum[:16])
        launcher = stage / ('Install narration.command' if platform == 'Darwin' else 'install-linux.sh')
        sha_tool = 'shasum -a 256' if platform == 'Darwin' else 'sha256sum'
        python = '/usr/bin/python3' if platform == 'Darwin' else 'python3'
        launcher.write_text('#!/bin/bash\nset -e\ncd "$(dirname "$0")"\n' +
            f'[[ "$({sha_tool} install.py | cut -d\' \' -f1)" == "{hashes["install.py"]}" ]]\n' +
            f'exec {python} -B install.py --package "$PWD" --sha256 {checksum} --apply\n')
        launcher.chmod(0o755)
        if not release.exists():
            os.rename(stage, release)
        else:
            if digest(release / 'MANIFEST.json') != checksum:
                raise ValueError('Existing release manifest differs')
            if (release / launcher.name).read_bytes() != launcher.read_bytes():
                raise ValueError('Existing launcher differs')
            if any(digest(release / key) != value for key, value in hashes.items()):
                raise ValueError('An existing release file differs')
        return release, checksum


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('destination', type=Path)
    cli.add_argument('--platform',choices=['Darwin','Linux'],default='Darwin')
    args = cli.parse_args()
    root, sha = package(args.destination,args.platform)
    print(json.dumps({'path': str(root), 'manifest_sha256': sha}))
