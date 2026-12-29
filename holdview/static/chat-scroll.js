// Proseview: follow only while already at the bottom; preserve the reader's position.
export function captureScroll(log,thread,signature) {
  const changed=log.dataset.thread!==thread;
  return {top:log.scrollTop,atBottom:changed || log.scrollHeight-log.scrollTop-log.clientHeight<=8,
    activity:!changed && log._signature!=null && log._signature!==signature,thread,signature};
}
export function restoreScroll(log,previous,button) {
  log.dataset.thread=previous.thread;log._signature=previous.signature;log._following=previous.atBottom;
  if(previous.atBottom){log.scrollTop=log.scrollHeight;button.hidden=true;}
  else{log.scrollTop=previous.top;if(previous.activity)button.hidden=false;}
}
export function patchLog(log,html) {
  const template=document.createElement('template');template.innerHTML=html;
  const incoming=[...template.content.children],old=[...log.children];
  incoming.forEach((next,index)=>{
    const current=old[index];
    if(!current){log.append(next);return;}
    const open = [...current.querySelectorAll('details[open]')].map(d => d.querySelector('summary')?.textContent);
    if (open.length) {
      for (const details of next.querySelectorAll('details')) {
        if (open.includes(details.querySelector('summary')?.textContent)) details.open = true;
      }
    }
    if(current.outerHTML===next.outerHTML)return;
    const selection=getSelection();
    if(selection && !selection.isCollapsed && current.contains(selection.anchorNode)){log._deferred=true;return;}
    current.replaceWith(next);
  });
  old.slice(incoming.length).forEach(el=>el.remove());
}
export function wireScroll(log,button) {
  button.onclick=()=>{log.scrollTop=log.scrollHeight;button.hidden=true;};
  log.addEventListener('scroll',()=>{log._following=log.scrollHeight-log.scrollTop-log.clientHeight<=8;if(log._following)button.hidden=true;},{passive:true});
  const sizes=new ResizeObserver(()=>{if(log._following)log.scrollTop=log.scrollHeight;});
  new MutationObserver(()=>{sizes.disconnect();if(log.lastElementChild)sizes.observe(log.lastElementChild);}).observe(log,{childList:true});
}
