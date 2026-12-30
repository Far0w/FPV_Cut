'use strict';
// Trick names stay local, including user additions. A dialog edits a draft.
function make(tag,cls='',text=''){
  const node=document.createElement(tag);node.className=cls;node.textContent=text;return node
}
function action(text,fn){
  const button=make('button','',text);button.type='button';button.disabled=busy;button.onclick=fn;return button
}
const tagKey=t=>t.trim().replace(/\s+/g,' ').toLowerCase();
const isHook=clip=>clip.tags?.some(t=>tagKey(t)==='hook');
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
const cacheStatus=new Map();
// Energy of each flight every half second, from 1 to 5 like the music.
const flightLevels=new Map();
function suggestedEnergy(clip){
  const levels=flightLevels.get(clip.name);
  return levels?levels[Math.min(levels.length-1,Math.floor((Math.round(clip.t*30)+7)/15))]:0
}
const energyOf=clip=>clip.energy||suggestedEnergy(clip);
function energyTag(clip){
  const level=energyOf(clip),tag=make('span','energyTag',level?musicStep.names[level]:'…');
  tag.title=level?'Energy · '+(clip.energy?'set by you':'suggested from the movement')+'. Change it in Identify.':'Energy · waiting for the analysis of this flight';
  tag.style.setProperty('--level',level?musicStep.colors[level]:'#777');return tag
}
// This player may not decode the videos of HDZero. Then every flight needs a copy.
const needsCopies=!source.canPlayType('video/mp4; codecs="hvc1.1.6.L120.90"');
async function scanOne(name,force=false){
  if(scanned.has(name))return;
  if(scanRequests.has(name))return scanRequests.get(name);
  const job=post('motion',{name,force,copy:needsCopies}).then(result=>{
    const item=videos.find(v=>v.name===name);
    if(!item)return;
    if(result.copy&&!proxyFiles.has(name))useCopy(item,result.copy);
    flightLevels.set(name,result.levels);
    cacheStatus.set(name,result.cache);
    scanned.set(name,result.blackouts);moving.set(name,result.moving);
    hits.set(name,result.crashes.map(h=>({...h,name})));scanErrors.delete(name)
  }).catch(err=>{if(videos.some(v=>v.name===name))scanErrors.set(name,err.message);throw err})
    .finally(()=>{
      scanRequests.delete(name);drawCrashes();drawTimeline();musicHint();shortButtons();
      if(!el('editor').hidden&&!busy&&current()?.name===name)draw()
    });
  scanRequests.set(name,job);
  if(current()?.name===name)drawCrashes();
  return job
}
async function scanImported(){
  drawCrashes();
  // The flight on screen first, then the others in their order.
  const waiting=name=>videos.some(v=>v.name===name)&&!scanned.has(name)&&!scanErrors.has(name);
  for(;;){
    const shown=current()?.name,name=waiting(shown)?shown:videos.find(v=>waiting(v.name))?.name;
    if(!name)return;
    try{await scanOne(name)}catch(err){/* Report each failed source in Crash review. */}
  }
}
el('rescanFlight').onclick=()=>work('Reanalysing this flight…',async()=>{
  const name=current().name;
  scanned.delete(name);cacheStatus.delete(name);moving.delete(name);hits.delete(name);flightLevels.delete(name);
  invalidate();usePlan(null);
  await scanOne(name,true);refreshPlan();tell('Motion analysis updated · '+name)
});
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
  el('setupScan').textContent=progress+' · '+[...cacheStatus.values()].filter(v=>v==='Loaded from disk').length+' cached'+' · '+pending.length+' to review in ◎ Moments, Crashes';
  if(queueMode)drawQueuePage();
  const flight=current();
  const list=el('crashList');list.replaceChildren();
  el('crashPanel').hidden=flight?.kind!=='video';
  if(el('crashPanel').hidden)return;
  const name=flight.name;
  const local=pending.filter(h=>h.name===name);
  el('analysisStatus').textContent='Motion · '+(cacheStatus.get(name)||'Waiting for analysis');
  el('rescanFlight').disabled=busy||scanRequests.has(name);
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
      action('Retry',async()=>{try{await scanOne(name,true)}catch(err){drawCrashes()}}));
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
const toggles=['loop','speed','follow','diversity','avoidReuse','includeCrashes'];
let previewing=false,batch=null,chosen=0,renderKind='full';
const showPace=()=>{el('paceName').textContent=musicStep.paceText();el('follow').disabled=el('loop').disabled=busy||el('pace').value==='1'};
function shortButtons(){
  for(const id of ['longEdit','shortCount','shortDuration','shortStructure','pace','shortFlights','slow','slowLevel','zoom','zoomLevel','contrast','glitch','glitchLevel','title','series','episode','colour','hookText','shortsToReview','judgeStart','effectsToRender','effectsBuild','effectShort','toRender','renderFullTab','renderShortsTab','renderBuild','backToFull','openWith','oneStructure','undoSwaps',...toggles])el(id).disabled=busy;
  el('toShorts').disabled=busy;
  el('shorts').disabled=el('previewShort').disabled=busy||!batch||!!formatError;
  for(const control of [...el('shortList').children,...el('renderList').querySelectorAll('button,input'),...shortPanel.querySelectorAll('.shotTools button')])control.disabled=busy;
  if(!el('renderPage').hidden)drawRender();
  if(!el('effectsPage').hidden)drawEffects();
  judge.draw();
  if(el('pace').value==='1')el('follow').disabled=el('loop').disabled=true;
  el('previewAll').disabled=busy&&!previewing||!batch||!!formatError;
  drawSeek();
  layoutButtons();
  const eligible=state.clips.filter(c=>(c.rating>=3||isFiller(c))&&c.sync!==false&&(state.shortOptions.includeCrashes||!isCrash(c)));
  // From the second pace up, the hits of the track are enough.
  const paced=state.shortOptions.pace>1,canPlan=eligible.length&&(state.beats.length||paced&&state.music);
  el('buildShorts').disabled=busy||!canPlan;
  const count=pendingHits().length;
  el('shortInput').textContent=(!eligible.length?'Mark a synced 3–5★ moment outside a crash.':
    !canPlan?'Choose your music in 02 Music'+(paced?'.':' and mark at least one accent.'):
    eligible.length+' synced candidate(s) · '+(eligible.some(isFiller)?eligible.filter(isFiller).length+' filler · ':'')+(state.shortOptions.structure==='impact'?eligible.filter(isHook).length+' tagged Hook · ':'')+state.beats.length+' music accent(s)'+(state.beats.length?'':'. The music alone sets the cuts.'))+
    (videos.length>scanned.size+scanErrors.size?' · Crash scan in progress.':'')+
    (count?' · '+count+' possible crash(es) pending review. Unconfirmed suggestions do not exclude footage.':'')+
    (formatError?' · '+formatError:'')
}
function leaveShorts(){judge.leave();musicStep.leave();shortVideo.pause();shortPanel.hidden=el('effectsPage').hidden=el('renderPage').hidden=true}
// One player serves steps 3, 5 and 6, so a preview follows from one to the other.
const placeScreen=slot=>{const screen=el('shortScreen');if(screen.parentElement!==el(slot)){shortVideo.pause();el(slot).append(screen)}};
function fillSettings(){
  el('shortCount').value=state.shortOptions.count;
  el('shortDuration').value=state.shortOptions.duration;showMargin();
  el('shortStructure').value=state.shortOptions.structure;
  for(const id of toggles)el(id).checked=state.shortOptions[id];
  el('pace').value=state.shortOptions.pace;showPace();el('shortFlights').checked=state.allFlights
}
function showShorts(){
  judge.leave();source.pause();el('result').pause();musicStep.leave();el('paceHome').append(el('paceTools'));
  el('editor').hidden=el('montage').hidden=el('setup').hidden=el('effectsPage').hidden=el('renderPage').hidden=true;
  shortPanel.hidden=false;placeScreen('screenEdit');
  fillSettings();
  drawLayouts();showShortFormat();
  if(batch&&!composition)loadComposition();
  tell('');buttons();window.scrollTo(0,0)
}
el('toShorts').onclick=el('renderBuild').onclick=el('effectsBuild').onclick=showShorts;

