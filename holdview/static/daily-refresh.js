// Cached workspace renders first. A small shared status endpoint tracks the work.
export function setupDailyRefresh({ state, api, esc, modal, refresh, renderView, showError }) {
  const strip = document.querySelector('#dataRefreshStrip');
  const button = document.querySelector('#refreshDataButton');
  let current, timer, checking = false, polling = null, requestVersion = 0, requestIsManual = false, queuedManual = false, ready = false, checkedDay = '', finished = '';
  const localDay = () => new Intl.DateTimeFormat('en-CA', { timeZone: state.data?.portfolio?.settings?.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone, year:'numeric',month:'2-digit',day:'2-digit' }).format(new Date());
  const time = value => value ? new Date(value).toLocaleString(undefined, { timeZone: current?.timezone || state.data?.portfolio?.settings?.timezone, month:'short', day:'numeric', hour:'numeric', minute:'2-digit' }) : 'Not checked yet';
  const running = () => current?.status === 'running';
  const checks = () => ({prices:'price checks',filings:'SEC filing checks',signals:'trend calculations',news:'news checks',fundamentals:'fundamental checks',calendar:'calendar checks',following:'disclosure checks'}[current?.phase] || 'checks');
  function elapsed() {
    const start=Date.parse(current?.started_at),end=current?.finished_at?Date.parse(current.finished_at):Date.now();
    if(!Number.isFinite(start) || !Number.isFinite(end) || end<start)return '';
    const seconds=Math.floor((end-start)/1000),minutes=Math.floor(seconds/60);
    return minutes?minutes+'m '+String(seconds%60).padStart(2,'0')+'s':seconds+'s';
  }
  function paint() {
    if (!current || !strip) return;
    const issue = ['partial','failed','interrupted'].includes(current.status);
    const reasons=[];
    if(current.summary?.tickers_with_errors)reasons.push(current.summary.tickers_with_errors+(current.summary.tickers_with_errors===1?' stock could not update':' stocks could not update'));
    button.classList.toggle('is-refreshing', running());
    button.setAttribute('aria-busy', String(running()));
    button.querySelector('span').textContent = running() ? 'Refreshing…' : 'Refresh all stocks';
    button.setAttribute('aria-label', running() ? 'View refresh progress' : 'Refresh all stocks');
    const optionalIssues = Number(Boolean(current?.summary?.news_unavailable)) + Number(Boolean(current?.summary?.fundamentals_unavailable));
    const optSuffix = optionalIssues ? ' · ' + optionalIssues + ' source' + (optionalIssues === 1 ? ' needs' : 's need') + ' attention' : '';
    const message = running() ? current.stage+(elapsed()?' · '+elapsed()+' elapsed':'') : current.status === 'disabled' ? current.stage : current.status === 'failed' ? 'Refresh could not finish · ' + current.stage : current.finished_at ? (!issue && optionalIssues ? 'Refreshed ' + time(current.finished_at) + optSuffix + (current.summary?.sec_contact_needed ? ' · SEC filings skipped (optional)' : '') : (issue ? '' : 'Refresh complete · ') + (current.summary?.sec_contact_needed ? 'Prices checked ' : 'Prices and filings checked ') + time(current.finished_at) + (issue ? ' · ' + (reasons.join(' · ') || 'Some sources need attention') : '') + (current.summary?.sec_contact_needed ? ' · SEC filings skipped (optional)' : '') + optSuffix) : current.status === 'interrupted' ? 'The last refresh was interrupted. Retry when you’re ready.' : 'Prices and filings check automatically when you open Holdview each day.';
    const progress = running() ? '<progress class="data-refresh-bar" '+(current.total>0?'max="'+Number(current.total)+'" value="'+Number(current.completed || 0)+'" aria-label="'+esc(checks()+' completed')+'"':'aria-label="Data refresh in progress"')+'></progress>' : '';
    strip.innerHTML = '<span class="data-refresh-summary"><span class="data-refresh-message"><i class="refresh-dot '+(running()?'running':issue?'attention':current.finished_at?'complete':'')+'" aria-hidden="true"></i><span class="'+(running()?'shimmer-text':'')+'">'+esc(message)+'</span></span>'+progress+'</span><span class="refresh-strip-actions"><button class="pill-btn refresh-strip-button" data-action="daily-refresh" aria-label="'+(running()?'View refresh progress':'Refresh all stocks')+'">'+(running()?'<span class="shimmer-text">Refreshing…</span>':'Refresh all stocks')+'</button><button class="text-button" data-action="refresh-details">Details</button></span>';
    const detail = document.querySelector('#marketRefreshDetail');
    if (detail) detail.innerHTML = details();
  }
  function details() {
    const rows = Object.entries(current?.tickers || {});
    const failures = rows.filter(([,row])=>row.price_error || row.filing_error);
    const skipped = rows.filter(([,row])=>row.prices === 'skipped');
    const label = (ticker,row) => row.name && row.name !== ticker ? row.name+' ('+ticker+')' : ticker;
    const active = running(), terminal = ['complete','partial'].includes(current?.status);
    const heading = active ? 'Refreshing market data…' : current?.status === 'partial' ? 'Refresh finished · '+failures.length+(failures.length===1?' source unavailable':' sources unavailable') : current?.status === 'complete' ? 'Refresh complete' : current?.status === 'failed' ? 'Refresh could not finish' : 'Market data status';
    const count = active && current.total > 0 ? Number(current.completed || 0)+' of '+Number(current.total)+' '+checks()+' finished' : active ? 'Working in the background' : terminal ? 'Check finished' : '';
    const duration=elapsed();
    const progress = active || terminal ? '<div class="refresh-progress-panel '+(current?.status === 'partial'?'has-issues':'')+'"><div class="refresh-progress-caption"><strong class="'+(active?'shimmer-text':'')+'">'+esc(heading)+'</strong><span class="'+(active?'shimmer-text':'')+'">'+esc(count)+'</span></div><progress class="refresh-dialog-bar" '+(active?(current.total>0?'max="'+Number(current.total)+'" value="'+Number(current.completed || 0)+'"':''):'max="1" value="1"')+' aria-label="'+(active?'Refresh progress':'Refresh finished')+'"></progress><p class="refresh-current-stage'+(active?' shimmer-text':'')+'">'+esc((active?current.stage:'Finished '+time(current.finished_at))+(duration?' · '+(active?duration+' elapsed':'Took '+duration):''))+'</p></div>' : '<h3>'+esc(heading)+'</h3>';
    const describe = (row, type) => {
      const error = row[type === 'prices' ? 'price_error' : 'filing_error'];
      if (error) return '<span class="refresh-source-error">Could not update</span><small>'+esc(error)+'</small>';
      const value = row[type];
      return esc(value === 'updated' ? 'Checked successfully' : value === 'cached' ? 'Using saved data' : value === 'skipped' ? 'Skipped — no active ticker in import' : value?.includes('SEC contact') ? 'Skipped — optional checks not set up' : value?.startsWith('skipped:') ? 'Skipped — '+value.slice(9) : value || 'Not checked');
    };
    return progress+
      (active?'<p class="help">Saved data stays visible during updates. You can close this window while the refresh continues.</p>':'')+
      (current?.summary?'<dl class="refresh-outcomes"><div><dt>Market prices</dt><dd>'+Number(current.summary.prices_updated || 0)+' updated'+(current.summary.prices_skipped?' · '+Number(current.summary.prices_skipped)+' skipped':'')+'</dd></div><div><dt>SEC filing checks</dt><dd>'+(current.summary.sec_contact_needed?'Skipped — optional setup is off':Number(current.summary.filings_updated || 0)+' checked')+'</dd></div>'+(current.summary.news_unavailable || current.summary.news_updated || (current.summary.macro_news_status && current.summary.macro_news_status !== 'skipped') ? '<div><dt>News &amp; macro</dt><dd>'+(current.summary.news_unavailable?'News unavailable (cached items preserved)':Number(current.summary.news_updated || 0)+' updated')+'</dd></div>' : '')+(current.summary.fundamentals_unavailable || current.summary.fundamentals_updated || current.summary.calendar_updated ? '<div><dt>Fundamentals &amp; calendar</dt><dd>'+(current.summary.fundamentals_unavailable?'Fundamentals unavailable (cached data preserved)':Number(current.summary.fundamentals_updated || 0)+' fundamentals · '+Number(current.summary.calendar_updated || 0)+' calendar')+'</dd></div>' : '')+'</dl>':'')+
      (current?.status === 'failed'?'<p class="form-error">'+esc(current.stage)+'. Saved data was preserved.</p>':'')+
      (current?.summary?.sec_contact_needed?'<aside class="refresh-setup-note"><strong>Optional filing checks were skipped.</strong> Your price refresh can finish without them.<details><summary>Why does enabling this ask for contact details?</summary><p>The SEC asks automated tools to identify the requester and provide a contact email. Holdview includes the contact you enter with its requests. You do not need an SEC account, and you can leave this feature off.</p><a href="https://www.sec.gov/about/webmaster-frequently-asked-questions" target="_blank" rel="noopener">SEC automated-access guidance ↗</a></details></aside>':'')+
      (skipped.length?'<ul class="refresh-skip-list">'+skipped.map(([ticker,row])=>'<li><strong>'+esc(label(ticker,row))+'</strong> — live quote skipped. '+esc(row.price_note || 'No active ticker was supplied in your import; the imported value is kept.')+'</li>').join('')+'</ul>':'')+
      (failures.length?'<ul class="refresh-issue-list">'+failures.slice(0,5).map(([ticker,row])=>'<li><strong>'+esc(ticker)+'</strong> · '+(row.price_error?'Price data could not be updated.':'SEC filings could not be updated.')+'</li>').join('')+'</ul>'+(failures.length>5?'<p class="help">'+(failures.length-5)+' more issues are listed below.</p>':''):'')+
      (rows.length?'<details class="refresh-source-details"><summary>Results by holding ('+rows.length+')</summary><div class="table-wrap"><table class="refresh-source-table"><thead><tr><th>Holding</th><th>Prices</th><th>SEC filings</th></tr></thead><tbody>'+rows.map(([ticker,row])=>'<tr><td>'+esc(label(ticker,row))+'</td><td>'+describe(row,'prices')+'</td><td>'+describe(row,'filings')+'</td></tr>').join('')+'</tbody></table></div></details>':'')+
      '<details class="refresh-behavior"><summary>Automatic refresh and source dates</summary><p class="help">Automatic checks run each day you open Holdview ('+esc(current?.timezone || 'workspace time')+'). Each quote and filing keeps its own source date.</p></details>'+
      '<div class="button-row">'+(active?'<button class="primary-pill" disabled>Updating…</button>':current?.status === 'failed' || current?.status === 'partial' || current?.status === 'interrupted'?'<button class="primary-pill" data-action="daily-refresh">Retry refresh</button>':'<button class="primary-pill" data-action="close-modal">Done</button>')+(current?.summary?.sec_contact_needed?'<button class="pill-btn" data-action="filings">Enable filing checks (optional)</button>':'')+'</div>';
  }
  function inspect() {
    modal('Prices and filings', '<div id="marketRefreshDetail">'+details()+'</div>');
  }
  async function accept(value, notify = true) {
    current = value; paint();
    clearTimeout(timer);
    if (running()) timer = setTimeout(poll, document.hidden ? 8000 : 1500);
    else if (notify && current.id && current.finished_at && current.id !== finished) {
      finished = current.id;
      const area = document.querySelector('.main-area'), top = area?.scrollTop;
      await refresh(false);
      if (['home','portfolio'].includes(state.view) && !document.activeElement?.matches('input,textarea,[contenteditable=true]') && getSelection()?.isCollapsed !== false) {
        renderView(); if (area) area.scrollTop = top;
      }
    }
  }
  async function poll() {
    const version=requestVersion;
    if(polling===version || checking)return;
    clearTimeout(timer);
    polling=version;
    try {
      const value=await api('/api/refresh/status');
      if(version===requestVersion)await accept(value);
    }
    catch {
      if(version!==requestVersion)return;
      const message=strip?.querySelector('.data-refresh-message span');
      if(message)message.textContent = 'Connection interrupted. Showing saved data; retrying…';
      timer = setTimeout(poll, 8000);
    }
    finally {if(polling===version)polling=null;}
  }
  async function start(force = false) {
    if (checking) { if(force){inspect();if(!requestIsManual || !running())queuedManual=true;} return; }
    if (!force && (running() || checkedDay === localDay())) return;
    if (force && running()) { inspect(); poll(); return; }
    checking = true;
    requestVersion++; // An older status response must not replace this new run.
    clearTimeout(timer);
    checkedDay = localDay();
    requestIsManual = force;
    current = {timezone:current?.timezone, status:'running', phase:'starting', stage:'Starting price and filing checks…', completed:null, total:null};
    paint();
    if(force)inspect();
    try { await accept(await api('/api/refresh/start', { force })); checkedDay = localDay(); }
    catch (e) { current={status:'failed',stage:/Unknown action|Not found/.test(e.message)?'Holdview was updated. Reload the page to enable the new refresh service':'Could not start the refresh: '+e.message}; paint(); checkedDay=localDay(); }
    finally { checking = false; if(queuedManual){queuedManual=false;if(!running())start(true);} }
  }
  function opened() {
    ready = true;
    requestVersion++;
    current = state.data?.market_refresh || {status:'idle'};
    finished = current.finished_at ? current.id : '';
    paint();
    // A page may open halfway through a refresh started by another tab. Join
    // its status stream; start() deliberately does nothing while it is running.
    if(running()) {
      if(current.day===localDay())checkedDay=current.day;
      poll();
    } else start();
  }
  const returned = () => {
    if(!ready || document.hidden || !state.data)return;
    if(!running() && checkedDay!==localDay())start();
    else poll(); // Resync even on the same day after a tab/browser suspension.
  };
  document.addEventListener('visibilitychange', returned);
  window.addEventListener('focus', returned);
  return { opened, start: () => start(true), inspect };
}
