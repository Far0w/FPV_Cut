'use strict';
// Finished films: cards, and a player that goes from one to the next. The same
// ones serve the library, with every edit, and an edit, with its own.
const exportList=(()=>{
  const dialog=el('exportDialog'),video=el('exportVideo');
  let items=[],at=0,own=[];
  const node=(name,text='',className='')=>{const n=document.createElement(name);n.textContent=text;n.className=className;return n};
  const size=bytes=>bytes<1e6?Math.max(1,Math.round(bytes/1e3))+' KB':bytes<1e9?Math.round(bytes/1e6)+' MB':(bytes/1e9).toFixed(1)+' GB';
  const when=f=>new Date(f.date*1000).toLocaleString([],{dateStyle:'medium',timeStyle:'short'});
  function cards(films,{owner=false}={}){
    return films.map((f,i)=>{
      const box=node('div','','card film'),main=node('button','','cardOpen'),image=node('img'),words=node('span','','cardText');
      image.alt='';image.loading='lazy';image.src='exports/picture/'+f.id+'?'+f.stamp;image.onerror=()=>image.classList.add('blank');
      words.append(node('strong',f.name),node('small',(owner?f.edit+' · ':'')+f.kind),node('small',when(f)+' · '+size(f.size)));
      main.title='Play '+f.name;main.append(image,words);main.onclick=()=>open(films,i);
      box.append(main);return box
    })
  }
  function open(films,index){
    items=films;at=index;draw();
    if(!dialog.open)dialog.showModal()
  }
  function draw(){
    const f=items[at];
    el('exportTitle').textContent=f.name;
    el('exportInfo').textContent=f.edit+' · '+f.kind+' · '+when(f)+' · '+size(f.size);
    el('exportPrevious').disabled=at<=0;el('exportNext').disabled=at>=items.length-1;
    video.onerror=()=>{if(dialog.open)el('exportInfo').textContent='This film cannot be played. It may have been moved or deleted.'};
    video.poster='exports/picture/'+f.id+'?'+f.stamp;video.src='exports/file/'+f.id+'?'+f.stamp;
    video.play().catch(()=>{})
  }
  const move=step=>{if(items[at+step]){at+=step;draw()}};
  el('exportPrevious').onclick=()=>move(-1);el('exportNext').onclick=()=>move(1);
  el('exportFolder').onclick=()=>post('show-export',{id:items[at].id}).catch(err=>{el('exportInfo').textContent=err.message});
  el('exportClose').onclick=()=>dialog.close();
  // Let go of the file, or Windows refuses to move or delete it.
  dialog.addEventListener('close',()=>{video.onerror=null;video.pause();video.removeAttribute('src');video.removeAttribute('poster');video.load()});
  dialog.addEventListener('keydown',event=>{
    if(event.target===video||event.ctrlKey||event.altKey||event.metaKey)return;
    if(event.key==='ArrowLeft'){event.preventDefault();move(-1)}
    if(event.key==='ArrowRight'){event.preventDefault();move(1)}
  });
  // In an edit: the panel follows from step 3 to step 5.
  async function refresh(){
    if(!doc)return;
    try{
      const response=await reach('exports'),found=await response.json();
      if(response.ok)own=found
    }catch{/* The list comes back with the next export. */}
    show()
  }
  function show(){
    const slot=!el('renderPage').hidden?el('renderPage'):!el('montage').hidden?el('montage'):!shortPanel.hidden?shortPanel:null,panel=el('ownExports');
    if(slot&&panel.parentElement!==slot)slot.append(panel);
    panel.hidden=!own.length;el('ownExportsCount').textContent=own.length;
    if(panel.dataset.shown===JSON.stringify(own))return;
    panel.dataset.shown=JSON.stringify(own);el('ownExportList').replaceChildren(...cards(own))
  }
  return {cards,open,refresh,show}
})();
