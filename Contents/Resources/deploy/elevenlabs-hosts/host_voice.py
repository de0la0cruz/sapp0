"""File-based intake for independently runnable, non-series narrated videos.

No network or provider credentials are used here. The Studio Chrome operator
generates each approved recording through the canonical Sapp0 intake.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

RESOURCES = Path(os.environ.get('SAPP0_RESOURCES', Path(__file__).resolve().parents[2])).resolve()
INTAKE = RESOURCES/'narration/intake.py'
POLICY = RESOURCES/'governance/narration-policy.v1.json'
DIRECTORY = RESOURCES/'governance/narrators.v1.json'
STATE = (Path.home()/'Library/Application Support/Sapp0' if sys.platform == 'darwin'
         else Path(os.environ.get('XDG_STATE_HOME', Path.home()/'.local/state'))/'sapp0')
QUEUE = Path(os.environ.get('SAPP0_EXTERNAL_NARRATION', STATE/'External Narration'))
SLUG = re.compile(r'[a-z][a-z0-9-]{0,63}\Z')
LANGS = {'en','fr'}


class NarrationPending(RuntimeError):
    """The exact media or the owner's voice choice is still outstanding."""


def encoded(obj):
    return (json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True)+'\n').encode()


def checksum(data):
    return hashlib.sha256(data).hexdigest()


def reference(path):
    p=Path(path).resolve()
    return {'path':str(p),'sha256':checksum(p.read_bytes()),'bytes':p.stat().st_size}


def immutable(path,data):
    """Link a completed file into place, retaining prior content on reruns."""
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.partial-',delete=False) as fp:
        tmp=Path(fp.name)
        fp.write(data)
        fp.flush()
        os.fsync(fp.fileno())
    try:
        try: os.link(tmp,path)
        except FileExistsError:
            if path.read_bytes()!=data:
                raise ValueError(f'Existing file has different content: {path}')
    finally:
        tmp.unlink()


def load(path):
    return json.loads(Path(path).read_text())


def existing_policy():
    p=load(POLICY)
    if (p.get('provider'),p.get('route'),p.get('required_plan'),p.get('legacy_generation_allowed'))!=('elevenlabs','chrome_ui','Creator',False):
        raise ValueError(f'Unsupported narration policy at {POLICY}')
    return p


def catalog_voice(language, gender):
    directory = load(DIRECTORY)
    if directory.get('schema') != 'sapp0-elevenlabs-narrator-directory-v1' or directory.get('provider') != 'ElevenLabs':
        raise ValueError('Invalid narrator directory')
    rows = directory.get('voices', [])
    assignments = {(row['language'],row['gender']) for row in rows}
    if len(rows) != 4 or assignments != {(lang,sex) for lang in LANGS for sex in ('female','male')}:
        raise ValueError('The narrator directory must have exactly one entry per supported assignment')
    row = next((r for r in rows if (r['language'],r['gender']) == (language,gender)),None)
    if row is None or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',row['voice_id']) or not row['voice_name'].strip():
        raise ValueError('Unrecognized or incomplete narrator assignment')
    return dict(row, directory=reference(DIRECTORY), observed_on=directory['observed_on'])


def choose_voice(home, gender, supplied_id, supplied_name, use_catalog):
    if supplied_id is not None or supplied_name is not None:
        if not supplied_id or not supplied_name:
            raise ValueError('Supply both the assigned voice ID and the exact display name')
        return supplied_id, supplied_name
    if not use_catalog:
        raise ValueError('Supply the named assignment, or --catalog for the verified language/gender choice')
    existing = home/'SELECTION.json'
    if existing.is_file():
        selection = load(existing)
        if selection['gender'] != gender:
            raise ValueError('Existing edition has a different assigned gender')
        return selection['voice_id'], selection['voice_name']
    languages = {row['language'] for row in load(home/'REQUEST.json')['phrases']}
    if len(languages) != 1:
        raise ValueError('A catalog voice requires one assigned language in this edition')
    row = catalog_voice(languages.pop(), gender)
    return row['voice_id'], row['voice_name']


