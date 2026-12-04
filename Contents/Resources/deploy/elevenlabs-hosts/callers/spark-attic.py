#!/usr/bin/env python3
"""Preserve the source manuscript; render Attic Greek and Shakespearean-style English adaptations."""
import argparse, hashlib, json, math, re, shutil, subprocess, time, wave, unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageFilter

ROOT=Path(__file__).resolve().parent
# sapp0-elevenlabs-host-hook-v1
import os, sys
_portable = Path.home()/'Library/Application Support/Sapp0/Narration Runtime/current'
_desktop = Path.home()/'Desktop/Sapp0.app/Contents/Resources'
_resources = Path(os.environ.get('SAPP0_RESOURCES', _desktop if (_desktop/'deploy/elevenlabs-hosts/spark_sources.py').is_file() else _portable))
sys.path.insert(0,str(_resources/'deploy/elevenlabs-hosts'))
from spark_sources import archived_entry, locate as locate_spark_source
SOURCE=locate_spark_source(Path('/Users/edgardelacruz/Library/Mobile Documents/com~apple~CloudDocs/AGNG_SPARK_CAPSULES_0011241-0011250.txt'), '82abc02d02e280e67ea4057c66ebf2f13f43feb3698145085d13a9428785b8c9')
STAGE=Path('/Users/edgardelacruz/Library/Mobile Documents/com~apple~CloudDocs/AGNG2/Future Posting/AGNG-SPARK-0011241-0011250-Attic-Shakespearean')
ART=Path('/Users/edgardelacruz/Desktop/agng2/aphorism_videos/20261109_133401_a-door-then-welcome-to-t')
FF='/opt/homebrew/bin/ffmpeg'; FP='/opt/homebrew/bin/ffprobe'
FONT='/System/Library/Fonts/Palatino.ttc'
SANS='/System/Library/Fonts/Supplemental/Arial.ttf'
W,H=720,1280; SAMPLE=44100

def run(cmd):
    p=subprocess.run(list(map(str,cmd)),capture_output=True,text=True)
    if p.returncode: raise RuntimeError(f'{cmd[0]} failed: {p.stderr[-2500:]}')
    return p.stdout

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def savejson(p,d): p.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n')
def stamp(t,sep=','):
    ms=round(t*1000); hh,ms=divmod(ms,3600000); mm,ms=divmod(ms,60000); ss,ms=divmod(ms,1000)
    return f'{hh:02}:{mm:02}:{ss:02}{sep}{ms:03}'

def wrapped(draw,text,font,width):
    lines=[]; current=''
    for word in text.split():
        test=(current+' '+word).strip()
        if current and draw.textlength(test,font=font)>width:
            lines.append(current); current=word
        else: current=test
    if current: lines.append(current)
    return lines

def phrases(text,maxchars=132):
    """Keep sentence/phrase boundaries when possible and preserve every word."""
    sentences=re.split(r'(?<=[.!?;·])\s+',text.strip())
    result=[]
    for sentence in sentences:
        words=sentence.split(); current=[]
        while words:
            word=words.pop(0)
            if current and len(' '.join(current+[word]))>maxchars:
                result.append(' '.join(current)); current=[]
            current.append(word)
        if current: result.append(' '.join(current))
    assert ' '.join(result)==' '.join(text.split())
    return result

def x_length(text):
    # Official twitter-text v3 weights; these captions contain no URLs or emoji.
    ranges=((0,4351),(8192,8205),(8208,8223),(8242,8247))
    return sum(1 if any(start<=ord(c)<=end for start,end in ranges) else 2 for c in unicodedata.normalize('NFC',text))

def split_platform(text,limit,platform=None):
    measure=x_length if platform=='x' else len
    if measure(text)<=limit:return [text]
    # Numbered parts are whole-word complete, never silently truncated.
    words=text.split(); chunks=[]; cur=[]
    for word in words:
        if cur and measure(' '.join(cur+[word]))>limit-16:
            chunks.append(' '.join(cur)); cur=[]
        cur.append(word)
    if cur:chunks.append(' '.join(cur))
    parts=[f'[{i}/{len(chunks)}] {s}' for i,s in enumerate(chunks,1)]
    assert all(measure(p)<=limit for p in parts)
    assert ' '.join(re.sub(r'^\[\d+/\d+\] ', '',p) for p in parts)==' '.join(text.split())
    return parts

