import { accountOwner } from "./account-picker.js";
const number = (n) =>
  Number(n).toLocaleString("en-US", { maximumFractionDigits: 1 });
const date = (iso) =>
  iso
    ? new Date(iso.slice(0, 10) + "T12:00:00").toLocaleDateString("en-US", {
        month: "short",
        day: "numeric",
        year: "numeric",
      })
    : "Not imported";
export function readableCoverage(p, scope, esc) {
  const accounts = scope?.accounts || p.snapshot.accounts;
  if (!accounts.length) return "";
  return `<details class="snapshot-details hv-account-coverage"><summary>Account coverage <span>· ${accounts.length} account${accounts.length === 1 ? "" : "s"}</span></summary><div class="hv-coverage-scroll"><table class="hv-coverage-table"><caption class="sr-only">Latest positions import for each selected account</caption><thead><tr><th>Broker</th><th>Account</th><th>Owner</th><th>Last import</th></tr></thead><tbody>${accounts.map((a) => `<tr><td>${esc(a.broker)}</td><td>${esc(a.nickname || a.registration || a.account)}</td><td>${esc(accountOwner(a) || "Unassigned")}</td><td><time datetime="${esc(a.as_of || "")}">${esc(date(a.as_of))}</time></td></tr>`).join("")}</tbody></table></div></details>`;
}
function reason(trigger, q, holding, p) {
  if (trigger === "Above position cap")
    return {
      label: "Position exceeds your limit",
      detail: `${number(holding?.weight_total)}% of the total portfolio · your limit is ${number(p.settings.position_cap_pct)}%`,
      tone: "rule",
    };
  const imported = trigger.match(
    /^Price moved ([+-]?[\d.]+)% since prior snapshot$/,
  );
  if (imported)
    return {
      label: "Price changed between imports",
      detail: `${imported[1]}% since the previous broker import · your threshold is ${number(p.settings.price_move_pct)}%`,
      tone: "rule",
    };
  const decision = trigger.match(/^Price moved ([+-]?[\d.]+)% since decision$/);
  if (decision)
    return {
      label: "Price changed since your last decision",
      detail: `${decision[1]}% · your threshold is ${number(p.settings.price_move_pct)}%`,
      tone: "rule",
    };
  if (trigger === "Re-check due")
    return {
      label: "Your scheduled re-check is due",
      detail: "The re-check date saved with your last decision has arrived.",
      tone: "rule",
    };
  if (trigger === "Review age exceeded")
    return {
      label: "Your review is due for an update",
      detail: `The last recorded review is older than ${p.settings.max_review_days} days.`,
      tone: "routine",
    };
  if (trigger === "Above sector cap") {
    const sector = p.sectors.find((s) => s.sector === holding?.sector);
    return {
      label: "Sector exceeds your limit",
      detail: `${holding?.sector || "This sector"} is ${number(sector?.weight_stocks)}% of single-stock holdings · limit ${number(p.settings.stock_sector_cap_pct)}%`,
      tone: "rule",
    };
  }
  if (trigger === "Journal/watchlist trigger hit")
    return {
      label: "Your saved alert was reached",
      detail:
        "A price or portfolio-weight condition in your journal or watchlist was met.",
      tone: "rule",
    };
  const filing = trigger.match(/^([\w-]+) filed (\d{4}-\d{2}-\d{2})/);
  if (filing) {
    const forms = {
      "10-Q": "Quarterly report",
      "10-K": "Annual report",
      "8-K": "Company event report",
      4: "Insider filing",
      "6-K": "Company update",
    };
    return {
      label: "A new company filing is available",
      detail: `${forms[filing[1]] || filing[1]} · filed ${date(filing[2])}`,
      tone: "event",
    };
  }
  if (trigger.startsWith("Reported earnings "))
    return {
      label: "Earnings have been reported",
      detail: trigger.replace("Reported earnings ", "Reported "),
      tone: "event",
    };
  if (trigger.startsWith("Earnings "))
    return {
      label: "Earnings are approaching",
      detail: trigger,
      tone: "event",
    };
  return {
    label: trigger.startsWith("Sourced event: ")
      ? "New evidence to review"
      : "New information to review",
    detail: trigger.replace(/^Sourced event: /, ""),
    tone: "event",
  };
}
export function reviewReasons(q, holding, data, esc) {
  const p = data.portfolio;
  let reasons = (q.triggers || []).map((t) => reason(t, q, holding, p));
  if (!reasons.length) {
    if (q.never_reviewed || q.backlog_selected)
      reasons = [
        {
          label: "Routine first review",
          detail: p.session.picked
            ? "No review recorded yet. You selected this holding for the session."
            : "No review recorded yet. Included among your largest unreviewed holdings.",
          tone: "routine",
        },
      ];
    else if (q.status === "awaiting_decision")
      reasons = [
        {
          label: "A review is waiting for your decision",
          detail: "A saved review is ready to read and decide on.",
          tone: "routine",
        },
      ];
    else if (q.status === "decided")
      reasons = [
        {
          label: "Decision recorded",
          detail: "Reviewed during this session.",
          tone: "routine",
        },
      ];
    else
      reasons = [
        {
          label: "Selected for this session",
          detail: "Included in your current review selection.",
          tone: "routine",
        },
      ];
  }
  return `<div class="hv-review-reasons" title="${esc(reasons.map((r) => r.label + ": " + r.detail).join("\n"))}">${reasons
    .slice(0, 2)
    .map(
      (r) =>
        `<div class="hv-review-reason hv-review-${r.tone}"><strong>${esc(r.label)}</strong><span>${esc(r.detail)}</span></div>`,
    )
    .join(
      "",
    )}${reasons.length > 2 ? `<span class="hv-review-extra">+ ${reasons.length - 2} more reasons · open holding</span>` : ""}</div>`;
}
export function reviewQueueSummary(p) {
  const queue = p.queue.filter(
      (q) => q.needs_attention && q.status !== "decided",
    ),
    triggered = queue.filter((q) => q.triggers?.length).length,
    first = queue.filter((q) => !q.triggers?.length && q.never_reviewed).length,
    pending = queue.length - triggered - first;
  return (
    [
      triggered ? `${triggered} flagged by saved rules` : "",
      first ? `${first} routine first review${first === 1 ? "" : "s"}` : "",
      pending
        ? `${pending} saved review${pending === 1 ? "" : "s"} to finish`
        : "",
    ]
      .filter(Boolean)
      .join(" · ") || "Your current review selection."
  );
}
export function reviewRules(p) {
  return `<details class="hv-review-rules"><summary>Why are these holdings here?</summary><ul><li>A stock exceeds your ${number(p.settings.position_cap_pct)}% limit for the total portfolio.</li><li>A price changed by at least ${number(p.settings.price_move_pct)}% between broker imports or since your last decision.</li><li>A saved re-check date is due, or a review is older than ${p.settings.max_review_days} days.</li><li>A saved alert, filing, earnings event, or sourced update needs a look.</li><li>The current session also includes up to ${p.settings.first_review_per_session} previously unreviewed holdings for a routine first pass.</li></ul><p>Each holding below shows its actual reason. Routine first reviews are separate from rule-triggered flags.</p></details>`;
}
