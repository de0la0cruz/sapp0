'use strict';
const $=id=>document.getElementById(id), escapeHtml=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const e=escapeHtml, pad=i=>String(i).padStart(3,'0');
let state,sel=1,tab='Library',detailKey='',lastSeen='';
const tabs=['Library','Narration queue','Publishing','Rate limits','Accounts','Posting desk','Backlog','Task desk'];
const urlLink=(url,label)=>{try{return new URL(url).protocol==='https:'?'<a rel="noreferrer" target="_blank" href="'+e(url)+'">'+e(label)+'</a>':e(label)}catch{return e(label)}};
function choose(name){tab=name;document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('active',b.textContent===name));$('browse').hidden=name!=='Library';$('other').hidden=name==='Library';if(state)renderOther(true)}
for(const name of tabs){let b=document.createElement('button');b.textContent=name;b.onclick=()=>choose(name);$('tabs').append(b)}
function rows(){
 const q=$('search').value.trim().toLowerCase(),f=$('filter').value;
 const matches=state.episodes.filter(x=>(pad(x.seq)+' '+x.name+' '+x.language).toLowerCase().includes(q)&&({'All episodes':true,'Playable video':x.video,'Awaiting video':!x.video,'Playable podcast':Object.values(x.editions).some(Boolean),'Live posts':x.posts.some(p=>p.state==='LIVE')}[f]));
 $('rows').innerHTML=matches.map(x=>'<button class="row '+(x.seq===sel?'selected':'')+'" data-seq="'+x.seq+'"><span><span class="num">'+pad(x.seq)+'</span>'+e(x.name)+'</span><span class="tag '+(x.video?'ok':'')+'">'+(x.video?'Playable':'Pending')+'</span></button>').join('')||'<p class="item">No matching episodes.</p>';
}
$('search').oninput=()=>rows();$('filter').onchange=()=>rows();$('rows').onclick=ev=>{const b=ev.target.closest('button');if(b){sel=+b.dataset.seq;detail();rows()}};
function detail(){const x=state.episodes.find(y=>y.seq===sel);if(!x)return;const key=JSON.stringify(x);if(key===detailKey)return;detailKey=key;const base='/media/'+pad(sel)+'/';
 $('detail').innerHTML='<small>Episode '+pad(sel)+' · '+e(x.language)+' · '+e(x.voice)+'</small><h2>'+e(x.name)+'</h2>'+(x.video?'<video controls preload="metadata" src="'+base+'video"></video>':'<p class="item">Video awaiting verified delivery.</p>')+'<a href="'+base+'essay" target="_blank">Read transcript</a><h3>French podcasts</h3>'+['female','male'].map(v=>'<div class="item">'+(v==='female'?'Female':'Male')+' voice '+(x.editions[v]?'<audio controls preload="none" src="'+base+v+'"></audio>':'<span class="tag">Pending</span>')+'</div>').join('')+Object.keys(x.podcastVideos||{}).filter(v=>x.podcastVideos[v]).map(v=>'<div class="dest"><span>French podcast video · '+e(v)+'</span><a target="_blank" href="'+base+v+'-film">Play MP4</a></div>').join('')+'<h3>Video destinations</h3>'+x.posts.map(p=>'<div class="dest"><span>'+e(p.platform)+'</span><span>'+urlLink(p.url||p.planner_url,p.state)+'</span></div>').join('');}
