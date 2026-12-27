'use strict';
// Camera format of each flight. Only the setting is saved: the server
// measures black borders again whenever a file changes.
let formatShown='',formatSerial=0,originalSize='';
const formatOf=name=>({camera:'auto',trim:true,...state.framing[name]});
// Anything already previewed or exported no longer matches the settings.
function exportOutdated(){el('shortDownload').hidden=true;el('shortMessage').textContent='';remember()}
function outdated(){previews.clear();clearVideo();exportOutdated()}
const formatLabel=pic=>(pic.camera==='source'?Number(pic.recorded.toFixed(2))+':1 as recorded':pic.camera)+
  (pic.guess?' (automatic)':'');
function drawFormat(force=false){
  const panel=el('formatPanel'),m=current();
  panel.hidden=m?.kind!=='video';
  if(panel.hidden)return;
  const setting=formatOf(m.name),preset=['auto','4:3','16:9','source'].includes(setting.camera);
  // Keep the text field open while a custom format is being typed.
  const typing=document.activeElement===el('customFormat');
  if(!typing){
    el('cameraFormat').value=preset?setting.camera:'custom';
    el('customFormat').hidden=preset;
    el('customFormat').value=preset?'':setting.camera
  }
  el('trimBorders').checked=setting.trim;
  for(const id of ['cameraFormat','customFormat','trimBorders','formatAll'])el(id).disabled=busy;
  el('formatNow').textContent=setting.camera==='auto'?'Automatic':setting.camera==='source'?'As recorded':setting.camera;
  const key=JSON.stringify([m.name,setting]);
  if(panel.open&&(force||formatShown!==key)){formatShown=key;checkFormat(m,setting)}
}
async function checkFormat(m,setting){
  const token=++formatSerial,image=el('formatImage'),info=el('formatInfo');
  info.textContent='Checking the picture…';info.classList.remove('error');
  try{
    const length=Number.isFinite(source.duration)?Math.max(0,source.duration-.2):0;
    const pic=await post('framing',{name:m.name,setting,t:Math.min(source.currentTime||0,length)});
    if(token!==formatSerial)return;
    image.hidden=!pic.image;if(pic.image)image.src=pic.image;
    info.textContent='Camera '+formatLabel(pic)+' · picture '+pic.width+' × '+pic.height+
      (pic.borders.some(Boolean)?' after trimming black borders':'')
  }catch(err){
    if(token!==formatSerial)return;
    formatShown='';image.hidden=true;info.textContent=err.message;info.classList.add('error')
  }
}
function setFormat(change){
  const name=current().name,setting={...formatOf(name),...change};
  if(setting.camera==='auto'&&setting.trim)delete state.framing[name];
  else state.framing[name]=setting;
  outdated();drawFormat()
}
el('formatPanel').ontoggle=()=>drawFormat();
source.addEventListener('pause',()=>{if(el('formatPanel').open&&!el('formatPanel').hidden)drawFormat(true)});
source.addEventListener('seeked',()=>{if(source.paused&&el('formatPanel').open&&!el('formatPanel').hidden)drawFormat(true)});
el('cameraFormat').onchange=()=>{
  const value=el('cameraFormat').value;
  if(value==='custom'){el('customFormat').hidden=false;el('customFormat').focus();return}
  setFormat({camera:value})
};
el('customFormat').onchange=()=>{
  const value=el('customFormat').value.replace(/\s+/g,'').replace(/[x×/]/,':').replace(/,/g,'.');
  const match=/^(\d{1,4}(?:\.\d{1,3})?):(\d{1,4}(?:\.\d{1,3})?)$/.exec(value),shape=match?match[1]/match[2]:0;
  if(!(shape>=.4&&shape<=4)){
    el('formatInfo').textContent='Enter width:height, for example 5:4.';el('formatInfo').classList.add('error');return
  }
  el('customFormat').blur();setFormat({camera:value})
};
el('trimBorders').onchange=()=>setFormat({trim:el('trimBorders').checked});
el('formatAll').onclick=()=>{
  const setting=formatOf(current().name);
  state.framing=Object.create(null);
  if(setting.camera!=='auto'||!setting.trim)for(const {name} of videos)state.framing[name]={...setting};
  outdated();drawFormat();tell('Picture format applied to '+videos.length+' videos.')
};

