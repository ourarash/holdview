// "Who else is in it": for one holding, what insiders, funds you follow and members of Congress you follow
// have recently bought or sold, from the Following data. Rendered into [data-who-else] slots, which are
// filled again when the deferred Following data arrives.

const DAY = 86_400_000;
export const WHO_ELSE_DAYS = 90;

const dollars = (n) => {
  const v = Math.abs(Number(n) || 0);
  return "$" + (v >= 1e9 ? (v / 1e9).toFixed(1) + "B" : v >= 1e6 ? (v / 1e6).toFixed(1) + "M" : v >= 1e3 ? Math.round(v / 1e3) + "K" : Math.round(v));
};
const recent = (date, today, days) => date && (today - new Date(String(date).slice(0, 10) + "T12:00:00").getTime()) / DAY <= days;
const people = (rows) => new Set(rows.map((r) => r.person || r.manager_id)).size;
const quarterLabel = (q) => {
  const m = /^(\d{4})-(\d{2})/.exec(String(q || ""));
  return m ? `Q${Math.ceil(Number(m[2]) / 3)} ${m[1]}` : "";
};

// Plain summary parts for one ticker: [{kind, stance (1 buy, -1 sell, 0 held), text, id}].
export function whoElse(ticker, following, { today = Date.now(), days = WHO_ELSE_DAYS } = {}) {
  const rows = (following?.items || []).filter((r) => r.ticker === ticker);
  const parts = [];

  const insiders = rows.filter((r) => r.source_kind === "insiders" && !r.routine && recent(r.traded || r.disclosed, today, days));
  for (const [type, verb, stance] of [["buy", "bought", 1], ["sell", "sold", -1]]) {
    const group = insiders.filter((r) => r.type === type);
    if (!group.length) continue;
    const total = group.reduce((sum, r) => sum + (Number(r.amount) || 0), 0);
    const n = people(group);
    parts.push({ kind: "insiders", stance, id: group[0].id,
      text: `Insiders ${verb}${total ? " " + dollars(total) : ""} (${n} ${n === 1 ? "person" : "people"})` });
  }

  // Funds: each followed fund's latest reported quarter only; options and bonds are left out.
  const fundRows = rows.filter((r) => r.source_kind === "funds" && !r.put_call && (r.share_type || "SH") === "SH");
  const latest = new Map();
  for (const r of fundRows) {
    const prev = latest.get(r.manager_id);
    if (!prev || String(r.quarter) > String(prev.quarter)) latest.set(r.manager_id, r);
  }
  const funds = [...latest.values()];
  if (funds.length) {
    const added = funds.filter((r) => r.change === "new" || r.change === "added");
    const cut = funds.filter((r) => r.change === "trimmed" || r.change === "exited");
    const held = funds.length - added.length - cut.length;
    const quarter = quarterLabel(funds.map((r) => r.quarter).sort().pop());
    const bits = [
      added.length && `${added.length} added`,
      cut.length && `${cut.length} ${cut.every((r) => r.change === "exited") ? "sold out" : "trimmed"}`,
      held && `${held} held`,
    ].filter(Boolean);
    const stance = added.length > cut.length ? 1 : cut.length > added.length ? -1 : 0;
    parts.push({ kind: "funds", stance, id: (added[0] || cut[0] || funds[0]).id,
      text: `Funds you follow: ${bits.join(", ")}${quarter ? ` (${quarter})` : ""}` });
  }

  // Congress: disclosed ranges, so the total is a range too.
  const congress = rows.filter((r) => r.source_kind === "congress" && recent(r.disclosed || r.traded, today, days));
  for (const [type, verb, stance] of [["buy", "bought", 1], ["sell", "sold", -1]]) {
    const group = congress.filter((r) => r.type === type);
    if (!group.length) continue;
    const low = group.reduce((sum, r) => sum + (Number(r.amount_lower) || 0), 0);
    const open = group.some((r) => r.amount_upper == null || r.amount_upper === "");
    const high = group.reduce((sum, r) => sum + (Number(r.amount_upper) || 0), 0);
    const n = people(group);
    parts.push({ kind: "congress", stance, id: group[0].id,
      text: `${n} ${n === 1 ? "member" : "members"} of Congress ${verb} (${dollars(low)}${open ? "+" : "–" + dollars(high)})` });
  }
  return parts;
}

export function whoElseHtml(ticker, following, esc, { plain = false, ...options } = {}) {
  const parts = whoElse(ticker, following, options);
  if (!parts.length) return "";
  return `<span class="who-else-label" title="Recent trades by company insiders (last ${WHO_ELSE_DAYS} days), funds you follow (latest quarterly report) and members of Congress you follow (last ${WHO_ELSE_DAYS} days)">Who else:</span> ` +
    parts.map((p) => {
      const body = `<i class="who-arrow" aria-hidden="true">${p.stance > 0 ? "▲" : p.stance < 0 ? "▼" : "●"}</i> ${esc(p.text)}`;
      // Inside a clickable row (a button) the parts stay plain text: buttons cannot nest.
      return plain
        ? `<span class="who-else-part" data-stance="${p.stance}">${body}</span>`
        : `<button type="button" class="who-else-part link-btn" data-stance="${p.stance}" data-follow-open data-follow-item-id="${esc(p.id || "")}" title="Open in Insiders, funds &amp; Congress">${body}</button>`;
    }).join(`<span class="who-else-sep"> · </span>`);
}

// An empty slot to place in a view; filled now if Following is loaded, otherwise when it arrives.
export function whoElseSlot(state, ticker, esc, className = "who-else", { plain = false } = {}) {
  return `<span class="${className}" data-who-else="${esc(ticker)}"${plain ? " data-who-plain" : ""}>` +
    `${state.data.following ? whoElseHtml(ticker, state.data.following, esc, { plain }) : ""}</span>`;
}

export function fillWhoElse(state, esc, root = document) {
  for (const slot of root.querySelectorAll("[data-who-else]")) slot.innerHTML = whoElseHtml(slot.dataset.whoElse, state.data.following, esc, { plain: slot.hasAttribute("data-who-plain") });
}