// Step 5: effects on the tricks. They never move a cut, so no short is rebuilt.
const LOOKS=['slow','zoom','glitch','contrast','title'];
function showEffects(){
  if(busy)return;
  leaveQueue();leaveShorts();source.pause();el('result').pause();
  el('editor').hidden=el('montage').hidden=el('setup').hidden=true;
  el('effectsPage').hidden=false;placeScreen('screenEffects');
  for(const id of LOOKS)el(id).checked=state.shortOptions[id];
  drawSeries();tell('');window.scrollTo(0,0);draw();
  if(batch){drawLayouts();if(!composition)loadComposition()}else resume()
}
function drawEffects(){
  el('effectsEmpty').hidden=!!batch;el('effectsWork').hidden=!batch;
  if(!batch)return;
  const list=el('effectShort');
  if(list.options.length!==batch.plans.length)list.replaceChildren(...batch.plans.map((plan,i)=>new Option(shortName(i),String(i))));
  list.value=String(chosen);
  const slowed=composition?.slowed;
  el('slowInfo').textContent=!state.shortOptions.slow||!slowed?'':slowed.length?'In '+shortName(chosen)+' · at '+slowed.map(t=>time(t/30)).join(', '):
    'No trick of '+shortName(chosen)+' fits. Raise the energy of a trick in Identify to slow it.'
}
el('goEffects').onclick=showEffects;
el('effectShort').onchange=()=>selectShort(Number(el('effectShort').value));

