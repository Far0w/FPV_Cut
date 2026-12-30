'use strict';
// The library: every flight and moment of this computer, and where they are.
// Only shown on the home page. The server never copies the footage, and only
// changes the date of a file when asked.
const libraryPage=(()=>{
  const page=el('library'),cards=el('cards'),filters=el('filters'),player=el('playDialog'),video=el('playVideo');
  const ENERGY=musicStep.names,STEP=60;
  // Kept while FPV Cut is open: sorting a session comes back to the same place.
  const NONE={quality:[1,5],energy:[1,5],from:'',to:'',places:[],unplaced:false,tag:'',fresh:false,crashes:false,chosen:false};
  const kept=(()=>{try{return JSON.parse(sessionStorage.getItem('fpv-library'))||{}}catch{return {}}})();
  let view=null,mode=kept.mode||'moments',session=kept.session||'',filter={...NONE,...kept.filter},limit=STEP,report=null,polling=0;
  let order={moments:'session',flights:'session',...kept.order},pages=null;
  // The selection holds marks of moments, or flights. last is where a Shift click starts.
  let picked=new Set(),last=null,open=null,saving=Promise.resolve();
  // What goes into an edit: mark: key or filler, and whole flights for passages.
  // target is the open edit it goes to. Without one, it starts a new edit.
  const memory=(key,value)=>{
    try{
      if(value===undefined)return JSON.parse(sessionStorage.getItem(key));
      sessionStorage.setItem(key,JSON.stringify(value))
    }catch{return null}
  };
  const basket=new Map(memory('fpv-basket')||[]);
  let target=memory('fpv-target');
  const listing=()=>mode==='moments'||mode==='flights';
  const make=(name,text='',className='')=>{const node=document.createElement(name);node.textContent=text;node.className=className;return node};
  const isCrash=m=>m.tags.some(t=>t.toLowerCase()==='crash');
  const plural=(n,word)=>n+' '+word+(n===1?'':'s');
  const flightOf=m=>view.flights.find(f=>f.id===m.flight);
  const keyOf=item=>mode==='moments'?item.mark:item.id;
  const dayOf=f=>{if(!f.date)return '';const d=new Date(f.date*1000),two=n=>String(n).padStart(2,'0');return d.getFullYear()+'-'+two(d.getMonth()+1)+'-'+two(d.getDate())};
  const dayText=day=>day?new Date(day+'T12:00').toLocaleDateString([],{dateStyle:'medium'}):'Unknown date';
  const clock=t=>time(t).split('.')[0];

  function picture(id){
    const image=make('img');
    image.alt='';image.loading='lazy';image.src='library/picture/'+id;
    // No picture of a flight that was missing from the start.
    image.onerror=()=>image.classList.add('blank');
    return image
  }
  function toggle(label,on,action){
    const button=make('button',label);
    button.setAttribute('aria-pressed',String(on));
    button.onclick=()=>{action();limit=STEP;show()};
    return button
  }
  function inSession(){
    return m=>!session||flightOf(m).session===session
  }
  const between=(value,[a,b])=>a===1&&b===5||value>=a&&value<=b;
  const has=(places,name)=>places.some(p=>p.toLowerCase()===name.toLowerCase());
  // What both a video and a moment have. Several places narrow the search: forest and Copenhagen.
  function matches(flight,places){
    const day=dayOf(flight);
    return (!session||flight.session===session)&&(!filter.from||day&&day>=filter.from)&&(!filter.to||day&&day<=filter.to)&&
      (!filter.unplaced||!places.length)&&filter.places.every(p=>has(places,p))
  }
  function chosen(){
    // A flight fits when one part of it has this energy.
    const calm=([a,b])=>a===1&&b===5;
    if(mode==='flights')return sorted(view.flights.filter(f=>matches(f,f.places)&&(!filter.chosen||basket.has(f.id))&&
      (calm(filter.energy)||f.energy.some(n=>between(n,filter.energy)))));
    const tag=filter.tag.toLowerCase();
    return sorted(view.moments.filter(m=>matches(flightOf(m),m.places)&&(!filter.chosen||basket.has(m.mark))&&(filter.crashes||!isCrash(m))&&between(m.rating,filter.quality)&&
      between(m.energy||0,filter.energy)&&(!filter.fresh||!m.projects.length)&&(!tag||m.tags.some(t=>t.toLowerCase()===tag))))
  }
  // The list comes sorted by session, then time. Each order keeps that among equals.
  const mean=f=>f.energy.length?f.energy.reduce((a,b)=>a+b,0)/f.energy.length:0;
  const dated=x=>(x.flight?flightOf(x):x).date||0;
  const ORDERS={
    moments:{session:['Session',null],newest:['Newest first',m=>-dated(m)],oldest:['Oldest first',m=>dated(m)||Infinity],
      quality:['Best quality',m=>-m.rating],strong:['Strongest energy',m=>-(m.energy||0)],calm:['Calmest energy',m=>m.energy||9],
      least:['Least used',m=>m.projects.length],trick:['Trick',m=>(m.tags.find(t=>!/^(hook|crash)$/i.test(t))||'\uffff').toLowerCase()]},
    flights:{session:['Session',null],newest:['Newest first',f=>-dated(f)],oldest:['Oldest first',f=>dated(f)||Infinity],
      strong:['Strongest energy',f=>-mean(f)],calm:['Calmest energy',f=>mean(f)||9],long:['Longest',f=>-(f.seconds||0)],
      moments:['Most moments',f=>-f.moments],name:['Name',f=>f.name.toLowerCase()]}
  };
  function sorted(items){
    const by=(ORDERS[mode][order[mode]]||ORDERS[mode].session)[1];
    if(!by)return items;
    const keys=new Map(items.map(i=>[i,by(i)]));
    return items.sort((a,b)=>{const x=keys.get(a),y=keys.get(b);return typeof x==='string'?x.localeCompare(y):x===y?0:x-y})
  }
  function showSessions(){
    const total=view.moments.length;
    const all=toggle('All sessions',!session,()=>{session='';report=null});
    all.append(make('span',String(total)));
    el('sessionList').replaceChildren(all,...view.sessions.map(s=>{
      const button=toggle(s.name,session===s.path,()=>{session=s.path;report=null});
      button.title=s.path;button.append(make('span',s.missing?'missing '+s.missing:String(s.moments),s.missing?'lost':''));
      if(s.done)button.title+='\n'+s.done+' / '+s.flights+' flights reviewed';
      return button
    }))
  }
  const set=(key,value)=>{filter[key]=value;limit=STEP;show()};
  function list(options,value,change,label){
    const box=make('select');
    box.append(...options.map(([v,text])=>new Option(text,v)));
    box.value=String(value);box.setAttribute('aria-label',label);
    box.onchange=()=>change(box.value);
    return box
  }
  function group(name,...nodes){
    const box=make('span','','filter');box.append(make('span',name,'eyebrow'),...nodes);return box
  }
  function range(name,key,texts){
    const options=texts.map((text,i)=>[i+1,text]),[a,b]=filter[key];
    // Crossed ends make no sense: the other one follows.
    const box=group(name,list(options,a,v=>set(key,[+v,Math.max(+v,b)]),name+' from'),make('span','to'),
      list(options,b,v=>set(key,[Math.min(a,+v),+v]),name+' to'));
    box.classList.toggle('on',a!==1||b!==5);return box
  }
  function day(key,label){
    const input=make('input');
    input.type='date';input.value=filter[key];input.setAttribute('aria-label',label);
    input.onchange=()=>set(key,input.value);return input
  }
  function counted(values){
    const counts=new Map();
    for(const v of values)counts.set(v,(counts.get(v)||0)+1);
    return [...counts].sort((a,b)=>a[0].localeCompare(b[0]))
  }
  function showFilters(){
    const moments=mode==='moments',here=view.moments.filter(inSession());
    const dates=group('Date',day('from','From'),make('span','to'),day('to','To'));
    dates.classList.toggle('on',!!(filter.from||filter.to));
    const spots=counted((moments?here:view.flights.filter(f=>!session||f.session===session)).flatMap(x=>x.places));
    for(const p of filter.places)if(!spots.some(([name])=>name.toLowerCase()===p.toLowerCase()))spots.push([p,0]);
    const place=group('Places',...spots.map(([name,n])=>{
      const on=has(filter.places,name);
      return toggle(name+' · '+n,on,()=>{filter.places=on?filter.places.filter(p=>p.toLowerCase()!==name.toLowerCase()):[...filter.places,name];filter.unplaced=false})
    }),toggle('No place yet',filter.unplaced,()=>{filter.unplaced=!filter.unplaced;filter.places=[]}));
    place.title='Several places together: only what has all of them';
    const nodes=[dates,place];
    if(!moments)nodes.unshift(range('Energy','energy',ENERGY.slice(1)));
    if(moments){
      const tags=counted(here.flatMap(m=>m.tags.filter(t=>t.toLowerCase()!=='crash')));
      if(filter.tag&&!tags.some(([name])=>name===filter.tag))tags.push([filter.tag,0]);
      const trick=group('Trick',list([['','All'],...tags.map(([name,n])=>[name,name+' · '+n])],filter.tag,v=>set('tag',v),'Trick'));
      trick.classList.toggle('on',!!filter.tag);
      const never=toggle('Never used',filter.fresh,()=>{filter.fresh=!filter.fresh});
      never.title='Moments that do not appear in any project';
      nodes.unshift(range('Quality','quality',[1,2,3,4,5].map(n=>n+'★')),range('Energy','energy',ENERGY.slice(1)));
      nodes.push(trick,never,toggle('Show crashes',filter.crashes,()=>{filter.crashes=!filter.crashes}))
    }
    if(basket.size)nodes.push(toggle('Chosen for the edit',filter.chosen,()=>{filter.chosen=!filter.chosen}));
    if(JSON.stringify(filter)!==JSON.stringify(NONE))nodes.push(toggle('Clear filters',false,()=>{filter={...NONE}}));
    const orders=ORDERS[mode];
    const sort=group('Sort by',list(Object.entries(orders).map(([key,[text]])=>[key,text]),orders[order[mode]]?order[mode]:'session',
      v=>{order[mode]=v;limit=STEP;show()},'Sort by'));
    sort.classList.toggle('on',order[mode]!=='session');
    filters.replaceChildren(...nodes,sort)
  }
  // Choosing what goes into an edit.
  const ROLES={key:'Key',filler:'Filler'};
  const roleOf=key=>basket.get(key);
  let under=null;
  function assign(keys,role){
    keys=keys.filter(Boolean);
    if(!keys.length)return;
    if(mode==='flights'&&role==='key'){tell('Whole flights can only be filler. Choose key moments under Moments.',true);return}
    // The same key twice takes them out again.
    const away=keys.every(k=>roleOf(k)===role);
    for(const k of keys)if(away)basket.delete(k);else basket.set(k,role);
    memory('fpv-basket',[...basket]);
    const items=plural(keys.length,mode==='moments'?'moment':'flight');
    tell(away?items+' taken out.':items+(role==='key'?' chosen as key.':mode==='moments'?' chosen as filler.':': FPV Cut may take passages from '+(keys.length===1?'it.':'them.')));
    if(player.open)drawSheet();show()
  }
  function basketRows(){
    const marks=new Map(view.moments.map(m=>[m.mark,m])),flights=new Set(view.flights.map(f=>f.id));
    for(const k of [...basket.keys()])if(!marks.has(k)&&!flights.has(k))basket.delete(k);
    const rows=[...basket];
    return {key:rows.filter(([,r])=>r==='key').map(([k])=>k),filler:rows.filter(([k,r])=>r==='filler'&&marks.has(k)).map(([k])=>k),
      flights:rows.filter(([k])=>flights.has(k)).map(([k])=>k),sessions:new Set(rows.map(([k])=>view.flights.find(f=>f.id===(marks.get(k)?.flight||k)).session)).size}
  }
  function showBasket(){
    const rows=basketRows(),total=basket.size,shown=chosen();
    el('basket').hidden=!listing()||!view.moments.length&&!target;
    el('basketTitle').textContent=target?'Add to “'+target.name+'”':'New edit';
    el('basketCount').textContent=total?[plural(rows.key.length,'key moment'),rows.filler.length+' filler',rows.flights.length&&plural(rows.flights.length,'flight')+' for passages',plural(rows.sessions,'session')].filter(Boolean).join(' · '):
      mode==='moments'?'Point at a clip, or play it, then press K for a key moment or F for filler.':'Point at a flight and press F to let FPV Cut take passages from it.';
    el('basketKey').hidden=mode!=='moments';
    for(const id of ['basketKey','basketFiller']){el(id).disabled=busy||!shown.length;el(id).textContent=(id==='basketKey'?'Key · all ':'Filler · all ')+shown.length+' shown'}
    el('basketClear').hidden=!total;
    el('basketGo').disabled=busy||!total;el('basketGo').textContent=target?'Add →':'Create the edit →';
    el('basketBack').hidden=!target
  }
  async function send(){
    const {key,filler,flights}=basketRows();
    return work(target?'Adding to the edit…':'Creating the edit…',async()=>{
      await saving;
      const {url}=await post('library-send',{key,filler,flights,edit:target?.url});
      basket.clear();memory('fpv-basket',[]);memory('fpv-target',null);target=null;
      leaving=true;location.assign(url)
    }).then(showBasket)
  }
  el('basketGo').onclick=send;
  el('basketKey').onclick=()=>assign(chosen().map(keyOf),'key');
  el('basketFiller').onclick=()=>assign(chosen().map(keyOf),'filler');
  el('basketClear').onclick=()=>{basket.clear();filter.chosen=false;memory('fpv-basket',[]);tell('');show()};
  el('basketBack').onclick=()=>{leaving=true;const url=target.url;memory('fpv-target',null);location.assign(url)};
  function card(item,title,action,...text){
    const box=make('div','','card'),main=make('button','','cardOpen'),words=make('span','','cardText'),pick=make('input','','pick');
    const key=keyOf(item);
    words.append(...text);main.append(picture(mode==='moments'?item.id:firstOf(item)?.id||item.id+'-1000'),words);
    main.title=title;pick.type='checkbox';pick.checked=picked.has(key);pick.setAttribute('aria-label','Select '+text[0].textContent);
    main.onclick=event=>{
      if(event.ctrlKey||event.metaKey||event.shiftKey)choose(key,event.shiftKey);else action()
    };
    pick.onclick=event=>choose(key,event.shiftKey);
    const role=roleOf(key);
    if(role)box.append(make('span',ROLES[role],'role '+role));
    else if(target&&mode==='moments'&&[...item.projects,...item.edits].some(p=>p.file===target.file))box.append(make('span','In this edit','role'));
    // K and F work on the card under the mouse too.
    box.onmouseenter=()=>{under=key};box.onmouseleave=()=>{if(under===key)under=null};
    box.dataset.key=key;box.classList.toggle('picked',pick.checked);box.append(main,pick);return box
  }
  // Shift takes everything between the last click and this one.
  function choose(key,shift){
    const keys=chosen().map(keyOf),a=keys.indexOf(last),b=keys.indexOf(key);
    if(shift&&a>=0)for(const k of keys.slice(Math.min(a,b),Math.max(a,b)+1))picked.add(k);
    else if(picked.has(key))picked.delete(key);
    else picked.add(key);
    last=key;showPicked()
  }
  function showPicked(){
    const all=chosen().map(keyOf),known=new Set(all);
    // Never change something that is not on screen.
    for(const key of picked)if(!known.has(key))picked.delete(key);
    for(const box of cards.children){
      const on=picked.has(box.dataset.key);
      box.classList.toggle('picked',on);box.querySelector('.pick').checked=on
    }
    cards.classList.toggle('picking',picked.size>0);
    const moments=mode==='moments',videos=pickedFlights().length;
    el('bulk').hidden=!picked.size;
    el('bulkCount').textContent=plural(picked.size,moments?'moment':'flight')+' selected';
    el('bulkAll').textContent='Select all '+all.length;el('bulkAll').hidden=picked.size===all.length;
    el('bulkDaySet').textContent='Set date'+(moments?' of '+plural(videos,'video'):'');
    for(const id of ['bulkTrick','bulkRating','bulkEnergy','bulkHide','bulkKey'])el(id).hidden=!moments;
    showBasket()
  }
  const pickedFlights=()=>mode==='moments'?[...new Set(view.moments.filter(m=>picked.has(m.mark)).map(m=>m.flight))]:[...picked];
  const projectsText=n=>n?'In '+plural(n,'project'):'Never used';
  const below=(f,places)=>[...places,dayText(dayOf(f))].join(' · ');
  function energyBadge(level,suggested){
    const tag=make('span',level?ENERGY[level]:'Energy…','energyTag');
    tag.style.setProperty('--level',level?musicStep.colors[level]:'#777');
    tag.title=level?'Energy · '+(suggested?'suggested from the movement':'set by you'):'The movement of this flight is still to be measured';return tag
  }
  // The energy of a whole flight, from its start on the left to its end.
  function energyStrip(levels){
    const box=make('span','','energyStrip');
    box.title=levels.length?'Energy from start to end':'The movement of this flight is still to be measured';
    box.append(...levels.map(n=>{const i=make('i');i.style.background=musicStep.colors[n];i.style.height=n*20+'%';return i}));return box
  }
  function marksLine(m){
    const line=make('span','','cardMarks');
    line.append(make('span','★'.repeat(m.rating)+'☆'.repeat(5-m.rating),'cardStars'),energyBadge(m.energy,m.suggested));return line
  }
  function momentCard(m){
    const f=flightOf(m);
    return card(m,f.name,()=>openSheet(m),make('strong',m.label||m.tags.join(', ')||'Moment'),
      marksLine(m),
      make('small',m.label&&m.tags.join(', ')||f.name+' · '+clock(m.t)),
      make('small',below(f,m.places)),
      make('small',f.missing?'Flight missing':projectsText(m.projects.length),f.missing?'lost':''))
  }
  const firstOf=f=>view.moments.find(m=>m.flight===f.id);
  function flightCard(f){
    return card(f,f.path,()=>openSheet(f),make('strong',f.name),make('span',f.seconds?clock(f.seconds):'','cardStars'),
      energyStrip(f.energy),make('small',plural(f.moments,'moment')+({done:' · Reviewed',review:' · In progress'}[f.review]||'')),
      make('small',below(f,f.places)),make('small',f.missing?'Flight missing':'',f.missing?'lost':''))
  }
  function show(){
    if(!view)return;
    const current=view.sessions.find(s=>s.path===session);
    if(session&&!current)session='';
    showSessions();
    for(const [id,name] of MODES)el(id).setAttribute('aria-pressed',String(mode===name));
    try{sessionStorage.setItem('fpv-library',JSON.stringify({mode,session,filter,order}))}catch{/* Only a convenience. */}
    el('sessionTools').hidden=!current||!listing();
    filters.hidden=!listing();pageList.hidden=listing();cards.hidden=!listing();
    if(!listing())return showPages(current);
    showFilters();
    const items=chosen(),word=mode==='moments'?'moment':'flight';
    const total=mode==='moments'?view.moments.filter(inSession()).length:view.flights.filter(f=>!session||f.session===session).length;
    el('shelfTitle').textContent=current?.name||'All sessions';
    el('shelfCount').textContent=items.length===total?plural(total,word):items.length+' of '+plural(total,word);
    el('shelfPath').textContent=current?.path||'';
    if(current){
      const root=view.folders.find(f=>f.path===current.root);
      el('sessionEdit').disabled=el('sessionSort').disabled=!root.exists||current.missing===current.flights;
      el('sessionLocate').hidden=!current.missing;
      el('sessionRemove').textContent='Remove '+(current.root===current.path?'':'“'+current.root.split(/[\\/]/).pop()+'” ')+'from library'
    }
    showReport();
    cards.replaceChildren(...items.slice(0,limit).map(mode==='moments'?momentCard:flightCard));
    el('moreCards').hidden=items.length<=limit;
    el('placeNames').replaceChildren(...counted([...view.flights,...view.moments].flatMap(x=>x.places)).map(([name])=>new Option(name)));
    showPicked();
    const empty=el('shelfEmpty');
    empty.hidden=!!items.length;
    if(!items.length){
      empty.replaceChildren(make('strong',!view.sessions.length?'Your library is empty':mode==='moments'&&!total?'No moments here yet':'Nothing matches'),
        make('span',!view.sessions.length?'Add a folder of flights, or read the projects you already made.':
          mode==='moments'&&!total?session?'Click “Mark and sort this session” to find your tricks.':'Choose a session, then mark your tricks.':'Remove a filter to see more.'))
    }
  }
  // All edits, and all finished films.
  const pageList=el('pages'),MODES=[['showMoments','moments'],['showFlights','flights'],['showEdits','edits'],['showFilms','exports']];
  function showPages(current){
    showReport();
    for(const id of ['bulk','basket','moreCards'])el(id).hidden=true;
    el('shelfTitle').textContent=(mode==='edits'?'Edits':'Exports')+(current?' · '+current.name:'');
    el('shelfPath').textContent='';
    const empty=el('shelfEmpty');
    if(!pages){el('shelfCount').textContent='';pageList.replaceChildren();empty.hidden=true;return}
    const edits=pages.edits.filter(e=>!session||e.sessions.includes(session)),files=new Set(edits.map(e=>e.file));
    const items=mode==='edits'?edits:pages.exports.filter(f=>files.has(f.project));
    el('shelfCount').textContent=plural(items.length,mode==='edits'?'edit':'export');
    pageList.replaceChildren(...mode==='edits'?items.map(editCard):exportList.cards(items,{owner:true}));
    empty.hidden=!!items.length;
    if(!items.length)empty.replaceChildren(make('strong',mode==='edits'?'No edits here yet':'No exports here yet'),
      make('span',mode==='edits'?'Choose moments, then click “Create the edit”.':'Films appear here as soon as they are exported.'))
  }
  function editCard(e){
    const box=make('div','','card'),main=make('button','','cardOpen'),words=make('span','','cardText'),copy=make('button','Duplicate','ghost');
    words.append(make('strong',e.name),make('small',plural(e.moments,'moment')+' · '+plural(e.sessions.length,'session')),
      make('small',new Date(e.saved*1000).toLocaleString([],{dateStyle:'medium',timeStyle:'short'})),
      make('small',e.exports?plural(e.exports,'export'):'Not exported',e.exports?'found':''));
    main.title=e.file;main.append(e.picture?picture(e.picture):make('span','','noPicture'),words);
    main.onclick=()=>openWorkspace('load-project','Opening '+e.name+'…',{recent:e.file});
    copy.title='Copy this edit into a new project. The first one does not change.';
    copy.onclick=()=>work('Copying '+e.name+'…',async()=>{const {name}=await post('library-duplicate',{file:e.file});await loadPages();tell('“'+name+'” created.')});
    const tools=make('div','','bar cardTools');tools.append(copy);
    if(e.exports){const films=make('button','See exports','ghost');films.onclick=()=>exportList.open(pages.exports.filter(f=>f.project===e.file),0);tools.append(films)}
    box.append(main,tools);return box
  }
  async function loadPages(){
    const response=await reach('library/edits'),data=await response.json();
    if(!response.ok)throw Error(data.error||'The edits cannot be read.');
    pages=data;show()
  }
  function showReport(){
    const box=el('locateReport');
    box.hidden=!report;
    if(!report)return;
    const words={renamed:r=>'Found as “'+r.to+'”. Same content.',other:()=>'A file has this name, but it is another video. Not linked.',absent:()=>'Not in this folder.'};
    const rows=make('ul');
    rows.append(...report.check.map(r=>{
      const row=make('li');row.append(make('strong',r.name),make('span',words[r.state](r),r.state==='renamed'?'found':'lost'));return row
    }));
    box.replaceChildren(make('h2','Found '+report.found+' of '+plural(report.total,'missing flight')),
      make('p','FPV Cut compared the content of the files, not their names. Missing flights keep their moments.'),rows)
  }

  // The sheet of one moment or one video. Each change is saved at once.
  const isFlight=item=>!('mark' in item);
  const current=()=>open&&(open.mark?view.moments.find(m=>m.mark===open.mark):view.flights.find(f=>f.id===open.flight));
  function openSheet(item){
    open=isFlight(item)?{flight:item.id}:{mark:item.mark};
    play(item);drawSheet();
    if(!player.open)player.showModal()
  }
  function play(item){
    const flight=isFlight(item)?item:flightOf(item);
    const clip=isFlight(item)?{id:item.id+'-1000',before:1,after:12}:item;
    const say=text=>{el('playInfo').textContent=text};
    say(flight.missing?'This flight is missing. Find its folder to play it.':'Preparing…');
    video.onerror=null;video.hidden=flight.missing;
    if(flight.missing){video.removeAttribute('src');video.load();return}
    video.onloadeddata=()=>say('');
    video.onerror=()=>{if(player.open)say('This passage cannot be played.')};
    video.poster='library/picture/'+clip.id;
    video.src='library/preview/'+[clip.id,Math.round(clip.before*1000),Math.round(clip.after*1000)].join('/');
    video.play().catch(()=>{})
  }
  function project(entry){
    const button=make('button','Open '+entry.name);
    button.title=entry.file;button.disabled=!entry.exists;
    if(!entry.exists)button.textContent=entry.name+' · file not found';
    button.onclick=()=>{stop();openWorkspace('load-project','Opening '+entry.name+'…',{recent:entry.file})};
    return button
  }
  function drawSheet(){
    const item=current();
    if(!item){if(player.open)player.close();return}
    const flight=isFlight(item)?item:flightOf(item),moment=item!==flight,all=chosen().map(keyOf),at=all.indexOf(keyOf(item));
    el('playTitle').textContent=moment?item.label||item.tags.join(', ')||'Moment':flight.name;
    el('playPrevious').disabled=at<=0;el('playNext').disabled=at<0||at>=all.length-1;
    el('sheetMoment').hidden=!moment;
    el('playSort').hidden=flight.missing;el('playSort').textContent=moment?'Adjust in the player…':'Mark this flight…';
    el('sheetPlaceInfo').textContent=!moment?'for the whole video':item.ownPlaces?'for this moment only':item.places.length?'from its video':'';
    el('sheetPlaces').replaceChildren(...item.places.map(p=>{
      const b=make('button',p+' ×','chip');b.setAttribute('aria-label','Remove '+p);b.onclick=()=>changeItem({leave:[p]});return b
    }));
    const role=roleOf(keyOf(item));
    el('sheetKey').hidden=!moment;el('sheetKey').setAttribute('aria-pressed',String(role==='key'));el('sheetFiller').setAttribute('aria-pressed',String(role==='filler'));
    const facts=[['Flight',flight.name],['Date',dayText(dayOf(flight))+(flight.corrected?' · corrected':'')]];
    if(moment){
      if(document.activeElement!==el('sheetName'))el('sheetName').value=item.label;
      el('sheetStars').replaceChildren(rating({rating:item.rating},'Quality',()=>{}));
      [...el('sheetStars').querySelectorAll('button')].forEach((b,i)=>{b.onclick=()=>changeItem({rating:i+1})});
      el('sheetGuess').textContent=!item.energy?'· waiting for the analysis of this flight':item.suggested?'· suggested from the movement':'· set by you';
      el('sheetEnergy').replaceChildren(...[1,2,3,4,5].map(n=>{
        const b=make('button',ENERGY[n]);
        b.style.setProperty('--level',musicStep.colors[n]);b.setAttribute('aria-pressed',String(item.energy===n));
        // Click the level you set again to go back to the suggestion.
        b.onclick=()=>changeItem({energy:!item.suggested&&item.energy===n?null:n});return b
      }));
      el('sheetTags').replaceChildren(...item.tags.map(t=>{
        const b=make('button',t+' ×','chip'+(t.toLowerCase()==='crash'?' crash':''));
        b.setAttribute('aria-label','Remove '+t);b.onclick=()=>changeItem({remove:[t]});return b
      }));
      facts.push(['At',clock(item.t)],['Length',(item.before+item.after).toFixed(1)+' s']);
      el('sheetProjectsTitle').textContent=projectsText(item.projects.length);
      el('sheetProjects').replaceChildren(...item.projects.map(project));
      if(item.edits.length)el('sheetProjects').append(make('small','Marked in '+item.edits.map(e=>e.name).join(', ')+', but not shown in the edit.'))
    }else{
      const own=view.moments.filter(m=>m.flight===flight.id),used=new Map(own.flatMap(m=>m.projects).map(p=>[p.file,p]));
      facts.push(['Length',flight.seconds?clock(flight.seconds):'—'],['Picture',flight.width?flight.width+' × '+flight.height:'—'],
        ['Moments',own.length+' · '+own.filter(m=>m.projects.length).length+' used']);
      el('sheetProjectsTitle').textContent=used.size?'Its moments are in '+plural(used.size,'project'):'No moment used yet';
      el('sheetProjects').replaceChildren(...[...used.values()].map(project))
    }
    el('sheetFacts').replaceChildren(...facts.flatMap(([name,value])=>[make('dt',name),make('dd',value)]));
    el('sheetDay').hidden=!flight.corrected||flight.missing
  }
  function moveSheet(step){
    const items=chosen(),next=items[items.findIndex(i=>keyOf(i)===(open.mark||open.flight))+step];
    if(next)openSheet(next)
  }
  // One request at a time, in the order of the clicks.
  function change(payload,after){
    return saving=saving.then(async()=>{
      try{
        const result=await post('library-change',payload);
        view=result;tricks=result.names;
        el('trickNames').replaceChildren(...tricks.map(name=>new Option(name)));
        show();if(player.open)drawSheet();
        const lost=result.failed.length?' '+result.failed.length+' could not be changed: '+result.failed.join(', ')+'.':'';
        tell((after||'')+lost,!!lost);if(player.open)el('playInfo').textContent=lost
      }catch(err){tell(err.message,true);if(player.open){el('playInfo').textContent=err.message;drawSheet()}}
    })
  }
  const changeItem=value=>open.mark?change({moments:[open.mark],change:value}):change({flights:[open.flight],change:value});
  el('sheetName').onchange=()=>changeItem({label:el('sheetName').value});
  el('sheetPlace').onsubmit=event=>{
    event.preventDefault();
    const names=placesIn('sheetPlaceName');el('sheetPlaceName').value='';
    if(names.length)changeItem({join:names})
  };
  // In the player, a choice goes on to the next clip. Taking it back stays.
  function pick(role){
    const key=open.mark||open.flight,again=roleOf(key)===role;
    if(role==='key'&&!open.mark)return;
    assign([key],role);
    if(!again)moveSheet(1)
  }
  el('sheetKey').onclick=()=>pick('key');el('sheetFiller').onclick=()=>pick('filler');
  el('sheetTrick').onsubmit=event=>{
    event.preventDefault();
    const name=el('sheetTrickName').value.trim();el('sheetTrickName').value='';
    if(name)changeItem({add:[name]})
  };
  el('sheetDay').onclick=()=>{const item=current();change({flights:[item.flight||item.id],change:{day:null}},'First date restored.')};
  el('playPrevious').onclick=()=>moveSheet(-1);el('playNext').onclick=()=>moveSheet(1);
  el('playSort').onclick=()=>{const item=current();sort(isFlight(item)?item:flightOf(item),item.mark)};
  // Mark, Crashes and Identify on one session, without a project.
  function sort(flight,mark){
    const folder=flight?flight.session:session;stop();
    return work('Opening the session…',async()=>{
      await saving;
      const {url}=await post('library-sort',{session:folder,name:flight?.name});
      leaving=true;location.assign(url+(mark?'#mark='+encodeURIComponent(mark):''))
    })
  }
  el('sessionSort').onclick=()=>sort();
  function stop(){
    open=null;video.onerror=null;video.pause();video.removeAttribute('src');video.load();
    if(player.open)player.close()
  }
  player.addEventListener('close',stop);
  el('playClose').onclick=()=>player.close();

  const placesIn=id=>el(id).value.split(/[,;]/).map(p=>p.trim()).filter(Boolean);
  // The same change on everything selected.
  function bulk(value,text){
    return change({moments:mode==='moments'?[...picked]:[],flights:mode==='moments'?[]:[...picked],change:value},text)
  }
  el('bulkAll').onclick=()=>{for(const item of chosen())picked.add(keyOf(item));showPicked()};
  el('bulkNone').onclick=()=>{picked.clear();showPicked()};
  function bulkPlaces(join){
    const names=placesIn('bulkPlaceName'),count=plural(picked.size,mode==='moments'?'moment':'flight');
    if(!names.length){el('bulkPlaceName').focus();return}
    el('bulkPlaceName').value='';
    bulk(join?{join:names}:{leave:names},'“'+names.join('”, “')+'” '+(join?'added to ':'removed from ')+count+'.')
  }
  el('bulkPlace').onsubmit=event=>{event.preventDefault();bulkPlaces(true)};
  el('bulkPlaceOff').onclick=()=>bulkPlaces(false);
  el('bulkKey').onclick=()=>assign([...picked],'key');el('bulkFiller').onclick=()=>assign([...picked],'filler');
  el('bulkDay').onsubmit=event=>{
    event.preventDefault();
    const flights=pickedFlights(),day=el('bulkDayValue').value;
    if(confirm('Change the date of '+plural(flights.length,'video')+' to '+dayText(day)+'?\n\nThis changes the date of the files in your folders. The time of day stays, and you can give a file its first date back from its sheet.'))
      change({flights,change:{day}},plural(flights.length,'video')+' dated '+dayText(day)+'.')
  };
  el('bulkTrick').onsubmit=event=>{
    event.preventDefault();
    const name=el('bulkTrickName').value.trim();el('bulkTrickName').value='';
    if(name)bulk({add:[name]},'“'+name+'” added to '+plural(picked.size,'moment')+'.')
  };
  for(const [id,title,key,texts] of [['bulkRating','Set quality…','rating',[1,2,3,4,5].map(n=>'★'.repeat(n))],['bulkEnergy','Set energy…','energy',ENERGY.slice(1)]]){
    const box=el(id);
    box.append(new Option(title,''),...texts.map((text,i)=>new Option(text,i+1)));
    if(key==='energy')box.append(new Option('Suggested','0'));
    box.onchange=()=>{const n=+box.value;if(box.value)bulk({[key]:n||null},plural(picked.size,'moment')+' changed.');box.value=''}
  }
  el('bulkHide').onclick=()=>{
    if(confirm('Remove '+plural(picked.size,'moment')+' from the library?\n\nYour videos stay, and so do the edits that already have '+(picked.size===1?'it':'them')+'.'))
      bulk({hide:true},plural(picked.size,'moment')+' removed.')
  };
  document.addEventListener('keydown',event=>{
    if(page.hidden||event.altKey||event.target.closest('input,select,textarea'))return;
    const key=event.key.toLowerCase(),plainKey=!event.ctrlKey&&!event.metaKey;
    if(player.open){
      if(!plainKey||event.repeat)return;
      if((key==='arrowleft'||key==='arrowright')&&event.target!==video){event.preventDefault();moveSheet(key==='arrowleft'?-1:1)}
      if(open?.mark&&/^[1-5]$/.test(key))changeItem({rating:+key});
      if(open&&(key==='k'||key==='f'))pick(key==='k'?'key':'filler');
      return
    }
    if(document.querySelector('dialog[open]'))return;
    if(!listing())return;
    if(plainKey&&!event.repeat&&(key==='k'||key==='f'))assign(picked.size?[...picked]:[under||document.activeElement?.closest?.('.card')?.dataset.key],key==='k'?'key':'filler');
    if(key==='a'&&!plainKey){event.preventDefault();el('bulkAll').onclick()}
    if(key==='escape'&&picked.size)el('bulkNone').onclick()
  });

  async function load(){
    const response=await reach('library'),data=await response.json();
    if(!response.ok)throw Error(data.error||'The library cannot be read.');
    view=data;show();if(player.open)drawSheet();follow(data.status);
    if(!listing())await loadPages()
  }
  // Folders are read again in the background. Show what it finds as it goes.
  function follow(status){
    clearTimeout(polling);
    el('libraryStatus').textContent=status.stage?status.stage+(status.total?' · '+status.done+' / '+status.total:'')+'…':status.energy?'Measuring the energy of your flights · '+status.energy+' left. You can go on working.':'';
    if(!status.stage&&!status.energy||page.hidden)return;
    polling=setTimeout(async()=>{
      try{
        const next=await (await reach('library/status')).json();
        if(next.stage!==status.stage||next.energy!==status.energy)await load();else follow(next)
      }catch(err){tell(err.message,true)}
    },status.stage?700:4000)
  }
  const act=(message,name,payload,done)=>work(message,async()=>{
    const result=await post(name,payload);
    if(result)await done(result);
    tell(result?result.message||'':'Selection cancelled.');
    await load()
  });
  el('addFolder').onclick=()=>act('Choose a folder of flights…','library-add',{},()=>{session='';mode='flights'});
  el('importProjects').onclick=()=>act('Choose the folder that holds your projects…','library-import',{},result=>{
    result.message=plural(result.done,'project')+' read.'+(result.failed.length?' Not readable: '+result.failed.join(', ')+'.':'')
  });
  el('sessionLocate').onclick=()=>act('Choose where these flights are now…','library-locate',{folder:view.sessions.find(s=>s.path===session).root},result=>{
    session='';report=result
  });
  el('sessionRemove').onclick=()=>{
    const root=view.sessions.find(s=>s.path===session).root;
    if(confirm('Remove this folder from the library?\n\n'+root+'\n\nYour videos and projects stay where they are.'))
      act('Removing the folder…','library-remove',{folder:root},()=>{session=''})
  };
  el('sessionEdit').onclick=()=>openWorkspace('folder','Opening the session…',{session});
  for(const [id,name] of MODES)el(id).onclick=()=>{
    mode=name;limit=STEP;picked.clear();last=null;show();
    if(!listing())loadPages().catch(err=>tell(err.message,true))
  };
  el('moreCards').onclick=()=>{limit+=STEP;show()};

  function route(){
    const open=location.hash==='#library';
    page.hidden=!open;el('start').hidden=open;el('backHome').hidden=!open;
    if(open)return load().catch(err=>tell(err.message,true));
    clearTimeout(polling);picked.clear();stop();tell('');
    // Going home ends the choice for an open edit.
    target=null;memory('fpv-target',null)
  }
  function start(home){
    window.addEventListener('hashchange',route);
    el('openLibrary').onclick=()=>{location.hash='library'};
    const at=name=>()=>{mode=name;session='';location.hash='library'};
    el('newEdit').onclick=()=>{at('moments')();if(home&&!home.flights)tell('Add a folder of flights first, or start from a folder on the home screen.')};
    el('allEdits').onclick=at('edits');el('allExports').onclick=at('exports');
    if(target){mode='moments';location.hash='library'}
    el('backHome').onclick=()=>{location.hash=''};
    if(home){
      el('doorPictures').append(...home.pictures.map(picture));
      if(home.flights)el('libraryCount').textContent=[plural(home.sessions,'session'),plural(home.flights,'flight'),plural(home.moments,'moment')].join(' · ')
    }
    tricks=workspace.tags||[];el('trickNames').replaceChildren(...tricks.map(name=>new Option(name)));
    route();
    // A flight added while FPV Cut was open.
    post('library-refresh',{}).catch(()=>{})
  }
  return{start,picture}
})();