def enqueue(series,source,texts,languages,edition=None,use='original'):
    existing_policy()
    if not SLUG.fullmatch(series) or series=='gen333':
        raise ValueError('A separate application namespace is required')
    if not texts or len(languages)!=len(texts) or any(not isinstance(t,str) or not t.strip() for t in texts):
        raise ValueError('One nonempty reviewed phrase and one language per entry are required')
    original=Path(source).read_bytes()
    identity = [series, checksum(original), texts, languages]
    if edition is not None:
        if not SLUG.fullmatch(edition):
            raise ValueError('Use a lowercase edition name such as french-female')
        identity.append(edition)
    if use not in {'original', 'podcast'}:
        raise ValueError('Unknown narration use')
    if use != 'original':
        identity.append({'use':use})
    key = checksum(encoded(identity))
    home=(QUEUE/series/key).resolve()
    immutable(home/'source.txt',original)
    rows=[]
    for i,(text,lang) in enumerate(zip(texts,languages)):
        script=home/f'{i+1:03d}.txt'
        immutable(script,text.encode())
        rows.append({'work_id':f'{key[:22]}-{i+1:03d}','script':script.name,
                     'script_sha256':checksum(text.encode()),'language':lang})
    brief={'schema':'sapp0-external-narration-v1','series':series,'work_key':key,
           'source_sha256':checksum(original),'phrases':rows,'required_languages':sorted(LANGS),
           'required_route':'elevenlabs-creator-chrome'}
    if use != 'original':
        brief['use'] = use
    if edition is not None:
        brief['edition'] = edition
    immutable(home/'REQUEST.json',encoded(brief))
    unsupported=set(languages)-LANGS
    if unsupported:
        raise NarrationPending(f'The approved languages are French and English. Source languages {", ".join(sorted(unsupported))} require a separately approved FR/EN edition. Preserved request: {home/"REQUEST.json"}')
    return home


def intake_python():
    if sys.version_info >= (3, 10):
        return sys.executable
    options = [os.environ.get('SAPP0_INTAKE_PYTHON')]
    options.extend(shutil.which('python3.'+str(minor)) for minor in (11, 12, 13, 14, 10))
    options.extend(sorted((Path.home()/'.local/share/uv/python').glob('cpython-3.1*-*/bin/python3')))
    for path in options:
        if path and Path(path).is_file():
            check = subprocess.run([str(path), '-I', '-c', 'import sys;sys.exit(sys.version_info < (3,10))'],
                                   capture_output=True)
            if check.returncode == 0:
                return str(Path(path).resolve())
    raise RuntimeError('The narration intake requires Python 3.10 or later. Set SAPP0_INTAKE_PYTHON to its absolute path.')


def command(*args):
    result=subprocess.run([intake_python(),'-B',str(INTAKE),*(str(a) for a in args)],capture_output=True,text=True)
    if result.returncode:
        raise ValueError('Sapp0 intake: '+(result.stderr or result.stdout).strip()[-600:])
    return json.loads(result.stdout)


def prepare(home,gender,voice_id,voice_name,approval):
    brief=load(home/'REQUEST.json')
    if gender not in {'female','male'} or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',voice_id) or not voice_name.strip():
        raise ValueError('Use the exact voice ID, name and gender observed in ElevenLabs')
    approval=Path(approval).resolve()
    if not approval.is_file(): raise ValueError('Supply the actual source-approval record')
    if any(row['language'] not in LANGS for row in brief['phrases']):
        raise NarrationPending('Edition still uses an unapproved language')
    if checksum((home/'source.txt').read_bytes())!=brief['source_sha256']:
        raise ValueError('Stored source has changed')
    current=home/'SELECTION.json'
    if current.exists():
        previous=load(current)
        if (previous['gender'],previous['voice_id'],previous['voice_name'])!=(gender,voice_id,voice_name):
            raise ValueError('Existing voice selection differs; preserve the existing edition')
        for row,item in zip(brief['phrases'],previous['attempts']):
            plan=load(home/item['attempt']/'PLAN.json')
            if plan['script_approval_ref']['sha256']!=reference(approval)['sha256']:
                raise ValueError('Existing script approval differs')
    records=[]
    for row in brief['phrases']:
        script=reference(home/row['script'])
        if script['sha256']!=row['script_sha256']:raise ValueError('Script changed')
        request={'schema':'sapp0-narration-request-v1','series':brief['series'],'work_id':row['work_id'],
                 'use':brief.get('use','original'),'language':row['language'],'gender':gender,'voice_id':voice_id,
                 'voice_name':voice_name,'script_ref':script,'source_ref':reference(home/'source.txt'),
                 'script_approval_ref':reference(approval)}
        rq=home/(row['work_id']+'-'+checksum(encoded(request))[:16]+'.request.json')
        immutable(rq,encoded(request))
        at=home/'attempts'/(row['work_id']+'-'+checksum(encoded(request))[:16])
        at.parent.mkdir(exist_ok=True)
        command('prepare','--request',rq,'--out',at)
        records.append({'work_id':row['work_id'],'attempt':str(at.relative_to(home)),'request_sha256':reference(rq)['sha256']})
    immutable(home/'SELECTION.json',encoded({'gender':gender,'voice_id':voice_id,'voice_name':voice_name,'attempts':records}))
    return records


