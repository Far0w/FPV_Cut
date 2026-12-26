'use strict';
// Trick names stay local, including user additions. A dialog edits a draft.
function make(tag,cls='',text=''){
  const node=document.createElement(tag);node.className=cls;node.textContent=text;return node
}
function action(text,fn){
  const button=make('button','',text);button.type='button';button.disabled=busy;button.onclick=fn;return button
}
const tagKey=t=>t.trim().replace(/\s+/g,' ').toLowerCase();
const isCrash=clip=>clip.tags?.some(t=>tagKey(t)==='crash');
let tricks=[],draftTags=[],browse=false;
const tagInput=el('tagInput');
function addChips(parent,tags){
  if(!tags?.length)return;
  const row=make('div','chips');
  for(const name of tags)row.append(make('span',tagKey(name)==='crash'?'chip crash':'chip',name));
  parent.append(row)
}
function tagNames(){
  const unique=new Map();
  for(const tag of [...tricks,...state.clips.flatMap(c=>c.tags||[])])
    if(!unique.has(tagKey(tag)))unique.set(tagKey(tag),tag);
  return unique
}
function startTags(clip){
  draftTags=[...(clip.tags||[])];tagInput.value='';browse=false;showTags()
}
function showTags(){
  const chips=el('draftTags'),choices=el('tagChoices');
  chips.replaceChildren();choices.replaceChildren();
  el('browseTags').setAttribute('aria-expanded',String(browse));
  el('browseTags').textContent=browse?'Hide list':'All tricks';
  const used=draftTags.map(tagKey);
  for(const [i,t] of draftTags.entries()){
    const btn=action(t+' ×',()=>{draftTags.splice(i,1);showTags()});
    btn.className='chip'+(tagKey(t)==='crash'?' crash':'');
    btn.setAttribute('aria-label','Remove '+t);
    if(editing?.suggestion&&tagKey(t)==='crash')btn.disabled=true;
    chips.append(btn)
  }
  const q=tagKey(tagInput.value);
  if(!browse&&!q)return;
  const options=[...tagNames()].filter(([k])=>k.includes(q)&&!used.includes(k));
  for(const [,name] of options.slice(0,browse?undefined:7)){
    choices.append(action(name,()=>addTag(name)))
  }
}
function addTag(raw){
  const key=tagKey(raw);
  if(!key){browse=true;showTags();tagInput.focus();return}
  const name=tagNames().get(key)||raw.trim().replace(/\s+/g,' ');
  if(!draftTags.some(t=>tagKey(t)===key))draftTags.push(name);
  tagInput.value='';showTags();tagInput.focus()
}
tagInput.oninput=showTags;
tagInput.onkeydown=event=>{
  if(event.key==='Enter'&&!event.isComposing){
    event.preventDefault();addTag(tagInput.value)
  }
};
el('tagAdd').onclick=()=>addTag(tagInput.value);
el('browseTags').onclick=()=>{browse=!browse;showTags()};
async function saveNewTags(tags){
  if(tags.every(t=>tricks.some(name=>tagKey(t)===tagKey(name))))return;
  try{tricks=(await post('remember-tags',{tags})).tags}
  catch(err){tell('Moment kept. Could not store custom tags for other projects. '+err.message,true)}
}