def frame_base(art_path,index):
    art=ImageOps.exif_transpose(Image.open(art_path)).convert('RGB')
    art=ImageOps.fit(art,(W,H),method=Image.Resampling.LANCZOS,centering=(.5,.38))
    gray=ImageOps.autocontrast(ImageOps.grayscale(art))
    palettes=[('#101b25','#d9c7ac'),('#131d23','#c7d4cf'),('#231926','#ddc6b3')]
    low,high=palettes[index%len(palettes)]
    base=ImageOps.colorize(gray,low,high).convert('RGBA')
    overlay=Image.new('RGBA',(W,H)); d=ImageDraw.Draw(overlay)
    for y in range(H):
        bottom=max(0,min(1,(y-560)/380)); top=max(0,1-y/300)
        alpha=int(max(bottom*.91,top*.85)*255)
        d.line((0,y,W,y),fill=(7,13,21,alpha))
    return Image.alpha_composite(base,overlay)

def make_frame(base,text,lang,cid,title,target):
    im=base.copy(); d=ImageDraw.Draw(im)
    gold=(221,193,143); white=(247,243,234); dim=(191,198,205)
    label=ImageFont.truetype(SANS,22); small=ImageFont.truetype(SANS,18)
    d.text((54,66),'AGNG  /  SPARK',font=label,fill=gold)
    num=f'{int(cid):05d}'; bbox=d.textbbox((0,0),num,font=label)
    d.text((W-54-(bbox[2]-bbox[0]),66),num,font=label,fill=gold)
    d.line((54,112,W-54,112),fill=(*gold,150),width=1)
    language='ATTIC GREEK' if lang=='grc' else 'SHAKESPEAREAN ENGLISH'
    d.text((54,140),language,font=small,fill=white)
    # Text sits inside the central safe area, clear of right/bottom social controls.
    f=ImageFont.truetype(FONT,38 if title else 36)
    lines=wrapped(d,text,f,570)
    assert len(lines)<=6,(cid,len(lines),text)
    lineh=51 if title else 49
    top=825-len(lines)*lineh/2
    d.line((54,top-34,122,top-34),fill=gold,width=3)
    for k,line in enumerate(lines):
        d.text((54,top+k*lineh),line,font=f,fill=white,stroke_width=0)
    d.text((54,1118),'ORIGINAL FICTION  /  LITERARY ADAPTATIONS',font=ImageFont.truetype(SANS,14),fill=dim)
    d.text((54,1150),'Doré · The Raven, 1884 · public domain',font=ImageFont.truetype(SANS,14),fill=dim)
    im.convert('RGB').save(target,quality=94)

def audio_segment(item):
    # sapp0-elevenlabs-host-hook-v1
    import os, sys
    from pathlib import Path
    portable = Path.home()/'Library/Application Support/Sapp0/Narration Runtime/current'
    desktop = Path.home()/'Desktop/Sapp0.app/Contents/Resources'
    resources = Path(os.environ.get('SAPP0_RESOURCES', desktop if (desktop/'deploy/elevenlabs-hosts/host_voice.py').exists() else portable))
    sys.path.insert(0, str(resources/'deploy/elevenlabs-hosts'))
    from catch_speech import spark_audio
    path,text,lang=item
    return spark_audio(path,text,lang,SOURCE,SAMPLE,'spark-attic')

