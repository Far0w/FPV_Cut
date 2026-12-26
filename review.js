'use strict';
// Decisions live outside the saved project. A source range survives a reorder,
// while a different trim must be reviewed again.
const autoReview=(()=>{
  const modal=el('autoDialog'), video=el('autoVideo'), list=el('autoList');
  const filter=el('autoFilter'), seek=el('autoSeek'), context=el('autoContext');
  const storage='review:'+location.pathname;
  let history=[], active=null, queue=[], from=0, to=0, raf=0, serial=0, notice='';
  try{
    const saved=JSON.parse(sessionStorage.getItem(storage));
    if(Array.isArray(saved))history=saved
  }catch{}
  const frames=a=>[a.name,a.start,a.end];
  const key=a=>JSON.stringify(frames(a));
  const signature=clips=>JSON.stringify([state.music,state.beats.map(b=>[b.t,b.rating]),
    clips.map(c=>[c.name,c.t,c.before,c.after,c.rating,!!c.locked,c.sync!==false])]);
  const additions=()=>cutPlan?.additions||[];
  const rejected=()=>history.filter(h=>h.exclude);
  let accepted=new Set(history.filter(h=>!h.exclude).map(h=>key(h.item)));
  const kept=a=>accepted.has(key(a));
  const pending=()=>additions().filter(a=>!kept(a));
  const duration=a=>((a.end-a.start)/cutPlan.fps).toFixed(2)+' s';
  const position=a=>time(a.position/cutPlan.fps);
  function payload(clips,actions=history){
    const data={...state,clips};
    if(!adaptive())return data;
    const blocks=actions.filter(h=>h.exclude);
    data.reviewExclusions=blocks.map(h=>frames(h.item));
    const last=blocks[blocks.length-1];
    if(last&&last.signature===signature(clips))data.reviewPairs=last.pairs;
    return data
  }
  function update(){
    const items=additions(), excluded=rejected().length;
    el('autoPanel').hidden=!adaptive()||(!cutPlan?.order&&!history.length);
    el('openAuto').disabled=busy||!items.length;
    const n=pending().length;
    const seconds=items.reduce((s,a)=>s+(a.end-a.start),0)/(cutPlan?.fps||30);
    el('autoCount').textContent=items.length?
      n+' / '+items.length+' pending · '+seconds.toFixed(2)+' s added':'No automatic footage to review';
    el('autoScope').textContent=excluded+' excluded · Inserts and extensions · Adaptive long edit only · Not saved to project';
    el('autoNotice').textContent=notice;
    el('undoAuto').hidden=!history.length;
    el('undoAuto').disabled=busy;
    el('autoPending').textContent=n+' pending';
    el('autoUndo').disabled=busy||!history.length
  }
  function confirmExport(){
    if(!adaptive())return true;
    const n=pending().length;
    if(!n)return true;
    return confirm(n+' automatic range(s) still pending. Export without reviewing them?')
  }
  function stop(){
    cancelAnimationFrame(raf);video.pause();el('autoPlay').textContent='Play'
  }
  function reset(){
    serial++;stop();video.onerror=video.onloadedmetadata=null;
    video.removeAttribute('src');video.load()
  }
  function clock(){
    if(!active)return;
    const t=video.currentTime, fps=cutPlan.fps;
    const inside=t>=active.start/fps&&t<active.end/fps;
    el('autoPhase').textContent=inside?active.kind:'Context';
    el('autoPhase').classList.toggle('active',inside);
    el('autoClock').textContent=time(t);
    seek.value=t
  }
  function finish(){
    stop();
    if(el('autoChain').checked&&queue.indexOf(active)<queue.length-1)move(1)
  }
  function tick(){
    clock();
    if(video.currentTime>=to)return finish();
    if(!video.paused)raf=requestAnimationFrame(tick)
  }
  function play(){
    if(!active||!video.readyState||busy)return;
    if(video.currentTime>=to-0.005||video.currentTime<from)video.currentTime=from;
    const token=serial;
    video.play().catch(err=>{
      if(token===serial&&err.name!=='AbortError')el('autoMessage').textContent='Press Play to start the review.'
    })
  }
  function toggle(){if(video.paused)play();else stop()}
  video.onplay=()=>{el('autoPlay').textContent='Pause';cancelAnimationFrame(raf);tick()};
  video.onpause=()=>{el('autoPlay').textContent='Play'};
  video.onended=finish;
  video.onclick=el('autoPlay').onclick=toggle;
  seek.oninput=()=>{stop();video.currentTime=Number(seek.value);clock()};
  function bounds(){
    if(!active||!Number.isFinite(video.duration))return;
    const fps=cutPlan.fps, pad=context.checked ? 0.5 : 0;
    const a=active.start/fps,b=active.end/fps;
    from=Math.max(0,a-pad);to=Math.min(video.duration,b+pad);
    if(to<=from){
      el('autoMessage').textContent='Playback is shorter than this range. Check the original file.';
      return
    }
    seek.min=from;seek.max=to;
    el('autoSpan').style.left=(a-from)*100/(to-from)+'%';
    el('autoSpan').style.width=(Math.min(b,to)-a)*100/(to-from)+'%';
    video.currentTime=from;clock();play()
  }
  context.onchange=bounds;
  function show(a){
    reset();active=a;
    const index=queue.indexOf(a);
    el('autoPrev').disabled=index<=0;
    el('autoNext').disabled=index<0||index>=queue.length-1;
    el('autoKeep').disabled=!a||kept(a);
    el('autoReject').disabled=el('autoPlay').disabled=seek.disabled=!a;
    el('autoMessage').textContent=notice;
    el('autoGrid').hidden=!a;
    if(!a){
      if(!cutPlan?.error)el('autoMessage').textContent=(notice?notice+' ':'')+'Review complete. No additions left to check.';
      return
    }
    for(const [i,b] of [...list.children].entries()){
      if(i===index)b.setAttribute('aria-current','true');else b.removeAttribute('aria-current')
    }
    list.children[index]?.scrollIntoView({block:'nearest',inline:'nearest'});
    el('autoFile').textContent=a.name;
    el('autoTimes').textContent='Source '+time(a.start/cutPlan.fps)+' – '+time(a.end/cutPlan.fps)+
      '  ·  Edit '+position(a)+'  ·  '+duration(a);
    el('autoPhase').textContent='Loading…';el('autoClock').textContent='';
    const file=media.find(m=>m.name===a.name), token=serial;
    const copy=!originalMode.has(a.name)&&proxyFiles.get(a.name);
    video.onloadedmetadata=()=>{
      if(token!==serial)return;
      if(video.videoWidth)bounds();else video.onerror()
    };
    video.onerror=async()=>{
      if(token!==serial)return;
      if(copy){el('autoMessage').textContent='Playback copy unavailable. Check this file in Setup.';return}
      el('autoMessage').textContent='Preparing playback copy…';
      try{
        await prepareCopy(file);
        if(token===serial){originalMode.delete(a.name);show(a)}
      }catch(err){if(token===serial)el('autoMessage').textContent=err.message}
    };
    video.src=copy||'media/'+media.indexOf(file);video.load()
  }
  function drawQueue(target){
    update();
    queue=filter.checked?pending():additions();
    list.replaceChildren();
    for(const a of queue){
      const b=action((kept(a)?'✓ ':'')+a.kind+' · '+duration(a),()=>show(a));
      b.toggleAttribute('data-kept',kept(a));
      b.append(make('small','','Shot '+a.shot+'  /  Edit '+position(a)));list.append(b)
    }
    show(queue.find(a=>target&&key(a)===key(target))||
         queue.find(a=>target&&a.position>=target.position)||queue[0]||null)
  }
  function move(delta){
    const next=queue[queue.indexOf(active)+delta];
    if(!busy&&next)show(next)
  }
  function describeChange(previous,next){
    const used=new Set(next.order||[]);
    const missing=(previous?.order||[]).filter(i=>i!==null&&!used.has(i));
    const report=[];
    if(next.error)report.push(next.error);
    if(missing.length)report.push('No longer used: '+missing.map(i=>clipTitle(state.clips[i])).join(', ')+'.');
    if(next.frames<previous?.frames)report.push('Shorter edit: '+(next.frames/next.fps).toFixed(2)+' s. Undo to restore.');
    return report.join(' ')
  }
  async function decide(kind){
    if(busy||(!active&&kind!=='undo'))return;
    const undo=kind==='undo';
    if(undo&&!history.length)return;
    const item=undo?history[history.length-1].item:active;
    if(!undo&&kind==='keep'&&kept(item))return;
    const entry=undo?history[history.length-1]:{item,exclude:kind==='exclude'};
    const previous=cutPlan;
    if(!undo&&entry.exclude){
      entry.signature=signature(state.clips);
      entry.pairs=payload(state.clips).reviewPairs||cutPlan.pairs
    }
    const proposed=undo?history.slice(0,-1):[...history,entry];
    stop();
    if(entry.exclude){
      planningRevision++;clearTimeout(planTimer);
      busy=true;buttons();el('autoGrid').inert=true;el('autoDecisions').inert=true;
      el('autoMessage').textContent='Rebuilding with the same sync points…';
      try{
        const next=syncCount()&&state.beats.length?await post('assignment',payload(state.clips,proposed)):null;
        notice=next?describeChange(previous,next):'';
        if(!notice&&next){
          const added=next.additions.filter(a=>!previous?.additions?.some(old=>key(old)===key(a)));
          notice=(undo?'Decision undone.':'Range excluded.')+' '+added.length+' new or changed range(s).'
        }
        usePlan(next);
        // Only the long edit changed. Preserve the independent shorts batch.
        el('result').pause();el('output').hidden=el('download').hidden=el('ranges').hidden=true;
        el('savedOutputs').textContent=''
      }catch(err){
        el('autoMessage').textContent='Review unchanged. '+err.message;tell(err.message,true);return
      }finally{
        busy=false;el('autoGrid').inert=false;el('autoDecisions').inert=false;buttons()
      }
    }
    history=proposed;
    accepted=new Set(history.filter(h=>!h.exclude).map(h=>key(h.item)));
    try{sessionStorage.setItem(storage,JSON.stringify(history))}catch{notice+=' Decisions are only available until refresh.'}
    draw();
    if(modal.open){
      filter.checked=undo?!kept(item):true;
      drawQueue(item)
    }
  }
  el('openAuto').onclick=()=>{
    source.pause();el('result').pause();
    filter.checked=!!pending().length;
    modal.showModal();drawQueue()
  };
  el('autoClose').onclick=()=>modal.close();
  modal.onclose=()=>{reset();active=null};
  filter.onchange=()=>drawQueue(active);
  el('autoPrev').onclick=()=>move(-1);el('autoNext').onclick=()=>move(1);
  el('autoKeep').onclick=()=>decide('keep');
  el('autoReject').onclick=()=>decide('exclude');
  el('autoUndo').onclick=el('undoAuto').onclick=()=>decide('undo');
  modal.addEventListener('keydown',e=>{
    if(busy||e.altKey||e.ctrlKey||e.metaKey||e.repeat)return;
    const fn={k:()=>decide('keep'),x:()=>decide('exclude'),z:()=>decide('undo'),
      arrowleft:()=>move(-1),arrowright:()=>move(1),' ':toggle}[e.key.toLowerCase()];
    if(fn){e.preventDefault();fn()}
  });
  return {update,payload,confirmExport,clearNotice:()=>{notice=''}}
})();
