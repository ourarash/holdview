export async function organizeFiles({api,esc,modal,refresh,toast}) {
  modal('Organize saved files','<p role="status">Preparing a preview. Files have not moved.</p>');
  const plan=await api('/api/files/organize/preview',{});
  const changes=plan.moves.length+(plan.metadata_updates?.length || 0);
  const rows=plan.moves.map(move=>`<tr><td>${esc(move.old)}</td><td>${esc(move.new)}</td></tr>`).join('');
  modal('Organize saved files',`${plan.pending_migration?'<p class="callout">A file move was interrupted. Use Undo last file moves to restore its original locations before organizing again.</p>':''}<p>${plan.moves.length} files can move into company folders. Original bytes and saved links are preserved. Unknown companies stay in Unfiled.</p>${rows?`<div class="table-wrap"><table><thead><tr><th>Current location</th><th>New location</th></tr></thead><tbody>${rows}</tbody></table></div>`:'<p>No file moves are needed.</p>'}${changes?`<button class="primary-pill" id="applyFileOrganization">Organize ${plan.moves.length} files${plan.metadata_updates?.length?` · ${plan.metadata_updates.length} document details`:''}</button>`:''}<p id="organizationStatus" role="status"></p><button class="pill-btn" id="undoFileOrganization" ${plan.last_migration?'':'hidden'}>Undo last file moves</button>`);
  const apply=document.querySelector('#applyFileOrganization'),undo=document.querySelector('#undoFileOrganization'),status=document.querySelector('#organizationStatus');
  let manifest=plan.last_migration;
  if(apply)apply.onclick=async()=>{apply.disabled=true;try{const result=await api('/api/files/organize/apply',{signature:plan.signature});manifest=result.manifest;undo.hidden=false;status.textContent=`Moved ${result.moved} files. Saved citations still resolve. Rollback record: ${manifest}`;await refresh(false);toast('Files organized');}catch(e){status.textContent=e.message;apply.disabled=false;}};
  undo.onclick=async()=>{undo.disabled=true;try{const result=await api('/api/files/organize/rollback',{manifest});status.textContent=`Restored ${result.restored} file locations.`;await refresh(false);toast('File moves undone');}catch(e){status.textContent=e.message;undo.disabled=false;}};
}
