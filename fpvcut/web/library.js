'use strict';
// The library: every flight and moment of this computer, and where they are.
// Only shown on the home page. The server never copies the footage, and only
// changes the date of a file when asked.
const libraryPage=(()=>{
  const page=el('library'),cards=el('cards'),filters=el('filters'),player=el('playDialog'),video=el('playVideo');
  const ENERGY=musicStep.names,STEP=60;
  // Kept while FPV Cut is open: sorting a session comes back to the same place.
  const NONE={quality:[1,5],energy:[1,5],from:'',to:'',place:'',tag:'',fresh:false,crashes:false};
  const kept=(()=>{try{return JSON.parse(sessionStorage.getItem('fpv-library'))||{}}catch{return {}}})();
  let view=null,mode=kept.mode||'moments',session=kept.session||'',filter={...NONE,...kept.filter},limit=STEP,report=null,polling=0;
  // The selection holds marks of moments, or flights. last is where a Shift click starts.
  let picked=new Set(),last=null,open=null,saving=Promise.resolve();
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
  // What both a video and a moment have. NO_PLACE finds what is still to be placed.
  const NO_PLACE='\n';
  function matches(flight,place){
    const day=dayOf(flight);
    return (!session||flight.session===session)&&(!filter.from||day&&day>=filter.from)&&(!filter.to||day&&day<=filter.to)&&
      (!filter.place||(filter.place===NO_PLACE?!place:place===filter.place))
  }
  function chosen(){
    if(mode==='flights')return view.flights.filter(f=>matches(f,f.place));
    const tag=filter.tag.toLowerCase();
    return view.moments.filter(m=>matches(flightOf(m),m.place)&&(filter.crashes||!isCrash(m))&&between(m.rating,filter.quality)&&
      between(m.energy||0,filter.energy)&&(!filter.fresh||!m.projects.length)&&(!tag||m.tags.some(t=>t.toLowerCase()===tag)))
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
    const spots=counted((moments?here:view.flights.filter(f=>!session||f.session===session)).map(x=>x.place).filter(Boolean));
    if(filter.place&&filter.place!==NO_PLACE&&!spots.some(([name])=>name===filter.place))spots.push([filter.place,0]);
    const place=group('Place',list([['','Everywhere'],...spots.map(([name,n])=>[name,name+' · '+n]),[NO_PLACE,'No place yet']],filter.place,v=>set('place',v),'Place'));
    place.classList.toggle('on',!!filter.place);
    const nodes=[dates,place];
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
    if(JSON.stringify(filter)!==JSON.stringify(NONE))nodes.push(toggle('Clear filters',false,()=>{filter={...NONE}}));
    filters.replaceChildren(...nodes)
  }
  function card(item,title,action,...text){
    const box=make('div','','card'),main=make('button','','cardOpen'),words=make('span','','cardText'),pick=make('input','','pick');
    const key=keyOf(item);
    words.append(...text);main.append(picture(mode==='moments'?item.id:firstOf(item)?.id||item.id+'-1000'),words);
    main.title=title;pick.type='checkbox';pick.checked=picked.has(key);pick.setAttribute('aria-label','Select '+text[0].textContent);
    main.onclick=event=>{
      if(event.ctrlKey||event.metaKey||event.shiftKey)choose(key,event.shiftKey);else action()
    };
    pick.onclick=event=>choose(key,event.shiftKey);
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
    for(const id of ['bulkTrick','bulkRating','bulkEnergy','bulkHide'])el(id).hidden=!moments
  }
  const pickedFlights=()=>mode==='moments'?[...new Set(view.moments.filter(m=>picked.has(m.mark)).map(m=>m.flight))]:[...picked];
  const projectsText=n=>n?'In '+plural(n,'project'):'Never used';
  const under=(f,place)=>[place,dayText(dayOf(f))].filter(Boolean).join(' · ');
  function momentCard(m){
    const f=flightOf(m);
    return card(m,f.name,()=>openSheet(m),make('strong',m.label||m.tags.join(', ')||'Moment'),
      make('span','★'.repeat(m.rating)+'☆'.repeat(5-m.rating),'cardStars'),
      make('small',[m.label&&m.tags.join(', '),ENERGY[m.energy]].filter(Boolean).join(' · ')||f.name+' · '+clock(m.t)),
      make('small',under(f,m.place)),
      make('small',f.missing?'Flight missing':projectsText(m.projects.length),f.missing?'lost':''))
  }
  const firstOf=f=>view.moments.find(m=>m.flight===f.id);
  function flightCard(f){
    return card(f,f.path,()=>openSheet(f),make('strong',f.name),make('span',f.seconds?clock(f.seconds):'','cardStars'),
      make('small',plural(f.moments,'moment')+({done:' · Reviewed',review:' · In progress'}[f.review]||'')),
      make('small',under(f,f.place)),make('small',f.missing?'Flight missing':'',f.missing?'lost':''))
  }
  function show(){
    if(!view)return;
    const current=view.sessions.find(s=>s.path===session);
    if(session&&!current)session='';
    showSessions();showFilters();
    const items=chosen(),word=mode==='moments'?'moment':'flight';
    const total=mode==='moments'?view.moments.filter(inSession()).length:view.flights.filter(f=>!session||f.session===session).length;
    try{sessionStorage.setItem('fpv-library',JSON.stringify({mode,session,filter}))}catch{/* Only a convenience. */}
    el('shelfTitle').textContent=current?.name||'All sessions';
    el('shelfCount').textContent=items.length===total?plural(total,word):items.length+' of '+plural(total,word);
    el('shelfPath').textContent=current?.path||'';
    el('showMoments').setAttribute('aria-pressed',String(mode==='moments'));
    el('showFlights').setAttribute('aria-pressed',String(mode==='flights'));
    el('sessionTools').hidden=!current;
    if(current){
      const root=view.folders.find(f=>f.path===current.root);
      el('sessionEdit').disabled=el('sessionSort').disabled=!root.exists||current.missing===current.flights;
      el('sessionLocate').hidden=!current.missing;
      el('sessionRemove').textContent='Remove '+(current.root===current.path?'':'“'+current.root.split(/[\\/]/).pop()+'” ')+'from library'
    }
    showReport();
    cards.replaceChildren(...items.slice(0,limit).map(mode==='moments'?momentCard:flightCard));
    el('moreCards').hidden=items.length<=limit;
    el('placeNames').replaceChildren(...counted([...view.flights,...view.moments].map(x=>x.place).filter(Boolean)).map(([name])=>new Option(name)));
    showPicked();
    const empty=el('shelfEmpty');
    empty.hidden=!!items.length;
    if(!items.length){
      empty.replaceChildren(make('strong',!view.sessions.length?'Your library is empty':mode==='moments'&&!total?'No moments here yet':'Nothing matches'),
        make('span',!view.sessions.length?'Add a folder of flights, or read the projects you already made.':
          mode==='moments'&&!total?session?'Click “Mark and sort this session” to find your tricks.':'Choose a session, then mark your tricks.':'Remove a filter to see more.'))
    }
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
    const place=el('sheetPlace');
    if(document.activeElement!==place)place.value=item.place;
    el('sheetPlaceInfo').textContent=!moment?'for the whole video':item.ownPlace?'for this moment only':item.place?'from its video':'';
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
  el('sheetPlace').onchange=()=>changeItem({place:el('sheetPlace').value});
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

  // The same change on everything selected.
  function bulk(value,text){
    return change({moments:mode==='moments'?[...picked]:[],flights:mode==='moments'?[]:[...picked],change:value},text)
  }
  el('bulkAll').onclick=()=>{for(const item of chosen())picked.add(keyOf(item));showPicked()};
  el('bulkNone').onclick=()=>{picked.clear();showPicked()};
  el('bulkPlace').onsubmit=event=>{
    event.preventDefault();
    const place=el('bulkPlaceName').value.trim(),count=plural(picked.size,mode==='moments'?'moment':'flight');
    bulk({place},place?'“'+place+'” set on '+count+'.':'Place removed from '+count+'.')
  };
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
      return
    }
    if(document.querySelector('dialog[open]'))return;
    if(key==='a'&&!plainKey){event.preventDefault();el('bulkAll').onclick()}
    if(key==='escape'&&picked.size)el('bulkNone').onclick()
  });

  async function load(){
    const response=await reach('library'),data=await response.json();
    if(!response.ok)throw Error(data.error||'The library cannot be read.');
    view=data;show();if(player.open)drawSheet();follow(data.status)
  }
  // Folders are read again in the background. Show what it finds as it goes.
  function follow(status){
    clearTimeout(polling);
    el('libraryStatus').textContent=status.stage?status.stage+(status.total?' · '+status.done+' / '+status.total:'')+'…':'';
    if(!status.stage||page.hidden)return;
    polling=setTimeout(async()=>{
      try{
        const next=await (await reach('library/status')).json();
        if(next.stage!==status.stage)await load();else follow(next)
      }catch(err){tell(err.message,true)}
    },700)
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
  for(const [id,name] of [['showMoments','moments'],['showFlights','flights']])el(id).onclick=()=>{mode=name;limit=STEP;picked.clear();last=null;show()};
  el('moreCards').onclick=()=>{limit+=STEP;show()};

  function route(){
    const open=location.hash==='#library';
    page.hidden=!open;el('start').hidden=open;el('backHome').hidden=!open;
    if(open)return load().catch(err=>tell(err.message,true));
    clearTimeout(polling);picked.clear();stop();tell('');
  }
  function start(home){
    window.addEventListener('hashchange',route);
    el('openLibrary').onclick=()=>{location.hash='library'};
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