function renderOther(forced=false){if(tab==='Library')return;const o=$('other');if(tab==='Task desk'&&!forced&&o.querySelector('textarea'))return;
 if(tab==='Narration queue'){if(forced||!o.querySelector('#narration-workspace'))window.renderNarrationQueue(o);return}
 if(tab==='Accounts')o.innerHTML='<h2>Accounts</h2><div class="cards">'+state.accounts.map(a=>'<div class="card"><h3>'+e(a.platform)+'</h3>'+e(a.account)+'<p>'+e(a.login||'')+'</p><p>'+e(a.route_status||'')+'</p><small>'+e(a.scope)+'</small></div>').join('')+'</div>';
 if(tab==='Posting desk' && (forced||!o.querySelector('#manualpost'))){
  o.innerHTML='<h2>Posting desk</h2><div id="manualpost"></div>';
  fetch('/api/prepared').then(r=>r.json()).then(batch=>{
   const box=$('manualpost');if(!box)return;
   const destinations={'Facebook':'https://www.facebook.com/','Instagram · Edgar':'https://www.instagram.com/edgar.dela.cruz/','Instagram · Pure':'https://www.instagram.com/pure_atheologist/','Bluesky':'https://bsky.app/','X':'https://x.com/pornotheologist','YouTube':'https://studio.youtube.com/'};
   for(const item of batch.placements){
    const local=batch.items[item.seq];if(!local)continue;
    const ep=state.episodes.find(ep=>ep.seq===item.seq),actual=ep?.posts.find(p=>p.platform===item.platform);
    if(actual && /LIVE|SCHEDULED|SUBMITTED/i.test(actual.state))continue;
    const card=document.createElement('article');card.className='card';
    const title=document.createElement('h3');title.textContent=pad(local.seq)+' · '+local.title+' · '+item.platform;card.append(title);
    const reason=document.createElement('p');reason.textContent=actual?.reason||item.reason;card.append(reason);
    const actions=document.createElement('div');actions.className='manual-actions';
    for(const [label,value] of [['Copy caption',local.caption],['Copy file path',local.path]]){
     const b=document.createElement('button');b.textContent=label;b.onclick=async()=>{try{await navigator.clipboard.writeText(value);b.textContent='Copied'}catch{prompt(label,value)}};actions.append(b)
    }
    const play=document.createElement('a');play.href='/media/'+pad(local.seq)+'/video';play.target='_blank';play.textContent='Play original';actions.append(play);
    const link=document.createElement('a');link.href=destinations[item.platform];link.target='_blank';link.rel='noreferrer';link.textContent='Open platform';actions.append(link);card.append(actions);box.append(card)
   }
   if(!box.children.length)box.textContent='No prepared placements currently need manual posting.'
  })
 }
 if(tab==='Backlog'&&(forced||!o.querySelector('#backlogs'))){o.innerHTML='<h2>After the 333</h2><p id="backlogs"></p>';fetch('/api/backlog').then(r=>r.json()).then(b=>{const n=$('backlogs');if(n)n.innerHTML=(b.items||[]).map(x=>'<span class="dest"><span>'+e(x.id)+' · '+e(x.title)+'</span><a target="_blank" href="/backlog/'+e(x.edition)+'/'+encodeURIComponent(x.file)+'">'+e(x.edition)+'</a></span>').join('')})}
 if(tab==='Rate limits')o.innerHTML='<h2>Rate limits</h2><p><a href="/rates.csv" download="Rate limits.csv">Download sheet</a></p>'+state.limits.map(l=>'<article class="card"><h3>'+e(l.platform)+' · '+e(l.account)+'</h3>'+e(l.message)+'<p>'+e(l.status)+'</p><small>'+e(l.observed)+' · '+e(l.reset)+'</small></article>').join('');
 if(tab==='Publishing'){
  const placements=state.episodes.flatMap(ep=>ep.posts.map(post=>({...post,seq:ep.seq,name:ep.name})));
  const schedules=placements.filter(p=>p.state==='SCHEDULED');
  const links=items=>items.map(p=>'<div class="dest"><span>'+pad(p.seq)+' · '+e(p.name)+'</span>'+urlLink(p.url||p.planner_url,p.platform)+'</div>').join('');
  const site=state.feed.site;
  const feeds=site?['female','male'].map(v=>urlLink(site+v+'.xml',v==='female'?'Female voice RSS':'Male voice RSS')).join(' · '):'';
  o.innerHTML='<h2>Publishing queue</h2><p>'+urlLink(site,'Public listening site')+' · '+feeds+'</p><p>'+e(state.feed.feed_pairs||0)+' episodes in each feed · '+e(state.counts.podcastVideos||0)+' French podcast MP4s ready locally · '+e(state.feed.originals_public||0)+' original MP4s in the public catalog</p>'+state.directoryStatus.map(d=>'<div class="dest"><span>'+e(d.service)+'</span><span>'+e(d.state)+'</span></div>').join('')+'<p><a href="/queue.csv" download="Publishing queue.csv">Download publishing queue</a> · <a href="/register.md">Markdown posting register</a></p><h3>Scheduled placements · '+schedules.length+'</h3>'+links(schedules)+'<h3>Published placements · '+e(state.counts.live||0)+'</h3>'+links(placements.filter(p=>p.state==='LIVE'&&p.url));
 }

 if(tab==='Task desk'){o.innerHTML='<h2>Task desk</h2><p><a href="/originals">Review saved original narration</a> · <a href="http://127.0.0.1:8765/">Local operations</a> · <a href="https://sapp0-operations.edgar-delacruz9.chatgpt.site/" target="_blank" rel="noreferrer">Operations snapshot</a></p><p>Cosmos commitments confirmed '+e(state.blockchain.confirmed)+' of '+e(state.blockchain.events)+'. Pending '+e(state.blockchain.pending)+'.</p><p>iCloud Drive · '+e(state.mirror.files)+' files in the checked local copy. Remote upload: '+e(state.mirror.cloud)+'.</p><form><label for="request">New instruction</label><textarea id="request" maxlength="3000" required></textarea><button class="pill">Add to register</button><p id="receipt" role="status"></p></form><h3>Master tasks</h3><div id="tasklist"></div>';fetch('/api/tasks').then(r=>r.json()).then(x=>{const n=$('tasklist');if(n){let items=Array.isArray(x.catalog)?x.catalog:x.catalog.tasks||[];n.innerText=(x.private||items.map(t=>(t.id||'')+'  '+(t.title||t.task||t.description||'')+' · '+(t.status||t.state||'')).join('\n'))}});o.querySelector('form').onsubmit=async ev=>{ev.preventDefault();const b=ev.target.querySelector('button');b.disabled=true;try{const r=await fetch('/api/intake',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:$('request').value})});if(!r.ok)throw Error(r.status);const d=await r.json();$('request').value='';$('receipt').textContent='Recorded '+(d.event_id||d.id||'');}catch(err){$('receipt').textContent='Could not save. '+err}finally{b.disabled=false}}}
}
async function refresh(){try{let r=await fetch('/api/status');if(!r.ok)throw Error();const next=await r.json(),sig=JSON.stringify(next);state=next;
 $('pulse').textContent='● Live · '+new Date().toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'});
 if(sig===lastSeen)return;lastSeen=sig;const c=state.counts;
 $('stats').innerHTML=[[c.videos||0,'Verified videos / '+state.total],[(c.female||0)+(c.male||0),'French editions / '+(2*state.total)],[state.total-(c.videos||0),'Videos pending'],[c.live||0,'Recorded live video posts']].map(([n,s])=>'<div class="metric"><b>'+n+'</b><span>'+s+'</span></div>').join('');rows();detail();renderOther()}catch{$('pulse').textContent='Disconnected · reconnecting'} }
choose(new URLSearchParams(location.search).get('view')==='narration'?'Narration queue':'Library');refresh();setInterval(refresh,8000);
