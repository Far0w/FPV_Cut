'use strict';
// Step 4: watch the shorts shot by shot. Each shot plays to its end and waits
// there for a verdict, which starts the next one. The favourites then come back
// in a new round, without what was bad. Rounds stay in the project. A shot that
// starts a little too early or too late is shifted here, without another round.
const judge=(()=>{
  const page=el('judgePage'),video=el('judgeVideo'),stage=el('judgeStage');
  const SIGNS=['–','✕','✓','★'],WORDS=['No opinion','Bad','Good','Super'];
  const FRAME=1/30;
  let now=0,hold=false,stopHere=false,before=false,wanted=false,moved=false,complete=false;
  let raf=0,flashTimer,preparing=false,loaded='',slow=false,suggestions=[];
  let nudge=null,nudgeTimer;     // The shot being shifted, and frames still to move
  const failed=new Map(),thumbs=new Map();
  const visible=()=>!page.hidden;
  const review=()=>state.review;
  const round=()=>review().rounds[review().active-1];
  const plan=()=>before?round().before[chosen]:batch.plans[chosen];
  const autoStop=()=>el('judgeStop').checked&&!before;

  // One entry for each shot of a plan, in frames of the short.
  const cuts=new WeakMap();
  const shiftOf=(p,k)=>p.shifts?.[k]||0;
  function shots(p){
    if(cuts.has(p))return cuts.get(p);
    let from=0;
    const rows=p.segments.map(([name,start,size],k)=>{
      const move=p.moves?.[k],mark=p.marks?p.marks[k]?.[1]:p.order[k]===null?undefined:Math.round(state.clips[p.order[k]].t*30);
      // Where the action lands in the flight, to put it on the beat elsewhere.
      const landing=mark!==undefined&&mark!==null?mark+shiftOf(p,k):start+(move?Math.round(move[0]*(move[1]+1)/2):Math.floor(size/2));
      const row={k,from,to:from+size,name,start,size,used:p.sources[k][2],landing,clip:mark??null};
      from+=size;return row
    });
    cuts.set(p,rows);return rows
  }
  const same=(v,p,s)=>v.short===p.key&&v.at===s.from&&v.name===s.name&&v.start===s.start&&v.size===s.size;
  const verdictOf=(p,s)=>review().verdicts.find(v=>same(v,p,s))?.v;
  // Both ends of a loop are one shot, cut in two: they share one verdict.
  const tied=(p,k)=>p.loop!==undefined&&p.segments.length>1&&(!k||k===p.segments.length-1);
  const ends=p=>[shots(p)[0],shots(p).at(-1)];
  function setVerdict(p,s,v){
    for(const part of tied(p,s.k)?ends(p):[s])record(p,part,v)
  }
  // Edits made before 0.27.1 may hold two verdicts for one loop. The last one given counts.
  function link(){
    const {rounds,verdicts}=review();
    let changed=false;
    for(const p of new Set([...batch.plans,...rounds.flatMap(r=>[...r.plans,...r.before])])){
      if(!tied(p,0))continue;
      const rows=ends(p).map(s=>verdicts.findLastIndex(row=>same(row,p,s))),last=Math.max(...rows);
      if(last<0||rows.every(at=>at>=0&&verdicts[at].v===verdicts[last].v))continue;
      const {v,label}=verdicts[last];
      ends(p).forEach((s,i)=>{if(rows[i]!==last)record(p,s,v,label)});
      changed=true
    }
    if(changed)remember()
  }
  function record(p,s,v,label){
    const list=review().verdicts,old=list.findIndex(row=>same(row,p,s));
    if(old>=0)list.splice(old,1);
    list.push({short:p.key,at:s.from,name:s.name,start:s.start,size:s.size,used:s.used,landing:s.landing,clip:s.clip,shift:shiftOf(p,s.k),v,label:label??(review().active?'Round '+(review().active+1)+' · ':'')+shortName(batch.plans.indexOf(p))})
  }
  const waiting=p=>shots(p).filter(s=>verdictOf(p,s)===undefined);
  const liked=()=>batch.plans.filter(p=>review().favourites.includes(p.key));

  // Previews are made ahead, one at a time, while the first ones are watched.
  const layoutFor=p=>{const own=layoutsOf(p);return own.includes(shown)?shown:own[0]};
  const slot=(i,old)=>(old?'before|':'')+i+'|'+layoutFor(batch.plans[i]);
  async function prepare(){
    if(preparing||!batch||!visible()||busy||nudge)return;
    preparing=true;
    try{
      while(visible()&&batch&&!busy&&!nudge){
        const order=[...batch.plans.keys()],line=[...order.slice(chosen),...order.slice(0,chosen)].map(i=>[i,false]);
        if(before)line.unshift([chosen,true]);
        const next=line.find(([i,old])=>!previews.has(slot(i,old))&&!failed.has(slot(i,old)));
        if(!next)return;
        const [i,old]=next,key=slot(i,old),source=batch,sequence=batch.plans[i],look=JSON.stringify([state.shortOptions,state.compositions]);
        try{
          const result=await post('preview-short',{...state,ahead:true,batchId:old?undefined:batch.id,before:old,index:i,layout:layoutFor(batch.plans[i])});
          if(batch!==source||source.plans[i]!==sequence||look!==JSON.stringify([state.shortOptions,state.compositions]))continue;
          previews.set(key,result)
        }catch(err){
          // A shift goes first: this preview starts again after it.
          if(batch!==source||source.plans[i]!==sequence||nudge)continue;
          failed.set(key,err.message)
        }
        if(visible()){load();drawList()}
      }
    }finally{preparing=false}
  }
  // Show the short on screen as soon as its preview exists.
  function load(at){
    if(!batch||!visible())return;
    const key=slot(chosen,before),result=previews.get(key),wait=el('judgeWait');
    wait.hidden=!!result;
    if(!result){
      if(loaded){video.pause();video.removeAttribute('src');video.load();loaded=''}
      wait.textContent=failed.has(key)?'This preview could not be made.':'Preparing '+shortName(chosen)+'…';
      if(failed.has(key))wait.append(make('small','',failed.get(key)),action('Try again',()=>{failed.delete(key);load()}));
      prepare();return
    }
    if(loaded===result.file){if(at!==undefined)video.currentTime=at;return}
    loaded=result.file;
    const start=at??shots(plan())[now].from*FRAME;
    video.onloadedmetadata=()=>{
      video.playbackRate=slow?.5:1;video.currentTime=start+.002;
      if(wanted)play()
    };
    video.onerror=()=>{if(loaded){loaded='';previews.delete(key);failed.set(key,'This preview does not play.');load()}};
    video.src=result.file;video.load();prepare()
  }
  function open(i,start=true){
    link();
    if(i!==chosen)moved=true;
    chosen=i;composition=null;before=false;complete=false;hold=stopHere=false;
    const rows=shots(plan()),first=rows.find(s=>verdictOf(plan(),s)===undefined);
    // A new round is watched from its start, to judge the new shots in context.
    now=!review().active&&first?first.k:0;
    video.pause();wanted=start;loaded='';load();draw()
  }

  function play(){
    wanted=true;hold=false;
    if(!loaded)return;
    video.play().catch(err=>{if(err.name!=='AbortError'){wanted=false;drawPlayer()}})
  }
  function goTo(k,start=true,stop=false){
    now=k;hold=false;stopHere=stop;complete=false;
    if(loaded)video.currentTime=shots(plan())[k].from*FRAME+.002;
    if(start)play();
    drawShot()
  }
  function tick(){
    cancelAnimationFrame(raf);
    if(!visible()||!batch||!loaded||video.paused)return;
    const rows=shots(plan()),t=video.currentTime;
    for(;;){
      const s=rows[now],must=stopHere||autoStop()&&verdictOf(plan(),s)===undefined;
      if(t>=(s.from+s.to)/2*FRAME)picture(s);
      // Stop on the last picture of the shot, never on the next one.
      if(must&&t>=(s.to-1.2)*FRAME){
        video.pause();video.currentTime=(s.to-.5)*FRAME;
        hold=true;stopHere=false;wanted=false;drawShot();return
      }
      if(t<(s.to-.1)*FRAME||now===rows.length-1)break;
      now++;drawShot()
    }
    raf=requestAnimationFrame(tick)
  }
  video.onplay=()=>{drawPlayer();tick()};
  video.onpause=drawPlayer;
  video.onended=()=>{
    if(hold)return;
    const last=shots(plan()).at(-1);
    if(stopHere||autoStop()&&verdictOf(plan(),last)===undefined){hold=true;stopHere=false;wanted=false;drawShot();return}
    forward()
  };
  // After the last shot: the next short that still waits for verdicts.
  function forward(){
    if(before){goTo(0,false);return}
    const next=batch.plans.findIndex((p,i)=>i>chosen&&(waiting(p).length||!autoStop()));
    if(next>=0)return open(next);
    const back=batch.plans.findIndex(p=>waiting(p).length);
    if(back>=0&&autoStop())return open(back);
    video.pause();wanted=false;complete=true;draw()
  }
  function toggle(){
    if(hold)return goTo(now,true,verdictOf(plan(),shots(plan())[now])!==undefined);
    if(complete)return goTo(0);
    if(video.paused)play();else{wanted=false;video.pause()}
  }
  function aimed(){
    const late=!el('judgeStop').checked&&!video.paused&&now&&video.currentTime<shots(plan())[now].from*FRAME+.35;
    return late?now-1:now
  }
  function decide(v){
    if(!batch||!loaded||busy)return;
    if(before)return say('This is the earlier version. Go back to “This round” to judge.');
    // Without the pause, a key pressed right after a cut is for the shot before.
    const p=plan(),s=shots(p)[aimed()],atEnd=hold||video.paused;
    setVerdict(p,s,v);stopHere=false;say('Each shot stops at its end. Rate it, and the next one starts.');
    flash(SIGNS[v]+' '+WORDS[v],v);
    remember();
    // While it plays, the verdict counts and the music simply goes on.
    if(atEnd){if(now<shots(p).length-1)goTo(now+1);else{hold=false;forward()}}
    if(!complete)draw()
  }
  function flash(text,v='',stay=false){
    clearTimeout(flashTimer);
    const box=el('judgeFlash');box.textContent=text;box.dataset.v=v;box.hidden=false;
    if(!stay)flashTimer=setTimeout(()=>{box.hidden=true},700)
  }

  // Shift a shot in its flight. The cuts, the music and the other shots stay.
  // Quick presses add up, then the shot plays again with its music.
  const offsetText=n=>n?(n>0?'+':'−')+(Math.abs(n)/30).toFixed(1)+' s':'0.0 s';
  function shift(by){
    if(!batch||busy||!by)return;
    if(before)return say('This is the earlier version. Go back to “This round” to shift a shot.');
    if(!nudge){
      if(!loaded)return;
      nudge={k:aimed(),by:0,running:false}
    }
    nudge.by+=by;wanted=hold=stopHere=complete=false;now=nudge.k;video.pause();
    const text=offsetText(shiftOf(plan(),nudge.k)+nudge.by);
    flash(text+' · preparing…','',true);
    say('Preparing the shot at '+text+'. It plays again by itself.');
    if(!nudge.running){clearTimeout(nudgeTimer);nudgeTimer=setTimeout(settle,220)}
    drawShot()
  }
  async function settle(){
    const job=nudge,source=batch,i=chosen,here=()=>batch===source&&chosen===i;
    let problem='';
    if(!job)return;
    job.running=true;
    try{
      while(job.by&&here()){
        const by=job.by,made=await post('shift-shot',{...state,batchId:source.id,index:i,shot:job.k,by});
        job.by-=by;
        if(!here())break;
        replaceShifted(i,made);
        if(job.by)continue;
        const key=slot(i,false),result=await post('preview-short',{...state,batchId:source.id,index:i,layout:layoutFor(source.plans[i])});
        if(here()&&!job.by)previews.set(key,result)
      }
    }catch(err){problem=err.message}
    if(nudge===job)nudge=null;
    el('judgeFlash').hidden=true;
    if(!here()||!visible())return;
    now=job.k;loaded='';wanted=true;load();draw();
    say(problem||(shiftOf(plan(),now)?'Shifted by '+offsetText(shiftOf(plan(),now))+'. '+(plan().loop!==undefined&&(!now||now===shots(plan()).length-1)?'The first and the last shot of a loop move together.':'The other shots did not move.')+' Press 3 to lock it.':'Back to its first timing.'))
  }
  function replaceShifted(i,{plan,id,shifts}){
    const old=batch.plans[i],from=shots(old),{rounds,favourites}=review();
    if(review().active){
      round().plans[i]=plan;
      // The sequence has a new name. What was said and chosen for it follows.
      const shared=rounds.some(r=>[...r.plans,...r.before].some(p=>p.key===old.key));
      const mine=review().verdicts.filter(v=>v.short===old.key);
      if(shared)review().verdicts.push(...mine.map(v=>({...v,short:plan.key})));
      else for(const v of mine)v.short=plan.key;
      const at=favourites.indexOf(old.key);if(at>=0)favourites[at]=plan.key;
      if(state.compositions[old.key]){
        saveComposition({...state.compositions[old.key]},plan.key);
        if(!shared&&plan.key!==old.key)delete state.compositions[old.key]
      }
    }else saveComposition({shifts:shifts.length?shifts:undefined},plan.key);
    batch.plans[i]=plan;batch.id=id;composition=null;moved=true;
    // A verdict was about the earlier timing.
    const gone=from.filter((s,k)=>plan.segments[k][1]!==s.start);
    review().verdicts=review().verdicts.filter(v=>!gone.some(s=>same(v,plan,s)));
    for(const key of [...previews.keys()])if(key.startsWith(i+'|'))previews.delete(key);
    for(const key of [...failed.keys()])if(key.startsWith(i+'|'))failed.delete(key);
    exportOutdated()
  }
  function next(){
    if(!batch||!loaded||busy)return;
    if(!before&&verdictOf(plan(),shots(plan())[now])===undefined){
      setVerdict(plan(),shots(plan())[now],0);remember()
    }
    if(now<shots(plan()).length-1)goTo(now+1);else forward();
    if(!complete)draw()
  }
  function favourite(){
    if(!batch||before||busy)return;
    const list=review().favourites,key=batch.plans[chosen].key,at=list.indexOf(key);
    if(at>=0)list.splice(at,1);
    else if(liked().length>1)return say('Two favourites at most. Remove one first.');
    else list.push(key);
    remember();draw()
  }
  // A small picture of each shot, taken while it plays.
  const thumbKey=s=>s.name+'|'+s.start+'|'+s.size;
  const dress=(button,key)=>button.style.setProperty('background','#17191a url('+thumbs.get(key)+') center top/cover no-repeat','important');
  function picture(s){
    const key=thumbKey(s);
    if(thumbs.has(key)||video.readyState<2||!video.videoWidth)return;
    const canvas=make('canvas'),w=video.videoWidth,h=video.videoHeight,size=Math.min(w,h*.5);
    canvas.width=120;canvas.height=80;
    canvas.getContext('2d').drawImage(video,(w-size)/2,(h-size*2/3)/2,size,size*2/3,0,0,120,80);
    thumbs.set(key,canvas.toDataURL('image/jpeg',.7));
    const button=el('judgeShots').children[s.k];
    if(button)dress(button,key)
  }

  // The next round keeps the music and the cuts of the favourites.
  function carry(old,plan,all=false){
    const from=shots(old),to=shots(plan);
    from.forEach((s,k)=>{
      const v=verdictOf(old,s),stays=s.name===to[k].name&&s.start===to[k].start;
      if(stays&&(all||!plan.fresh[k])&&v!==undefined&&verdictOf(plan,to[k])===undefined)
        review().verdicts.push({...review().verdicts.find(row=>same(row,old,s)),short:plan.key})
    });
    const look={...state.compositions[old.key]};
    for(const id of ['swaps','shifts','opening','structure','skip'])delete look[id];
    if(JSON.stringify(old.marks)!==JSON.stringify(plan.marks))delete look.picks;
    if('cover' in look&&plan.fresh[to.findIndex(s=>look.cover>=s.from&&look.cover<s.to)])delete look.cover;
    if(Object.keys(look).length)saveComposition(look,plan.key)
  }
  function build(){
    if(!batch||!liked().length)return;
    video.pause();wanted=false;
    return work('Building the next round…',async()=>{
      const names=batch.plans.map((p,i)=>[p.key,round()?.names?.[i]||shortName(i)]);
      const made=await withProgress('Improving your favourite',()=>post('improve-shorts',{...state,batchId:batch.id}));
      made.names=made.before.map(p=>names.find(([key])=>key===p.key)[1]);
      made.plans.forEach((p,i)=>{carry(made.before[i],p);if(!review().favourites.includes(p.key))review().favourites.push(p.key)});
      review().rounds.push(made);review().active=review().rounds.length;
      remember();
      await loadBatch(0);
      const count=made.plans.flatMap(p=>p.fresh).filter(Boolean).length;
      tell('');wanted=true;after=()=>{open(0);say(count+(count===1?' new shot. ':' new shots. ')+'Super shots did not move. Judge the new ones, or compare with “Before”.')}
    }).finally(run)
  }
  // A challenger that does not convince gives its place back at once.
  const former=k=>{const p=batch?.plans[chosen];return review().active&&!before&&p?.fresh?.[k]?shots(round().before[chosen])[k]:null};
  const canReturn=k=>{const s=former(k);return !!s&&verdictOf(round().before[chosen],s)!==1};
  function putBack(){
    if(!batch||busy||!canReturn(now))return;
    const i=chosen,k=now,r=round(),old=batch.plans[i],earlier=r.before[i];
    video.pause();wanted=false;
    return work('Putting the earlier shot back…',async()=>{
      const {plan}=await post('restore-shot',{...state,batchId:batch.id,index:i,shot:k});
      carry(old,plan,true);carry(earlier,plan);
      r.plans[i]=plan;
      const at=review().favourites.indexOf(old.key);if(at>=0)review().favourites[at]=plan.key;
      remember();await loadBatch(i);tell('');
      after=()=>{open(i,false);now=k;loaded='';wanted=true;load();draw();say('The earlier shot is back. The next round will look for something better again, unless you press 3.')}
    }).finally(run)
  }
  // Playback starts once the page is free again.
  let after=null;
  function run(){const task=after;after=null;task?.()}
  function goRound(active){
    if(busy||active===review().active)return;
    if(!active&&review().built!==signature())return say('The settings changed since these drafts. Build new ones in 03 Edit.');
    video.pause();
    const former=review().active;
    return work('Opening…',async()=>{
      review().active=active;
      try{await loadBatch(0)}
      catch(err){review().active=former;await loadBatch(0);throw err}
      remember();tell('');after=()=>open(0,false)
    }).finally(run)
  }
  // Another draw of drafts, without anything that was judged bad.
  function fresh(){
    state.draw=1+Math.floor(Math.random()*(2**31-2));
    showShorts();
    return Promise.resolve(buildBatch(0)).then(()=>{if(batch)enter()})
  }

  // What the verdicts say about the marked tricks themselves.
  async function lessons(){
    const told=review().verdicts.filter(v=>v.clip!==null&&(v.v===1||v.v===3));
    if(!told.length||!workspace.home)return [];
    const answer=await fetch(workspace.home+'library',{cache:'no-store'});
    if(!answer.ok)return [];
    const {moments,flights}=await answer.json(),marks=new Map(moments.map(m=>[m.mark,m])),names=new Map(flights.map(f=>[f.id,f.name]));
    // A moment chosen in the library keeps its mark. Others are found by their place in this edit.
    const here=moments.filter(m=>[...m.projects,...m.edits].some(p=>p.file===doc?.file));
    const momentOf=clip=>marks.get(clip.mark)||here.find(m=>names.get(m.flight)===clip.name&&Math.abs(m.t-clip.t)<.02);
    const found=new Map();
    for(const v of told){
      const clip=state.clips.find(c=>c.name===v.name&&Math.round(c.t*30)===v.clip),moment=clip&&momentOf(clip);
      if(!moment)continue;
      if(!found.has(moment.mark))found.set(moment.mark,{clip,moment,verdicts:new Set(),where:new Set()});
      const row=found.get(moment.mark);row.verdicts.add(v.v);row.where.add(v.label)
    }
    // Super here and bad there says more about the place than about the trick.
    return [...found.values()].filter(row=>row.verdicts.size===1).flatMap(({clip,moment,verdicts,where})=>{
      const v=[...verdicts][0],rating=Math.max(1,Math.min(5,moment.rating+(v===3?1:-1)));
      return rating===moment.rating||review().taught.includes(moment.mark+':'+v)?[]:[{clip,v,moment,rating,where:[...where].sort().join(', ')}]
    })
  }
  async function finish(){
    if(!batch||busy)return;
    video.pause();wanted=false;before=false;
    try{suggestions=await lessons()}catch{suggestions=[]}
    if(!visible())return;
    if(!suggestions.length)return showEffects();
    el('judgeLessons').replaceChildren(...suggestions.map(row=>{
      const label=make('label'),box=make('input'),image=make('img'),text=make('span','',clipTitle(row.clip));
      box.type='checkbox';box.checked=true;box.onchange=countLessons;row.box=box;
      image.alt='';image.src=workspace.home+'library/picture/'+row.moment.id;image.onerror=()=>image.classList.add('blank');
      text.append(make('small','',SIGNS[row.v]+' '+WORDS[row.v]+' in '+row.where));
      label.append(box,image,text,make('b','',row.moment.rating+'★ → '+row.rating+'★'));return label
    }));
    countLessons();el('judgeDone').showModal()
  }
  function countLessons(){
    const n=suggestions.filter(row=>row.box.checked).length;
    el('judgeApply').disabled=!n;el('judgeApply').textContent='Apply '+n+(n===1?' change':' changes')
  }
  el('judgeApply').onclick=async()=>{
    const chosenRows=suggestions.filter(row=>row.box.checked);
    el('judgeApply').disabled=true;
    try{
      for(const rating of new Set(chosenRows.map(row=>row.rating))){
        const rows=chosenRows.filter(row=>row.rating===rating);
        await post(workspace.home+'library-change',{moments:rows.map(row=>row.moment.mark),change:{rating}});
        review().taught.push(...rows.map(row=>row.moment.mark+':'+row.v))
      }
      remember();el('judgeDone').close();showEffects();tell('Quality updated in the library. This edit keeps its own ratings.')
    }catch(err){el('judgeDoneInfo').textContent=err.message;countLessons()}
  };
  el('judgeSkip').onclick=()=>{el('judgeDone').close();showEffects()};
  el('judgeBack').onclick=()=>el('judgeDone').close();
  el('judgeDone').onclose=()=>{el('judgeDoneInfo').textContent=''};

  const say=text=>{el('judgeStatus').textContent=text};
  function drawPlayer(){
    const playing=!video.paused;
    stage.classList.toggle('playing',playing);stage.classList.toggle('holding',hold);
    el('judgePlay').disabled=busy||!!nudge;
    el('judgePlay').textContent=nudge?'Preparing…':playing?'❚❚ Pause':hold?'↻ Again':'▶ Play';
    el('judgeBig').hidden=playing||hold||!loaded||!!nudge;
    el('judgeAsk').hidden=!hold
  }
  function drawShot(){
    if(!batch)return;
    const p=plan(),rows=shots(p),s=rows[now],v=verdictOf(p,s),news=!before&&p.fresh?.[now],last=now===rows.length-1;
    const clip=p.order[now]===null||before?null:state.clips[p.order[now]];
    el('judgeTitle').textContent=shortName(chosen)+' · shot '+(tied(p,now)?'1 and '+rows.length:now+1)+' of '+rows.length+(tied(p,now)?' · loop':'')+(clip?' · '+clipTitle(clip):'');
    el('judgeNow').textContent=before?'The version before this round.':
      news?(news[0]===3?'New here. Super in '+news[1]+': does it work with this music?':news[0]===2?'New here. Good in '+news[1]+'.':canReturn(now)?'New here, against a shot that was not super. Is it better?':'New here. You have never judged this passage.'):
      v===3?'Locked with this moment of the music.':v===2?'Good. The next round looks for a better match here.':v===1?'Goes away in the next round.':v===0?'No opinion. The next round tries something else here.':
      last?'Last shot. Press H first if this short is a favourite.':'Picture and music together: what do you think?';
    if(tied(p,now)&&!before)el('judgeNow').textContent+=' The video loops here: shots 1 and '+rows.length+' are one shot, with one verdict.';
    el('judgeNew').hidden=!news;el('judgeReturn').hidden=!canReturn(now);el('judgeReturn').disabled=busy;
    for(const button of page.querySelectorAll('[data-verdict]')){
      button.setAttribute('aria-pressed',String(Number(button.dataset.verdict)===v));button.disabled=busy||before||!loaded
    }
    el('judgeOffset').textContent=offsetText(shiftOf(p,now)+(nudge?.by||0));
    el('judgeOffset').disabled=busy||before||!!nudge||!loaded||!shiftOf(p,now);
    for(const button of page.querySelectorAll('[data-shift]'))button.disabled=busy||before||!loaded;
    [...el('judgeShots').children].forEach((b,k)=>{b.classList.toggle('now',k===now);b.classList.toggle('twin',k!==now&&tied(p,k)&&tied(p,now))});
    drawPlayer()
  }
  const strip=p=>{
    const marks=make('span','judgeMarks');
    for(const s of shots(p)){const bar=make('i');bar.style.flexGrow=s.size;bar.dataset.v=verdictOf(p,s)??'';marks.append(bar)}
    return marks
  };
  function drawList(){
    if(!batch)return;
    el('judgeList').replaceChildren(...batch.plans.map((p,i)=>{
      const button=action('',()=>open(i)),left=waiting(p).length,key=slot(i,false);
      const head=make('span','',shortName(i)+(review().favourites.includes(p.key)?' ♥':''));
      button.append(head,make('small','',(round()?.names?'from '+round().names[i]+' · ':'')+durationText(p)+' · '+(failed.has(key)?'no preview':!previews.has(key)?'preparing…':left?left+' to judge':'judged')),strip(p));
      button.setAttribute('aria-pressed',String(i===chosen));return button
    }))
  }
  function draw(){
    if(!visible()||busy&&!batch)return;
    el('judgeEmpty').hidden=!!batch;el('judgeWork').hidden=!batch;
    if(!batch)return;
    const {rounds,active}=review(),p=plan(),rows=shots(p);
    el('judgeRounds').replaceChildren(...[null,...rounds].map((r,i)=>{
      const count=r?r.plans.length:0,button=action(r?'Round '+(i+1)+(count>1?' · '+count+' shorts':r.names?' · '+r.names[0]:''):'Drafts',()=>goRound(i));
      button.setAttribute('aria-pressed',String(i===active));return button
    }));
    drawList();
    el('judgeShots').replaceChildren(...rows.map(s=>{
      const v=verdictOf(p,s),news=!before&&p.fresh?.[s.k],button=action('',()=>goTo(s.k,true,!before)),label=make('b','',v===undefined?String(s.k+1):SIGNS[v]);
      button.style.flexGrow=s.size;label.dataset.v=v??'';
      if(thumbs.has(thumbKey(s)))dress(button,thumbKey(s));
      if(news)button.append(make('em','','New'));
      if(tied(p,s.k)){const sign=make('span','judgeTie','⟲ Loop');sign.title='The first and the last shot are one shot';button.append(sign)}
      button.append(label);button.title=button.ariaLabel='Shot '+(s.k+1)+' · '+(v===undefined?'to judge':WORDS[v])+(news?' · new':'')+(tied(p,s.k)?' · one shot with '+(s.k?1:rows.length)+', across the loop':'');return button
    }));
    const left=waiting(p).length,own=review().favourites.includes(batch.plans[chosen].key),favourites=liked();
    el('judgeCount').textContent=(rows.length-left)+' of '+rows.length+' judged. Click a shot to see it again and change its verdict.';
    el('judgeFavourite').textContent=own?'♥ Favourite · H':'♡ Make it a favourite · H';el('judgeFavourite').setAttribute('aria-pressed',String(own));
    el('judgeCompare').hidden=!active;
    el('judgeAfter').setAttribute('aria-pressed',String(!before));el('judgeBefore').setAttribute('aria-pressed',String(before));
    const all=batch.plans.flatMap(q=>shots(q).map(s=>verdictOf(q,s))),n=v=>all.filter(x=>x===v).length,lines=[];
    if(favourites.length)lines.push('Base: '+favourites.map(q=>shortName(batch.plans.indexOf(q))).join(' and ')+'. Its music, cuts and rhythm stay.');
    else lines.push('Pick one or two favourites. They give the direction: rhythm, music and cuts.');
    lines.push('In this round: '+n(3)+' super, '+n(2)+' good, '+n(1)+' bad.');
    if(n(2)+n(0))lines.push('Super shots are locked. Every other one you judged meets something new.');
    if(p.warnings.length&&active)lines.push(...p.warnings);
    el('judgeDirection').replaceChildren(...lines.map(text=>make('li','',text)));
    el('judgeBuild').textContent=favourites.length?'Build round '+(rounds.length+2)+' →':'Choose a favourite first';
    el('judgeBuild').disabled=busy||!favourites.length;
    el('judgeBuild').classList.toggle('primary',!active||n(0)+n(1)+n(2)>0);
    el('judgeFresh').hidden=!!active;
    for(const id of ['judgeFavourite','judgeFinish','judgeFresh','judgePlay','judgePrevious','judgeNext','judgeSlow','judgeAfter','judgeBefore'])el(id).disabled=busy;
    if(complete)say(!favourites.length?'All seen. Choose your favourite with H, then build the next round.':
      n(1)||n(2)||n(0)?'All seen. The next round looks for a better match for every shot that is not super. Finish when you like it as it is.':'Every shot is super. Finish, your short is ready.');
    drawShot();load()
  }
  async function enter(){
    if(busy||visible())return;
    leaveQueue();leaveShorts();source.pause();el('result').pause();
    el('editor').hidden=el('montage').hidden=el('setup').hidden=true;
    page.hidden=false;tell('');say('Each shot stops at its end. Rate it, and the next one starts.');window.scrollTo(0,0);buttons();
    if(!batch)await resume();
    if(batch&&visible())open(chosen);else draw()
  }
  function leave(){
    if(page.hidden)return;
    page.hidden=true;wanted=false;hold=false;before=false;video.pause();cancelAnimationFrame(raf);
    video.removeAttribute('src');video.load();loaded='';
    if(moved&&batch){moved=false;selectShort(chosen)}
  }
  function compare(old){
    if(before===old||busy)return;
    const at=loaded?video.currentTime:0,going=!video.paused;
    before=old;hold=stopHere=false;complete=false;video.pause();wanted=going||old;loaded='';
    const rows=shots(plan());now=Math.max(0,rows.findLastIndex(s=>s.from*FRAME<=at+.001));
    load(at);draw()
  }
  // While a shot is on its way to its new place, only more shifting makes sense.
  page.addEventListener('click',e=>{if(nudge&&!e.target.closest('#judgeShift')){e.preventDefault();e.stopPropagation()}},true);
  for(const button of page.querySelectorAll('[data-shift]'))button.onclick=()=>shift(Number(button.dataset.shift));
  el('judgeOffset').onclick=()=>shift(-shiftOf(plan(),now));
  for(const button of page.querySelectorAll('[data-verdict]'))button.onclick=()=>decide(Number(button.dataset.verdict));
  el('judgeReturn').onclick=putBack;
  el('judgePlay').onclick=el('judgeBig').onclick=video.onclick=toggle;
  el('judgePrevious').onclick=()=>batch&&goTo(Math.max(0,now-1),true,!before);
  el('judgeNext').onclick=next;
  el('judgeSlow').onclick=()=>{slow=!slow;video.playbackRate=slow?.5:1;el('judgeSlow').setAttribute('aria-pressed',String(slow))};
  el('judgeStop').checked=localStorage.getItem('fpv-judge-stop')!=='no';
  el('judgeStop').onchange=()=>{localStorage.setItem('fpv-judge-stop',el('judgeStop').checked?'yes':'no');el('judgeStop').blur()};
  el('judgeFavourite').onclick=favourite;el('judgeBuild').onclick=build;el('judgeFinish').onclick=finish;el('judgeFresh').onclick=fresh;
  el('judgeAfter').onclick=()=>compare(false);el('judgeBefore').onclick=()=>compare(true);
  el('goReview').onclick=el('shortsToReview').onclick=enter;
  el('judgeTitle').textContent='';
  el('judgeStart').onclick=()=>showShorts();
  document.addEventListener('keydown',e=>{
    if(!visible()||!batch||busy||e.repeat||e.ctrlKey||e.metaKey||e.altKey||document.querySelector('dialog[open]'))return;
    // Digits by their place on the keyboard: no Shift needed on a French one.
    const v={Digit1:1,Digit2:2,Digit3:3,Numpad1:1,Numpad2:2,Numpad3:3}[e.code];
    const run=v?()=>decide(v):{' ':toggle,ArrowRight:next,ArrowLeft:()=>el('judgePrevious').click(),h:favourite,H:favourite,b:putBack,B:putBack,
      k:()=>shift(-3),K:()=>shift(-3),l:()=>shift(3),L:()=>shift(3)}[e.key];
    if(nudge&&!/^[kl]$/i.test(e.key)){if(run)e.preventDefault();return}
    if(run){e.preventDefault();run()}
  });
  // Space must not also press the button that was clicked last.
  document.addEventListener('keyup',e=>{if(e.code==='Space'&&visible()&&!document.querySelector('dialog[open]'))e.preventDefault()});
  return {draw,leave,visible,forget:()=>failed.clear()}
})();