// Serial background scans keep marking responsive. A foreground planner
// joins the same request if its source is already being processed.
const hits=new Map(),scanRequests=new Map(),scanErrors=new Map();
function pendingHits(){
  return [...hits.values()].flat().filter(h=>!state.crashReviews[h.id]&&
    !state.clips.some(c=>c.name===h.name&&isCrash(c)&&Math.abs(c.t-h.t)<1))
}
async function scanOne(name){
  if(scanned.has(name))return;
  if(scanRequests.has(name))return scanRequests.get(name);
  const job=post('motion',{name}).then(result=>{
    scanned.set(name,result.blackouts);moving.set(name,result.moving);
    hits.set(name,result.crashes.map(h=>({...h,name})));scanErrors.delete(name)
  }).catch(err=>{scanErrors.set(name,err.message);throw err})
    .finally(()=>{scanRequests.delete(name);drawCrashes();drawTimeline();musicHint();shortButtons()});
  scanRequests.set(name,job);
  if(current()?.name===name)drawCrashes();
  return job
}
async function scanImported(){
  drawCrashes();
  for(const {name} of videos){
    try{await scanOne(name)}catch(err){/* Report each failed source in Crash review. */}
  }
}
function reviewCrash(hit){
  openMoment({name:hit.name,label:'Crash',t:hit.t,rating:3,before:2,after:2,
              tags:['Crash'],suggestion:hit.id})
}
function decideCrash(hit,decision){
  if(busy)return;
  state.crashReviews[hit.id]=decision;
  if(decision==='confirmed'){
    state.clips.push({name:hit.name,label:'Crash',t:hit.t,rating:3,before:2,after:2,tags:['Crash']});
    changed();tell('Crash confirmed · '+hit.name+' · '+time(hit.t))
  }else{
    remember();drawCrashes();drawTimeline();shortButtons()
  }
}
function drawCrashes(){
  if(!videos.length)return;
  const pending=pendingHits(),done=scanned.size+scanErrors.size;
  const progress=(done<videos.length?'Scanning for crashes · ':'Crash scan complete · ')+done+' / '+videos.length+
    (scanErrors.size?' · '+scanErrors.size+' failed':'');
  el('setupScan').textContent=progress+' · '+pending.length+' to review in Mark footage';
  const flight=current();
  const list=el('crashList');list.replaceChildren();
  el('crashPanel').hidden=flight?.kind!=='video';
  if(el('crashPanel').hidden)return;
  const name=flight.name;
  const local=pending.filter(h=>h.name===name);
  const failed=scanErrors.has(name);
  el('crashNav').textContent=failed?'Scan failed':!scanned.has(name)?
    (scanRequests.has(name)?'Scanning…':'Queued'):local.length?local.length+' to review':'No pending suggestions';
  el('scanStatus').textContent=name+' · Only confirmed suggestions create markers.';
  for(const h of local){
    const row=make('div','entry'),label=make('span','marker-title');
    const seek=action(time(h.t)+' · '+h.confidence+' confidence',()=>jumpToMarker(h.t));
    seek.className='seekMarker';label.append(seek);
    label.append(make('small','','Stopped '+h.stopped+' s'));
    row.append(label,action('▶ Review',()=>reviewCrash(h)),action('Confirm',()=>decideCrash(h,'confirmed')),
               action('Ignore',()=>decideCrash(h,'ignored')));
    list.append(row)
  }
  if(failed){
    const message=scanErrors.get(name);
    const row=make('div','entry');
    row.append(make('span','marker-title error',name+' · '+message),
      action('Retry',async()=>{try{await scanOne(name)}catch(err){drawCrashes()}}));
    list.append(row)
  }
  el('resetIgnored').hidden=!ignoredHere().length;
  el('resetIgnored').disabled=busy
}
function ignoredHere(){
  return (hits.get(current()?.name)||[]).filter(hit=>state.crashReviews[hit.id]==='ignored')
}
el('resetIgnored').onclick=()=>{
  for(const hit of ignoredHere())delete state.crashReviews[hit.id];
  remember();drawCrashes();drawTimeline();shortButtons()
};

// An independent workspace. The client never supplies render segments.
const shortVideo=el('shortVideo'),shortPanel=el('shortWorkspace');
const toggles=['diversity','avoidReuse','includeCrashes'];
let batch=null,chosen=0;
function shortButtons(){
  for(const id of ['longEdit','shortCount','shortDuration',...toggles])el(id).disabled=busy;
  el('toShorts').disabled=busy;
  el('shorts').disabled=el('previewShort').disabled=busy||!batch||!!formatError;
  for(const button of el('shortList').children)button.disabled=busy;
  const eligible=state.clips.filter(c=>c.rating>=3&&c.sync!==false&&(state.shortOptions.includeCrashes||!isCrash(c)));
  const canPlan=eligible.length&&state.beats.length;
  el('buildShorts').disabled=busy||!canPlan;
  const count=pendingHits().length;
  el('shortInput').textContent=(!eligible.length?'Mark a synced 3–5★ moment outside a crash.':
    !state.beats.length?'Mark at least one music accent.':
    eligible.length+' synced candidate(s) · '+state.beats.filter(b=>b.rating>=4).length+' strong accents')+
    (videos.length>scanned.size+scanErrors.size?' · Crash scan in progress.':'')+
    (count?' · '+count+' possible crash(es) pending review. Unconfirmed suggestions do not exclude footage.':'')+
    (formatError?' · '+formatError:'')
}
function leaveShorts(){shortVideo.pause();shortPanel.hidden=true}
function showShorts(){
  source.pause();el('result').pause();
  el('editor').hidden=el('montage').hidden=el('setup').hidden=true;
  shortPanel.hidden=false;
  el('shortCount').value=state.shortOptions.count;
  el('shortDuration').value=state.shortOptions.duration;
  for(const id of toggles)el(id).checked=state.shortOptions[id];
  tell('');shortButtons();window.scrollTo(0,0)
}
el('toShorts').onclick=showShorts;

