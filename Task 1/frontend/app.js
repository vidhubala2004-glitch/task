const API_BASE = window.API_BASE || '';
const $=s=>document.querySelector(s), app=$('#app');
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const inr=v=>v>=1e5?'\u20b9'+(v/1e5).toFixed(1)+'L':v>=1e3?'\u20b9'+Math.round(v/1e3)+'K':'\u20b9'+Math.round(v);
const SEG={quiet:'Went quiet',lapsed:'Lapsed',slipping:'Slipping',growing:'Growing',steady:'Steady',returning:'Returning',inactive:'No billing 6m'};
let CFG, state={bdm:localStorage.bdm||'', day:null, visit:null};
const api=(p,o)=>fetch(API_BASE+p,o).then(r=>{if(!r.ok)throw new Error('HTTP '+r.status);return r.json()});
function hav(a,b,c,d){const R=6371000,t=Math.PI/180,dp=(c-a)*t,dl=(d-b)*t,h=Math.sin(dp/2)**2+Math.cos(a*t)*Math.cos(c*t)*Math.sin(dl/2)**2;return 2*R*Math.asin(Math.sqrt(h))}
const chip=o=>`<span class="chip ${o.segment}">${SEG[o.segment]}</span>`;

// ---- offline queue: a BDM in a basement shop must not lose a visit ----
const queue=()=>JSON.parse(localStorage.queue||'[]');
function showSync(){const n=queue().length;$('#sync').textContent=n?`${n} to sync`:''}
async function flush(){
  for(const v of queue()){
    try{const r=await fetch(API_BASE+'/api/visits',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(v)});
      if(r.ok||r.status===400){localStorage.queue=JSON.stringify(queue().filter(x=>x.client_id!==v.client_id))}}catch(e){break}
  }showSync()}
addEventListener('online',flush);

