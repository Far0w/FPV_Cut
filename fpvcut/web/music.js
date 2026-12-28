'use strict';
// Step 2: listen to the track, mark accents and correct its energy. The server
// measures. This page only draws the result and stores what the user changes.
const musicStep=(()=>{
  const page=el('musicPage'),track=el('track'),list=el('trackList');
  const overview=el('overview'),closeup=el('closeup');
  const NAMES=['','Calm','Easy','Medium','High','Peak'];
  const COLORS=['','#5b7fa6','#4fb3a5','#c9b458','#f0913a','#f2545b'];
  const PACES=['','Calm','Relaxed','Lively','Punchy','Frantic'];
  const NEAR=8;             // Seconds shown in the close-up
  const views=new Map(),asked=new Map(),failed=new Map();
  let loaded='',picked=0,request=0;
  const visible=()=>!page.hidden;
  const tracks=()=>media.filter(m=>m.kind==='audio');
  const view=()=>views.get(state.music);

  function levelOf(energy,levels){
    let best=1;
    for(let n=2;n<=5;n++)if(energy>=(levels[n-1]+levels[n])/2)best=n;
    return best
  }
  // Measured parts, cut where the user asked, with the levels set by hand.
  function parts(){
    const heard=view();
    if(!heard)return[];
    const starts=new Set(heard.sections.map(s=>s[0])),end=heard.sections.at(-1)[1];
    const cuts=new Set(state.energy.splits);
    for(const [a,b] of state.energy.levels){cuts.add(a);cuts.add(b)}
    const edges=[...new Set([...starts,...cuts,end])].filter(t=>t>=0&&t<=end).sort((a,b)=>a-b);
    return edges.slice(0,-1).map((start,i)=>{
      const stop=edges[i+1],middle=(start+stop)/2;
      const own=state.energy.levels.find(([a,b])=>a<=middle&&middle<b);
      const energy=own?heard.levels[own[2]]:heard.sections.find(([a,b])=>a<=middle&&middle<b)[2];
      return {start,stop,energy,level:levelOf(energy,heard.levels),manual:!!own,split:!starts.has(start)}
    })
  }
  const partAt=(all,t)=>all.find(p=>p.start<=t&&t<p.stop)||all.at(-1);
  // What the energy does around an accent: the start of another part is a turn.
  function turn(all,t){
    const i=all.findIndex((p,k)=>k&&Math.abs(p.start-t)<=.8);
    if(i<0)return null;
    const step=all[i].energy-all[i-1].energy;
    return Math.abs(step)<.09?null:{up:step>0,level:all[i].level}
  }
  function shotSeconds(energy){
    const heard=view(),options=state.shortOptions;
    const seconds=heard?.paces[options.pace];
    return seconds?seconds*(options.follow?heard.stretch[Math.round(100*energy)]:1):null
  }

  function listen(){
    const name=state.music;
    if(!name||views.has(name)||asked.has(name)||failed.has(name))return;
    asked.set(name,post('music',{name}).then(result=>views.set(name,result))
      .catch(err=>failed.set(name,err.message))
      .finally(()=>{asked.delete(name);draw()}));
    draw()
  }
  function open(){
    if(busy)return;
    leaveQueue();leaveShorts();source.pause();el('result').pause();
    el('editor').hidden=el('montage').hidden=el('setup').hidden=true;
    page.hidden=false;el('paceSlot').append(el('paceTools'));
    if(!state.music&&tracks().length)state.music=tracks()[0].name;
    fillSettings();window.scrollTo(0,0);tell('');load();buttons();draw()
  }
  function leave(){track.pause();page.hidden=true}
  function load(){
    const index=media.findIndex(m=>m.name===state.music);
    if(index<0){track.removeAttribute('src');loaded='';return}
    if(loaded!==state.music){
      loaded=state.music;picked=0;
      track.src=proxyFiles.get(state.music)||'media/'+index
    }
    listen()
  }
  track.onerror=()=>{
    const item=media.find(m=>m.name===loaded);
    if(!item||!track.hasAttribute('src'))return;
    if(proxyFiles.has(loaded)){tell('This track cannot be played.',true);return}
    tell('Preparing a playback copy of the track…');
    prepareCopy(item).then(()=>{
      if(loaded===item.name)track.src=proxyFiles.get(loaded);
      tell('')
    }).catch(err=>tell(err.message,true))
  };
  const choose=name=>{draw();list.value=name;list.onchange()};
  list.onchange=()=>{
    const own=state.beats.length||state.energy.levels.length||state.energy.splits.length;
    if(own&&!confirm('Replace the music track, its accents and its energy corrections?')){list.value=state.music;return}
    state.music=list.value;state.beats=[];state.energy={splits:[],levels:[]};
    load();changed()
  };

  function seek(t){
    track.currentTime=Math.max(0,Math.min(t,(track.duration||t)-.01));
    picked=t;draw()
  }
  function mark(t=track.currentTime){
    if(!state.music||busy)return;
    if(state.beats.some(b=>Math.round(b.t*30)===Math.round(t*30))){tell('There is already an accent here.');return}
    state.beats.push({t});state.beats.sort((a,b)=>a.t-b.t);changed()
  }
  // Corrections change the shorts, never the marked accents or the long edit.
  function corrected(message){resetBatch();remember();draw();buttons();tell(message)}
  function setLevel(level){
    const part=partAt(parts(),picked),rows=[];
    for(const [a,b,n] of state.energy.levels){
      if(a<part.start)rows.push([a,Math.min(b,part.start),n]);
      if(b>part.stop)rows.push([Math.max(a,part.stop),b,n])
    }
    if(level)rows.push([part.start,part.stop,level]);
    state.energy.levels=rows.sort((a,b)=>a[0]-b[0]);
    corrected(level?'Energy set to '+NAMES[level]+'.':'Back to the measured energy.')
  }
  function split(){
    const t=Math.round(track.currentTime*100)/100,part=partAt(parts(),t);
    if(t-part.start<.5||part.stop-t<.5){tell('Move the playhead at least half a second away from the edges of this part.',true);return}
    state.energy.splits=[...state.energy.splits,t].sort((a,b)=>a-b);
    picked=t;corrected('Split at '+time(t)+'. Now choose the energy of this part.')
  }
  function join(){
    const part=partAt(parts(),picked);
    state.energy.splits=state.energy.splits.filter(t=>t!==part.start);
    // The earlier part takes over, with its own level if it had one.
    const before=partAt(parts(),part.start-.01);
    picked=before.start;
    const rows=state.energy.levels.filter(([a,b])=>b<=before.start||a>=part.stop);
    const own=state.energy.levels.find(([a,b])=>a<=before.start&&before.start<b);
    state.energy.levels=own?[...rows,[before.start,part.stop,own[2]]].sort((a,b)=>a[0]-b[0]):rows;
    corrected('Parts joined.')
  }

  function canvasFor(canvas){
    const ratio=devicePixelRatio||1,box=canvas.getBoundingClientRect();
    const w=Math.round(box.width*ratio),h=Math.round(box.height*ratio);
    if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h}
    const pen=canvas.getContext('2d');
    pen.setTransform(ratio,0,0,ratio,0,0);pen.clearRect(0,0,box.width,box.height);
    return [pen,box.width,box.height]
  }
  function wave(pen,heard,all,from,to,width,height,step){
    // The height is the loudness, the colour is the energy.
    const middle=height/2,x=t=>(t-from)/(to-from)*width;
    let k=0;
    for(let px=0;px<width;px+=step){
      const a=from+px/width*(to-from),b=from+(px+step)/width*(to-from);
      if(a<0||a>=heard.length)continue;
      while(k<all.length-1&&all[k].stop<=a)k++;
      let top=0;
      for(let i=Math.floor(a*10);i<=Math.floor(b*10);i++)top=Math.max(top,heard.volume[i]||0);
      const size=Math.max(1,Math.min(1,top/.62)*(height-14)/2);
      pen.fillStyle=COLORS[all[k].level];
      pen.fillRect(px,middle-size,Math.max(1,step-1),2*size)
    }
    return x
  }
  function drawOverview(){
    const heard=view();if(!heard)return;
    const all=parts(),[pen,w,h]=canvasFor(overview),active=partAt(all,picked);
    pen.fillStyle='#ffffff14';
    pen.fillRect(active.start/heard.length*w,0,(active.stop-active.start)/heard.length*w,h);
    const x=wave(pen,heard,all,0,heard.length,w,h,3);
    // The measured curve, so a correction can be compared with it.
    pen.strokeStyle='#ffffffb0';pen.lineWidth=1.5;pen.beginPath();
    heard.curve.forEach((v,i)=>pen.lineTo(x(i*.5+.25),h-4-v*(h-8)));
    pen.stroke();
    pen.fillStyle='#000';
    for(const part of all.slice(1))pen.fillRect(x(part.start)-1,0,2,h);
    drawAccents(pen,x,h,0,heard.length);
    pen.fillStyle='#fff';pen.fillRect(x(track.currentTime)-1,0,2,h)
  }
  function drawAccents(pen,x,h,from,to){
    for(const beat of state.beats){
      if(beat.t<from||beat.t>to)continue;
      const at=x(beat.t),size=7;
      pen.fillStyle='#83d6ed';pen.strokeStyle='#0a0b0b';pen.lineWidth=2;
      pen.beginPath();pen.moveTo(at-size,0);pen.lineTo(at+size,0);pen.lineTo(at,size*1.7);pen.closePath();
      pen.stroke();pen.fill()
    }
  }
  function drawCloseup(){
    const heard=view();if(!heard)return;
    const now=track.currentTime,from=now-NEAR/2,to=now+NEAR/2;
    const [pen,w,h]=canvasFor(closeup),all=parts();
    pen.globalAlpha=.42;
    const x=wave(pen,heard,all,from,to,w,h,Math.max(2,w/(NEAR*10)));
    pen.globalAlpha=1;
    for(const [t,strength,bass] of heard.hits){
      if(t<from||t>to)continue;
      const size=(h-10)*Math.max(.12,strength);
      pen.fillStyle=bass>=.5?'#f7c408':'#e8ecee';
      pen.fillRect(x(t)-(bass>=.5?1.5:.5),h-size,bass>=.5?3:1,size)
    }
    drawAccents(pen,x,h,from,to);
    pen.fillStyle='#fff';pen.fillRect(w/2-1,0,2,h)
  }
  // Highlight the last row the music has reached, and keep it in sight.
  function follow(rows){
    let last=null;
    for(const row of rows.children)if(+row.dataset.t<=track.currentTime+.02)last=row;
    const before=rows.querySelector('.reached');
    if(before===last)return;
    before?.classList.remove('reached');before?.removeAttribute('aria-current');
    if(!last)return;
    last.classList.add('reached');last.setAttribute('aria-current','true');
    if(!track.paused)rows.scrollTop=last.offsetTop-rows.offsetTop-rows.clientHeight/3
  }
  function playhead(){
    follow(el('foundList'));follow(el('beats'));
    el('trackClock').textContent=time(track.currentTime)+(Number.isFinite(track.duration)?' / '+time(track.duration):'');
    drawOverview();drawCloseup();
    const heard=view();if(!heard)return;
    const part=partAt(parts(),track.currentTime);
    el('nowLevel').textContent=NAMES[part.level];el('nowLevel').style.color=COLORS[part.level]
  }
  function animate(){
    request=0;if(!visible())return;
    if(!track.paused){picked=track.currentTime;const part=partAt(parts(),picked);if(part&&part.start!==shownPart)drawPart()}
    playhead();
    if(!track.paused&&!track.ended)request=requestAnimationFrame(animate)
  }
  for(const event of ['playing','pause','seeked','loadedmetadata','ended'])track.addEventListener(event,()=>{if(!request)animate()});
  new ResizeObserver(()=>{if(visible())playhead()}).observe(overview);
  overview.onclick=event=>{
    const box=overview.getBoundingClientRect(),heard=view();
    if(heard)seek((event.clientX-box.left)/box.width*heard.length)
  };
  closeup.onclick=event=>{
    const box=closeup.getBoundingClientRect(),heard=view();
    if(!heard)return;
    const t=track.currentTime+((event.clientX-box.left)/box.width-.5)*NEAR;
    // Land on the hit under the pointer rather than a few pixels beside it.
    const near=heard.hits.reduce((best,hit)=>Math.abs(hit[0]-t)<Math.abs(best-t)?hit[0]:best,Infinity);
    seek(Math.abs(near-t)<.08?near:t)
  };

  let shownPart=-1;
  function drawPart(){
    const heard=view(),all=parts();
    if(!heard)return;
    const part=partAt(all,picked);shownPart=part.start;
    el('partTitle').textContent=time(part.start)+' – '+time(part.stop);
    const seconds=shotSeconds(part.energy);
    el('partInfo').textContent=(part.manual?'Set by you':'Measured')+(seconds?' · shots of about '+seconds.toFixed(1)+' s':' · cuts follow your accents only');
    const row=el('partLevels');row.replaceChildren();
    for(let n=1;n<=5;n++){
      const button=action(NAMES[n],()=>setLevel(n));
      button.style.setProperty('--level',COLORS[n]);button.setAttribute('aria-pressed',String(part.level===n));
      row.append(button)
    }
    const auto=action('Measured',()=>setLevel(0));auto.disabled=busy||!part.manual;auto.title='Forget my correction';
    row.append(auto);
    el('joinPart').hidden=!part.split;el('joinPart').disabled=el('splitPart').disabled=busy
  }
  function jump(t,text){
    const button=action(text,()=>seek(t));button.className='seekMarker';button.title='Jump to '+time(t);return button
  }
  function drawLists(){
    const heard=view(),all=parts(),rows=el('beats');
    rows.replaceChildren();
    state.beats.forEach((beat,i)=>{
      const row=item('',[['×','Delete accent',()=>state.beats.splice(i,1)]]),label=row.querySelector('.marker-title');
      label.append(jump(beat.t,(i+1)+'. '+time(beat.t)));
      if(heard){
        const change=turn(all,beat.t),here=partAt(all,beat.t);
        label.append(make('small',change?(change.up?'rises':'falls'):'',change?(change.up?'↑ Rises to ':'↓ Falls to ')+NAMES[change.level]:NAMES[here.level]))
      }
      row.dataset.t=beat.t;rows.append(row)
    });
    el('nb').textContent=state.beats.length;el('emptyBeats').hidden=state.beats.length>0;
    const found=el('foundList');found.replaceChildren();
    el('foundPanel').hidden=!heard;if(!heard)return;
    const free=t=>state.beats.every(b=>Math.abs(b.t-t)>.35);
    const turns=all.slice(1).map(p=>({t:p.start,change:turn(all,p.start)})).filter(m=>m.change);
    const drops=heard.drops.filter(t=>turns.every(m=>Math.abs(m.t-t)>1)).map(t=>({t}));
    const moments=[...turns,...drops];
    moments.push(...heard.bass.filter(t=>moments.every(m=>Math.abs(m.t-t)>1)).map(t=>({t,bass:true})));
    for(const {t,change,bass} of moments.filter(m=>free(m.t)&&(!m.bass||el('showBass').checked)).sort((a,b)=>a.t-b.t)){
      const row=make('div','entry'),label=make('span','marker-title');
      label.append(jump(t,time(t)),make('small',change?(change.up?'rises':'falls'):'',
        change?(change.up?'↑ Rises to ':'↓ Falls to ')+NAMES[change.level]:bass?'Strong bass hit':'The bass comes back'));
      row.append(label,action('+ Accent',()=>mark(t)));row.dataset.t=t;found.append(row)
    }
    el('foundCount').textContent=found.childElementCount
  }
  function draw(){
    if(!visible())return;
    const names=tracks().map(m=>m.name);
    if([...list.options].map(o=>o.value).join('\n')!==names.join('\n'))list.replaceChildren(...names.map(n=>new Option(n,n)));
    list.value=state.music;list.disabled=busy||!names.length;
    const heard=view(),error=failed.get(state.music);
    el('noTrack').hidden=names.length>0;el('trackPanel').hidden=!names.length;
    el('trackMap').hidden=el('partPanel').hidden=!heard;
    el('trackWait').hidden=!!heard;el('trackWait').classList.toggle('error',!!error);
    el('trackWait').textContent=error||'Listening to the track. This takes a few seconds, once per track…';
    el('retryTrack').hidden=!error;
    el('markAccent').disabled=busy||!state.music;
    if(heard){
      const all=parts(),total=all.reduce((sum,p)=>sum+p.energy*(p.stop-p.start),0)/heard.length;
      el('trackFacts').textContent=(heard.tempo?'About '+heard.tempo+' BPM · ':'No steady tempo · ')+NAMES[levelOf(total,heard.levels)]+' on average, up to '+NAMES[Math.max(...all.map(p=>p.level))];
      drawPart()
    }else el('trackFacts').textContent='';
    el('trackLength').textContent=el('lengthHint').textContent==='—'?'':'Suggested length for your marked footage · '+el('lengthHint').textContent;
    drawLists();playhead();showPace()
  }
  const paceText=()=>{
    const pace=+el('pace').value,heard=view(),seconds=heard?.paces[pace]||{2:2.6,3:2,4:1.4,5:.75}[pace];
    if(!seconds)return PACES[pace]+' · about 4 s per shot, on your accents only';
    if(!state.shortOptions.follow)return PACES[pace]+' · about '+seconds.toFixed(1)+' s per shot';
    if(!heard)return PACES[pace]+' · '+seconds.toFixed(1)+' s per shot on the strongest parts, longer on calm ones';
    const all=parts().map(p=>seconds*heard.stretch[Math.round(100*p.energy)]);
    return PACES[pace]+' · '+Math.min(...all).toFixed(1)+' to '+Math.max(...all).toFixed(1)+' s per shot in this track'
  };
  const nameAt=energy=>{const heard=view();return NAMES[levelOf(energy,heard?.levels||{1:.1,2:.26,3:.42,4:.58,5:.8})]};
  el('goMusic').onclick=open;
  el('markAccent').onclick=()=>mark();
  el('splitPart').onclick=split;el('joinPart').onclick=join;
  el('showBass').onchange=drawLists;
  el('retryTrack').onclick=()=>{failed.delete(state.music);listen()};
  function toggle(){if(track.paused)track.play().catch(()=>{});else track.pause()}
  el('playTrack').onclick=toggle;
  return {draw,choose,leave,visible,mark,toggle,paceText,nameAt,names:NAMES,colors:COLORS}
})();