function clearVideo(){
  shortVideo.pause();shortVideo.removeAttribute('src');shortVideo.load();shortVideo.hidden=true;
  el('previewHint').textContent='Preview uses available playback copies. Export always uses the originals.'
}
function resetBatch(){
  batch=null;clearVideo();
  el('shortResults').hidden=el('shortReview').hidden=el('shortDownload').hidden=true;
  el('shortEmpty').hidden=false;
  el('shortMessage').textContent=el('batchInfo').textContent='';
  el('shortList').replaceChildren();el('shortSequence').replaceChildren()
}
function shortSettings(){
  resetBatch();
  const options=state.shortOptions;
  options.count=Number(el('shortCount').value);
  if(el('shortDuration').checkValidity())options.duration=el('shortDuration').valueAsNumber;
  for(const id of toggles)options[id]=el(id).checked;
  remember();shortButtons()
}
for(const id of ['shortCount','shortDuration',...toggles])el(id).oninput=shortSettings;
const durationText=plan=>Number((plan.frames/plan.fps).toFixed(2))+' s';
const musicRange=plan=>time(plan.start/plan.fps)+' – '+time((plan.start+plan.frames)/plan.fps);
const shortName=i=>'Short '+String(i+1).padStart(2,'0');
function selectShort(i){
  chosen=i;clearVideo();
  const plan=batch.plans[i];
  [...el('shortList').children].forEach((b,j)=>b.setAttribute('aria-pressed',String(i===j)));
  el('shortReview').hidden=false;el('shortEmpty').hidden=true;
  el('shortTitle').textContent=shortName(i)+' · '+durationText(plan);
  el('shortMusic').textContent=state.music+' · '+musicRange(plan);
  el('shortWarning').hidden=!plan.warnings.length;
  el('shortWarning').textContent=plan.warnings.join(' · ');
  const sequence=el('shortSequence');sequence.replaceChildren();
  const pairByClip=new Map(plan.pairs.map(p=>[p.clip,p]));
  let cursor=0;
  plan.segments.forEach(([name,offset,size],k)=>{
    const index=plan.order[k],clip=index===null?null:state.clips[index],beat=pairByClip.get(index);
    const row=make('div','entry'),label=make('span','marker-title',clip?clipTitle(clip):'Auto cut');
    row.dataset.start=cursor/plan.fps;row.dataset.stop=(cursor+size)/plan.fps;
    const info=[name,time(offset/plan.fps)+' – '+time((offset+size)/plan.fps)];
    if(beat)info.push('Accent '+time(beat.beat)+' · '+beat.rating+'★');
    else if(clip)info.push(clip.sync===false?'Free shot':'Extra moment');
    if(plan.shared.includes(index))info.push('Shared');
    label.append(make('small','',info.join(' · ')));
    addChips(label,clip?.tags);
    row.append(make('span','stamp',time(cursor/plan.fps)),label,make('span','starsText',clip?clip.rating+'★':''));
    sequence.append(row);cursor+=size
  });
  const marked=plan.order.filter(n=>n!==null);
  el('shortStats').textContent=marked.length+' moments · '+plan.pairs.length+' synced · '+plan.average+'★ avg.'
}
shortVideo.ontimeupdate=()=>{
  for(const row of el('shortSequence').children)
    row.classList.toggle('active',!shortVideo.hidden&&shortVideo.currentTime>=+row.dataset.start&&shortVideo.currentTime<+row.dataset.stop)
};
el('buildShorts').onclick=()=>{
  if(!el('shortDuration').reportValidity())return;
  resetBatch();
  return work('Matching moments with music…',async()=>{
    el('batchInfo').textContent='Checking motion and building sequences…';
    try{batch=await post('plan-shorts',state)}
    catch(err){el('batchInfo').textContent=err.message;throw err}
    const notes=Object.entries(batch.excluded).map(([reason,n])=>n+' '+reason);
    el('batchInfo').textContent=notes.length?'Skipped · '+notes.join(' · '):'';
    el('shortResults').hidden=false;
    el('shorts').textContent='Export '+batch.plans.length+(batch.plans.length===1?' short':' shorts');
    batch.plans.forEach((plan,i)=>{
      const button=action('',()=>selectShort(i)),heading=make('span','bar',shortName(i)+' · '+durationText(plan));
      const flag=plan.warnings.length;
      heading.append(make('span','quality'+(flag?' caution':''),flag?'Review':'Ready'));
      button.append(heading,make('small','',plan.average+'★ · '+musicRange(plan)));
      el('shortList').append(button)
    });
    selectShort(0);tell('Shorts ready for review.')
  })
};
el('previewShort').onclick=()=>work('Rendering short preview…',async()=>{
  clearVideo();
  el('previewHint').textContent='Rendering preview…';
  const result=await post('preview-short',{...state,batchId:batch.id,index:chosen}).catch(err=>{el('previewHint').textContent=err.message;throw err});
  shortVideo.hidden=false;shortVideo.src=result.file;
  el('previewHint').textContent='Playback copies · '+result.copies+' / '+result.sources+' sources. Remaining shots use originals.';
  tell('Preview ready.');shortVideo.play().catch(()=>tell('Preview ready. Press Play.'))
});
el('shorts').onclick=()=>work('Exporting shorts from the originals…',async()=>{
  shortVideo.pause();
  el('shortMessage').textContent='Exporting from original footage…';
  const result=await post('shorts',{...state,batchId:batch.id})
    .catch(err=>{el('shortMessage').textContent=err.message;throw err});
  const link=el('shortDownload');
  link.href=result.file;link.download=doc?doc.name+' - Shorts.zip':'fpv-shorts.zip';link.hidden=false;
  el('shortMessage').textContent=result.saved?result.saved.join('\n'):'Your ZIP is ready.';
  if(!result.saved)link.click();
  tell(result.saved?'Shorts saved in your project.':'Export complete.')
});
