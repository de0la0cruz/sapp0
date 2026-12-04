"""Run the Weekly AI Updates podcast's established entry points through approved audio."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
from host_voice import enqueue, approved_audio, immutable, reference, encoded, NarrationPending

RATE = 44100


def write_mp3(path, pcm):
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder)/'edition.mp3'
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-f', 's16le', '-ar', str(RATE),
                        '-ac', '1', '-i', 'pipe:0', '-map_metadata', '-1', '-c:a', 'libmp3lame',
                        '-b:a', '128k', str(target)], input=pcm, check=True)
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-i', str(target),
                        '-map', '0:a:0', '-f', 'null', '-'], check=True)
        immutable(path, target.read_bytes())


def run(mode, scriptdir):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--language', choices=['en', 'fr'])
    cli.add_argument('--french-script', type=Path, help='Reviewed French reading with one line per original row')
    cli.add_argument('--edition', help='An independent label, such as french-female or english-male')
    cli.add_argument('legacy_args', nargs='*')
    args = cli.parse_args()
    if args.language is None:
        cli.error('This source edition was originally Russian. Choose --language en for its existing English text, or --language fr --french-script FILE for a reviewed French reading.')
    args_out = args.legacy_args
    base = scriptdir.parent
    if mode == 'chunks':
        if len(args_out) != 1: cli.error('Supply the existing chunk output directory as the positional argument')
        output = Path(args_out[0])
    elif mode == 'par':
        if len(args_out) != 4: cli.error('Supply the earlier VOICE OUTDIR WORKERS SEED arguments. Actual voices come from the reviewed selection.')
        output = Path(args_out[1])
    else:
        if len(args_out) > 1: cli.error('At most one historical traversal argument is supported')
        output = base/'segs'
    source = scriptdir/'segments.tsv'
    rows = [line.split('\t') for line in source.read_text().splitlines() if line.strip()]
    if not rows or any(len(row) < 2 for row in rows):
        raise ValueError('The source requires its original and English columns')
    if args.language == 'fr':
        if not args.french_script: cli.error('French requires --french-script')
        phrases = args.french_script.read_text().splitlines()
        if len(phrases) != len(rows) or any(not row.strip() for row in phrases):
            raise ValueError('A French line is required for each source line')
    else:
        if args.french_script:cli.error('The French script option requires --language fr')
        phrases = [row[1] for row in rows]
    home = enqueue('weekly-ai-podcast', source, phrases, [args.language]*len(rows),
                   edition=args.edition or args.language, use='podcast')
    try:
        takes = approved_audio(home)
    except NarrationPending as error:
        print(json.dumps({'stage':'AWAITING_APPROVED_NARRATION','request':str(home/'REQUEST.json'),
                          'lines':len(rows),'language':args.language,'reason':str(error)}, ensure_ascii=False))
        return 3
    destination = output/'elevenlabs-editions'/home.name/mode
    size = (len(rows)+7)//8 if mode == 'chunks' else 1
    files = []
    for index, start in enumerate(range(0, len(rows), size)):
        pcm, events, offset, ids = [], [], 0, list(range(start, min(start+size,len(rows))))
        for i in ids:
            asset, _ = takes[i]
            data = subprocess.check_output(['ffmpeg','-nostdin','-v','error','-xerror','-i',str(asset),
                                           '-map','0:a:0','-ar',str(RATE),'-ac','1','-f','s16le','-'])
            if not data or len(data)%2:raise ValueError('Invalid approved audio decode')
            length = len(data)//2
            events.append({'o':round(offset*10_000_000/RATE),
                           'd':round((offset+length)*10_000_000/RATE)-round(offset*10_000_000/RATE),'t':phrases[i]})
            offset += length
            pcm.append(data)
        name = f'chunk_{index}' if mode == 'chunks' else f'raw_{start:03d}'
        target = destination/(name+'.mp3')
        write_mp3(target,b''.join(pcm))
        if mode == 'chunks':
            immutable(destination/(name+'.json'),encoded({'ids':ids,'ev':events}))
        files.append({'audio':reference(target),'source_rows':ids,'takes':[takes[i][1] for i in ids]})
    receipt = destination/'PUBLICATION_MANIFEST.json'
    immutable(receipt,encoded({'stage':'ASSEMBLED_FROM_REVIEWED_AUDIO','series':'weekly-ai-podcast',
             'route':'chrome_ui','provider':'elevenlabs','language':args.language,
             'request':reference(home/'REQUEST.json'),'files':files,'published':False}))
    print(json.dumps({'manifest':reference(receipt),'count':len(files)}))
    return 0
