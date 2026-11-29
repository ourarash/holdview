// Local, lazy Mermaid rendering. No network diagrams, HTML labels or clickable graph actions.
let library,queue=Promise.resolve();const cache=new Map();let sequence=0;
function load() {
  if(!library)library=new Promise((resolve,reject)=>{
    const script=document.createElement('script');script.src='/static/vendor/mermaid.min.js';
    script.onload=()=>resolve(window.mermaid);script.onerror=()=>{library=null;script.remove();reject(Error('The diagram renderer could not load.'));};document.head.append(script);
  });
  return library;
}
function safeSource(source) {
  return source.length<=12000 && /^(flowchart|graph|pie|sequenceDiagram)\b/.test(source.trim()) &&
    !/%%\{|^---|<(?:[a-z!/])|@\{|url\s*\(|^\s*(?:click|style|classDef|linkStyle)\b/im.test(source);
}
export function setupDiagrams(root=document.body) {
  function scan() {
    for(const code of root.querySelectorAll('pre>code.language-mermaid')) {
      if(code.closest('details:not([open])') || code.dataset.diagramQueued)continue;
      const status=code.closest('.chat-message-card')?.querySelector('.message-state')?.textContent;
      if(['running','responding','waiting'].includes(status)) {code.parentElement.classList.add('diagram-pending');continue;}
      const source=code.textContent,pre=code.parentElement;code.dataset.diagramQueued='yes';
      const figure=document.createElement('figure');figure.className='generated-diagram';figure.setAttribute('aria-label','Explanation diagram');figure.innerHTML='<p class="help" role="status">Preparing diagram…</p>';pre.replaceWith(figure);
      queue=queue.then(async()=>{
        try {
          if(!safeSource(source))throw Error('This diagram needs a supported flow, sequence or pie chart without embedded actions.');
          const theme=document.documentElement.dataset.theme || '',key=theme+'\n'+source;
          let svg=cache.get(key);
          if(!svg){
            const m=await load(),css=getComputedStyle(document.documentElement);
            m.initialize({startOnLoad:false,securityLevel:'strict',htmlLabels:false,suppressErrorRendering:true,
              maxTextSize:12000,maxEdges:100,theme:'base',fontFamily:'system-ui, sans-serif',
              themeVariables:{primaryColor:css.getPropertyValue('--surface-card').trim() || '#242828',primaryTextColor:css.getPropertyValue('--text-main').trim() || '#e5e7e6',primaryBorderColor:'#82ac9b',lineColor:'#9ba5a4',secondaryColor:'#765d5a',tertiaryColor:'#3c5149',pie1:'#82ac9b',pie2:'#bd7975',pie3:'#a598c7',pie4:'#72a9c5'},
              flowchart:{useMaxWidth:true},sequence:{useMaxWidth:true}});
            svg=(await m.render('hvdiagram'+(++sequence),source)).svg;
            cache.set(key,svg);if(cache.size>40)cache.delete(cache.keys().next().value);
          }
          if(!figure.isConnected)return;
          const template=document.createElement('template');template.innerHTML=svg;
          template.content.querySelectorAll('script,foreignObject,iframe,image,a').forEach(el=>el.remove());
          for(const el of template.content.querySelectorAll('*'))for(const attr of [...el.attributes]){
            if(/^on/i.test(attr.name) || /href$/i.test(attr.name) && !attr.value.startsWith('#') || /url\s*\(\s*['"]?(?!#)/i.test(attr.value))el.removeAttribute(attr.name);
          }
          figure.replaceChildren(template.content);
          const caption=document.createElement('figcaption');caption.textContent='AI explanation diagram · use the accompanying citations to check its claims.';figure.append(caption);
        }catch(error){
          figure.replaceChildren();const note=document.createElement('p');note.className='generated-diagram-error';note.textContent='Diagram unavailable. The accompanying explanation and sources remain available.';
          const details=document.createElement('details'),summary=document.createElement('summary'),original=document.createElement('pre');summary.textContent='Inspect diagram source';original.textContent=source;details.append(summary,original);figure.append(note,details);
        }
      });
    }
  }
  let scheduled=false;const schedule=()=>{if(scheduled)return;scheduled=true;queueMicrotask(()=>{scheduled=false;scan();});};
  new MutationObserver(schedule).observe(root,{childList:true,subtree:true});
  root.addEventListener('toggle',schedule,true);scan();
}
