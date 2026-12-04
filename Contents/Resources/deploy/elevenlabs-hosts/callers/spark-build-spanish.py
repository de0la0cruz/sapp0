import json,hashlib,shutil,datetime,html,sys
from pathlib import Path
# sapp0-elevenlabs-host-hook-v1
import os, sys
_portable = Path.home()/'Library/Application Support/Sapp0/Narration Runtime/current'
_desktop = Path.home()/'Desktop/Sapp0.app/Contents/Resources'
_resources = Path(os.environ.get('SAPP0_RESOURCES', _desktop if (_desktop/'deploy/elevenlabs-hosts/spark_sources.py').is_file() else _portable))
sys.path.insert(0,str(_resources/'deploy/elevenlabs-hosts'))
from spark_sources import archived_entry, locate as locate_spark_source
import renderer as r
W=Path(__file__).resolve().parent
entries=json.loads((W/'original-entries.json').read_text())
spanish=json.loads((W/'translations-es.json').read_text())
r.ROOT=W
archived_entry(r.STAGE)
r.STAGE.mkdir(parents=True,exist_ok=True)
(r.STAGE/'sources').mkdir(exist_ok=True)
for name in ['original-entries.json','translations-es.json','renderer.py','build.py']:
 shutil.copy2(W/name,r.STAGE/name)
art=json.loads((r.ART/'art_credits.json').read_text())['images'][2]
art={**art,'date':'1884','artist':'Gustave Doré','local_source_path':str(r.ART/'art'/art['local'])}
assert r.sha(r.ART/'art'/art['local'])==art['sha256']
results=[]
for e in entries:
 r.SOURCE=locate_spark_source(Path(e['source_path']),e['source_sha256'])
 sourcecopy=r.STAGE/'sources'/r.SOURCE.name
 if not sourcecopy.exists():shutil.copy2(r.SOURCE,sourcecopy)
 assert r.sha(sourcecopy)==e['source_sha256']
 result=r.render(e['id'],e,spanish[e['id']],e['source_sha256'],art)
 results.append(result);r.savejson(r.STAGE/'render-progress.json',results)
r.savejson(r.STAGE/'render-verification.json',{'count':len(results),'records':results,'all_originals_unchanged':True,'publication_performed':False})
print(json.dumps({'complete':True,'count':len(results),'stage':str(r.STAGE)}),flush=True)