// Layouts of each short. The sequence stays the same, so no rebuild is needed.
const layoutNames={focus:'Focus',triptych:'Focus and Triptych',original:'First video’s frame'};
let composition=null,composeSerial=0,choosing='',shown='focus';
const seenShots=new Map(),previews=new Map();
const keptShort=plan=>!state.compositions[plan.key]?.skip;
const layoutsOf=plan=>state.compositions[plan.key]?.layouts||state.shortOptions.layouts;
const versionKey=()=>chosen+'|'+shown;
function showShortFormat(){
  const layouts=state.shortOptions.layouts,sizes=layouts.some(v=>v!=='original')?['1080 × 1920']:[];
  if(layouts.includes('original'))sizes.push(originalSize);
  el('shortFormat').textContent=sizes.join(' and ')+' · 30 fps · H.264 / AAC'
}
const layoutBoxes=id=>[...el(id).querySelectorAll('input')];
function layoutButtons(){
  for(const box of layoutBoxes('batchLayouts'))box.disabled=busy;
  for(const button of el('layoutTabs').children)button.disabled=busy;
  for(const id of ['switching','oneSwitching'])el(id).disabled=busy;
  for(const button of el('layoutStrip').children)button.disabled=busy;
  for(const control of document.querySelectorAll('#outerShots :is(button,select,input),#shortSequence .outer :is(button,select,input)'))control.disabled=busy;
  drawSeek()
}
function drawLayouts(){
  for(const box of layoutBoxes('batchLayouts'))box.checked=state.shortOptions.layouts.includes(box.value);
  drawSwitching();
  if(!batch)return;
  const layouts=layoutsOf(batch.plans[chosen]),tabs=el('layoutTabs');
  drawFiles();
  if(!layouts.includes(shown))shown=Object.keys(layoutNames).find(v=>layouts.includes(v));
  tabs.hidden=layouts.length<2;tabs.replaceChildren(make('small','','View'));
  for(const [layout,name] of Object.entries(layoutNames)){
    if(!layouts.includes(layout))continue;
    const tab=action(name,()=>{shown=layout;showVersion(shortVideo.hidden?0:shortVideo.currentTime)});
    tab.setAttribute('aria-pressed',String(layout===shown));tabs.append(tab)
  }
  el('previewShort').textContent='▶ Preview '+(layouts.length>1?layoutNames[shown]:'short');
  const kept=batch.plans.filter(keptShort),files=kept.reduce((n,plan)=>n+layoutsOf(plan).length,0),count=kept.length;
  if(!busy)el('shorts').disabled=!count||!!formatError;
  el('shorts').textContent='Export '+count+(count===1?' short':' shorts')+(files>count?' · '+files+' files':'')
}
function showPreview(result,at=0){
  shortVideo.loop=batch.plans[chosen].loop!==undefined;
  shortVideo.hidden=false;shortVideo.src=result.file;drawZones();drawSeek();
  if(at)shortVideo.addEventListener('loadedmetadata',()=>{shortVideo.currentTime=Math.min(at,shortVideo.duration)},{once:true});
  el('previewHint').textContent='Playback copies · '+result.copies+' / '+result.sources+' sources. Remaining shots use originals.'+(result.copies?' Copies are less smooth than the export.':'')
}
// Show one version of a short. A preview already rendered comes back at once.
function showVersion(at=0){
  clearVideo();drawLayouts();
  const ready=previews.get(versionKey());
  if(ready)showPreview(ready,at);
  return loadComposition()
}
// Return the ticked layouts, or undo the click that removed the last one.
function tickedLayouts(id){
  const ticked=layoutBoxes(id).filter(box=>box.checked).map(box=>box.value);
  if(!ticked.length){drawLayouts();tell('Keep at least one layout.',true);return null}
  tell('');return ticked
}
function layoutsChanged(){
  const before=versionKey();
  exportOutdated();showShortFormat();drawLayouts();
  if(batch&&versionKey()!==before)showVersion()
}
el('batchLayouts').onchange=()=>{
  const ticked=tickedLayouts('batchLayouts');
  if(!ticked)return;
  state.shortOptions.layouts=ticked;
  // The batch setting replaces the ones chosen short by short. Picks remain.
  if(batch)for(const plan of batch.plans)if(state.compositions[plan.key])delete state.compositions[plan.key].layouts;
  layoutsChanged()
};
// One line per short: the versions to export, and a click to look at it.
function drawFiles(){
  const list=el('renderList');list.replaceChildren();
  batch.plans.forEach((plan,i)=>{
    const row=make('div','entry'),name=action(shortName(i)+(keptShort(plan)&&state.shortOptions.title&&state.shortOptions.series?' · '+episodeName(i):'')+' · '+durationText(plan),()=>selectShort(i)),boxes=make('span','layoutBoxes');
    const keep=make('input');keep.type='checkbox';keep.checked=keptShort(plan);keep.disabled=busy;keep.title='Export this short';keep.setAttribute('aria-label','Export '+shortName(i));
    keep.onchange=()=>{
      saveComposition({skip:keep.checked?undefined:true},plan.key);
      // The episodes after this one get another number.
      if(state.shortOptions.title&&state.shortOptions.series)lookChanged();else{exportOutdated();drawLayouts()}
    };
    name.setAttribute('aria-pressed',String(i===chosen));row.classList.toggle('skipped',!keep.checked);row.append(keep,name,boxes);
    for(const [layout,label] of Object.entries(layoutNames)){
      const box=make('input'),field=make('label');box.type='checkbox';box.value=layout;box.disabled=busy;
      box.checked=layoutsOf(plan).includes(layout);field.append(box,' '+label);boxes.append(field);
      box.onchange=()=>{
        const ticked=[...boxes.querySelectorAll('input')].filter(b=>b.checked).map(b=>b.value);
        if(!ticked.length){box.checked=true;tell('Keep at least one layout.',true);return}
        tell('');
        if(i!==chosen)selectShort(i);
        saveComposition({layouts:ticked});layoutsChanged()
      }
    }
    list.append(row)
  })
}

