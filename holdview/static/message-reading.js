const LABEL_RE=/\[(Fact|Inference|Analyst opinion)\]/;
export function readableMessage(html) {
  const root=document.createElement('div');root.innerHTML=html;
  const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT),nodes=[];
  while(walker.nextNode())if(!walker.currentNode.parentElement.closest('a,code,pre,button'))nodes.push(walker.currentNode);
  for(const node of nodes){
    if(!LABEL_RE.test(node.textContent))continue;
    node.textContent=node.textContent.replace(/[ \t]*\[(Fact|Inference|Analyst opinion)\][ \t]*/g,(match,_,offset,str)=>{
      const before=str.slice(0,offset),after=str.slice(offset+match.length);
      const hasLeft=before.trim().length>0||!!node.previousSibling;
      const hasRight=(after.trim().length>0||!!node.nextSibling)&&!/^[.,;:!?)\]]/.test(after);
      return hasLeft&&hasRight?' ':'';
    });
  }
  for(const p of root.querySelectorAll('p')){
    if(!p.textContent.trim()&&!p.querySelector('img,br'))p.remove();
  }
  return root.innerHTML;
}
