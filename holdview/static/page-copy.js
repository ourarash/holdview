export function setupPageCopy({state, api, toast, showError}) {
  const menu = document.querySelector('#pageCopy');
  const trigger = menu.querySelector('summary');
  const pathButtons = [...menu.querySelectorAll('[data-copy-page]:not([data-copy-page="url"])')];

  function filePath() {
    const route = new URLSearchParams(location.hash.slice(1));
    if (['file', 'pdf'].includes(state.view)) return route.get('path') || '';
    if (state.view === 'case' && state.caseId) return `cases/${state.caseId}/case.md`;
    if (state.view === 'ticker' && state.tab === 'review')
      return document.querySelector('#mainContent [data-review-path]')?.dataset.reviewPath || '';
    if (state.view === 'ticker' && state.tab === 'brief') {
      const path = `briefs/${state.ticker}.md`;
      return state.data?.files?.some(f => f.path === path) ? path : '';
    }
    if (state.view === 'job') return state.data?.jobs?.find(j => j.id === state.job)?.path || '';
    return '';
  }

  function close(focus = false) {
    menu.open = false;
    if (focus) trigger.focus({preventScroll: true});
  }
  menu.addEventListener('toggle', () => {
    trigger.setAttribute('aria-expanded', String(menu.open));
    if (!menu.open) return;
    const path = filePath();
    pathButtons.forEach(button => {button.hidden = !path;});
  });
  menu.addEventListener('click', async event => {
    const button = event.target.closest('[data-copy-page]');
    if (!button) return;
    button.disabled = true;
    try {
      let text = location.href;
      if (button.dataset.copyPage !== 'url') {
        const path = filePath();
        if (!path) throw Error('This page has no backing file. Copy its page URL instead.');
        const info = await api('/api/files/info?path=' + encodeURIComponent(path));
        const root = state.data.workspace.replace(/\/$/, '') + '/';
        text = button.dataset.copyPage === 'absolute' ? info.absolute_path :
          info.absolute_path.startsWith(root) ? info.absolute_path.slice(root.length) : info.path;
      }
      try { await navigator.clipboard.writeText(text); }
      catch {
        const field = document.createElement('textarea');
        field.value = text;
        field.style.cssText = 'position:fixed;opacity:0';
        document.body.append(field);field.select();
        const copied = document.execCommand('copy');field.remove();
        if (!copied) throw Error('Clipboard unavailable. ' + text);
      }
      toast(button.dataset.copyPage === 'url' ? 'Copied page URL' : 'Copied file path');
      close(true);
    } catch (error) {showError(error);}
    finally {button.disabled = false;}
  });
  document.addEventListener('click', event => {if (!menu.contains(event.target)) close();});
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && menu.open) {event.preventDefault();event.stopImmediatePropagation();close(true);}
  }, true);
  window.addEventListener('popstate', () => close());
}
