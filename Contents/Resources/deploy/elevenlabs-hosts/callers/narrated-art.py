"""Render the doorway edition of A0001 from the verified queue and the prior AGNG art folder."""
from pathlib import Path
import hashlib
import importlib.util
import json
import math
import os
import shutil
import subprocess
import tempfile
from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parents[2]
QUEUE = ROOT / 'outputs/AGNG-Generations-Social-2026-11-10/queue.json'
STUDIO = Path.home() / 'Desktop/agng2'
PREVIOUS = STUDIO / 'aphorism_videos/20261109_133401_a-door-then-welcome-to-t'
LOCAL = ROOT / 'outputs/AGNG-Generations-Art-Videos/A0001'
ICLOUD = Path.home() / 'Library/Mobile Documents/com~apple~CloudDocs/AGNG2/Future Posting/AGNG-Generations-Art-Videos/A0001'
WIDTH, HEIGHT, FPS = 1080, 1920, 30
spec = importlib.util.spec_from_file_location('studio_pipeline', STUDIO/'apps/AGNG_Play_Catch_the_Sky/pipeline.py')
pipeline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pipeline)
# sapp0-elevenlabs-host-hook-v1
# The imported current Catch the Sky pipeline owns approved ElevenLabs narration.

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def run(args):
    subprocess.run([str(arg) for arg in args], check=True)

def copy_checked(source, dest):
    if dest.exists():
        if digest(dest) != digest(source):
            raise RuntimeError(f'Already staged with a different fingerprint: {dest}')
        return
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as tmp:
        with source.open('rb') as f:
            shutil.copyfileobj(f, tmp)
        tmp.flush()
        os.fsync(tmp.fileno())
    tmp = Path(tmp.name)
    try:
        if digest(tmp) != digest(source):
            raise IOError('Copy verification failed')
        os.link(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)

def subtitle_time(t):
    msec = round(t * 1000)
    return f'{msec//3600000:02}:{msec//60000%60:02}:{msec//1000%60:02},{msec%1000:03}'

def make_art(art, target):
    """Keep the person, table and arched doorway visible, with darkened lower text area."""
    image = ImageOps.fit(ImageOps.grayscale(Image.open(art)),(WIDTH,HEIGHT),centering=(0.52,0.52))
    image = ImageOps.autocontrast(image, cutoff=(0.5,0.4))
    image = ImageOps.colorize(image, (8,23,24), (237,223,199), mid=(122,124,109), midpoint=146)
    mask = Image.new('L',(1,HEIGHT))
    mask.putdata([round(194*max(0,min(1,(y/HEIGHT - .53)/.34))**0.9) for y in range(HEIGHT)])
    return Image.composite(Image.new('RGB',image.size,(7,23,25)),image,mask.resize(image.size)).save(target,quality=98)

def make_label(path):
    overlay = Image.new('RGBA',(WIDTH,HEIGHT))
    d = ImageDraw.Draw(overlay)
    f = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',25)
    d.text((82,124), 'AG:NG  /  APOTHEGM A0001', font=f, stroke_width=1, stroke_fill=(17,26,24,205), fill=(246,239,222,255))
    d.line((84,168,254,168),fill=(218,182,115,255),width=3)
    overlay.save(path)

def main():
    item = next(p for p in json.loads(QUEUE.read_text())['posts'] if p['source_id']=='A0001')
    lines = ['Difference becomes hospitable','when neither guest must surrender','a name at the door.']
    assert ' '.join(lines) == item['text']
    credits = json.loads((PREVIOUS/'art_credits.json').read_text())
    artworks = next(v for v in credits.values() if isinstance(v,list))
    credit = next(c for c in artworks if c['local']=='art3.jpg')
    art = PREVIOUS/'art'/credit['local']
    assert credit['license']=='Public domain' and digest(art)==credit['sha256']
    with tempfile.TemporaryDirectory(prefix='agng-a0001-') as tempdir:
        work=Path(tempdir)
        final=work/'package'
        final.mkdir()
        (work/'source.txt').write_bytes(item['text'].encode('utf-8'))
        (work/'formatted.txt').write_text('\n'.join(lines)+'\n')
        pipeline.step_tts(pipeline.Run(work))
        timing=json.loads((work/'timings.json').read_text())
        dur=timing['duration']
        image=work/'doorway.jpg'
        make_art(art,image)
        label=work/'label.png'
        make_label(label)
        n=math.ceil(dur*FPS)
        inputs=['-i',image,'-i',work/'speech.wav','-i',label]
        graph=[f"[0:v]scale=2160:-1,zoompan=z='1+0.045*on/{n}':x='(iw-iw/zoom)*0.6':y='(ih-ih/zoom)*0.43':d={n}:s={WIDTH}x{HEIGHT}:fps={FPS},setsar=1[base]",'[base][2:v]overlay=0:0[labeled]']
        active='labeled'
        srt=[]
        for idx, cue in enumerate(timing['lines']):
            overlay=work/f'cue{idx}.png'
            pipeline.caption_png(cue['text'], WIDTH,HEIGHT, 68, int(HEIGHT*.73), overlay)
            inputs+=['-i',overlay]
            start=max(0,cue['start']-.10)
            end=(timing['lines'][idx+1]['start']-.11 if idx+1<len(lines) else dur-.14)
            graph.append(f"[{active}][{idx+3}:v]overlay=0:0:enable='between(t,{start:.3f},{end:.3f})'[cue{idx}]")
            srt.append(f"{idx+1}\n{subtitle_time(start)} --> {subtitle_time(end)}\n{cue['text']}\n")
            active=f'cue{idx}'
        graph.append(f"[{active}]format=yuv420p[out]")
        out=final/'A0001.mp4'
        run(['ffmpeg','-nostdin','-loglevel','error',*inputs,'-filter_complex',';'.join(graph),'-map','[out]','-map','1:a:0','-c:v','libx264','-profile:v','high','-level','4.1','-crf','19','-preset','fast','-c:a','aac','-b:a','160k','-ar','48000','-ac','2','-movflags','+faststart','-t',str(dur),out])
        (final/'A0001.srt').write_text('\n'.join(srt))
        (final/'caption.txt').write_text(item['caption']+'\n')
        (final/'art-credit.txt').write_text('Gustave Doré. Illustration for The Raven, 1884.\nPublic domain. Cropped, tinted and animated for this edition.\n'+credit['source_page']+'\n')
        (final/'transcript.txt').write_text(item['text']+'\n')
        run(['ffmpeg','-nostdin','-v','error','-xerror','-i',out,'-f','null','-'])
        manifest = {
            'series': 'agng-generations-art-videos', 'work_id': item['source_id'],
            'provider': timing['provider'], 'route': timing['route'], 'gender': timing['gender'],
            'voice_id': timing['voice_id'], 'voice_name': timing['voice'], 'language': timing['language'],
            'queue_sha256': digest(QUEUE), 'source_sha256': digest(work/'source.txt'),
            'video_sha256': digest(out), 'audio': timing['speech']['sha256'],
            'phrases': [row['narration'] for row in timing['lines']],
        }
        (final/'PUBLICATION_MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
        version='elevenlabs-'+digest(out)[:16]
        for dest in [LOCAL/version, ICLOUD/version]:
            dest.mkdir(parents=True,exist_ok=True)
            for src in sorted(final.iterdir()):
                copy_checked(src,dest/src.name)
        print(json.dumps({'local':str(LOCAL/version/'A0001.mp4'),'icloud':str(ICLOUD/version/'A0001.mp4'),'sha256':digest(out),'bytes':out.stat().st_size,'timings':timing},indent=2))
if __name__=='__main__':
    main()
