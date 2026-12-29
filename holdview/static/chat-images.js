const imageURL = path => '/api/chat/image?path=' + encodeURIComponent(path);
export const imageMarkup = (images, esc) => (images || []).map(image =>
  '<a class="chat-sent-image" href="' + esc(imageURL(image.path)) + '" target="_blank" rel="noopener"><img src="' + esc(imageURL(image.path)) + '" alt="' + esc(image.name || 'Pasted image') + '"></a>').join('');

export function setupChatImages({input, api, esc, toast, getDraft, enabled = () => true, onChange = () => {}}) {
  const previews = document.createElement('div');
  previews.className = 'chat-image-previews';
  previews.setAttribute('aria-label', 'Images attached to this message');
  (input.mentionEditor?.view.dom || input).before(previews);
  const rows = () => enabled() ? getDraft().images || [] : [];
  const pending = () => rows().some(image => image.uploading || image.error);
  const isCurrent = owner => enabled() && getDraft() === owner;
  const selection = () => rows().filter(image => image.path && !image.error && !image.uploading).map(image =>
    Object.fromEntries(['path', 'hash', 'name', 'width', 'height', 'media_type'].map(key => [key, image[key]])));
  function sync() {
    previews.hidden = !enabled();
    input.required = rows().length === 0;
    previews.innerHTML = rows().map((image, i) => '<div class="chat-image-preview"' +
      (image.uploading ? ' aria-busy="true"' : '') + '>' + (image.preview || image.path ? '<img src="' + esc(image.preview || imageURL(image.path)) + '" alt="' + esc(image.name || 'Pasted image') + '">' : '') +
      '<button type="button" data-remove-image="' + i + '" aria-label="Remove image ' + (i + 1) + '">×</button>' +
      (image.uploading ? '<small role="status">Attaching…</small>' : image.error ? '<small role="alert">Could not attach</small>' : '') + '</div>').join('');
  }
  function changed() {sync(); input.dispatchEvent(new Event('change', {bubbles:true})); onChange();}
  previews.onclick = event => {
    const button = event.target.closest('[data-remove-image]');
    if (button) {getDraft().images.splice(Number(button.dataset.removeImage), 1); changed(); input.focus();}
  };
  async function add(file, owner) {
    if ((owner.images || []).length >= 5) {toast('Attach up to five images per message'); return;}
    if (!['image/png', 'image/jpeg'].includes(file.type) || file.size > 8_000_000) {
      toast('Paste a PNG or JPEG image smaller than 8 MB'); return;
    }
    const image = {name: file.name || 'Pasted image', uploading: true};
    (owner.images ||= []).push(image);
    if (isCurrent(owner)) changed();
    try {
      const data = await new Promise((resolve, reject) => {
        const reader = new FileReader(); reader.onload = () => resolve(reader.result); reader.onerror = reject; reader.readAsDataURL(file);
      });
      image.preview = data;
      if (isCurrent(owner)) changed();
      const saved = await api('/api/chat/images', {name: image.name, data});
      Object.assign(image, saved, {uploading:false});
    } catch (error) {image.uploading = false; image.error = true; toast(error.message || 'Image could not be attached');}
    if (isCurrent(owner)) changed();
  }
  const paste = event => {
    if (!enabled() || input.disabled || input.readOnly) return false;
    const files = [...(event.clipboardData?.items || [])].filter(item => item.kind === 'file' && item.type.startsWith('image/')).map(item => item.getAsFile()).filter(Boolean);
    if (!files.length) return false;
    event.preventDefault();
    const owner = getDraft();
    for (const file of files) add(file, owner);
    return true;
  };
  if (input.mentionEditor) input.mentionEditor.onPaste(paste);
  else input.addEventListener('paste', paste);
  sync();
  return {sync, pending, selection};
}
