import { CLAIM_HELP } from "./claim-help.js";

export function decorateEvidence(root) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const textNodes = [];
  while (walker.nextNode())
    if (!walker.currentNode.parentElement.closest("a,code,pre,button")) textNodes.push(walker.currentNode);
  for (const node of textNodes) {
    const matches = [...node.textContent.matchAll(/\[(Fact|Inference|Analyst opinion)([^\]\n]{0,100})\]/g)];
    if (!matches.length) continue;
    const fragment = document.createDocumentFragment();
    let start = 0;
    for (const match of matches) {
      fragment.append(node.textContent.slice(start, match.index));
      const pill = document.createElement("button");
      const kind = match[1] === "Fact" ? "fact" : match[1] === "Inference" ? "inference" : "opinion";
      pill.type = "button";
      pill.dataset.action = "claim-help";
      pill.dataset.claim = kind;
      pill.setAttribute("aria-label", "Explain " + CLAIM_HELP[kind].label);
      pill.setAttribute("aria-haspopup", "dialog");
      pill.className =
        "claim-pill claim-" +
        (match[1] === "Fact" ? "fact" : match[1] === "Inference" ? "inference" : "opinion");
      pill.textContent = ({Fact:"From a source",Inference:"Reviewer’s interpretation","Analyst opinion":"Analyst’s view"})[match[1]] + match[2];
      pill.insertAdjacentHTML(
        "beforeend",
        '<svg viewBox="0 0 16 16" aria-hidden="true" focusable="false"><circle cx="8" cy="8" r="6"/><path d="M8 7v4M8 4.5v.5"/></svg>',
      );
      fragment.append(pill);
      start = match.index + match[0].length;
    }
    fragment.append(node.textContent.slice(start));
    node.replaceWith(fragment);
  }
}

export function evidenceLabels(html) {
  const root = document.createElement("div");
  root.innerHTML = html;
  decorateEvidence(root);
  return root.innerHTML;
}
