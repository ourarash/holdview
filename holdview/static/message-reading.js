const labels={'Fact':'From a source','Inference':'Reviewer’s interpretation','Analyst opinion':'Analyst’s view'};
export function readableMessage(html) {
  const root=document.createElement('div');root.innerHTML=html;
  const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT),nodes=[];
  while(walker.nextNode())if(!walker.currentNode.parentElement.closest('a,code,pre,button'))nodes.push(walker.currentNode);
  for(const node of nodes){
    const matches=[...node.textContent.matchAll(/\[(Fact|Inference|Analyst opinion)\]/g)];if(!matches.length)continue;
    const fragment=document.createDocumentFragment();let start=0;
    for(const m of matches){fragment.append(node.textContent.slice(start,m.index));const label=document.createElement('span');label.className='message-evidence-label';label.textContent=labels[m[1]];fragment.append(label);start=m.index+m[0].length;}
    fragment.append(node.textContent.slice(start));node.replaceWith(fragment);
  }
  return root.innerHTML;
}