// The title: a series, a number and a colour for every short of the batch.
const strengths={slow:['','Short','Medium','Long'],zoom:['','Light','Medium','Strong'],glitch:['','Light','Medium','Strong','Heavy','Extreme']};
const episodeName=i=>String(state.shortOptions.episode+batch.plans.slice(0,i).filter(keptShort).length).padStart(3,'0');
function drawSeries(){
  for(const id of ['slowLevel','zoomLevel','glitchLevel','series','episode','colour'])el(id).value=state.shortOptions[id];
  for(const [id,names] of Object.entries(strengths)){
    el(id+'Name').textContent=names[state.shortOptions[id+'Level']];el(id+'Field').hidden=!state.shortOptions[id]
  }
  for(const id of ['series','episode','colour'])el(id).parentElement.hidden=!state.shortOptions.title
}
function lookChanged(){
  previews.clear();exportOutdated();refreshLater()
}
// Leaving a text field for a button must not move that button under the mouse,
// or the click is lost. A preview rendered in the meantime is up to date.
function refreshLater(){
  setTimeout(()=>{
    if(busy)return refreshLater();
    if(batch){drawFiles();if(!previews.has(versionKey()))showVersion()}
  },250)
}
for(const [id,names] of Object.entries(strengths)){
  const slider=el(id+'Level');
  slider.oninput=()=>{el(id+'Name').textContent=names[slider.value]};
  slider.onchange=()=>{state.shortOptions[id+'Level']=Number(slider.value);lookChanged()}
}
el('series').onchange=()=>{
  if(!el('series').reportValidity())return;
  state.shortOptions.series=el('series').value.trim().replace(/\s+/g,' ');drawSeries();lookChanged()
};
el('episode').onchange=()=>{
  if(!el('episode').reportValidity())return;
  state.shortOptions.episode=el('episode').valueAsNumber;lookChanged()
};
el('colour').onchange=()=>{state.shortOptions.colour=el('colour').value;lookChanged()};

