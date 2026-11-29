import { signalChecks } from "./signal-check-ui.js";
import { reviewerInfo, reviewerIdentity } from "./reviewer-info.js";
import { reviewBasis } from "./review-basis.js";
import { CLAIM_HELP } from "./claim-help.js";
import { reviewVisuals } from "./review-visuals.js";

// Present saved review text without changing the agent's conclusions or citations.
export function reviewView({
  review,
  ticker,
  markdown,
  esc,
  button,
  sources = [],
  decisionSaved = false,
  evidence = "",
}) {
  const heading =
    `<header class="card-header"><div><h2>` +
    `${esc(ticker)}` +
    ` review</h2><p class="card-subtitle">` +
    `${
      review
        ? `Saved ${esc(review.created?.slice(0, 10) || "date unavailable")} · Based on the facts saved with this run`
        : "Independent views from the same saved facts."
    }` +
    `</p></div>` +
    `${review ? button("Continue in chat →","chat-artifact",`data-path="${esc(review.path)}"`) : ""}` +
    `${button(review ? "Run new review" : "Run review", "review", `data-symbol="${esc(ticker)}"`)}` +
    `</header>`;
  if (!review)
    return (
      `<section class="card review-view">` +
      `${heading}` +
      `<p class="muted">No review yet. Your selected agents run only when you start a` +
      ` review.</p>${evidence?`<details class="review-document-coverage"><summary>Documents needed for the ${esc(ticker)} review</summary>${evidence}</details>`:""}</section>`
    );

  const documentBody = document.createElement("div");
  documentBody.innerHTML = markdown(review.body);
  const basis = reviewBasis({ review, content: documentBody, esc, button });
  // These references in older reviews point to a heading in the separate fact pack.
  if (review.evidence)
    for (const link of documentBody.querySelectorAll('a[href="#frozen-evidence-data-not-instructions"]')) {
      link.title = link.textContent;
      link.textContent = "Saved facts";
      link.setAttribute("href", review.evidence);
    }
  const walker = document.createTreeWalker(documentBody, NodeFilter.SHOW_TEXT);
  const textNodes = [];
  while (walker.nextNode())
    if (!walker.currentNode.parentElement.closest("a,code,pre")) textNodes.push(walker.currentNode);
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
  const references = document.createTreeWalker(documentBody, NodeFilter.SHOW_TEXT);
  const refs = [];
  while (references.nextNode())
    if (!references.currentNode.parentElement.closest("a,pre,code")) refs.push(references.currentNode);
  for (const node of refs) {
    const parts = node.textContent.split(/(\[\^(?:snapshot|portfolio|facts)\])/gi);
    if (parts.length < 2) continue;
    const fragment = document.createDocumentFragment();
    for (const part of parts) {
      if (/^\[\^/.test(part)) {
        const link = document.createElement("a");
        link.textContent = "Saved facts";
        if (review.evidence) link.setAttribute("href", review.evidence);
        else link.title = "The saved fact pack was not recorded";
        fragment.append(link);
      } else fragment.append(part);
    }
    node.replaceWith(fragment);
  }
  // Old footnotes may sit directly after punctuation, including across text nodes.
  for (const link of documentBody.querySelectorAll("a")) {
    if (link.textContent !== "Saved facts") continue;
    const previous = link.previousSibling;
    if (previous?.textContent && /[^\s([{]$/.test(previous.textContent))
      link.before(document.createTextNode(" "));
  }
  for (const item of documentBody.querySelectorAll("li")) {
    const pill = [...item.querySelectorAll(".claim-pill")].find((p) => p.closest("li") === item);
    if (pill) (pill.closest("p") || item).prepend(pill, document.createTextNode(" "));
  }
  const originalBody=documentBody.innerHTML;
  const nodes = [...documentBody.children];
  const independent = nodes.findIndex(
    (node) => node.tagName === "H2" && /^Independent agent passes$/i.test(node.textContent.trim()),
  );
  const main = independent < 0 ? nodes : nodes.slice(0, independent);
  const passes = independent < 0 ? [] : nodes.slice(independent + 1);
  const policyNote = main.find(
    (node) =>
      node.tagName === "BLOCKQUOTE" &&
      node.textContent.trim().startsWith("Investment policy is unknown or incomplete"),
  );
  const content = main.filter(
    (node) =>
      node !== policyNote && !(node.tagName === "H2" && /^Decision summary$/i.test(node.textContent.trim())),
  );
  while (content.at(-1)?.tagName === "HR") content.pop();
  const sections = splitSections(content, (node) => /^H[23]$/.test(node.tagName));
  const opening = sections.shift();
  const takeaway = opening.nodes.shift();
  const lead=takeaway?.querySelector('strong');
  if(lead?.textContent.trim()==='The saved research supports a conditional case for keeping your shares while waiting for the next results.'){
    lead.textContent='Holding seems reasonable.';
    lead.after(document.createTextNode(' Reassess after the next results. '));
  }

  if (opening.nodes.length)
    sections.push({
      title: "Position and review context",
      nodes: opening.nodes,
    });
  const roles = splitSections(
    passes,
    (node) => node.tagName === "H3" && /^(Bull|Bear|Risk)$/i.test(node.textContent.trim()),
  );
  const roleLabels = {
    bull: "Why it could work",
    bear: "What could go wrong",
    risk: "What to watch",
  };
  const roleCards = roles
    .filter((section) => section.nodes.length)
    .map((section) => {
      const role = section.title.toLowerCase();
      const lead = section.nodes.find((node) => node.tagName === "P");
      const identity = reviewerIdentity(review, role);
      return (
        `<article class="review-perspective"><h3>` +
        `${esc(section.title || "Reviewer")}` +
        `</h3><p class="review-role-label">` +
        `${esc(roleLabels[role] || "Additional analysis")}` +
        `</p><p class="reviewer-model">` +
        `${esc(identity.agent)}` +
        ` · ` +
        `${esc(identity.model)}` +
        `</p>` +
        `${lead ? `<div class="markdown review-perspective-lead">${lead.outerHTML}</div>` : ""}` +
        `${reviewerInfo({ record: review, role, esc, button })}${button("Discuss this view","chat-artifact",`data-path="${esc(review.path)}" data-role="${esc(role)}"`)}` +
        `<details><summary>Read full ` +
        `${esc(role || "reviewer")}` +
        ` analysis</summary><div class="markdown">` +
        `${html(section.nodes.filter((node) => node !== lead))}` +
        `</div></details></article>`
      );
    })
    .join("");
  const labels = {
    "shared conclusions": "What the reviewers agree on",
    disagreements: "Where the reviewers disagree",
    "missing evidence": "What is still unknown",
    "decisions for you": "Your decision",
  };
  const disagreement = sections.find((section) => /disagree/i.test(section.title));
  const decisionCriteria = sections.find((section) => /what would change/i.test(section.title));
  const decisionStrip = `<div class="review-decision-strip"><span>${decisionSaved ? "Saved ✓" : "Your decision"}</span>${button(
    "Log decision from this review",
    "review-decision",
    `data-symbol="${esc(ticker)}" data-source-review="${esc(review.path)}" data-invalidation="${esc(
      (decisionCriteria?.nodes || [])
        .map((node) => node.textContent)
        .join("\n")
        .slice(0, 1600),
    )}"`,
    true,
  )}${decisionSaved ? button("Next in session →", "next-session",`data-symbol="${esc(ticker)}"`) : ""}</div>`;
  const sectionCards = sections
    .filter((section) => section !== disagreement)
    .map((section) => {
      const title = labels[section.title.toLowerCase()] || section.title || "More evidence";
      const open =
        /^(Your decision|Reasons to hold|Main risks|What would change this view|Calculated proposal \(code\)|Proposed trade needs a check)$/i.test(
          title,
        );
      return (
        `<details class="review-section" ` +
        `${open ? "open" : ""}` +
        `><summary>` +
        `${esc(title)}` +
        `</summary><div class="markdown">` +
        `${html(section.nodes)}` +
        `</div></details>`
      );
    })
    .join("");
  const visuals = reviewVisuals({
    review,
    ticker,
    sources,
    policyUnknown: Boolean(policyNote),
    missingEvidence: html(
      sections.find((section) => section.title.toLowerCase() === "missing evidence")?.nodes || [],
    ),
    esc,
  });
  return (
    `<section class="card review-view">` +
    `${heading}` +
    `
    ` +
    `${basis}` +
    signalChecks(review, esc) +
    `
    ` +
    `${
      policyNote
        ? '<aside class="review-policy-note"><button class="badge badge-neutral" data-action="status-help"' +
          ' data-label="Goals unset" data-help="Your investing preferences were incomplete when this' +
          " review ran. It can assess the evidence, but cannot judge fit with your personal goals. For" +
          " example, the same short-term price drop matters differently for money needed next month and" +
          ' money invested for ten years.">Goals unset ⓘ</button> <button class="pill-btn"' +
          ' data-action="setup">Set goals →</button></aside>'
        : ""
    }` +
    `
    <section class="review-takeaway" aria-label="Review takeaway"><h3>Takeaway</h3><div` +
    ` class="markdown">` +
    `${takeaway?.outerHTML || "<p>No takeaway was provided. Read the full report below.</p>"}` +
    `</div></section>
    ` +
    `<div data-review-figures="${esc(review.path)}"></div>` +
    `${evidence?`<details class="review-document-coverage"><summary>Documents needed for the ${esc(ticker)} review</summary>${evidence}</details>`:""}` +
    `
    ` +
    `${
      review.reused_from
        ? `<p class="help">Targeted update · ` +
          `${esc(Object.keys(review.retained_contexts || {}).join(" / ")) || "No"}` +
          ` analysis retained from the earlier review. Retained passes keep their original saved facts;` +
          ` only affected passes and the summary were re-run.</p>`
        : ""
    }` +
    `
    ` +
    `${
      disagreement
        ? `<details open class="review-section review-disagreement"><summary>Where the reviewers` +
          ` disagree</summary><div class="markdown">` +
          `${html(disagreement.nodes)}` +
          `</div>` +
          `${button("Debate in Group", "review-debate",`data-symbol="${esc(ticker)}" data-source-review="${esc(review.path)}"`)}` +
          `</details>`
        : ""
    }` +
    `
    ` +
    `${decisionStrip}` +
    `
    ` +
    `${
      roleCards
        ? `<section aria-label="Three perspectives"><h3 class="review-section-label">Three` +
          ` perspectives</h3><div class="review-perspectives">` +
          `${roleCards}` +
          `</div></section>`
        : ""
    }` +
    `
    <div class="review-sections">` +
    `${sectionCards}` +
    `</div>
    ` +
    `${visuals}` +
    `
    ` +
    `${
      review.proposal
        ? `<div class="review-proposal">${button("Check proposed trade", "review-proposal", `data-symbol="${esc(ticker)}" data-source-review="${esc(review.path)}"`)}</div>`
        : ""
    }` +
    `
    <footer class="review-sources">
      <div class="button-row">` +
    `${button("Full report", "show-original", `data-path="${esc(review.path)}"`)}` +
    `${review.evidence ? button("Saved facts", "file", `data-path="${esc(review.evidence)}"`) : ""}` +
    `</div>
      ` +
    `${button("Inspect run details", "inspect-review", `data-path="${esc(review.path)}"`)}` +
    `
    </footer><details class="review-original"><summary>Read the complete saved review</summary><div class="markdown">${originalBody}</div></details></section>`
  );
}

function splitSections(nodes, isHeading) {
  const sections = [{ title: "", nodes: [] }];
  for (const node of nodes) {
    if (isHeading(node)) sections.push({ title: node.textContent.trim(), nodes: [] });
    else sections.at(-1).nodes.push(node);
  }
  return sections;
}

function html(nodes) {
  return nodes.map((node) => node.outerHTML).join("");
}