def approved_audio(home):
    home=Path(home); brief=load(home/'REQUEST.json')
    if not (home/'SELECTION.json').exists():
        raise NarrationPending(f'Select an approved ElevenLabs voice and prepare these exact scripts: {home/"REQUEST.json"}')
    choice=load(home/'SELECTION.json')
    if len(choice['attempts'])!=len(brief['phrases']):raise ValueError('Attempt count mismatch')
    out=[]
    for row,item in zip(brief['phrases'],choice['attempts']):
        at=(home/item['attempt']).resolve()
        if at.parent!=(home/'attempts').resolve() or item['work_id']!=row['work_id']:raise ValueError('Attempt binding mismatch')
        status=command('verify','--attempt',at)
        if (status.get('stage') not in {'ACCEPTED_AUDIO', 'READY_FOR_RENDER'} or
                status.get('content_approved') is not True or status.get('playback_observed') is not True or
                not status.get('acceptance_ref') or not status.get('content_review_ref')):
            raise NarrationPending(f'{row["work_id"]} is awaiting verified ElevenLabs audio or source review: {at}')
        for k,v in [('series',brief['series']),('use',brief.get('use','original')),('work_id',row['work_id']),('language',row['language']),
                    ('gender',choice['gender']),('voice_id',choice['voice_id']),('voice_name',choice['voice_name']),
                    ('provider','elevenlabs'),('route','chrome_ui')]:
            if status.get(k)!=v:raise ValueError(f'{k} changed in approved attempt')
        plan=load(at/'PLAN.json')
        if plan['request_sha256']!=item['request_sha256'] or plan['script_ref']['sha256']!=row['script_sha256'] or plan['source_ref']['sha256']!=brief['source_sha256']:
            raise ValueError('Approved media does not belong to this phrase and source')
        asset=status['audio_ref'];path=(at/asset['path']).resolve()
        if path.parent!=at or reference(path)['sha256']!=asset['sha256']:
            raise ValueError('Approved audio checksum mismatch')
        if status.get('provenance_kind') == 'DERIVED_EXACT_PCM':
            if not status.get('parent_downloads') or status.get('original_web_download_claimed') is not False:
                raise ValueError('Incomplete source recording provenance')
            origin = {'kind':'DERIVED_EXACT_PCM','parent_downloads':status['parent_downloads'],
                      'composition_ref':status['derived_provenance_ref'],'original_web_download_claimed':False}
        else:
            origin = {'kind':'ORIGINAL_WEB_DOWNLOAD','download_ref':status['original_download_ref'],
                      'web_observation_ref':status['web_observation_ref']}
        out.append((path,{'provider':'elevenlabs','route':'chrome_ui','language':row['language'],'origin':origin,
            'gender':choice['gender'],'voice_id':choice['voice_id'],'voice_name':choice['voice_name'],
            'work_id':row['work_id'],'attempt':str(at),'script_sha256':row['script_sha256'],'audio_sha256':asset['sha256'],
            'acceptance_ref':status['acceptance_ref'],'content_review_ref':status['content_review_ref'],
            'playback_observation_ref':status['playback_observation_ref'],'qualifications':status['qualifications']}))
    return out


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest='command', required=True)
    stage = commands.add_parser('stage', help='Preserve one exact UTF-8 narration script and its original source')
    stage.add_argument('--use', choices=['original','podcast'],default='original')
    stage.add_argument('--source', type=Path, required=True)
    stage.add_argument('--script', type=Path, required=True)
    stage.add_argument('--series', default='spark-editions')
    stage.add_argument('--edition', help='Independent named edition, for example french-female or french-male')
    stage.add_argument('--language', choices=sorted(LANGS), required=True)
    v = commands.add_parser('voice', help='Show the observed catalog entry for an assignment')
    v.add_argument('--language',choices=sorted(LANGS),required=True)
    v.add_argument('--gender',choices=['female','male'],required=True)
    p = commands.add_parser('prepare')
    p.add_argument('--catalog', action='store_true', help='Resolve the verified catalog choice unless an explicit assignment exists')
    p.add_argument('--voice-id')
    p.add_argument('--voice-name')
    for arg in ['request', 'gender', 'approval']:
        p.add_argument('--' + arg, required=True)
    v = commands.add_parser('verify')
    v.add_argument('--request', required=True)
    args = cli.parse_args()
    if args.command == 'voice':
        result = catalog_voice(args.language,args.gender)
    elif args.command == 'stage':
        # Decode bytes without universal newline translation. The exact staged script
        # remains reusable across the canonical import and later source review.
        text = args.script.read_bytes().decode('utf-8')
        home = enqueue(args.series, args.source, [text], [args.language], args.edition,args.use)
        result = {'request': reference(home / 'REQUEST.json'), 'script': reference(home / '001.txt')}
    else:
        request = Path(args.request).resolve()
        if request.name != 'REQUEST.json' or not request.is_file():
            cli.error('Supply the staged REQUEST.json')
        if args.command == 'prepare':
            voice_id, voice_name = choose_voice(request.parent,args.gender,args.voice_id,args.voice_name,args.catalog)
            result = prepare(request.parent,args.gender,voice_id,voice_name,args.approval)
        else:
            result = [record for _, record in approved_audio(request.parent)]
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