// Step 6: the look of the shorts, and every export.
function showRender(kind){
  if(busy)return;
  renderKind=kind;leaveQueue();leaveShorts();
  source.pause();el('result').pause();
  const planned=!el('montage').hidden;
  el('editor').hidden=el('montage').hidden=el('setup').hidden=true;
  el('renderPage').hidden=false;placeScreen('screenRender');
  for(const id of LOOKS)el(id).checked=state.shortOptions[id];
  drawSeries();
  drawLayouts();showShortFormat();tell('');window.scrollTo(0,0);draw();
  if(kind==='full'){if(!planned&&state.clips.length&&state.beats.length)return loadPlan()}
  else if(!batch)return resume();
  else if(!composition)loadComposition()
}
function drawRender(){
  const full=renderKind==='full';
  el('renderFull').hidden=!full;el('renderEmpty').hidden=full||!!batch;el('renderShorts').hidden=full||!batch;
  el('renderFullTab').setAttribute('aria-pressed',String(full));el('renderShortsTab').setAttribute('aria-pressed',String(!full));
  el('renderFullInfo').textContent=cutPlan?.error||(cutPlan?.frames?cutPlan.segments.length+' shots · '+time(cutPlan.frames/cutPlan.fps):
    'Mark a moment in ◎ Moments and an accent in 02 Music first.');
  el('renderFullInfo').classList.toggle('error',!!cutPlan?.error)
}
el('goRender').onclick=()=>{
  if(!el('renderPage').hidden)return;
  // Render what was on screen. Coming from an earlier step, shorts go first.
  return showRender(!shortPanel.hidden||!el('effectsPage').hidden||judge.visible()||batch&&el('montage').hidden?'shorts':'full')
};
el('toRender').onclick=el('renderFullTab').onclick=()=>showRender('full');
el('effectsToRender').onclick=el('renderShortsTab').onclick=()=>showRender('shorts');
for(const id of LOOKS)el(id).onchange=()=>{
  state.shortOptions[id]=el(id).checked;drawSeries();if(batch)drawFiles();previews.clear();exportOutdated();
  if(batch)showVersion()
};
el('shortFlights').onchange=()=>{state.allFlights=el('shortFlights').checked;changed()};

