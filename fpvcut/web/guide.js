'use strict';
// The Quick guide opens on a chart of the whole way, from a flight to a short.
(()=>{
  const steps={
    folder:['Add a folder','Choose a folder of flights once. The videos stay where they are, and new flights appear by themselves.'],
    mark:['Mark','Watch a flight and press M on each trick. No need to judge its quality precisely: the review will tell.'],
    crash:['Crashes','FPV Cut suggests possible crashes. Confirm or ignore them. Optional.'],
    identify:['Identify','Name the tricks, and correct the quality and energy when you feel sure. Optional.'],
    pick:['Pick moments','Filter your sessions. K for a key moment, F for filler, then Create the edit.'],
    setup:['01 Setup','Name the edit, choose its folder and check the flights.'],
    music:['02 Music','Choose the track. FPV Cut finds its energy, its rises and its kicks. Correct a part if it feels wrong.'],
    edit:['03 Edit','Choose the number of shorts, their length and pace, then Build shorts. These are drafts to judge.'],
    review:['04 Review','Each shot plays and stops at its end. Press 1 for bad, 2 for good or 3 for super, and the next one starts. H marks a favourite. Build the next round: super shots stay, the others meet something new. Repeat until you like it.'],
    effects:['05 Effects','Slow motion, zoom and glitch on your shorts.'],
    render:['06 Render','Layouts, title and export from the original videos, ready for TikTok and Instagram.']};
  const nodes=[...document.querySelectorAll('#flow [data-step]')];
  function explain(id){
    for(const b of nodes)b.setAttribute('aria-pressed',String(b.dataset.step===id));
    const [title,text]=steps[id];el('flowText').replaceChildren(make('strong','',title),make('p','',text))
  }
  for(const b of nodes)b.onclick=()=>explain(b.dataset.step);
  explain('review');
  el('guideTile').onclick=()=>el('guideOpen').click()
})();
