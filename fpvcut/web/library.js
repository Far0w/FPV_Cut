'use strict';
// The library: every flight and moment of this computer, and where they are.
// Only shown on the home page. The server never copies or changes the footage.
const libraryPage=(()=>{
  const page=el('library'),cards=el('cards'),filters=el('filters'),player=el('playDialog'),video=el('playVideo');
  const ENERGY=['','Calm','Easy','Medium','High','Peak'],STEP=60;
  let view=null,mode='moments',session='',tag='',best=false,fresh=false,crashes=false,limit=STEP,report=null,polling=0;
  const make=(name,text='',className='')=>{const node=document.createElement(name);node.textContent=text;node.className=className;return node};
  const isCrash=m=>m.tags.some(t=>t.toLowerCase()==='crash');
  const plural=(n,word)=>n+' '+word+(n===1?'':'s');
  const flightOf=m=>view.flights.find(f=>f.id===m.flight);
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
  function chosen(){
    const here=inSession();
    return view.moments.filter(m=>here(m)&&(crashes||tag.toLowerCase()==='crash'||!isCrash(m))&&(!best||m.rating>=4)&&
      (!fresh||!m.used.length)&&(!tag||m.tags.includes(tag)))
  }
  function showSessions(){
    const total=view.moments.length;
    const all=toggle('All sessions',!session,()=>{session='';report=null});
    all.append(make('span',String(total)));
    el('sessionList').replaceChildren(all,...view.sessions.map(s=>{
      const button=toggle(s.name,session===s.path,()=>{session=s.path;report=null});
      button.title=s.path;button.append(make('span',s.missing?'missing '+s.missing:String(s.moments),s.missing?'lost':''));
      return button
    }))
  }
  function showFilters(){
    filters.hidden=mode!=='moments';
    const counts=new Map(),here=inSession();
    for(const m of view.moments)if(here(m))for(const t of m.tags)if(t.toLowerCase()!=='crash')counts.set(t,(counts.get(t)||0)+1);
    if(tag&&!counts.has(tag))tag='';
    const tags=[...counts].sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0]));
    filters.replaceChildren(toggle('★ 4 and more',best,()=>{best=!best}),toggle('Never used',fresh,()=>{fresh=!fresh}),
      toggle('Show crashes',crashes,()=>{crashes=!crashes}),
      ...tags.map(([name,n])=>toggle(name+' '+n,tag===name,()=>{tag=tag===name?'':name})));
    filters.children[1].title='Moments that are not in any exported video'
  }
  function momentCard(m){
    const flight=flightOf(m),card=make('button','','card'),text=make('span','','cardText');
    const title=make('strong',m.tags.join(', ')||m.label||'Moment');
    text.append(title,make('span','★'.repeat(m.rating)+'☆'.repeat(5-m.rating),'cardStars'),
      make('small',flight.name+' · '+clock(m.t)+(m.energy?' · '+ENERGY[m.energy]:'')),
      make('small',flight.missing?'Flight missing':m.used.length?'Used in '+m.used.join(', '):'Never used',flight.missing?'lost':''));
    card.append(picture(m.id),text);
    card.onclick=()=>play(m);
    return card
  }
  function flightCard(f){
    const card=make('button','','card'),text=make('span','','cardText');
    const first=view.moments.find(m=>m.flight===f.id);
    text.append(make('strong',f.name),make('span',f.seconds?clock(f.seconds):'','cardStars'),
      make('small',plural(f.moments,'moment')),make('small',f.missing?'Flight missing':f.width?f.width+' × '+f.height:'',f.missing?'lost':''));
    card.append(first?picture(first.id):picture(f.id+'-1000'),text);
    card.title=f.path;
    card.onclick=()=>{if(first){play(first);return}
      if(!f.missing)play({id:f.id+'-1000',flight:f.id,t:1,before:1,after:12,rating:0,tags:[],label:f.name,edits:[],used:[]})};
    return card
  }
  function show(){
    if(!view)return;
    const current=view.sessions.find(s=>s.path===session);
    if(session&&!current)session='';
    showSessions();showFilters();
    const items=mode==='moments'?chosen():view.flights.filter(f=>!session||f.session===session);
    const total=mode==='moments'?view.moments.filter(inSession()).length:items.length;
    el('shelfTitle').textContent=current?.name||'All sessions';
    el('shelfCount').textContent=mode==='moments'?(items.length===total?plural(total,'moment'):items.length+' of '+plural(total,'moment')):plural(total,'flight');
    el('shelfPath').textContent=current?.path||'';
    el('showMoments').setAttribute('aria-pressed',String(mode==='moments'));
    el('showFlights').setAttribute('aria-pressed',String(mode==='flights'));
    el('sessionTools').hidden=!current;
    if(current){
      const root=view.folders.find(f=>f.path===current.root);
      el('sessionEdit').disabled=!root.exists||current.missing===current.flights;
      el('sessionLocate').hidden=!current.missing;
      el('sessionRemove').textContent='Remove '+(current.root===current.path?'':'“'+current.root.split(/[\\/]/).pop()+'” ')+'from library'
    }
    showReport();
    cards.replaceChildren(...items.slice(0,limit).map(mode==='moments'?momentCard:flightCard));
    el('moreCards').hidden=items.length<=limit;
    const empty=el('shelfEmpty');
    empty.hidden=!!items.length;
    if(!items.length){
      empty.replaceChildren(make('strong',!view.sessions.length?'Your library is empty':mode==='moments'&&!total?'No moments here yet':'Nothing matches'),
        make('span',!view.sessions.length?'Add a folder of flights, or read the projects you already made.':
          mode==='moments'&&!total?'Mark tricks in an edit and save it. They appear here.':'Remove a filter to see more.'))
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
  function play(m){
    const flight=flightOf(m);
    el('playTitle').textContent=m.tags.join(', ')||m.label||'Moment';
    el('playInfo').textContent=flight.name+' · '+clock(m.t)+(flight.missing?' · This flight is missing. Find its folder to play it.':' · Preparing…');
    video.hidden=flight.missing;
    const ready=()=>{el('playInfo').textContent=flight.name+' · '+clock(m.t)};
    video.onloadeddata=ready;
    video.onerror=()=>{if(player.open&&!flight.missing)el('playInfo').textContent=flight.name+' · This moment cannot be played.'};
    if(!flight.missing){
      video.poster='library/picture/'+m.id;
      video.src='library/preview/'+[m.id,Math.round(m.before*1000),Math.round(m.after*1000)].join('/');
      video.play().catch(()=>{})
    }
    el('playEdits').replaceChildren(...m.edits.map(edit=>{
      const button=make('button','Open '+edit.name);
      button.title=edit.file;
      button.onclick=()=>{stop();openWorkspace('load-project','Opening '+edit.name+'…',{recent:edit.file})};
      return button
    }));
    player.showModal()
  }
  function stop(){
    video.onerror=null;video.pause();video.removeAttribute('src');video.load();
    if(player.open)player.close()
  }
  player.addEventListener('close',stop);
  el('playClose').onclick=()=>player.close();

  async function load(){
    const response=await reach('library'),data=await response.json();
    if(!response.ok)throw Error(data.error||'The library cannot be read.');
    view=data;show();follow(data.status)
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
  el('showMoments').onclick=()=>{mode='moments';limit=STEP;show()};
  el('showFlights').onclick=()=>{mode='flights';limit=STEP;show()};
  el('moreCards').onclick=()=>{limit+=STEP;show()};

  function route(){
    const open=location.hash==='#library';
    page.hidden=!open;el('start').hidden=open;el('backHome').hidden=!open;
    if(open)return load().catch(err=>tell(err.message,true));
    clearTimeout(polling);stop();tell('');
  }
  function start(home){
    window.addEventListener('hashchange',route);
    el('openLibrary').onclick=()=>{location.hash='library'};
    el('backHome').onclick=()=>{location.hash=''};
    if(home){
      el('doorPictures').append(...home.pictures.map(picture));
      if(home.flights)el('libraryCount').textContent=[plural(home.sessions,'session'),plural(home.flights,'flight'),plural(home.moments,'moment')].join(' · ')
    }
    route();
    // A flight added while FPV Cut was open.
    post('library-refresh',{}).catch(()=>{})
  }
  return{start,picture}
})();