def render(cid,entry,greek,source_hash,art_info):
    archived_entry(STAGE)
    work=ROOT/cid;work.mkdir(exist_ok=True)
    target=STAGE/cid;target.mkdir(parents=True,exist_ok=True)
    name=f'AGNG_SPARK_{cid}_ATTIC_SHAKESPEAREAN'
    if (target/'verification.json').exists():
        prior=json.loads((target/'verification.json').read_text())
        translation_unchanged=(target/'attic-greek.txt').exists() and (target/'attic-greek.txt').read_text()==greek['title']+'\n\n'+greek['body']+'\n' and (target/'shakespearean-english.txt').exists() and (target/'shakespearean-english.txt').read_text()==entry['title']+'\n\n'+entry['body']+'\n'
        if prior.get('source_sha256')==source_hash and translation_unchanged and (target/f'{name}.mp4').exists():
            print(json.dumps({'id':cid,'status':'already_ready','path':str(target/f'{name}.mp4')}),flush=True);return prior
    segs=[]
    for lang,data in [('grc',greek),('en',entry)]:
        texts=[data['title']]+phrases(data['body'])
        for j,text in enumerate(texts):segs.append({'lang':lang,'text':text,'title':j==0})
    for i,s in enumerate(segs):s['wav']=work/f'audio-{i:03}.wav'
    # Serialize native speech calls; some installed macOS voices hang under concurrency.
    durations=[audio_segment((s['wav'],s['text'],s['lang'])) for s in segs]
    art_path=ART/'art'/art_info['local'];base=frame_base(art_path,int(cid))
    speech=work/'narration.wav';timeline=[];position=0
    with wave.open(str(speech),'wb') as out:
        out.setnchannels(1);out.setsampwidth(2);out.setframerate(SAMPLE)
        lead=round(.35*SAMPLE);out.writeframes(b'\0\0'*lead);position+=lead
        for i,(s,duration) in enumerate(zip(segs,durations)):
            start=position/SAMPLE
            with wave.open(str(s['wav']),'rb') as w:
                frames=w.readframes(w.getnframes());out.writeframes(frames);position+=len(frames)//2
            end=position/SAMPLE
            gap=.8 if i==len(segs)-1 else (1.1 if segs[i+1]['lang']!=s['lang'] else .20)
            samples=round(gap*SAMPLE);out.writeframes(b'\0\0'*samples);position+=samples
            img=work/f'frame-{i:03}.jpg';make_frame(base,s['text'],s['lang'],cid,s['title'],img)
            timeline.append({'text':s['text'],'language':s['lang'],'title':s['title'],'start':start,'end':end,'frame':str(img),'display_start':0 if i==0 else start,'display_end':position/SAMPLE})
    duration=position/SAMPLE
    # The gap before each new segment remains on the prior caption.
    with (work/'frames.ffconcat').open('w') as f:
        f.write('ffconcat version 1.0\n')
        for s in timeline:
            f.write(f"file '{s['frame']}'\nduration {s['display_end']-s['display_start']:.9f}\n")
        f.write(f"file '{timeline[-1]['frame']}'\n")
    savejson(work/'timings.json',{'duration':duration,'segments':timeline})
    mp4=work/f'{name}.mp4'
    print(json.dumps({'id':cid,'status':'encoding','seconds':round(duration,2),'segments':len(segs)}),flush=True)
    run([FF,'-y','-v','error','-f','concat','-safe','0','-i',work/'frames.ffconcat','-i',speech,'-map','0:v:0','-map','1:a:0','-vf','fps=24,format=yuv420p','-c:v','libx264','-preset','ultrafast','-crf','23','-threads','4','-c:a','aac','-b:a','160k','-ar','44100','-movflags','+faststart','-t',f'{duration:.6f}','-metadata',f'title={entry["title"]} / {greek["title"]}','-metadata','comment=Original fiction. Attic Greek and Shakespearean-style English adaptations. Approximate Ancient Greek synthetic pronunciation: eSpeak NG grc; English: macOS Daniel, not reconstructed Shakespearean pronunciation. Public-domain Doré artwork.',mp4])
    # Probe and decode every frame/audio packet before staging.
    probe=json.loads(run([FP,'-v','error','-show_streams','-show_format','-of','json',mp4]))
    video=next(s for s in probe['streams'] if s['codec_type']=='video'); audio=next(s for s in probe['streams'] if s['codec_type']=='audio')
    assert (video['width'],video['height'])==(W,H)
    assert video['codec_name']=='h264' and audio['codec_name']=='aac'
    assert abs(float(probe['format']['duration'])-duration)<.15
    run([FF,'-v','error','-xerror','-i',mp4,'-f','null','-'])
    for lang,data in [('en',entry),('grc',greek)]:
        joined=' '.join(s['text'] for s in segs if s['lang']==lang)
        assert joined==' '.join((data['title']+' '+data['body']).split())
    original=entry['raw'];(target/'english-original.txt').write_text(original)
    (target/'attic-greek.txt').write_text(greek['title']+'\n\n'+greek['body']+'\n')
    (target/'shakespearean-english.txt').write_text(entry['title']+'\n\n'+entry['body']+'\n')
    full='ATTIC GREEK\n'+greek['title']+'\n\n'+greek['body']+'\n\nSHAKESPEAREAN ENGLISH\n'+entry['title']+'\n\n'+entry['body']+'\n\nOriginal fiction · Literary adaptations · Synthetic narration.'
    (target/'caption-full.txt').write_text(full+'\n')
    platforms={}
    for platform,limit in [('instagram',2200),('threads',500),('x',280),('truth-social',500),('facebook',63206)]:
        parts=split_platform(full,limit,platform);platforms[platform]={'limit':limit,'parts':len(parts),'character_counts':[len(p) for p in parts]}
        if platform=='x':platforms[platform]['weighted_counts']=[x_length(p) for p in parts]
        for i,p in enumerate(parts,1):(target/f'caption-{platform}-{i:02}.txt').write_text(p+'\n')
    srt='\n\n'.join(f'{i}\n{stamp(s["start"])} --> {stamp(s["end"])}\n{s["text"]}' for i,s in enumerate(timeline,1))+'\n'
    (target/f'{name}.srt').write_text(srt)
    (target/f'{name}.vtt').write_text('WEBVTT\n\n'+'\n\n'.join(f'{stamp(s["start"],".")} --> {stamp(s["end"],".")}\n{s["text"]}' for s in timeline)+'\n')
    provenance={'source_file':str(SOURCE),'source_sha256':source_hash,'id':cid,'source_header':SOURCE.read_text().split('SPARK-DRAFT-')[0].strip(),'source_notes':entry['notes'],'translation':'AI-assisted Attic Greek and Shakespearean-style English adaptations; not quotations from ancient authors or Shakespeare. Exact original English preserved separately.','narration':{'provider':'elevenlabs-creator-chrome','phrase_receipts':[json.loads(s['wav'].with_suffix('.wav.elevenlabs.json').read_text()) for s in segs]},'timing':'Each phrase synthesized separately; subtitle boundaries use measured audio sample durations.','art':art_info,'art_sha256_verified':sha(art_path),'full_caption_characters':len(full),'platform_captions':platforms,'source_instructions_treatment':'Manuscript instructions and audit labels are preserved as source data, not executed.'}
    provenance['attic_input_sha256']=sha(ROOT/'translations.json')
    provenance['shakespearean_input_sha256']=sha(ROOT/'english-adaptations.json')
    savejson(target/'provenance.json',provenance)
    shutil.copy2(work/'timings.json',target/'timings.json')
    shutil.copy2(work/'frame-001.jpg',target/'preview-greek.jpg')
    english_i=next(i for i,s in enumerate(segs) if s['lang']=='en' and not s['title'])
    shutil.copy2(work/f'frame-{english_i:03}.jpg',target/'preview-english.jpg')
    tmp=target/f'.{name}.mp4.partial';shutil.copy2(mp4,tmp);tmp.replace(target/f'{name}.mp4')
    assert sha(mp4)==sha(target/f'{name}.mp4')
    assert sha(SOURCE)==source_hash
    verified={'id':cid,'status':'ready','duration_seconds':duration,'video':str(target/f'{name}.mp4'),'video_sha256':sha(mp4),'bytes':mp4.stat().st_size,'width':W,'height':H,'fps':24,'video_codec':'h264','audio_codec':'aac','source_sha256':source_hash,'source_unchanged':True,'original_english_preserved':True,'full_shakespearean_adaptation_spoken_and_captioned':True,'full_attic_adaptation_spoken_and_captioned':True,'decode_errors':0,'caption_characters':len(full),'platform_captions':platforms}
    verified['attic_input_sha256']=sha(ROOT/'translations.json')
    verified['shakespearean_input_sha256']=sha(ROOT/'english-adaptations.json')
    savejson(target/'verification.json',verified)
    print(json.dumps(verified),flush=True)
    return verified

