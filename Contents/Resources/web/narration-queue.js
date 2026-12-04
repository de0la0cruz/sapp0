'use strict';
(() => {
 const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 let data, selected, host, timer;
 const get=id=>document.getElementById(id), pretty=s=>s.toLowerCase().replaceAll('_',' ');
 async function action(action,item){
  const result=await fetch('/api/narration-queue/action',{method:'POST',headers:{'Content-Type':'application/json'},
   body:JSON.stringify({action,id:item?.id,basis:item?.basis,token:item?.reservation_token})});
  const d=await result.json();if(!result.ok)throw Error(d.error||result.status);
  get('nq-message').textContent=action==='reconcile'?'Saved intake receipts checked; no generation started.':'Saved. No generation started.';
  await refresh();
 }
 async function run(actionName,item){try{await action(actionName,item)}catch(e){get('nq-message').textContent=e.message}}
 function rows(){
  if(!data)return;
  const q=get('nq-search').value.trim().toLowerCase(),status=get('nq-status').value,use=get('nq-use').value;
  const language=get('nq-language').value,gender=get('nq-gender').value;
  const matches=data.items.filter(x=>(x.id+' '+x.name+' '+x.original_language+' '+x.stage).toLowerCase().includes(q)
   &&(!status||x.stage===status)&&(!use||x.use===use)&&(!language||x.language===language)&&(!gender||x.gender===gender));
  get('nq-match-count').textContent=matches.length+' matching assignments';
  get('nq-rows').innerHTML=matches.map(x=>'<button class="row '+(x.id===selected?'selected':'')+'" data-id="'+esc(x.id)+'"><span><b>'+String(x.seq).padStart(3,'0')+' · '+esc(x.name)+'</b><small>'+esc(x.use)+' · '+esc(x.language)+' · '+esc(x.gender)+'</small></span><span class="tag '+(x.stage.startsWith('PRESERVED')?'ok':'')+'">'+esc(pretty(x.stage))+'</span></button>').join('')||'<p>No matching assignments.</p>';
 }
 function detail(){
  if(!data)return;
  const x=data.items.find(x=>x.id===selected);if(!x){get('nq-detail').textContent='Select an assignment.';return}
  const evidence=x.evidence||{},audio=evidence.audio_ref||evidence.download_ref,narrator=x.narrator;
  get('nq-detail').innerHTML='<small>'+esc(x.id)+'</small><h2>'+esc(x.name)+'</h2><p class="tag">'+esc(pretty(x.stage))+'</p>'
   +'<p>'+esc(x.next_action)+'</p><dl><dt>Required voice</dt><dd>'+esc(x.language==='en'?'English':'French')+' · '+esc(x.gender)+'</dd>'
   +'<dt>Original source language</dt><dd>'+esc(x.original_language)+'</dd><dt>Assigned provider</dt><dd>ElevenLabs Creator · Chrome</dd>'
   +'<dt>Observed voice for this take</dt><dd>'+esc(evidence.voice_name||'Not selected for this assignment')+'</dd></dl>'
   +'<p class="nq-preflight"><b>Before Generate speech:</b> confirm this edition’s voice ID and model, then set ElevenLabs Language override to '+esc(x.language==='en'?'English':'French')+'. If that model has no language override, the operator must verify the voice and language controls that are available and record that absence. Recheck after changing editions. This preflight does not establish the settings of an older recording.</p>'
   +(narrator?'<div class="card"><h3>'+esc(narrator.selection_basis==='SPECIFIC_NAMED_ASSIGNMENT'?'Specifically assigned narrator':narrator.selection_basis==='RECORDED_FOR_THIS_TAKE'?'Recorded narrator':'Matching catalog narrator')+'</h3><p>'+esc(narrator.voice_name)+'</p><code>'+esc(narrator.voice_id||'Voice ID still needs account verification')+'</code><p>'+esc(narrator.evidence||'Preserve this named selection; do not substitute a directory default.')+'</p><small>Confirm this voice in the account before a new generation. Catalog availability is separate from audio completion.</small></div>':'')
   +(x.archived_media_ref?'<p class="nq-preserved">Verified existing '+(x.use==='original'?'video':'audio')+' preserved. This row is not queued for re-synthesis. A catalog narrator above applies only to a separately authorized future edition; it does not change the preserved voice.</p>':'')
   +(x.hold_reasons.length?'<h3>Required review</h3><ul>'+x.hold_reasons.map(h=>'<li>'+esc(h)+'</li>').join('')+'</ul>':'')
   +(!x.archived_media_ref&&x.downstream_requirements?.length?'<h3>After generation</h3><ul>'+x.downstream_requirements.map(h=>'<li>'+esc(h)+'</li>').join('')+'</ul><p>Approved source preparation can proceed now. These caption requirements apply before final video delivery.</p>':'')
   +(x.diagnostics?.length?'<h3>Findings on preserved takes</h3>'+x.diagnostics.map(d=>'<p>Applies to audio '+esc((d.audio_sha256||'see receipt').slice(0,20))+'…</p><ul>'+d.holds.map(h=>'<li>'+esc(h)+'</li>').join('')+'</ul><small>Evidence '+esc(d.reference.sha256)+'</small>').join(''):'')
   +(audio?'<p><b>Downloaded audio evidence</b><br><code>'+esc(audio.sha256)+'</code><br>Content approved: '+(evidence.content_approved===true?'yes':'no')+' · Render ready: '+(evidence.render_ready===true?'yes':'no')+'</p>':'')
   +(x.attempts?.length?'<h3>Preserved provider takes · '+x.attempts.length+'</h3>'+x.attempts.map(a=>'<p>'+esc(a.voice_name)+' · '+esc(pretty(a.stage))+'<br><small>'+esc(a.audio_ref?.sha256||a.plan_ref.sha256)+'</small></p>').join(''):'')
   +'<div class="manual-actions" id="nq-actions"></div><details><summary>Source and receipt paths</summary><pre>'+esc(JSON.stringify({source:x.source_ref,script:x.script_ref,approval:x.source_approval_ref,archive:x.archived_media_ref,evidence:x.evidence,attempts:x.attempts,diagnostics:x.diagnostics},null,2))+'</pre></details>'
   +'<details><summary>Preview assigned script</summary><pre id="nq-script">Open “Load script” to read the pinned source.</pre></details>';
  const add=(label,fn)=>{const b=document.createElement('button');b.textContent=label;b.onclick=fn;get('nq-actions').append(b)};
  if(x.script_ref){
   add('Load script',async()=>{try{const r=await fetch('/api/narration-script?id='+encodeURIComponent(x.id));if(!r.ok)throw Error('Source could not be verified');get('nq-script').textContent=await r.text();get('nq-script').parentElement.open=true}catch(e){get('nq-message').textContent=e.message}});
   add('Copy script path',()=>navigator.clipboard.writeText(x.script_ref.path).then(()=>get('nq-message').textContent='Copied pinned script path.'));
  }
  if(narrator?.voice_id)add('Copy narrator ID',()=>navigator.clipboard.writeText(narrator.voice_id).then(()=>get('nq-message').textContent='Copied '+narrator.voice_name+' voice ID.'));
  if(narrator?.catalog_url){const a=document.createElement('a');a.href=narrator.catalog_url;a.target='_blank';a.rel='noreferrer';a.textContent='Open voice catalog';get('nq-actions').append(a)}
  if(x.can_reserve)add('Reserve preparation',()=>run('reserve',x));
  if(x.stage==='RESERVED_FOR_PREPARATION')add('Release unused reservation',()=>run('release',x));
  if(x.stage==='PLANNED'&&x.reservation_token)add('Record attempt before Generate speech',()=>run('mark-attempt',x));
 }
 async function refresh(){
  const r=await fetch('/api/narration-queue');if(!r.ok)throw Error('Queue unavailable');data=await r.json();
  if(!host?.isConnected)return;
  const m=data.source_check;
  get('nq-summary').textContent=m.source_records+' sources · '+m.assignment_count+' saved edition assignments · '+m.verified_archive_videos+' preserved archive videos · '+m.verified_archive_french_editions+' preserved French audio editions';
  get('nq-provider').textContent='Required for future narration: ElevenLabs Creator through Chrome. Language and gender are saved per assignment. Existing recordings keep their historical provenance.';
  const next=data.next_eligible||data.next_preparation_candidate;
  get('nq-next').textContent=next?(data.next_eligible?'Next eligible preparation: ':'Next queued preparation: ')+String(next.seq).padStart(3,'0')+' · '+next.name+' · '+next.language+' / '+next.gender+(data.active_reservations.length?' · waiting for the active operator slot':''):'No new preparation eligible while a reservation or unresolved attempt holds the operator slot.';
  get('nq-next').onclick=()=>{if(next){selected=next.id;get('nq-message').textContent='';detail();rows()}};
  const current=get('nq-status').value;
  get('nq-status').innerHTML='<option value="">All progress states</option>'+Object.entries(data.counts).map(([s,n])=>'<option value="'+esc(s)+'">'+esc(pretty(s))+' ('+n+')</option>').join('');get('nq-status').value=current;
  get('nq-counts').textContent=Object.entries(data.counts).map(([s,n])=>n+' '+pretty(s)).join(' · ');
  if(!selected)selected=data.items.find(x=>x.evidence)?.id||next?.id||data.items[0]?.id;
  const separate=data.sequential_podcast;
  get('nq-sequential').textContent=separate?.takes?.length?'Separate sequential French podcast: '+separate.takes.map(t=>'episode '+t.seq+' · '+t.voice+' · '+pretty(t.stage||'pending')+' · file hash '+(t.file_verified?'verified':'unverified')).join('; ')+'. Excluded from the 999 GEN_333 assignments.':'Separate sequential French podcast is tracked outside this queue.';
  rows();detail();
 }
 window.renderNarrationQueue=async container=>{
  host=container;clearInterval(timer);
  container.innerHTML='<div id="narration-workspace"><h2>ElevenLabs narration queue</h2><p id="nq-provider"></p><p><a href="/sop.md" target="_blank">Read current SOP</a> · <a href="/narration-policy.json" target="_blank">Provider policy</a></p>'
   +'<p id="nq-summary"></p><button id="nq-next" class="pill"></button><p id="nq-counts" class="nq-small"></p>'
   +'<p>Reserve prepares a local operator task. This app never clicks Generate speech, buys credits, or starts a provider fallback. Review and publication require their own evidence.</p>'
   +'<div class="controls"><input id="nq-search" type="search" aria-label="Search narration assignments" placeholder="Search episode, name, language or progress…"><select id="nq-use" aria-label="Edition"><option value="">All editions</option><option value="original">Original video</option><option value="podcast">French podcast</option></select><select id="nq-language" aria-label="Narration language"><option value="">en + fr</option><option>en</option><option>fr</option></select><select id="nq-gender" aria-label="Narration gender"><option value="">All genders</option><option>female</option><option>male</option></select><select id="nq-status" aria-label="Narration progress"><option value="">All progress states</option></select></div>'
   +'<div class="manual-actions"><button id="nq-reconcile">Refresh saved intake receipts</button><span id="nq-match-count"></span></div><p id="nq-message" role="status"></p>'
   +'<div class="workspace"><div id="nq-rows"></div><aside id="nq-detail"></aside></div><p id="nq-sequential"></p></div>';
  ['nq-search','nq-use','nq-language','nq-gender','nq-status'].forEach(id=>get(id).oninput=()=>rows());
  get('nq-reconcile').onclick=()=>run('reconcile');
  get('nq-rows').onclick=ev=>{const b=ev.target.closest('button[data-id]');if(b){selected=b.dataset.id;get('nq-message').textContent='';detail();rows()}};
  try{await refresh()}catch(e){get('nq-message').textContent=e.message}
  timer=setInterval(()=>{if(!get('narration-workspace'))return clearInterval(timer);refresh().catch(()=>{})},20000);
 };
})();
