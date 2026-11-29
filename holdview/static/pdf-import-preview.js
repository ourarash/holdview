import {sizeText} from './ui-format.js';
export async function preparePdfImports(api,files) {
  return Promise.all(files.map(async file=>{
    const bytes=new Uint8Array(await file.arrayBuffer());
    if(bytes.length>30*1024*1024)throw Error('PDF exceeds 30 MB');
    let binary='';for(let i=0;i<bytes.length;i+=32768)binary+=String.fromCharCode(...bytes.subarray(i,i+32768));
    const encoded={name:file.name,data:btoa(binary)};
    return {encoded,proposal:await api('/api/research/prepare',encoded)};
  }));
}
export function pdfImportPreview(items,esc) {
  const field=(key,label,value,index)=>`<label class="form-field">${label}<input data-pdf-detail="${index}:${key}" value="${esc(value || '')}" ${key==='report_date'?'type="date"':''}></label>`;
  return `<div class="pdf-import-proposals">${items.map(({proposal:p},index)=>`<article class="ui-component"><strong>${esc(p.name)}</strong><p class="help">${p.pages} pages · ${sizeText(p.size)} · ${esc(p.tickers || 'Company not established')} · ${esc(p.report_date || 'Report date unknown')}</p><p class="help selectable-text">Proposed location: ${esc(p.location)}</p>${!p.text_available?'<p class="help">No extractable text. Kept unclassified; OCR or printed details are needed.</p>':''}<details><summary>Correct document details</summary><p class="help">Use details printed in the PDF. Unknown fields can stay blank.</p>${[['tickers','Stock symbols'],['provider','Publisher'],['report_type','Document type'],['report_date','Report date']].map(([k,l])=>field(k,l,p[k],index)).join('')}${Object.keys(p.metadata_evidence || {}).length?`<details><summary>Printed labels used</summary>${Object.entries(p.metadata_evidence).map(([key,e])=>`<p>${esc(key.replaceAll('_',' '))} · page ${e.page}: ${esc(e.quote)}</p>`).join('')}</details>`:''}</details></article>`).join('')}</div>`;
}
export function pdfImportDetails(root,index) {
  return Object.fromEntries([...root.querySelectorAll(`[data-pdf-detail^="${index}:"]`)].map(input=>[input.dataset.pdfDetail.split(':')[1],input.value]));
}