// The times of the sequence are links while a preview is on screen.
function drawSeek(){
  for(const button of document.querySelectorAll('#shortSequence .seekMarker,#outerShots .seekMarker'))button.disabled=busy||shortVideo.hidden;
  if(batch&&document.activeElement!==el('hookText'))drawTexts()
}
function clearVideo(){
  shortVideo.pause();shortVideo.removeAttribute('src');shortVideo.load();shortVideo.hidden=true;drawZones();drawSeek();
  el('previewHint').textContent='Preview uses available playback copies. Export always uses the originals.'
}
function resetBatch(){
  batch=null;composition=null;previews.clear();judge.forget();clearVideo();
  el('shortResults').hidden=el('shortReview').hidden=el('shortDownload').hidden=true;
  el('shortEmpty').hidden=false;
  el('shortMessage').textContent=el('batchInfo').textContent='';
  el('shortList').replaceChildren();el('effectShort').replaceChildren();el('renderList').replaceChildren();el('shortSequence').replaceChildren()
}
function shortSettings(){
  resetBatch();
  const options=state.shortOptions;
  if(el('shortCount').checkValidity())options.count=el('shortCount').valueAsNumber;
  if(el('shortDuration').checkValidity())options.duration=el('shortDuration').valueAsNumber;
  options.structure=el('shortStructure').value;
  options.pace=Number(el('pace').value);
  for(const id of toggles)options[id]=el(id).checked;
  showPace();
  showMargin();
  remember();shortButtons();musicStep.draw()
}
for(const id of ['shortCount','shortDuration','shortStructure',...toggles])el(id).oninput=shortSettings;
el('pace').oninput=showPace;el('pace').onchange=shortSettings;
function showMargin(){
  const margin=Math.min(3,.15*state.shortOptions.duration);
  el('shortMargin').textContent='±'+Number(margin.toFixed(1))+' s'
}
const durationText=plan=>Number((plan.frames/plan.fps).toFixed(2))+' s';
const musicRange=plan=>time(plan.start/plan.fps)+' – '+time((plan.start+plan.frames)/plan.fps);
const shortName=i=>'Short '+String(i+1).padStart(2,'0');
function selectShort(i,at=0){
  chosen=i;showVersion(at);
  const plan=batch.plans[i];
  [...el('shortList').children].forEach((b,j)=>b.setAttribute('aria-pressed',String(i===j)));
  drawTexts();drawFiles();el('renderTitle').textContent=shortName(i)+' · '+durationText(plan);
  el('shortReview').hidden=false;el('shortEmpty').hidden=true;
  el('shortTitle').textContent=shortName(i)+' · '+durationText(plan);
  el('shortMusic').textContent=state.music+' · '+musicRange(plan)+(batch.tempo?' · about '+batch.tempo+' BPM':'')+(plan.loop===undefined?'':' · loops'+(plan.loop?' after '+(plan.loop%4?plan.loop+' beats':plan.loop/4+' bars'):', picture only: no steady beat here'))+
    (plan.drops?.length?' · rises at '+plan.drops.map(t=>time(t/plan.fps)).join(', '):'')+
    (plan.falls?.length?' · falls at '+plan.falls.map(t=>time(t/plan.fps)).join(', '):'');
  el('shortWarning').hidden=!plan.warnings.length;
  el('shortWarning').textContent=plan.warnings.join(' · ');
  const sequence=el('shortSequence');sequence.replaceChildren();
  const pairByClip=new Map(plan.pairs.map(p=>[p.clip,p]));
  let cursor=0;
  el('shortEdit').hidden=!!batch.round;if(!batch.round)drawOpening(plan);
  plan.segments.forEach(([name,offset,size],k)=>{
    const index=plan.order[k],clip=index===null?null:state.clips[index],beat=pairByClip.get(index);
    const row=make('div','entry'),label=make('span','marker-title',clip?clipTitle(clip):'Auto cut');
    row.dataset.start=cursor/plan.fps;row.dataset.stop=(cursor+size)/plan.fps;
    const used=plan.sources[k][2],info=[name,time(offset/plan.fps)+' – '+time((offset+used)/plan.fps)];
    if(plan.energy)info.push(musicStep.nameAt(plan.energy[k])+' music');
    if(used>size*1.05)info.push('×'+(used/size).toFixed(1));
    if(beat)info.push(beat.rating?'Accent '+time(beat.beat):'On the beat');
    else if(clip)info.push(clip.sync===false?'Free shot':'Extra moment');
    if(plan.shifts?.[k])info.push('Shifted '+(plan.shifts[k]>0?'+':'−')+(Math.abs(plan.shifts[k])/30).toFixed(1)+' s');
    if(plan.shared.includes(index))info.push('Shared');
    if(index!==null&&index===plan.opening)info.push('Opening');
    // Both ends of a loop are one shot: another passage would break it.
    const joined=plan.loop!==undefined&&(k===0||k===plan.segments.length-1);
    if(joined&&!clip)info.push(k?'Leads back to the start':'Goes on from the end');
    label.append(make('small','',info.join(' · ')));
    addChips(label,clip?.tags);
    if(clip)label.append(energyTag(clip));
    if(!clip&&!batch.round){
      const tools=make('span','bar shotTools');
      const swap=action('Replace',()=>reviseShort({swaps:[...(shortEdit().swaps||[]),[name,offset-(plan.shifts?.[k]||0),size]]},'Finding another passage…'));
      swap.title='Another passage of the same length, in this short only';
      const drop=action('Exclude',()=>excludeShot(name,offset,used));
      drop.title='Never use this passage again, in shorts or in the long edit';
      if(!joined)tools.append(swap);tools.append(drop);label.append(tools)
    }
    const seek=action(time(cursor/plan.fps),()=>{shortVideo.currentTime=+row.dataset.start});
    seek.className='stamp seekMarker';seek.title='Show in the preview';
    row.append(seek,label,make('span','starsText',clip?clip.rating+'★':''));
    sequence.append(row);cursor+=size
  });
  const marked=plan.order.filter(n=>n!==null);
  const undo=el('undoSwaps');undo.hidden=!plan.replaced;
  if(plan.exhausted)tell('No other moving passage of this length is left. Cut kept.',true);
  el('shortStats').textContent=marked.length+' moments · '+plan.pairs.length+' synced · '+plan.average+'★ avg.'
}
shortVideo.ontimeupdate=()=>{
  for(const row of document.querySelectorAll('#shortSequence .entry,#outerShots .entry'))
    row.classList.toggle('active',!shortVideo.hidden&&shortVideo.currentTime>=+row.dataset.start&&shortVideo.currentTime<+row.dataset.stop)
};
function drawShortList(){
  el('shortList').replaceChildren();
  const count=batch.plans.length,copies=batch.plans.filter(p=>p.variant!=null).length;
  el('batchVariety').textContent=batch.round?'Round '+(batch.round+1)+' of your review. Build shorts starts again from drafts, and keeps this round in 04 Review.':count<2?'':count+' shorts · '+(copies?count-copies+' different main tricks. Mark more 4–5★ moments for more variety.':'each with its own main trick.');
  batch.plans.forEach((plan,i)=>{
    const button=action('',()=>selectShort(i)),heading=make('span','bar',shortName(i)+' · '+durationText(plan));
    const flag=plan.warnings.length;
    heading.append(make('span','quality'+(flag?' caution':''),flag?'Review':'Ready'));
    button.append(heading,make('small','',(plan.variant==null?'':'Variant of '+shortName(plan.variant)+' · ')+plan.average+'★ · '+musicRange(plan)));
    el('shortList').append(button)
  })
}
// Changes to one short. The rest of the batch keeps its sequences.
const shortEdit=()=>state.compositions[batch.plans[chosen].key]||{};
const clipPlace=clip=>({name:clip.name,t:clip.t});
const samePlace=(clip,place)=>!!place&&clip.name===place.name&&Math.round(clip.t*30)===Math.round(place.t*30);
const clipOption=(clip,i)=>new Option(clipTitle(clip)+(clip.tags?.length?' · '+clip.tags.join(', '):'')+' · '+clip.rating+'★ · '+clip.name+(clip.label?' '+time(clip.t):''),String(i));
function drawOpening(plan){
  const edit=state.compositions[plan.key]||{},list=el('openWith');
  const structure=edit.structure||state.shortOptions.structure;
  list.replaceChildren(new Option(structure==='impact'?'Automatic · Hook tags first':'Automatic',''));
  state.clips.forEach((clip,i)=>{
    if(clip.rating>=3&&clip.sync!==false&&(state.shortOptions.includeCrashes||!isCrash(clip)))list.append(clipOption(clip,i))
  });
  const current=state.clips.findIndex(c=>samePlace(c,edit.opening));
  list.value=current>=0?String(current):'';if(list.selectedIndex<0)list.value='';
  el('oneStructure').value=edit.structure||''
}
function reviseShort(change,message){
  const at=shortVideo.hidden?0:shortVideo.currentTime;
  return work(message,async()=>{
    const key=batch.plans[chosen].key,before=state.compositions[key];
    saveComposition(change);
    try{
      const next=await post('plan-shorts',{...state,batchId:batch.id});
      for(const old of [...previews.keys()])if(old.startsWith(chosen+'|'))previews.delete(old);
      batch=next;exportOutdated();drawShortList();
      tell('Short updated. Preview it again.');selectShort(chosen,at)
    }catch(err){
      if(before)state.compositions[key]=before;else delete state.compositions[key];
      throw err
    }
  })
}
// Another opening or structure gives another sequence: earlier choices made
// on its shots no longer apply.
const fresh={swaps:undefined,shifts:undefined,picks:undefined,cover:undefined};
el('openWith').onchange=()=>{
  const clip=state.clips[el('openWith').value];
  reviseShort({...fresh,opening:clip&&el('openWith').value!==''?clipPlace(clip):undefined},'Changing the opening…')
};
el('oneStructure').onchange=()=>reviseShort({...fresh,structure:el('oneStructure').value||undefined},'Changing the structure…');
el('undoSwaps').onclick=()=>reviseShort({swaps:undefined},'Restoring the first cuts…');
async function excludeShot(name,start,size){
  const index=chosen;
  state.cutHistory.push({exclude:true,item:{name,start,end:start+size,kind:'Auto cut',reason:'Shorts'}});
  autoReview.restore();changed();
  if(state.review.active)await work('Opening…',()=>loadBatch(index));else await buildBatch(index);
  if(batch)tell('Passage excluded everywhere. Restore it in ◎ Moments, Excluded footage.')
}
// What did not fit in the batch, so that nothing disappears in silence.
function drawUnused(){
  const used=new Set(batch.plans.flatMap(p=>p.order)),left=state.clips.filter((c,i)=>!used.has(i)&&!isCrash(c));
  el('unused').hidden=!left.length;
  el('unusedCount').textContent=left.length;
  el('unusedList').replaceChildren(...left.map(c=>make('small','',clipTitle(c)+' · '+c.rating+'★ · '+(isFiller(c)?'Filler':'Key')+' · '+c.name)))
}
el('buildShorts').onclick=()=>buildBatch(0);
function buildBatch(index){
  if(!el('shortCount').reportValidity()||!el('shortDuration').reportValidity())return;
  const review=state.review,built=signature();
  // New drafts start without what was judged bad. The same ones stay as they were.
  if(review.built!==built){
    const bad=new Map(review.verdicts.filter(v=>v.v===1).map(v=>[[v.name,v.start,v.used].join('|'),[v.name,v.start,v.start+v.used]]));
    review.avoid=[...bad.values()];review.built=built
  }
  review.active=0;remember();
  return work('Matching moments with music…',()=>loadBatch(index))
}
// The settings that decide on the drafts, in short. The look is not one of them.
const DRESS=['layouts','switching','series','episode','colour',...LOOKS,...LOOKS.map(id=>id+'Level')];
function signature(){
  const options=Object.entries(state.shortOptions).filter(([id])=>!DRESS.includes(id)).sort(),
    text=JSON.stringify([state.clips,state.beats,state.music,state.energy,options,state.allFlights,state.draw,state.cutHistory]);
  let a=0xdeadbeef,b=0x41c6ce57;
  for(let i=0;i<text.length;i++){const c=text.charCodeAt(i);a=Math.imul(a^c,2654435761);b=Math.imul(b^c,1597334677)}
  return (a>>>0).toString(16)+(b>>>0).toString(16)
}
// The drafts, or the round of their review that is open.
async function loadBatch(index){
  resetBatch();
  const kept=state.review.active;
  el('batchInfo').textContent=kept?'':'Checking motion and building sequences…';
  try{batch=await withProgress(kept?'Opening this round':'Building the shorts',()=>post('plan-shorts',state))}
  catch(err){el('batchInfo').textContent=err.message;throw err}
  const notes=Object.entries(batch.excluded).map(([reason,n])=>n+' '+reason);
  el('batchInfo').textContent=(batch.missing?batch.plans.length+' of '+state.shortOptions.count+' shorts. '+batch.missing+' ':'')+(notes.length?'Skipped · '+notes.join(' · '):'');
  el('shortResults').hidden=false;
  drawShortList();drawUnused();tell('Shorts ready for review.');
  selectShort(Math.min(index,batch.plans.length-1))
}
// A project that comes back finds the shorts it was reviewing.
async function resume(){
  const {active,built}=state.review;
  if(batch||busy||!doc||!state.clips.length||!state.music||!active&&built!==signature())return;
  await work('Opening your shorts…',async()=>{await loadBatch(0);tell('')})
}
el('previewShort').onclick=()=>work('Rendering short preview…',async()=>{
  const key=versionKey();
  clearVideo();
  el('previewHint').textContent='Rendering preview…';
  const result=await post('preview-short',{...state,batchId:batch.id,index:chosen,layout:shown}).catch(err=>{el('previewHint').textContent=err.message;throw err});
  previews.set(key,result);showPreview(result);
  tell('Preview ready.');shortVideo.play().catch(()=>tell('Preview ready. Press Play.'))
});
// Prepare every preview in a row. A second click stops after the current one.
el('previewAll').onclick=()=>{
  if(previewing){previewing=false;el('previewAll').textContent='Stopping…';return}
  const list=batch.plans.map((plan,i)=>({i,layout:layoutsOf(plan).includes(shown)?shown:layoutsOf(plan)[0]})).filter(v=>!previews.has(v.i+'|'+v.layout));
  previewing=true;
  return work('Rendering previews…',async()=>{
    try{
      for(const [n,{i,layout}] of list.entries()){
        if(!previewing)break;
        el('previewAll').textContent='Stop · '+(n+1)+' / '+list.length;tell('Rendering preview '+(n+1)+' / '+list.length+' · '+shortName(i));
        previews.set(i+'|'+layout,await post('preview-short',{...state,batchId:batch.id,index:i,layout}))
      }
      tell('Previews ready. Click a short to watch it.')
    }finally{previewing=false;el('previewAll').textContent='▶ Preview all';showVersion()}
  })
};
el('shorts').onclick=()=>work('Exporting shorts from the originals…',async()=>{
  shortVideo.pause();
  el('shortMessage').textContent='Exporting from original footage…';
  const result=await exportJob('shorts',{...state,batchId:batch.id})
    .catch(err=>{el('shortMessage').textContent=err.message;throw err});
  const link=el('shortDownload');
  if(result.file){link.href=result.file;link.hidden=false}
  el('shortMessage').textContent=result.saved?(result.kept?result.kept+(result.kept===1?' file was':' files were')+' already up to date.\n':'')+result.saved.join('\n'):'Your ZIP is ready.';
  if(result.saved)exportList.refresh();
  if(!result.saved)link.click();
  tell(result.saved?'Shorts saved in your project.':'Export complete.')
});

