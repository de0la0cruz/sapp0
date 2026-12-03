"""Write the owner's private Markdown posting register from confirmed evidence."""
from pathlib import Path
import os
from catalog import FILES, PROJECT, SOCIAL, load, snapshot

def write_current(path,text):
    data=text.encode()
    if path.is_file() and path.read_bytes()==data:return
    temp=path.with_name('.'+path.name+'.'+str(os.getpid()))
    temp.write_bytes(data);os.replace(temp,path)

def render():
    state=snapshot()
    counts=state['counts'];receipt=load(FILES/'feed-receipt.json',{})
    feeds={item['seq']:item for item in receipt.get('feed_episodes',[])}
    rows=['# Sapp0 posting register','',f"{state['total']} transcripts. {counts.get('videos',0)} verified original videos. {counts.get('live',0)} live video placements. {counts.get('female',0)} verified French female editions and {counts.get('male',0)} male editions. {len(feeds)} pairs in the public RSS feeds.",'','The 333 originals have first priority. File generation and account-specific publication can proceed in parallel. Additional collections follow the series. A service needs its own confirmed live link.','', '| Episode | Original video | '+' | '.join(SOCIAL)+' | French audio | Public podcast host |','|---|---|'+'---|'*(len(SOCIAL)+2)]
    for e in state['episodes']:
        cells=[f"{e['seq']:03d} · {e['name']}",'Verified' if e['video'] else 'Pending']
        for r in e['posts']:
            url=r.get('url') or r.get('planner_url')
            cells.append(f"[{r['state']}]({url})" if url else r['state'])
        links=feeds.get(e['seq'],{})
        cells+=[' / '.join(v for v in ('female','male') if e['editions'][v]) or 'Pending',' · '.join(f'[{v}]({links[v]})' for v in ('female','male') if v in links) or 'Pending']
        rows.append('| '+' | '.join(str(c).replace('|','&#124;') for c in cells)+' |')
    rows+=['','## Podcast services','']
    for row in state['directoryStatus']:rows.append('- '+row['service']+' — '+row['state'])
    rows+=['','[Full account and edition queue](http://127.0.0.1:48133/queue.csv) · [Observed platform limits](http://127.0.0.1:48133/rates.csv)','','## Additional videos','']
    backlog=load(FILES/'backlog.json',{})
    for r in backlog.get('items',[]):rows.append(f"- {r['id']} · {r['title']} · {r['edition']} · {r['file']} · queued after the 333")
    out='\n'.join(rows)+'\n';write_current(FILES/'VIDEOS_YET_TO_POST.md',out)
    if PROJECT.is_dir():write_current(PROJECT/'Sapp0 - Videos Yet to Post.md',out)
    audit_dirs=(Path.home()/'Desktop/agng2',Path.home()/'Library/Mobile Documents/com~apple~CloudDocs/AGNG2/Sapp0 Studio')
    for target in audit_dirs:
        if target.is_dir():write_current(target/'Sapp0 - Video Posting Audit.txt',out)
if __name__=='__main__':render()