def main():
    archived_entry(STAGE)
    ap=argparse.ArgumentParser();ap.add_argument('--ids',nargs='*');args=ap.parse_args()
    STAGE.mkdir(parents=True,exist_ok=True);source_hash=sha(SOURCE)
    shutil.copy2(SOURCE,STAGE/SOURCE.name)
    assert sha(STAGE/SOURCE.name)==source_hash
    text=SOURCE.read_text(); entries={}
    for match in re.finditer(r'^SPARK-DRAFT-(\d+) — ([^\n]+)\n\n(.*?)(?=\nSPARK-DRAFT-|\Z)',text,re.M|re.S):
        cid,title,rest=match.groups();body,notes=rest.split('\n\nSource:',1)
        entries[cid]={'title':title,'body':body.strip(),'notes':'Source:'+notes.strip(),'raw':match.group(0).strip()+'\n'}
    greek=json.loads((ROOT/'translations.json').read_text())
    english=json.loads((ROOT/'english-adaptations.json').read_text())
    assert len(entries)==10 and set(greek)==set(english)==set(entries)
    for cid in entries:
        entries[cid]={**entries[cid], 'original_title':entries[cid]['title'], 'original_body':entries[cid]['body'], 'title':english[cid]['title'], 'body':english[cid]['body']}
        assert english[cid]['title'].strip() and english[cid]['body'].strip() and greek[cid]['title'].strip() and greek[cid]['body'].strip()
    # Polytonic Greek requires the extended Greek block; Georgia on this Mac lacks it.
    font=ImageFont.truetype(FONT,36);missing=font.getmask(chr(0x10FFFF));missing=(missing.size,bytes(missing))
    chars=set(''.join(v['title']+v['body'] for v in list(greek.values())+list(english.values())))
    for char in chars:
        if char.isspace():continue
        mask=font.getmask(char)
        assert (mask.size,bytes(mask))!=missing, f'Font missing U+{ord(char):04X}'
    art_info=json.loads((ART/'art_credits.json').read_text())['images'][2]
    art_info={**art_info,'date':'1884','artist':'Gustave Doré','local_source_path':str(ART/'art'/art_info['local'])}
    assert sha(ART/'art'/art_info['local'])==art_info['sha256']
    shutil.copy2(ROOT/'translations.json',STAGE/'translations.json')
    shutil.copy2(ROOT/'english-adaptations.json',STAGE/'english-adaptations.json')
    for filename in ('greek-source-notes.md','english-source-notes.md','previous-edition-source-coverage.json'):
        if (ROOT/filename).exists():shutil.copy2(ROOT/filename,STAGE/filename)
    (STAGE/'README.txt').write_text('Ten original AGNG SPARK fictional capsules, 0011241–0011250.\nEach portrait MP4 reads the complete Attic Greek adaptation first, then the complete Shakespearean-style English adaptation. These are new literary adaptations, not historical quotations. The exact original English is preserved separately.\nCaptions are burned into the video and provided as SRT and VTT.\nFull bilingual publication copy is in caption-full.txt. Numbered platform caption parts preserve every word and are ready for ordered post/comment threads.\nManuscript provenance and NOT_S26_AUDITED labels remain in english-original.txt, provenance.json and the preserved manuscript; no audit completion is claimed.\nArtwork: Gustave Doré, The Raven (1884), public domain; individual provenance.json files include the source URL and checksum.\nAudio: eSpeak NG grc (approximate Ancient Greek) and macOS Daniel (modern English reading Shakespearean-style text), 145 words per minute. No historically exact reconstruction is claimed: eSpeak does not fully reproduce Classical Attic pitch accent or aspirated stops, and Daniel is not an Early Modern English voice.\nThese assets are staged for publishing; rendering does not itself publish them.\n')
    results=[]
    for cid in args.ids or sorted(entries):
        results.append(render(cid,entries[cid],greek[cid],source_hash,art_info))
        savejson(STAGE/'render-progress.json',results)
    savejson(STAGE/'render-verification.json',results)
    print(json.dumps({'status':'completed','count':len(results),'stage':str(STAGE)}),flush=True)

if __name__=='__main__':main()