// Temporary In/Out marks belong to the selected source. Only confirmed
// exclusions are shared between the project, long edit and short batches.
const drafts=new Map();
function drawExclusions(){
  const m=current();
  el('rangePanel').hidden=m?.kind!=='video';drawFormat();
  if(m?.kind!=='video')return;
  const draft=drafts.get(m.name)||{};
  el('blockDraft').textContent='In '+(draft.start==null?'—':time(draft.start/30))+
    '   /   Out '+(draft.end==null?'—':time(draft.end/30))+'   ·   Long edit and shorts';
  el('blockAdd').disabled=busy||!(draft.end>draft.start);
  for(const id of ['blockIn','blockOut','blockFile','blockReason'])el(id).disabled=busy;
  const list=el('blockedList');list.replaceChildren();
  for(const h of state.cutHistory){
    const a=h.item;
    if(!h.exclude||a.name!==m.name)continue;
    const line=make('div','bar');
    line.append(action(time(a.start/30)+' – '+time(a.end/30),()=>jumpToMarker(a.start/30)),
      make('small','',a.reason||a.kind),action('Restore',()=>{
        state.cutHistory=state.cutHistory.filter(other=>other!==h);
        autoReview.restore();changed()
      }));
    list.append(line)
  }
  el('rangeTotal').textContent=list.childElementCount+' in this flight'
}
for(const [id,edge] of [['blockIn','start'],['blockOut','end']]){
  el(id).onclick=()=>{
    source.pause();
    const name=current().name,d=drafts.get(name)||{};
    d[edge]=Math.round(source.currentTime*30);drafts.set(name,d);drawExclusions()
  }
}
function blockSelection(whole){
  const name=current().name;
  const range=whole?{start:0,end:Math.ceil(source.duration*30)}:drafts.get(name);
  if(!range||!(range.end>range.start)||!Number.isFinite(range.end)){
    tell('Wait for the video and set In before Out.',true);return
  }
  if(whole&&!confirm('Exclude all of '+name+' from long edits and shorts?'))return;
  state.cutHistory.push({exclude:true,item:{name,...range,kind:'Manual',reason:el('blockReason').value}});
  drafts.delete(name);autoReview.restore();changed()
}
el('blockAdd').onclick=()=>blockSelection(false);
el('blockFile').onclick=()=>blockSelection(true);

