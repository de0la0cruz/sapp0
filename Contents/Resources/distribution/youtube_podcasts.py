"""Package approved French recordings as independently playable YouTube podcast videos."""
import argparse
import concurrent.futures
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from archive import digest
from catalog import edition, file_hash, load, podcast_video

EXPORT=ROOT/'library/French YouTube Podcasts'
FFMPEG=shutil.which('ffmpeg') or '/opt/homebrew/bin/ffmpeg'
PROBE=shutil.which('ffprobe') or '/opt/homebrew/bin/ffprobe'

def command(args):
    result=subprocess.run(args,stdin=subprocess.DEVNULL,capture_output=True,check=True)
    return result.stdout

def package(pair):
    seq,voice=pair
    audio=edition(seq,voice)
    if not audio:return
    src=audio.parent
    script=load(src/'script.json',{})
    if script.get('mode')!='canonical French' and script.get('publication_ready') is not True:return
    original=load(src/(voice+'.json'),{})
    dest=EXPORT/f'{seq:03d}';dest.mkdir(exist_ok=True,parents=True)
    base=f'{voice}-{original["sha256"][:16]}'
    video=dest/(base+'.mp4');receipt=dest/(base+'.json')
    if receipt.is_file() and video.is_file() and load(receipt,{}).get('sha256')==file_hash(video):return
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        tmp=Path(tmp); visual=tmp/'visual.mp4'; final=tmp/'episode.mp4'
        # Encode a short, loopable cover once. The audio supplies the exact run time.
        cover=ROOT/'distribution'/(voice+'.jpg')
        command([FFMPEG,'-nostdin','-v','error','-loop','1','-framerate','1','-i',str(cover),'-t','1',
                 '-vf','scale=720:720,pad=1280:720:280:0:color=0x161616','-r','24','-c:v','libx264',
                 '-threads','1','-preset','veryfast','-tune','stillimage','-pix_fmt','yuv420p','-g','24',str(visual)])
        command([FFMPEG,'-nostdin','-v','error','-stream_loop','-1','-i',str(visual),'-i',str(audio),
                 '-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','128k','-threads','1',
                 '-metadata','title='+original['title'],'-metadata','artist=Edgar de la Cruz','-metadata:s:a:0','language=fra',
                 '-t',str(original['duration_seconds']),'-movflags','+faststart',str(final)])
        info=json.loads(command([PROBE,'-v','error','-show_entries','stream=codec_name,codec_type,duration,width,height','-of','json',str(final)]))
        picture,sound=info['streams']
        if picture['codec_name']!='h264' or sound['codec_name']!='aac' or abs(float(sound['duration'])-original['duration_seconds'])>.25:
            raise ValueError('Podcast video stream verification failed')
        command([FFMPEG,'-nostdin','-v','error','-xerror','-threads','1','-i',str(final),'-map','0:v','-map','0:a','-f','null','-'])
        if file_hash(audio)!=original['sha256']:raise ValueError('Podcast audio changed during packaging')
        stamp={'sequence':seq,'edition':voice,'source_audio_sha256':original['sha256'],'text_sha256':script['text_sha256'],
               'title':original['title'],'sha256':digest(final),'bytes':final.stat().st_size,'file':video.name,
               'full_decode_verified':True,'audio_seconds':float(sound['duration']),'cover_sha256':file_hash(cover),
               'purpose':'French YouTube podcast video','verified_at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
        temp=tmp/'receipt.json';temp.write_text(json.dumps(stamp,ensure_ascii=False,indent=2))
        os.replace(final,video);os.replace(temp,receipt)

def current():
    for p in sorted((ROOT/'podcasts/episodes').glob('*/script.json')):
        n=int(p.parent.name)
        for v in ('female','male'):yield n,v

def main():
    import fcntl
    EXPORT.mkdir(parents=True,exist_ok=True)
    handle=(ROOT/'var/youtube-podcast.lock').open('a')
    try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:return
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        while True:
            jobs={pool.submit(package,x):x for x in current()}
            errors={}
            for job in concurrent.futures.as_completed(jobs):
                try:job.result()
                except Exception as exc:errors[str(jobs[job])]=str(exc)[:500]
            verified=sum(podcast_video(n,v) is not None for n in range(1,334) for v in ('female','male'))
            status=ROOT/'var/youtube-podcast.json';pending=status.with_suffix('.temp')
            pending.write_text(json.dumps({'verified':verified,'errors':errors,'updated':datetime.datetime.now(datetime.timezone.utc).isoformat()}));os.replace(pending,status)
            if verified==666 and not errors:return
            time.sleep(20)
if __name__=='__main__':main()