async function boot(){
  try{
    CFG=await api('/api/config');
    route();
    flush();
  }catch(err){
    app.innerHTML=`<div class="card err"><b>Could not reach backend API</b><p class="mute">${esc(err.message)}. Set your Vercel backend URL in <code>config.js</code> (or start the local backend on port 8000).</p></div>`;
  }
}
addEventListener('hashchange',route);
function route(){
  if(!CFG) return;
  if(!state.bdm) return pick();
  const h=location.hash.slice(2).split('/');
  if(h[0]==='outlet') return outletPage(h[1]);
  if(h[0]==='visit') return visitPage(h[1]);
  if(h[0]==='all') return allPage();
  return weekPage();
}
function pick(){
  $('#ttl').textContent='Who are you?';
  app.innerHTML=`<div class="card"><label>Choose your name</label><select id="b"><option value="">Select...</option>${CFG.bdms.map(b=>`<option value="${b.code}">${esc(b.name)} - ${esc(b.territory)}</option>`).join('')}</select>
  <p class="mute">Prototype: no login. A real rollout would sign in with the phone number on the BDM record.</p></div>`;
  $('#b').onchange=e=>{if(e.target.value){state.bdm=localStorage.bdm=e.target.value;location.hash='#/';route()}};
}
async function weekPage(){
  const b=await api('/api/beat?bdm='+state.bdm);
  const days=['Mon','Tue','Wed','Thu','Fri'];
  const today=Math.min(Math.max(new Date().getDay()-1,0),4);
  if(state.day===null) state.day=today;
  const total=b.days.flat().length, done=b.days.flat().filter(o=>o.done).length;
  $('#ttl').textContent=`${b.bdm.name} - ${b.bdm.territory}`;
  app.innerHTML=`<div class="card"><div class="row"><div class="grow"><b>This week's beat</b><div class="mute">${done} of ${total} visits done. Billing as of ${esc(CFG.months.at(-1))}.</div></div>
  <button class="s" id="chg">Switch</button></div></div>
  <div class="tabs">${days.map((d,i)=>`<div class="tab ${i===state.day?'on':''}" data-i="${i}">${d} (${b.days[i].filter(o=>o.done).length}/${b.days[i].length})</div>`).join('')}</div>
  ${b.days[state.day].map((o,i)=>card(o,i+1)).join('')||'<p class="mute">Nothing planned.</p>'}
  <p class="mute">Shops are picked by what is most worth a visit (money at stake, how long since we spoke) and grouped by area so each day is one run. Don't agree? Open any shop from All shops.</p>`;
  document.querySelectorAll('.tab').forEach(t=>t.onclick=()=>{state.day=+t.dataset.i;weekPage()});
  $('#chg').onclick=()=>{state.bdm='';localStorage.bdm='';pick()};
}
const card=(o,n)=>`<a class="card oc ${o.done?'done':''}" href="#/outlet/${o.code}"><div class="row"><div class="grow"><b>${n?n+'. ':''}${esc(o.name)}</b> ${o.done?'<span class="tick">\u2713 visited</span>':''}
<div class="mute">${esc(o.town)} - ${esc(o.type)}</div></div>${chip(o)}</div><div style="margin-top:6px">${esc(o.headline)}</div>${o.why?`<div class="mute">${esc(o.why)}</div>`:''}</a>`;
async function allPage(){
  $('#ttl').textContent='All shops';
  const items=await api('/api/outlets?bdm='+state.bdm);
  app.innerHTML=`<a class="s" href="#/" style="display:block;margin-bottom:8px">\u2190 Back to beat</a><input id="q" placeholder="Search shop, owner or code"><div class="tabs" style="margin-top:8px"><div class="tab on" data-s="">All</div>${['quiet','slipping','lapsed','growing','steady','inactive'].map(s=>`<div class="tab" data-s="${s}">${SEG[s]}</div>`).join('')}</div><div id="list"></div>`;
  let seg='';const draw=()=>{const q=$('#q').value.toLowerCase();
    $('#list').innerHTML=items.filter(o=>(!seg||o.segment===seg)&&(o.name+o.owner+o.code).toLowerCase().includes(q)).slice(0,80).map(o=>card(o)).join('')};
  $('#q').oninput=draw;document.querySelectorAll('.tab').forEach(t=>t.onclick=()=>{document.querySelectorAll('.tab').forEach(x=>x.classList.remove('on'));t.classList.add('on');seg=t.dataset.s;draw()});draw();
}
async function outletPage(code){
  const o=await api('/api/outlet?code='+code);$('#ttl').textContent=o.name;
  const mx=Math.max(...o.series,1);
  app.innerHTML=`<a class="s" href="#/" style="display:block;margin-bottom:8px">\u2190 Back</a>
  <div class="card"><div class="row"><div class="grow"><b>${esc(o.name)}</b><div class="mute">${esc(o.owner)} - ${esc(o.town)} - ${esc(o.type)}</div></div>${chip(o)}</div>
  <div class="bars">${o.series.map((v,i)=>`<div><i style="height:${Math.round(v/mx*40)}px"></i>${esc(CFG.months[i].slice(5))}</div>`).join('')}</div>
  <div class="mute" style="margin-top:4px">Monthly billing, oldest to newest. Latest ${esc(CFG.months.at(-1))}: ${inr(o.series.at(-1))}</div></div>
  <div class="card"><b>Before you go in</b><ul class="b">${o.brief.map(x=>`<li>${esc(x)}</li>`).join('')}</ul></div>
  ${o.neighbours.length?`<div class="warn"><b>Shares a wall with:</b> ${o.neighbours.map(n=>esc(n.name)).join(', ')}. GPS cannot tell these apart, so you will be asked for the owner's confirmation code when you log this visit.</div>`:''}
  <div class="row" style="margin:10px 0">${o.has_phone?`<a class="s grow" id="call">Call owner</a>`:'<span class="mute grow">No valid phone on file</span>'}${o.lat?`<a class="s grow" target="_blank" href="https://www.google.com/maps/dir/?api=1&destination=${o.lat},${o.lng}">Directions</a>`:'<span class="mute grow">No location on file - your visit will add it</span>'}</div>
  <a class="p" href="#/visit/${o.code}">Start visit</a>`;
  if(o.has_phone) $('#call').onclick=()=>alert('Phone numbers open from the dialer. (Prototype: the number is deliberately not shown on screen.)');
}
let timerH;
async function visitPage(code){
  clearInterval(timerH);
  const o=await api('/api/outlet?code='+code), items=CFG.checklists.types[o.type]||[];
  const v=state.visit&&state.visit.outlet_code===code?state.visit:(state.visit={client_id:crypto.randomUUID?crypto.randomUUID():String(Date.now())+Math.random(),outlet_code:code,bdm_code:state.bdm,started_at:new Date().toISOString(),checklist:{},blocker:'',action:'',collected:'',order_value:'',next_visit:'',notes:'',owner_code:'',gps:null});
  $('#ttl').textContent='Visit - '+o.name;
  const needCode=o.neighbours.length>0||!o.lat;
  app.innerHTML=`<div class="card"><div class="row"><div class="grow"><b>${esc(o.name)}</b><div class="mute" id="gps">Getting location...</div></div><div class="timer" id="tm">0:00</div></div></div>
  <div class="card">${items.map(it=>`<div class="item" data-id="${it.id}"><div>${esc(it.text)}</div>${field(it,v)}</div>`).join('')}</div>
  ${needCode?`<div class="card"><label>Owner confirmation code - last 4 digits of the owner's phone (asked for because ${o.neighbours.length?'this shop shares a wall with another':'we have no map location for this shop'})</label><input id="oc" inputmode="numeric" maxlength="4" value="${esc(v.owner_code)}"></div>`:''}
  <div class="card"><label>Next visit (optional)</label><input type="date" id="nv" value="${esc(v.next_visit)}"><label>Notes (optional)</label><textarea id="nt" rows="2">${esc(v.notes)}</textarea></div>
  <button class="p" id="fin">Finish visit</button><p class="mute" id="msg"></p>`;
  const tick=()=>{const s=Math.floor((Date.now()-new Date(v.started_at))/1000);$('#tm').textContent=Math.floor(s/60)+':'+String(s%60).padStart(2,'0')};tick();timerH=setInterval(tick,1000);
  navigator.geolocation?.getCurrentPosition(p=>{v.gps={lat:p.coords.latitude,lng:p.coords.longitude,acc:p.coords.accuracy};
    const d=o.lat?Math.round(hav(v.gps.lat,v.gps.lng,o.lat,o.lng)):null;
    $('#gps').innerHTML=`Location captured (\u00b1${Math.round(p.coords.accuracy)} m)`+(d!==null?(d>150?` - <span class="bad">${d} m from the shop. Move closer or this will be flagged.</span>`:` - <span class="good">${d} m from the shop</span>`):'')},
    ()=>{$('#gps').innerHTML='<span class="bad">Location unavailable - turn on GPS or this visit will be flagged.</span>'},{enableHighAccuracy:true,timeout:15000});
  wire(items,v);$('#fin').onclick=()=>finish(o,items,v);
}
function field(it,v){
  const st=(v.checklist[it.id]||{}).status;
  const seg=`<div class="seg"><button class="d ${st==='done'?'on':''}" data-a="done">Done</button><button class="k ${st==='skip'?'on':''}" data-a="skip">Skipped</button></div>`;
  if(it.kind==='blocker') return `<select data-f="blocker"><option value="">Main reason...</option>${CFG.checklists.reasons.map(r=>`<option ${v.blocker===r?'selected':''}>${esc(r)}</option>`).join('')}</select>${seg}`;
  if(it.kind==='action') return `<input data-f="action" placeholder="e.g. priority stock of the new launch by Friday" value="${esc(v.action)}">${seg}`;
  if(it.kind==='money') return `<div class="row"><input data-f="collected" inputmode="numeric" placeholder="Collected \u20b9" value="${esc(v.collected)}"><input data-f="order_value" inputmode="numeric" placeholder="Next order \u20b9" value="${esc(v.order_value)}"></div>${seg}`;
  return seg;
}
function wire(items,v){
  document.querySelectorAll('.item').forEach(el=>{const id=el.dataset.id;
    el.querySelectorAll('.seg button').forEach(b=>b.onclick=()=>{v.checklist[id]={status:b.dataset.a};el.querySelectorAll('.seg button').forEach(x=>x.classList.toggle('on',x===b))});
    el.querySelectorAll('[data-f]').forEach(i=>i.oninput=()=>{v[i.dataset.f]=i.value;if(i.value&&!v.checklist[id]){v.checklist[id]={status:'done'};el.querySelector('.seg .d').classList.add('on')}})})}
async function finish(o,items,v){
  v.owner_code=$('#oc')?.value||'';v.next_visit=$('#nv').value;v.notes=$('#nt').value;
  const open=items.filter(i=>!v.checklist[i.id]);
  if(open.length){$('#msg').innerHTML=`<span class="bad">Mark each item Done or Skipped (${open.length} left).</span>`;return}
  const body={...v,ended_at:new Date().toISOString(),lat:v.gps?.lat,lng:v.gps?.lng,acc:v.gps?.acc};delete body.gps;
  clearInterval(timerH);
  localStorage.queue=JSON.stringify([...queue(),body]);state.visit=null;showSync();await flush();
  location.hash='#/';
}
boot();