// Both pages work directly on the same markers and decisions as Mark.
let queueMode='',focusItem=null;
const player=el('queuePlayer'), search=el('findTrick');
function leaveQueue(){
  player.pause();player.onloadedmetadata=player.ontimeupdate=null;
  player.removeAttribute('src');player.load();
  queueMode='';focusItem=null;el('batchReview').hidden=true
}
function openQueue(mode){
  if(busy)return;
  leaveQueue();leaveShorts();source.pause();el('result').pause();
  queueMode=mode;
  el('editor').hidden=el('setup').hidden=el('montage').hidden=true;
  el('batchReview').hidden=false;
  window.scrollTo(0,0);tell('');buttons();drawQueuePage()
}
el('goCrashes').onclick=()=>openQueue('goCrashes');
el('goTags').onclick=()=>openQueue('goTags');
function focusMoment(item){
  focusItem=item;search.value='';
  player.pause();player.onloadedmetadata=player.ontimeupdate=null;
  if(!item)return;
  const start=Math.max(0,item.t-(item.before??2)),end=item.t+(item.after??2);
  player.onloadedmetadata=()=>{
    player.currentTime=start;player.play().catch(()=>{})
  };
  player.ontimeupdate=()=>{
    if(!player.paused&&player.currentTime>=end)player.currentTime=start
  };
  player.onended=()=>{if(queueMode&&focusItem===item){player.currentTime=start;player.play().catch(()=>{})}};
  player.onerror=()=>{if(queueMode&&focusItem===item)tell('Playback failed. Create a playback copy in Setup.',true)};
  player.src=(!originalMode.has(item.name)&&proxyFiles.get(item.name))||'media/'+media.findIndex(m=>m.name===item.name)
}
function tagMoment(name){
  if(busy||!focusItem||queueMode!=='goTags')return;
  const key=tagKey(name);
  if(!key||key==='crash')return;
  const label=tagNames().get(key)||name.trim().replace(/\s+/g,' ');
  const tags=focusItem.tags||[];
  focusItem.tags=tags.some(t=>tagKey(t)===key)?tags.filter(t=>tagKey(t)!==key):[...tags,label];
  search.value='';changed();saveNewTags(focusItem.tags)
}
function showTricks(){
  const grid=el('trickGrid'),q=tagKey(search.value);
  grid.replaceChildren();
  for(const [key,name] of tagNames()){
    if(key==='crash'||!key.includes(q))continue;
    const b=action(name,()=>tagMoment(name));
    b.setAttribute('aria-pressed',String(!!focusItem?.tags?.some(t=>tagKey(t)===key)));
    grid.append(b)
  }
}
// Quality says which clips to show, energy where they belong in the music.
function rateMoment(clip){
  el('qualityStars').replaceChildren(rating(clip,'Quality'));
  const level=energyOf(clip),row=el('energyLevels');row.replaceChildren();
  for(let n=1;n<=5;n++){
    const button=action(musicStep.names[n],()=>{clip.energy=n;changed()});
    button.style.setProperty('--level',musicStep.colors[n]);button.setAttribute('aria-pressed',String(level===n));row.append(button)
  }
  const auto=action('Suggested',()=>{delete clip.energy;changed()});
  auto.disabled=busy||!clip.energy;auto.title='Go back to the suggestion';row.append(auto);
  const measured=suggestedEnergy(clip);
  el('energyInfo').textContent=clip.energy?'Set by you'+(measured?' · suggested '+musicStep.names[measured]:''):
    measured?'Suggested from the movement. Correct it if it feels wrong.':scanErrors.has(clip.name)?'This flight could not be analysed. Medium is used.':'Waiting for the analysis of this flight…'
}
search.oninput=showTricks;
el('customTrick').onclick=()=>tagMoment(search.value);
search.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing){e.preventDefault();tagMoment(search.value)}};
function drawQueuePage(){
  const crash=queueMode==='goCrashes';
  const rows=crash?pendingHits():state.clips.filter(c=>!isCrash(c));
  rows.sort((a,b)=>a.name.localeCompare(b.name)||a.t-b.t);
  const total=crash?[...hits.values()].flat().length:rows.length;
  const pending=crash?rows.length:rows.filter(c=>!c.tags?.length).length;
  const scanning=scanned.size+scanErrors.size<videos.length;
  el('queueTitle').textContent=crash?'Crash review':'Identify tricks';
  const next=el('continueReview');
  next.textContent=crash?'Identify tricks →':sorting()?'Back to the library →':'Edit →';next.disabled=busy;
  next.onclick=()=>el(crash?'goTags':sorting()?'goHome':'goEdit').click();
  el('queueCount').textContent=crash?pending+' pending · '+total+' detected':(total-pending)+' / '+total+' tagged';
  el('queueProgress').value=total?(total-pending)/total:0;
  el('queueHelp').textContent=crash?
    (scanning?'Scanning flights… ':pending?'Confirm an impact or ignore a false alarm. ':'No pending suggestions. ')+
    (scanErrors.size?scanErrors.size+' failed scans. Retry in Mark. ':'')+'Manual crashes are already confirmed.':
    (total?'Rate the quality, check the energy and tag the trick. '+(sorting()?'':'Good clips come first, each where the music has the same energy.'):'Mark a moment in Mark to start tagging.');
  const list=el('queueList'),tools=el('queueTools');
  list.replaceChildren();tools.replaceChildren();
  if(!rows.includes(focusItem))focusMoment(rows.find(c=>!c.tags?.length)||rows[0]||null);
  const c=focusItem;
  player.hidden=!c;el('identifyTools').hidden=crash||!c;
  el('queueSource').textContent=c?c.name:crash?'No clips waiting':'No moments yet';
  el('queueTime').textContent=c?time(c.t):'';
  if(!c){tools.append(action('Back to Mark',showEditor));return}
  const select=row=>{focusMoment(row);drawQueuePage()};
  const i=rows.indexOf(c);
  for(const row of rows){
    const detail=crash?row.confidence+' confidence':row.tags?.join(' · ')||'Untagged';
    const b=action(time(row.t)+'   '+row.name,()=>select(row));
    b.append(make('small','',detail));
    if(!crash){const level=energyOf(row);b.append(make('small','',row.rating+'★ · '+(level?musicStep.names[level]:'Energy…')))}
    list.append(b);
    if(row===c)b.setAttribute('aria-current','true')
  }
  const selected=list.querySelector('[aria-current]');
  list.scrollTop=Math.max(0,selected.offsetTop-list.offsetTop-list.clientHeight/3);
  if(crash){
    const confirmHit=action('Confirm crash',()=>decideCrash(c,'confirmed'));
    confirmHit.className='primary';
    tools.append(confirmHit,action('Ignore',()=>decideCrash(c,'ignored')),make('small','',c.confidence+' confidence · stopped '+c.stopped+' s'))
  }else{
    tools.append(action('← Previous',()=>select(rows[(i+rows.length-1)%rows.length])),
      action('Next →',()=>select(rows[(i+1)%rows.length])));
    addChips(tools,c.tags);showTricks();rateMoment(c)
  }
}