// The opening text and the cover belong to one short.
function drawTexts(){
  const edit=shortEdit(),set=Number.isInteger(edit.cover);
  el('hookText').value=edit.hook||'';
  el('setCover').disabled=busy||shortVideo.hidden;el('dropCover').disabled=busy;el('dropCover').hidden=!set;
  el('coverInfo').textContent=set?'Cover at '+time(edit.cover/30)+' · saved as a JPG beside the video':
    shortVideo.hidden?'Preview the short to choose a cover.':'Pause on a picture to use it as cover.'
}
el('hookText').onchange=()=>{
  if(!el('hookText').reportValidity())return;
  const hook=el('hookText').value.trim().replace(/\s+/g,' ');
  saveComposition({hook:hook||undefined});
  for(const key of [...previews.keys()])if(key.startsWith(chosen+'|'))previews.delete(key);
  exportOutdated();refreshLater()
};
el('setCover').onclick=()=>{
  shortVideo.pause();
  const last=batch.plans[chosen].frames-1;
  saveComposition({cover:Math.max(0,Math.min(last,Math.floor(shortVideo.currentTime*30+.01)))});
  exportOutdated();drawTexts()
};
el('dropCover').onclick=()=>{saveComposition({cover:undefined});exportOutdated();drawTexts()};

