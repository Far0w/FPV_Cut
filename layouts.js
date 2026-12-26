'use strict';
// Camera format of each flight. Only the setting is saved: the server
// measures black borders again whenever a file changes.
let formatShown='',formatSerial=0,originalSize='';
const formatOf=name=>({camera:'auto',trim:true,...state.framing[name]});
// Anything already previewed or exported no longer matches the settings.
function outdated(){clearVideo();el('shortDownload').hidden=true;el('shortMessage').textContent='';remember()}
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

// Layout of each short. The sequence stays the same, so no rebuild is needed.
let composition=null,composeSerial=0,choosing='';
const seenShots=new Map();
// Approximate areas covered by the apps, on a 1080 x 1920 picture. They change
// with the phone and the length of the caption. Never drawn in an export.
const ZONES={tiktok:[108,120,320,60],reels:[210,84,310,0],shorts:[120,96,300,0]};
const layoutOf=plan=>state.compositions[plan.key]?.layout||state.shortOptions.layout;
function showShortFormat(){
  el('shortFormat').textContent=(state.shortOptions.layout==='original'?originalSize:'1080 × 1920')+' · 30 fps · H.264 / AAC'
}
function layoutButtons(){
  for(const id of ['shortLayout','layoutOne'])el(id).disabled=busy;
  for(const control of el('outerShots').querySelectorAll('button,select,input'))control.disabled=busy
}
function drawZones(){
  const zones=el('zones'),tall=!!batch&&layoutOf(batch.plans[chosen])!=='original',margins=ZONES[el('zoneApp').value];
  el('shortStage').classList.toggle('tall',tall);
  zones.hidden=!margins||!tall||shortVideo.hidden;
  zones.replaceChildren();
  if(zones.hidden)return;
  const [top,right,bottom,left]=margins,h=100/1920,w=100/1080;
  const area=(name,css)=>{const node=make('i','',name);Object.assign(node.style,css);zones.append(node)};
  area('Search · tabs',{top:0,left:0,right:0,height:top*h+'%'});
  area('Caption · sound',{bottom:0,left:0,right:0,height:bottom*h+'%'});
  area('',{top:top*h+'%',bottom:bottom*h+'%',right:0,width:right*w+'%'});
  if(left)area('',{top:top*h+'%',bottom:bottom*h+'%',left:0,width:left*w+'%'})
}
el('zoneApp').onchange=drawZones;
async function loadComposition(){
  const token=++composeSerial,plan=batch.plans[chosen];
  el('layoutOne').value=layoutOf(plan);drawZones();
  el('outerPanel').hidden=layoutOf(plan)!=='triptych';
  el('shortPictures').textContent='Checking picture formats…';
  try{
    const result=await post('compose-short',{...state,batchId:batch.id,index:chosen});
    if(token!==composeSerial)return;
    composition=result;drawComposition()
  }catch(err){
    if(token===composeSerial){composition=null;el('outerShots').replaceChildren();el('shortPictures').textContent=err.message}
  }
}
function drawComposition(){
  const names=Object.entries(composition.pictures);
  el('shortPictures').textContent=names.length?'Picture · '+names.map(([name,pic])=>name+' '+formatLabel(pic)).join(' · ')+
    '. Change it in 02 Mark, Picture format.':'';
  const list=el('outerShots');list.replaceChildren();
  if(composition.layout!=='triptych')return;
  const empty=composition.outer.filter(s=>!s.name&&!s.manual).length;
  el('outerInfo').textContent='Slow, calm footage picked automatically. '+
    (empty?empty+' passage(s) without calm footage left show the blurred main picture.':'');
  for(const shot of composition.outer){
    const row=make('div','entry'),label=make('span','marker-title',(shot.band==='top'?'Top':'Bottom')+
      ' · '+time(shot.start/30)+' – '+time((shot.start+shot.frames)/30));
    const end=shot.source+Math.ceil(shot.frames*shot.rate);
    label.append(make('small','',shot.name?shot.name+' · '+time(shot.source/30)+' – '+time(end/30)+
      (shot.rate<1?' · half speed':' · normal speed')+(shot.manual?' · your pick':''):'Blurred main picture'));
    if(shot.refused)label.append(make('small','error','Your pick crosses excluded footage or the end of the flight. Automatic choice used.'));
    row.append(label);
    const tools=make('span','bar');
    if(shot.options.length)tools.append(action('Replace',()=>nextShot(shot)));
    tools.append(action('Choose…',()=>{choosing=choosing===shot.slot?'':shot.slot;drawComposition()}));
    if(shot.name)tools.append(action('Blur',()=>pickShot(shot.slot,null)));
    if(shot.manual||shot.refused)tools.append(action('Automatic',()=>pickShot(shot.slot)));
    row.append(tools);list.append(row);
    if(choosing===shot.slot)list.append(chooser(shot))
  }
  layoutButtons()
}
function editComposition(change){
  const key=batch.plans[chosen].key,saved=state.compositions;
  saved[key]={...saved[key],...change};
  const keys=Object.keys(saved);
  for(const old of keys.slice(0,Math.max(0,keys.length-500)))if(old!==key)delete saved[old];
  outdated();return loadComposition()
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
  const row=make('div','bar chooser'),flight=make('select'),start=make('input');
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
el('shortLayout').onchange=()=>{
  state.shortOptions.layout=el('shortLayout').value;
  // A new batch layout replaces the ones chosen short by short. Picks remain.
  if(batch)for(const plan of batch.plans)if(state.compositions[plan.key])delete state.compositions[plan.key].layout;
  outdated();showShortFormat();
  if(batch)loadComposition()
};
el('layoutOne').onchange=()=>editComposition({layout:el('layoutOne').value});
