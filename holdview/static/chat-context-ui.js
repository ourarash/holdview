export function setupChatContext({api,esc,modal,state,openFile}) {
  const date=v=>/^\d{4}-\d{2}-\d{2}$/.test(v || '')?v:v?new Date(v).toLocaleString(undefined,{timeZone:state.data?.portfolio?.settings?.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone}):'Not recorded';
  const link=(path,label)=>path?.endsWith('.pdf')?'<a href="/api/file?path='+encodeURIComponent(path)+'" target="_blank" rel="noopener">'+esc(label)+' ↗</a>':'<button class="text-button" data-context-file="'+esc(path)+'">'+esc(label)+'</button>';
  return async function inspect(data) {
    const body=modal('Conversation context','<p role="status">Reading the saved inputs…</p>');
    try {
      const c=await api('/api/discussion/context',data);if(!body.isConnected)return;
      const sources=scope=>{
        const grouped=new Map();
        for(const s of c.sources.filter(s=>s.scope===scope)){
          const key = s.quote ? JSON.stringify([s.path, s.page, s.quote]) : s.path || s.name;
          if (!grouped.has(key)) grouped.set(key, {...s,pages:new Set(),whole:false});
          const g=grouped.get(key);if(s.page)g.pages.add(s.page);else g.whole=true;
        }
        return [...grouped.values()].map(s=>{
          const supplied = s.selection
            ? "Selected passage" + (s.page ? ` · p. ${s.page}` : "")
            : s.whole ? "Whole supplied document" : "Pages " + [...s.pages].sort((a,b)=>a-b).join(", ");
          const detail = s.quote ? "Selected passage" : "Saved post text";
          const text = s.quote || s.text;
          return '<li>'+(s.path?(s.available?link(s.path,s.name):esc(s.name)):esc(s.name))+
            '<small>'+esc(s.report_date?'Report dated '+s.report_date:s.captured?'Captured '+date(s.captured):'Date not recorded')+
            ' · '+esc(supplied)+' · '+esc(s.status)+'</small>'+
            (text ? `<details><summary>${detail}</summary><pre class="context-exact">${esc(text)}</pre></details>` : '')+'</li>';
        }).join('') || '<li class="muted">None recorded</li>';
      };
      const holdings=c.portfolio.holdings;
      const numeric=v=>v==null || v===''?'Unavailable':Number(v).toLocaleString(undefined,{maximumFractionDigits:2});
      body.innerHTML='<p class="help">'+(c.saved?'Actual inputs and instructions saved for this turn.':data.inspect_saved?'Saved inputs behind this review. Original sources keep their dates.':'Preview of the next message’s inputs. They are saved when you Send.')+'</p>'+
        (c.origin?.path?'<div class="context-origin"><strong>'+esc(c.origin.label || 'Saved research')+'</strong><p>Saved '+esc(date(c.origin.created))+'</p>'+link(c.origin.path,c.origin.current_matches===false?'Open current file · different or missing saved version':'Open original '+(c.origin.kind || 'document'))+'</div>':'')+
        '<dl class="ui-facts"><dt>Facts saved</dt><dd>'+esc(date(c.as_of))+'</dd><dt>Agent / model</dt><dd>'+esc(c.agent || data.agent || (data.inspect_saved?'Not recorded':'Selected agent'))+' · '+esc(c.resolved_model || c.model || data.model || (data.inspect_saved?'Model not recorded':'CLI default · model resolved when you Send'))+'</dd><dt>Web access</dt><dd>'+esc(c.saved?(c.web?'Allowed for this turn':'Off for this turn'):data.inspect_saved?(data.web_status?.used===true?'Web research recorded':data.web_status?.allowed===false?'Web research off':'Tool use was not recorded with this review'):data.case?'Off for case chats':'Allowed when you send a research question')+'</dd></dl>'+
        (c.skills?.length?'<details><summary>Skills selected for this turn</summary><ul>'+c.skills.map(s=>'<li>'+esc('$'+s.name)+'<small>'+esc(s.path)+'</small></li>').join('')+'</ul></details>':'')+
        (c.chart?'<details><summary>Chart inputs supplied</summary><dl class="ui-facts"><dt>Ticker</dt><dd>'+esc(c.chart.ticker)+'</dd><dt>Interval</dt><dd>'+esc(({'1d':'Daily','1h':'Hourly','1wk':'Weekly','1mo':'Monthly'})[c.chart.interval] || c.chart.interval)+'</dd><dt>Coverage</dt><dd>'+esc(c.chart.coverage_note)+'</dd></dl></details>':'')+'<h3>Original sources</h3><ul class="context-source-list">'+sources('original')+'</ul><h3>Added for this discussion</h3><ul class="context-source-list">'+sources('added')+'</ul>'+
        (c.saved_document?'<details><summary>Document text supplied with these inputs</summary><pre class="context-exact">'+esc(c.saved_document)+'</pre></details>':'')+'<details><summary>Saved portfolio and investing preferences</summary><p>Portfolio value: '+numeric(c.portfolio.total)+'</p>'+(holdings.length?'<div class="table-wrap"><table><thead><tr><th>Holding</th><th>Shares</th><th>Value</th><th>Weight (%)</th></tr></thead><tbody>'+holdings.map(h=>'<tr><td>'+esc(h.ticker)+'</td><td>'+numeric(h.shares)+'</td><td>'+numeric(h.value)+'</td><td>'+numeric(h.weight_total)+'</td></tr>').join('')+'</tbody></table></div>':'<p>Position details were not included in these saved inputs.</p>')+'<h4>Investing preferences supplied</h4><pre class="context-exact">'+esc(c.policy || 'Not recorded in this saved pack')+'</pre></details>'+
        (c.saved?'<details><summary>Question sent</summary><p>'+esc(c.question)+'</p></details><details><summary>App instructions supplied to the agent</summary><pre class="context-exact">'+esc(c.instructions)+'</pre></details><details><summary>Full app prompt sent, including evidence</summary><pre class="context-exact">'+esc(c.prompt)+'</pre></details>':'<p class="help">Exact prompts for older turns are available only when recorded. New turns keep an inspectable copy.</p>');
      body.onclick=e=>{const target=e.target.closest('[data-context-file]');if(target){document.querySelector('#modal').close();openFile(target.dataset.contextFile);}};
    }catch(e){body.textContent=e.message;}
  };
}