// Show how far planning is. Counters come from the server. A stage whose
// length nobody knows shows a moving bar instead of an invented percentage.
const STAGES={'Reading the files':[0,45],'Loading motion analysis':[45,60],'Replacing excluded cuts':[65,99]};
async function withProgress(title,task,read=null){
  const panel=el('encoding'),bar=el('encodeBar'),label=el('encodeLabel'),stats=el('encodeStats');
  const started=performance.now();
  let active=true,timer,shown=0;
  const clock=s=>time(Math.round(s)).slice(0,-3);
  function draw(percent,text,estimate){
    const seconds=(performance.now()-started)/1000;
    label.textContent=text+(percent===null?'…':' · '+Math.floor(percent)+'%');
    if(percent===null)bar.removeAttribute('value');else bar.value=percent;
    const left=seconds*(100-percent)/percent;
    stats.textContent='Elapsed '+clock(seconds)+(estimate&&percent>3&&seconds>3?' · About '+clock(left)+' left':'');
    panel.hidden=false
  }
  async function poll(){
    try{
      const data=await (await fetch('plan-progress',{cache:'no-store'})).json();
      if(!active)return;
      if(read){const now=read(data);draw(Math.min(99,now.percent),now.label,now.estimate)}
      else{
        const range=STAGES[data.stage];
        if(range&&data.total)shown=Math.max(shown,range[0]+(range[1]-range[0])*data.done/data.total);
        draw(range?shown:null,data.stage?data.stage+(data.total?' '+data.done+' / '+data.total:''):title)
      }
    }catch{/* The request itself reports any real error. */}
    finally{if(active)timer=setTimeout(poll,200)}
  }
  // Most plans come back at once. Do not flash a panel for them.
  timer=setTimeout(poll,350);
  try{return await task()}
  finally{active=false;clearTimeout(timer);panel.hidden=true}
}
async function exportJob(endpoint,payload){
  const job=crypto.randomUUID?.()||String(Date.now()),started=performance.now();
  const panel=el('encoding'),bar=el('encodeBar'),label=el('encodeLabel'),stats=el('encodeStats');
  let active=true,timer;
  panel.hidden=false;bar.value=0;stats.textContent='';label.textContent='Preparing export…';
  async function poll(){
    try{
      const data=await (await fetch('export-progress',{cache:'no-store'})).json();
      if(!active||data.job!==job)return;
      const seconds=(performance.now()-started)/1000, speed=data.done/30/seconds;
      const percent=Math.min(99,Math.floor(100*data.done/data.total));
      bar.value=percent;
      label.textContent=(endpoint==='shorts'?'File '+data.index+' / '+data.count:'MP4')+' · '+percent+'%'+(data.done>=data.total?' · Finalizing…':'');
      stats.textContent='Elapsed '+time(seconds)+(speed?' · '+speed.toFixed(1)+'× · ETA '+time((data.total-data.done)/30/speed):' · Estimating…')
    }catch{/* The export request reports any actual rendering error. */}
    finally{if(active)timer=setTimeout(poll,250)}
  }
  try{
    const task=post(endpoint,{...payload,job});
    poll();
    const result=await task;
    active=false;bar.value=100;label.textContent='Export complete · 100%';
    stats.textContent='Elapsed '+time((performance.now()-started)/1000);
    await new Promise(resolve=>setTimeout(resolve,450));
    return result
  }finally{active=false;clearTimeout(timer);panel.hidden=true}
}