// A light sketch of what each app draws over the video, to check that nothing
// important sits below it. Positions change with the phone and the caption.
const ICONS={
  avatar:'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20z',
  like:'M12 21C5 15 2 12 2 8a5 5 0 0 1 10-2 5 5 0 0 1 10 2c0 4-3 7-10 13z',
  dislike:'M7 3h10l4 9h-7l1 8-2 1-6-8H3V3z',
  comment:'M3 4h18v13H11l-5 4v-4H3z',
  save:'M6 3h12v18l-6-5-6 5z',
  share:'M13 5l8 7-8 7v-4c-5 0-8 1-10 4 1-6 4-10 10-10z',
  more:'M4 10h4v4H4zM10 10h4v4h-4zM16 10h4v4h-4z'
};
const APPS={
  tiktok:{top:'Following   For You',right:['avatar','like','comment','save','share'],bottom:15},
  reels:{top:'Reels',right:['like','comment','share','more'],bottom:14},
  shorts:{top:'Shorts',right:['like','dislike','comment','share'],bottom:14}
};
function drawZones(){
  const zones=el('zones'),tall=!!batch&&shown!=='original',app=APPS[el('zoneApp').value];
  el('shortStage').classList.toggle('tall',tall);
  zones.hidden=el('zoneHint').hidden=!app||!tall||shortVideo.hidden;
  zones.replaceChildren();
  if(zones.hidden)return;
  zones.append(make('b','',app.top));
  const column=make('div','appIcons');column.style.bottom=app.bottom+'%';
  for(const icon of app.right){
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg'),path=document.createElementNS(svg.namespaceURI,'path');
    svg.setAttribute('viewBox','0 0 24 24');path.setAttribute('d',ICONS[icon]);svg.append(path);column.append(svg)
  }
  const caption=make('div','appCaption');caption.style.bottom=app.bottom-3.5+'%';
  caption.append(make('strong','','@your_name'),make('span','','Your caption on one or two lines #fpv'),make('span','','♪ Sound'));
  zones.append(column,caption)
}
el('zoneApp').onchange=drawZones;
async function loadComposition(){
  const token=++composeSerial;
  drawZones();
  el('outerPanel').hidden=shown!=='triptych';
  try{
    const result=await post('compose-short',{...state,batchId:batch.id,index:chosen,layout:shown});
    if(token!==composeSerial)return;
    composition=result;drawComposition()
  }catch(err){
    if(token===composeSerial){composition=null;drawComposition();tell(err.message,true)}
  }
}
function drawComposition(){
  if(!el('effectsPage').hidden)drawEffects();
  const list=el('outerShots'),sequence=el('shortSequence');list.replaceChildren();
  for(const row of sequence.querySelectorAll('.outer'))row.remove();
  if(composition?.layout!=='triptych')return;
  drawStrip();
  const empty=composition.outer.filter(s=>!s.name&&!s.manual).length,count=composition.passages.length;
  el('outerCount').textContent=composition.outer.length;el('outerList').hidden=!count;
  el('outerInfo').textContent=count?count+(count===1?' Triptych passage':' Triptych passages')+' · Every trick lands in Focus. Tricks, cuts and music stay in place.'+
    (empty?' '+empty+' outer video(s) without calm footage left show the blurred main picture.':''):'This short is too short to change layout. It stays in Focus.';
  // In the sequence, both videos follow the shot they appear with.
  const shots=[...sequence.children];
  for(const shot of composition.outer){
    list.append(...outerRows(shot));
    const at=shots.findLast(row=>+row.dataset.start<=shot.start/30+.001);
    let last=at;
    while(last?.nextSibling?.classList.contains('outer'))last=last.nextSibling;
    last?.after(...outerRows(shot))
  }
  layoutButtons()
}
// One outer video: where it comes from, when it shows and how to change it.
function outerRows(shot){
  const row=make('div','entry outer'),label=make('span','marker-title',shot.band==='top'?'▲ Top':'▼ Bottom');
  row.dataset.start=shot.start/30;row.dataset.stop=(shot.start+shot.frames)/30;
  const size=Math.ceil(shot.frames*shot.rate),end=shot.source+size;
  label.append(make('small','',shot.name?shot.name+' · '+time(shot.source/30)+' – '+time(end/30)+
    (shot.rate<1?' · half speed':' · normal speed')+(shot.manual?' · your pick':''):'Blurred main picture'));
  if(shot.refused)label.append(make('small','error','Your pick crosses excluded footage or the end of the flight. Automatic choice used.'));
  const tools=make('span','bar shotTools');
  if(shot.options.length)tools.append(action('Replace',()=>nextShot(shot)));
  if(shot.name){
    const drop=action('Exclude',()=>{
      // An excluded pick would come back as a refused one.
      const picks={...shortEdit().picks};delete picks[shot.slot];saveComposition({picks});
      return excludeShot(shot.name,shot.source,size)
    });
    drop.title='Never use this passage again, in shorts or in the long edit';tools.append(drop)
  }
  tools.append(action('Choose…',()=>{choosing=choosing===shot.slot?'':shot.slot;drawComposition()}));
  if(shot.name)tools.append(action('Blur',()=>pickShot(shot.slot,null)));
  if(shot.manual||shot.refused)tools.append(action('Automatic',()=>pickShot(shot.slot)));
  label.append(tools);
  const seek=action(time(shot.start/30),()=>{shortVideo.currentTime=+row.dataset.start});
  seek.className='stamp seekMarker';seek.title='Show in the preview';
  row.append(seek,label);
  return choosing===shot.slot?[row,chooser(shot)]:[row]
}
function saveComposition(change,key=batch.plans[chosen].key){
  const saved=state.compositions;
  saved[key]={...saved[key],...change};
  const keys=Object.keys(saved);
  for(const old of keys.slice(0,Math.max(0,keys.length-500)))if(old!==key)delete saved[old];
}
// How often a short alternates between Focus and Triptych. The sequence and the
// music stay the same, so moving the slider never rebuilds a short.
const switchNames=['','Rare','Now and then','Every trick','Often','Very often'];
const switchingOf=plan=>state.compositions[plan.key]?.switching??state.shortOptions.switching;
function drawSwitching(){
  const rate=state.shortOptions.switching;
  el('switching').value=rate;el('switchingName').textContent=switchNames[rate];
  el('switchingField').hidden=!state.shortOptions.layouts.includes('triptych')&&!batch?.plans.some(p=>layoutsOf(p).includes('triptych'));
  if(!batch)return;
  const own=switchingOf(batch.plans[chosen]);
  el('oneSwitching').value=own;el('oneSwitchingName').textContent=switchNames[own]+(own===rate?'':' · this short only')
}
for(const id of ['switching','oneSwitching'])el(id).oninput=()=>{el(id+'Name').textContent=switchNames[el(id).value]};
// Outer videos were chosen for the former passages.
el('switching').onchange=()=>{
  state.shortOptions.switching=Number(el('switching').value);
  if(batch)for(const plan of batch.plans){
    const saved=state.compositions[plan.key];
    if(saved){delete saved.switching;delete saved.picks}
  }
  for(const key of [...previews.keys()])if(key.endsWith('|triptych'))previews.delete(key);
  exportOutdated();drawSwitching();
  if(batch&&shown==='triptych')showVersion()
};
el('oneSwitching').onchange=()=>{
  const rate=Number(el('oneSwitching').value);
  editComposition({switching:rate===state.shortOptions.switching?undefined:rate,picks:undefined});drawSwitching()
};
// The short from start to end, with the Triptych passages highlighted.
function drawStrip(){
  const plan=batch.plans[chosen],strip=el('layoutStrip');let cursor=0;
  strip.replaceChildren();
  const block=(from,to,kind)=>{
    if(to<=from)return;
    const button=action('',()=>{if(!shortVideo.hidden)shortVideo.currentTime=from/plan.fps});
    button.className=kind;button.style.flexGrow=to-from;
    button.title=button.ariaLabel=(kind?'Triptych':'Focus')+' · '+time(from/plan.fps)+' – '+time(to/plan.fps);
    strip.append(button)
  };
  for(const [start,frames] of composition.passages){block(cursor,start,'');block(start,start+frames,'three');cursor=start+frames}
  block(cursor,plan.frames,'')
}
function editComposition(change){
  saveComposition(change);
  // Outer videos only appear in Triptych: other versions stay valid.
  previews.delete(versionKey());clearVideo();exportOutdated();return loadComposition()
}
function pickShot(slot,pick){
  const picks={...state.compositions[batch.plans[chosen].key]?.picks};
  if(pick===undefined)delete picks[slot];else picks[slot]=pick;
  choosing='';return editComposition({picks})
}
function nextShot(shot){
  // Walk through every option before offering the same passage again.
  const key=batch.plans[chosen].key+shot.slot,id=o=>o.name+'|'+o.start;
  const seen=seenShots.get(key)||new Set();
  if(shot.name)seen.add(shot.name+'|'+shot.source);
  let next=shot.options.find(o=>!seen.has(id(o)));
  if(!next){seen.clear();next=shot.options[0]}
  seen.add(id(next));seenShots.set(key,seen);
  return pickShot(shot.slot,next)
}
function chooser(shot){
  const row=make('div','bar chooser outer'),flight=make('select'),start=make('input');
  flight.setAttribute('aria-label','Flight');
  for(const {name} of videos)flight.append(new Option(name,name));
  if(shot.name)flight.value=shot.name;
  start.size=8;start.value=time(shot.source/30);start.setAttribute('aria-label','Start time, min:sec');
  const use=()=>{
    const match=/^(?:(\d+):)?(\d+(?:[.,]\d+)?)$/.exec(start.value.trim());
    if(!match){tell('Enter a start time such as 1:12.5.',true);return}
    pickShot(shot.slot,{name:flight.value,start:Math.round((Number(match[1]||0)*60+Number(match[2].replace(',','.')))*30)})
  };
  start.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();use()}};
  row.append(flight,make('small','','from'),start,action('Use passage',use));
  return row
}
