"""Assemble Catch the Sky's timed soundtrack from source-verified ElevenLabs takes."""
import json
import os
import tempfile
from pathlib import Path
import subprocess
import wave
from host_voice import enqueue, approved_audio, immutable, encoded, reference


def render(run,spoken_form):
    formatted=run.d/'formatted.txt'
    lines=[s for s in formatted.read_text().splitlines() if s.strip()]
    spoken=[spoken_form(s) for s in lines]
    setting = run.d/'narration-language.json'
    if setting.is_file():
        language = json.loads(setting.read_text())['language']
    else:
        language = run.state.get('narration_language') or os.environ.get('CTS_NARRATION_LANGUAGE', 'en')
    immutable(setting, encoded({'language': language}))
    home=enqueue('catch-the-sky',run.d/'source.txt',spoken,[language]*len(spoken))
    takes=approved_audio(home)
    rate=44100
    pcm=[bytes(round(.35*rate)*2)]
    cursor=len(pcm[0])//2; timings=[]
    for i,((path,metadata),line,text) in enumerate(zip(takes,lines,spoken)):
        chunk=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-xerror','-i',str(path),
            '-map','0:a:0','-ar',str(rate),'-ac','1','-f','s16le','-'])
        if not chunk or len(chunk)%2:raise ValueError('Invalid decoded phrase')
        frames=len(chunk)//2
        timings.append(dict(i=i,text=line,spoken=text,start=cursor/rate,end=(cursor+frames)/rate,
                            narration=metadata))
        pcm.append(chunk);cursor+=frames
        if i+1<len(lines):pcm.append(bytes(round(.30*rate)*2));cursor+=round(.30*rate)
    pcm.append(bytes(round(.80*rate)*2));cursor+=round(.80*rate)
    import io
    audio=io.BytesIO()
    with wave.open(audio,'wb') as stream:
        stream.setparams((1,2,rate,0,'NONE','not compressed'));stream.writeframes(b''.join(pcm))
    immutable(run.d/'speech.wav',audio.getvalue())
    # Preserve the historical full-audio filename expected by downstream exports.
    with tempfile.TemporaryDirectory(dir=run.d) as temp:
        aiff = Path(temp)/'full.aiff'
        subprocess.run(['ffmpeg','-v','error','-nostdin','-xerror','-i',str(run.d/'speech.wav'),
                        '-c:a','pcm_s16be','-f','aiff',str(aiff)],check=True)
        redecoded = subprocess.check_output(['ffmpeg','-v','error','-nostdin','-xerror','-i',str(aiff),
                                            '-f','s16le','-'])
        if redecoded != b''.join(pcm):
            raise ValueError('Final AIFF differs from assembled samples')
        immutable(run.d/'say_full.aiff', aiff.read_bytes())
    summary=dict(provider='elevenlabs',route='chrome_ui',voice=takes[0][1]['voice_name'],
                 voice_id=takes[0][1]['voice_id'],gender=takes[0][1]['gender'],language=language,
                 duration=cursor/rate,lines=timings,request=reference(home/'REQUEST.json'),
                 speech=reference(run.d/'speech.wav'))
    immutable(run.d/'timings.json',encoded(summary))
    return {'detail':f'ElevenLabs Creator · {summary["voice"]} · {cursor/rate:.1f} s','narration_provider':'elevenlabs-creator-chrome'}


def spark_audio(path,text,lang,source,sample_rate,series):
    """Legacy batch renderers retain their explicit language and real timing."""
    path=Path(path)
    home=enqueue(series,source,[text],[lang])
    (asset,metadata),=approved_audio(home)
    import io
    raw=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-xerror','-i',str(asset),
                                 '-map','0:a:0','-ac','1','-ar',str(sample_rate),'-f','s16le','-'])
    if not raw or len(raw)%2:raise ValueError('Invalid decoded source')
    pack=io.BytesIO()
    with wave.open(pack,'wb')as out:
        out.setparams((1,2,sample_rate,0,'NONE','not compressed'));out.writeframes(raw)
    immutable(path,pack.getvalue())
    immutable(path.with_suffix(path.suffix+'.elevenlabs.json'),encoded(dict(metadata,rendered_audio=reference(path))))
    return len(raw)/2/sample_rate
