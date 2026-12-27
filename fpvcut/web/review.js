'use strict';
// Subtract previously approved source frames from each new edit range.
// A small tolerance applies only to extra edges of an overlapping approval.
function unreviewed(item,approved,tolerance){
  const spans=approved.filter(a=>a.name===item.name&&a.start<item.end&&a.end>item.start)
    .sort((a,b)=>a.start-b.start);
  if(!spans.length)return [item];
  const result=[];
  let cursor=item.start;
  function add(end){
    if(end-cursor>tolerance)result.push({...item,start:cursor,end,position:item.position+cursor-item.start})
  }
  for(const a of spans){
    add(a.start);
    cursor=Math.max(cursor,a.end)
  }
  add(item.end);
  return result
}
const autoReview=(()=>{
  const modal=el('autoDialog'), video=el('autoVideo'), list=el('autoList');
  const filter=el('autoFilter'), seek=el('autoSeek'), context=el('autoContext');
  let history=[], active=null, queue=[], from=0, to=0, raf=0, serial=0, notice='';
  const key=a=>JSON.stringify([a.name,a.start,a.end]);
  const additions=()=>cutPlan?.additions||[];
  const rejected=()=>history.filter(h=>h.exclude);
  let accepted=[];
  function restore(){
    history=state.cutHistory;
    accepted=history.filter(h=>!h.exclude).map(h=>h.item);
    el('autoTolerance').value=String(state.reviewTolerance)
  }
  const unseen=a=>unreviewed(a,accepted,Math.round(state.reviewTolerance*30));
  const kept=a=>!unseen(a).length;
  const pending=()=>additions().flatMap(unseen);
  const duration=a=>((a.end-a.start)/cutPlan.fps).toFixed(2)+' s';
  const position=a=>time(a.position/cutPlan.fps);
  function payload(clips,actions=history){
    return {...state,clips,cutHistory:actions}
  }
  el('autoTolerance').onchange=()=>{
    state.reviewTolerance=Number(el('autoTolerance').value);
    remember();drawQueue(active)
  };
  function update(){
    const items=additions(), excluded=rejected().length;
    el('autoPanel').hidden=!adaptive()||(!cutPlan?.order&&!history.length);
    el('openAuto').disabled=busy||!items.length;
    const ranges=pending(), n=ranges.length, complete=items.filter(kept).length;
    const length=rows=>rows.reduce((s,a)=>s+(a.end-a.start),0);
    const total=length(items),remaining=length(ranges),fps=cutPlan?.fps||30;
    const pct=n?Math.min(99,Math.floor(100*(total-remaining)/total)):100;
    el('autoPercent').textContent=n?pct+'% reviewed':'100% · Review complete';
    el('autoProgress').value=pct;
    el('autoBreakdown').textContent=complete+' cleared · '+excluded+' excluded · '+n+
      ' pending · '+(remaining/fps).toFixed(2)+' s left';
    el('autoCount').textContent=items.length?
      (n?n+' pending · '+(remaining/fps).toFixed(2)+' s left':'Review complete')+' · '+items.length+' additions':'No automatic footage to review';
    el('autoScope').textContent=excluded+' excluded · '+complete+' cleared · '+(total/fps).toFixed(2)+
      ' s added · '+(dirty||!doc?'Save to keep decisions':'.fpv saved');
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
    const proposed=undo?history.slice(0,-1):[...history,entry];
    stop();
    notice='';
    if(entry.exclude){
      planningRevision++;clearTimeout(planTimer);
      busy=true;el('autoTolerance').disabled=el('autoClose').disabled=true;buttons();el('autoGrid').inert=true;el('autoDecisions').inert=true;
      el('autoMessage').textContent='Finding a local replacement…';
      try{
        const next=syncCount()&&state.beats.length?await post('assignment',payload(state.clips,proposed)):null;
        notice=next?describeChange(previous,next):'';
        if(!notice&&next){
          const added=next.additions.filter(a=>!previous?.additions?.some(old=>key(old)===key(a)));
          notice=(undo?'Decision undone.':next.rebuilt?'No local fit. Edit rebuilt.':'Range excluded.')+
            ' '+added.length+' new or changed range(s).'
        }
        usePlan(next);
        resetBatch();
        el('result').pause();el('output').hidden=el('download').hidden=el('ranges').hidden=true;
        el('savedOutputs').textContent=''
      }catch(err){
        el('autoMessage').textContent='Review unchanged. '+err.message;tell(err.message,true);return
      }finally{
        busy=false;el('autoTolerance').disabled=el('autoClose').disabled=false;el('autoGrid').inert=false;el('autoDecisions').inert=false;buttons()
      }
    }
    state.cutHistory=proposed;
    restore();remember();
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
  modal.oncancel=e=>{if(busy)e.preventDefault()};
  modal.onclose=()=>{reset();active=null};
  filter.onchange=()=>drawQueue(active);
  el('autoPrev').onclick=()=>move(-1);el('autoNext').onclick=()=>move(1);
  el('autoKeep').onclick=()=>decide('keep');
  el('autoReject').onclick=()=>decide('exclude');
  el('autoUndo').onclick=el('undoAuto').onclick=()=>decide('undo');
  document.addEventListener('keydown',e=>{
    if(!modal.open)return;
    if(busy||e.altKey||e.ctrlKey||e.metaKey||e.repeat)return;
    const fn={k:()=>decide('keep'),x:()=>decide('exclude'),z:()=>decide('undo'),
      arrowleft:()=>move(-1),arrowright:()=>move(1),' ':toggle}[e.key.toLowerCase()];
    if(fn){e.preventDefault();fn()}
  });
  return {restore,update,payload,confirmExport,clearNotice:()=>{notice=''}}
})();
