// Reading state belongs to this document, not to the PDF opened from one of its citations.
const storageKey='holdview-brief-positions';
const positions=new Map();
let stopRestoring=()=>{};
try {
  for(const [key,value] of JSON.parse(sessionStorage.getItem(storageKey)||'[]')) positions.set(key,value);
} catch { /* Reading still works when session storage is unavailable. */ }

function sections(reader) {
  const counts=new Map();
  return [...reader.querySelectorAll('.brief-section,.brief-context-note')].map((section)=>{
    const summary=section.querySelector(':scope>summary');
    const name=(summary?.querySelector('span')||summary)?.textContent.trim()||'';
    const prefix=(section.classList.contains('brief-context-note')?'context:':'section:')+name;
    const count=counts.get(prefix)||0;counts.set(prefix,count+1);
    return {section,key:prefix+':'+count};
  });
}

function blocks(reader) {
  const result=[];
  for(const selector of ['.brief-overview','.brief-reading-header','.brief-takeaway','.brief-section-heading']) {
    const element=reader.querySelector(selector);
    if(element) result.push({key:selector,element});
  }
  for(const {section,key} of sections(reader)) {
    [...section.querySelectorAll(':scope>summary,:scope>.reading-sheet>*,:scope>.markdown>*')]
      .forEach((element,index)=>result.push({key:key+':block:'+index,element}));
  }
  return result;
}

export function rememberBriefPosition() {
  stopRestoring();
  const reader=document.querySelector('.brief-reader[data-reading-key]');
  const scroller=document.querySelector('.main-area');
  if(!reader || !scroller) return;
  const top=scroller.getBoundingClientRect().top;
  const visible=blocks(reader).map((block)=>({...block,rect:block.element.getBoundingClientRect()})).filter((block)=>block.rect.height>0);
  const above=visible.filter((block)=>block.rect.top<=top+24).sort((a,b)=>b.rect.top-a.rect.top);
  const anchor=above[0]||visible[0];
  const key=reader.dataset.readingKey;
  const rows=sections(reader);
  let mode=reader.dataset.reportExpansion||'';
  if((mode==='all' && rows.some(({section})=>!section.open)) || (mode==='none' && rows.some(({section})=>section.open))) mode='';
  positions.delete(key);
  positions.set(key,{version:reader.dataset.readingVersion,mode,
    sections:rows.map(({section,key})=>[key,section.open]),
    top:scroller.scrollTop,left:scroller.scrollLeft,
    anchor:anchor?{key:anchor.key,offset:anchor.rect.top-top}:null});
  while(positions.size>30) positions.delete(positions.keys().next().value);
  try {sessionStorage.setItem(storageKey,JSON.stringify([...positions]));} catch { /* In-memory restoration remains available. */ }
}

export function restoreBriefPosition(reader, { scroll = true } = {}) {
  stopRestoring();
  const saved=positions.get(reader.dataset.readingKey);
  const scroller=document.querySelector('.main-area');
  if(!saved || !scroller) return;
  const states=new Map(saved.sections);
  for(const {section,key} of sections(reader)) {
    if(saved.mode) section.open=saved.mode==='all';
    else if(states.has(key)) section.open=states.get(key);
  }
  if(saved.mode) reader.dataset.reportExpansion=saved.mode;
  // Keep the section choices after edits, but don't jump into unrelated new prose.
  if(!scroll || saved.version!==reader.dataset.readingVersion) return;
  const controller=new AbortController();
  let frame=0,stopped=false;
  const observer=new ResizeObserver(()=>schedule());
  const stop=()=>{stopped=true;cancelAnimationFrame(frame);observer.disconnect();controller.abort();};
  stopRestoring=stop;
  function apply() {
    if(stopped || !reader.isConnected) return stop();
    const anchor=saved.anchor && blocks(reader).find((block)=>block.key===saved.anchor.key)?.element;
    scroller.scrollTop=anchor && anchor.getBoundingClientRect().height>0
      ? scroller.scrollTop+anchor.getBoundingClientRect().top-scroller.getBoundingClientRect().top-saved.anchor.offset
      : saved.top;
    scroller.scrollLeft=saved.left;
  }
  function schedule() {cancelAnimationFrame(frame);frame=requestAnimationFrame(apply);}
  // Restoration never competes with a deliberate scroll, a section click or an evidence jump.
  for(const type of ['wheel','touchstart','pointerdown','keydown']) scroller.addEventListener(type,stop,{once:true,passive:true,capture:true,signal:controller.signal});
  for(const image of reader.querySelectorAll('img')) if(!image.complete) {
    image.addEventListener('load',schedule,{once:true,signal:controller.signal});
    image.addEventListener('error',schedule,{once:true,signal:controller.signal});
  }
  // Content above the reader (the stock header, refresh strip) can also settle late and push the
  // reader down, so watch every container between the reader and the scroller, not just the reader.
  for(let node=reader; node && node!==scroller; node=node.parentElement) observer.observe(node);
  apply();schedule();
}

window.addEventListener('pagehide',rememberBriefPosition);
