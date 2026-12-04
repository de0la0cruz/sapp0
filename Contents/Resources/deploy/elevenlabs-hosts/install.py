"""Apply a checksum-verified Sapp0 ElevenLabs host handoff to the current Mac."""
import argparse, datetime, getpass, hashlib, json, os, platform, shutil, socket, sys, tempfile
from pathlib import Path

sys.dont_write_bytecode = True

ROOT=Path(__file__).resolve().parent
HOME=Path.home()
SYSTEM=platform.system()
BASE=(HOME/'Library/Application Support/Sapp0/Narration Runtime' if SYSTEM=='Darwin'
      else Path(os.environ.get('XDG_DATA_HOME',HOME/'.local/share'))/'sapp0/narration')
CLOUD=HOME/'Library/Mobile Documents/com~apple~CloudDocs/AGNG2'
def dig(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def run(package,expected,apply=False):
    package=Path(package).resolve()
    manifest=package/'MANIFEST.json'
    if dig(manifest)!=expected:raise ValueError('Installer manifest digest mismatch')
    release=json.loads(manifest.read_text())
    if release.get('platform') != SYSTEM or SYSTEM not in {'Darwin','Linux'}:
        raise ValueError('This package is for '+str(release.get('platform'))+'; current host is '+SYSTEM)
    if release.get('schema') != 'sapp0-elevenlabs-fleet-v2':
        raise ValueError('Unsupported release manifest')
    executables = set(release['executables'])
    allowed_executables = {'runtime/bin/agng-narration'}
    if SYSTEM == 'Darwin':
        allowed_executables.add('runtime/narration/render_overlay')
    if executables != allowed_executables or not executables <= release['files'].keys():
        raise ValueError('Unexpected executable file declarations')
    for rel,sha in release['files'].items():
        member = Path(rel)
        if member.is_absolute() or '..' in member.parts:
            raise ValueError('Invalid package path: '+rel)
        f = package/member
        if any((package/sub).is_symlink() for sub in (member,*member.parents)):
            raise ValueError('Symlink in package: '+rel)
        if not f.is_file() or dig(f)!=sha:
            raise ValueError('Package file verification failed: '+rel)
    base=BASE/'releases'/expected
    if apply:
        if shutil.disk_usage(HOME).free<5*1024**3:raise ValueError('Five GiB of free space required')
        for rel,digest in release['files'].items():
            if not rel.startswith('runtime/'):continue
            target=base/rel[len('runtime/'):]
            target.parent.mkdir(parents=True,exist_ok=True)
            src=package/rel
            mode = 0o700 if rel in executables else 0o600
            if target.exists():
                if target.is_symlink() or dig(target)!=digest or target.stat().st_mode & 0o777 != mode:
                    raise ValueError('Installed release differs: '+rel)
                continue
            with tempfile.NamedTemporaryFile(dir=target.parent,delete=False)as f:tmp=Path(f.name);f.write(src.read_bytes());f.flush();os.fsync(f.fileno())
            try:
                os.chmod(tmp, mode)
                try:os.link(tmp,target)
                except FileExistsError:
                    if dig(target)!=digest:raise
            finally:tmp.unlink(missing_ok=True)
        active=BASE/'current'
        if active.exists() and not active.is_symlink():raise ValueError('Preserved unrelated current directory')
        tmp=BASE/('.current-'+str(os.getpid()));tmp.symlink_to(base);os.replace(tmp,active)
    hooks=package/'runtime/deploy/elevenlabs-hosts'
    sys.path.insert(0,str(hooks))
    from patch_apps import patch_one
    known=json.loads((hooks/'callers.json').read_text())
    work=HOME/'Documents/Codex/2026-10-29/dow/work'
    targets=[]
    if SYSTEM == 'Darwin':
        for parent in [HOME/'Desktop/agng2/apps/AGNG_Play_Catch_the_Sky',CLOUD/'apps/AGNG_Play_Catch_the_Sky']:
            for kind,file in [('catch','pipeline.py'),('catch-server','server.py'),('catch-launch','Play Catch the Sky.command')]:
                targets.append((kind,parent/file))
        for kind,rel in [('narrated-art','narrated-art-20261111/render_apothegm.py'),
                         ('spark-attic','spark-attic-shakespeare-11241-11250/render_attic_shakespearean.py'),
                         ('spark-attic','spark-attic-shakespeare-11251-11253/renderer_core.py'),
                         ('spark-greek','spark-bilingual-11241-11250/render_bilingual.py'),
                         ('spark-build-attic','spark-attic-shakespeare-11251-11253/build.py'),
                         ('spark-build-spanish','spark-es-en-11254-11273/build.py'),
                         ('spark-spanish','spark-es-en-11254-11273/renderer.py')]:
            targets.append((kind,work/rel))
    weekly_roots = [HOME/'workspace/russian-ai-updates-ep1-tts/script']
    if SYSTEM == 'Linux':
        weekly_roots.append(Path('/workspace/russian-ai-updates-ep1-tts/script'))
    for weekly in weekly_roots:
        for mode in ['chunks','slow','par']:
            targets.append(('weekly-'+mode,weekly/('tts_'+mode+'.py')))
    results=[]
    for kind,path in targets:
        if not path.exists():
            results.append({'path':str(path),'status':'app_absent'});continue
        try:result=patch_one(path,kind,known[kind]['original_sha256'],hooks/'callers',BASE/'originals',apply)
        except ValueError as e:result={'path':str(path),'status':'different_revision_preserved','reason':str(e)}
        results.append(result)
    receipt=dict(schema='sapp0-elevenlabs-host-install-v1',host=socket.gethostname(),user=getpass.getuser(),
        time=datetime.datetime.now(datetime.timezone.utc).isoformat(),mode='installed' if apply else 'inspect',
        release=expected,runtime=str(base),platform=SYSTEM,app_actions=results,chrome_started=False,provider_requests=0,
        social_publishing=False,legacy_media_modified=False)
    if apply:
        folder=BASE/'receipts';folder.mkdir(exist_ok=True)
        path=folder/(datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
        with path.open('x')as f:json.dump(receipt,f,indent=2);f.write('\n')
        receipt['receipt_path']=str(path)
    return receipt

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--package',type=Path,required=True)
    parser.add_argument('--sha256',required=True);parser.add_argument('--apply',action='store_true');a=parser.parse_args()
    print(json.dumps(run(a.package,a.sha256,a.apply),indent=2))
