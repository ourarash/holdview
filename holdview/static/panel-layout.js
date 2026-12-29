// Shared, bounded panel resizing, following Proseview's edge-handle behavior.
export function setupPanelLayout() {
  const shell=document.querySelector("#appShell"), left=document.querySelector(".repo-sidebar"), right=document.querySelector("#discussPanel") || document.querySelector(".agent-dock");
  if(!left || !right) return;
  let widths={left:236,right:420};const preferred={...widths},appliers={};
  for(const side of ["left","right"]) {
    try { widths[side]=Number(localStorage.getItem("holdview-"+side+"-width")) || widths[side]; } catch {}
    preferred[side]=widths[side];
    const panel=side==="left"?left:right;
    let handle=panel.querySelector(side==="left"?".sidebar-resize-handle":".discuss-resize-handle");
    if(!handle) { handle=document.createElement("div");handle.className="sidebar-resize-handle";panel.append(handle); }
    handle.tabIndex=0; handle.setAttribute("role","separator");handle.setAttribute("aria-orientation","vertical");handle.setAttribute("aria-label","Resize "+(side==="left"?"Files":"Agents")+" panel");
    const apply=(value,remember=true)=>{
      const other=side==="left"?(shell.classList.contains("dock-closed")?0:widths.right):(shell.classList.contains("sidebar-closed")?0:widths.left);
      const rail=innerWidth>760?48:0;
      const min=side==="left"?160:300,max=Math.max(min,Math.min(side==="left"?520:Infinity,innerWidth-rail-other-360)); // Agents panel: only keep room for the middle panel.
      widths[side]=Math.round(Math.max(min,Math.min(max,value)));
      if(side==="left") {left.style.width=widths.left+"px";left.style.minWidth=widths.left+"px";}
      else right.style.setProperty("--agent-panel-width",widths.right+"px");
      for(const [k,v] of Object.entries({min,max,now:widths[side]}))handle.setAttribute("aria-value"+k,String(v));
      if(remember)preferred[side]=widths[side];
      if(remember)try{localStorage.setItem("holdview-"+side+"-width",String(widths[side]));}catch{}
    };
    handle.onpointerdown=(event)=>{
      if(innerWidth<=700)return;
      event.preventDefault();const start=event.clientX,w=widths[side],selection=document.body.style.userSelect;
      handle.setPointerCapture(event.pointerId);document.body.style.userSelect="none";handle.classList.add("is-dragging");
      const move=(e)=>apply(w+(e.clientX-start)*(side==="left"?1:-1));
      const done=()=>{document.body.style.userSelect=selection;handle.classList.remove("is-dragging");handle.removeEventListener("pointermove",move);handle.removeEventListener("pointerup",done);handle.removeEventListener("pointercancel",done);handle.removeEventListener("lostpointercapture",done);};
      handle.addEventListener("pointermove",move);handle.addEventListener("pointerup",done);handle.addEventListener("pointercancel",done);handle.addEventListener("lostpointercapture",done);
    };
    handle.onkeydown=(e)=>{if(!["ArrowLeft","ArrowRight","Home","End"].includes(e.key))return;e.preventDefault();apply(e.key==="Home"?0:e.key==="End"?Infinity:widths[side]+(e.key==="ArrowRight"?1:-1)*(e.shiftKey?50:20));};
    appliers[side]=apply;
    window.addEventListener("resize",()=>{if(innerWidth>700)apply(preferred[side],false);});
    apply(widths[side],false);
  }
  new MutationObserver(()=>{if(innerWidth>700){appliers.left(preferred.left,false);appliers.right(preferred.right,false);}}).observe(shell,{attributes:true,attributeFilter:["class"]});
}
