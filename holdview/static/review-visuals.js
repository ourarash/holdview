const colors = ["#72a9c5", "#a598c7", "#7dad98", "#cbb37c", "#cf817b", "#94a1a7"];

export function reviewVisuals({ review, ticker, sources, policyUnknown, missingEvidence, esc }) {
  const frozen = review.attachments?.find(
    (item) => item.ticker === ticker && item.figures && Object.keys(item.figures).length,
  );
  const source =
    frozen ||
    sources?.find(
      (item) => item.ticker === ticker && item.available && item.figures && Object.keys(item.figures).length,
    );
  if (!source) return "";
  const data = source.figures;
  const date = (value) => esc(value || "Date unavailable");
  const original = (chapter) => {
    const url = new URL(source.source_url);
    if (!["https:", "http:"].includes(url.protocol)) return "Source URL unavailable";
    url.hash = `#/stock-story/${encodeURIComponent(ticker)}/${chapter}`;
    return /* HTML */ `<a href="${esc(url.href)}" target="_blank" rel="noopener noreferrer"
      >Merrill / FactSet source</a
    >`;
  };
  const money = (value) => "$" + esc(value);
  const availableRisks = (data.risks || [])
    .map(
      (risk) =>
        /* HTML */ `<div class="review-risk-row">
          <div>
            <strong>` +
        `${esc(risk.label)}` +
        `</strong
            ><span class="review-risk-value">` +
        `${risk.available ? esc(risk.value) : "Source unavailable"}` +
        `</span>
          </div>
          ` +
        "".concat(
          risk.available && risk.scale
            ? /* HTML */ `<div
                class="review-risk-scale"
                role="img"
               ` +
                ` aria-label="` +
                "".concat(esc(risk.provider + ": " + risk.value)) +
                `"
              >
                ` +
                "".concat(
                  risk.scale
                    .map(
                      (label) =>
                        /* HTML */ `<i
                          class="${label === risk.value ? "selected" : ""}"
                          title="${esc(label)}"
                        ></i>`,
                    )
                    .join(""),
                ) +
                `
              </div>`
            : "",
        ) +
        `<small
            class="markdown"
            >` +
        `${
          risk.available
            ? /* HTML */ `<a
                href="${esc(risk.path)}#page=${risk.page}${risk.quote ? "&amp;quote=" + encodeURIComponent(risk.quote) : ""}"
                >${esc(risk.provider)} · ${date(risk.date)} · p. ${risk.page}</a
              >`
            : esc(risk.provider + " · original file missing or changed")
        }` +
        `<br />Saved
            PDF reference</small
          >
          <details>
           ` +
        ` <summary>What does this measure?</summary>
            <p>` +
        `${esc(risk.explanation)}` +
        `</p>
          </details>
        </div>`,
    )
    .join("");
  const beta = data.beta;
  const betaView = beta
    ? /* HTML */ `<div class="review-risk-row">
        <div>
          <strong>Market sensitivity</strong><span class="review-risk-value">${esc(beta.value)} beta</span>
        </div>
        ${
          beta.width && beta.benchmark_width
            ? /* HTML */ `<div class="review-beta">
                <div>
                  <span>${esc(ticker)}</span><i style="width:${esc(beta.width)}%"></i
                  ><b>${esc(beta.value)}</b>
                </div>
                <div>
                  <span>Market</span><i style="width:${esc(beta.benchmark_width)}%"></i
                  ><b>${esc(beta.benchmark)}</b>
                </div>
              </div>`
            : /* HTML */ `<p class="help">Benchmark beta: ${esc(beta.benchmark)}</p>`
        }<small>${esc(beta.period)} beta · ${date(beta.date)} · ${original(3)}</small>
        <details>
          <summary>What does beta tell me?</summary>
          <p>
            Historical sensitivity to market movements. A value above 1 means greater market sensitivity over
            the measured period. It does not measure every business risk or give a probability of loss.
          </p>
        </details>
      </div>`
    : "";
  const count = new Set((review.attachments || []).map((item) => item.path)).size;
  const documentLabel = Array.isArray(review.attachments)
    ? `${count} attached document${count === 1 ? "" : "s"}`
    : "Attached document list not recorded";
  const web = review.web_research;
  const webStatus =
    web?.used === true
      ? "Web research was observed"
      : web?.allowed === false
        ? "Web research was off"
        : "Web research use is not recorded";
  const policy =
    policyUnknown || review.policy_status?.policy_known === false
      ? "Your investing preferences were incomplete. Portfolio fit remains unassessed."
      : review.policy_status?.policy_known === true
        ? "Investing preferences were supplied with this review."
        : "Policy completeness was not recorded with this review.";
  const evidence = /* HTML */ `<article class="review-figure">
    <h3>How well can I check this review?</h3>
    <p class="help">Source coverage and open questions, rather than an accuracy percentage.</p>
    <ul class="review-evidence-list">
      <li>
        <strong>${documentLabel}</strong>
        <p>
          Supplied to the reviewers. Use the citations to check individual claims; attachment alone does not
          establish verification.
        </p>
      </li>
      <li>
        <strong>${webStatus}</strong>
        <p>The source list above shows pages cited, rather than a complete search history.</p>
      </li>
      <li>
        <strong>Fit with your plans</strong>
        <p>
          ${esc(policy)}
          <button class="pill-btn" data-action="setup" data-settings-tab="goals">Set goals →</button>
        </p>
      </li>
    </ul>
    ${
      missingEvidence
        ? /* HTML */ `<details>
            <summary>What the review says is still unknown</summary>
            <div class="markdown">${missingEvidence}</div>
          </details>`
        : '<p class="help">No separate missing-evidence section was recorded.</p>'
    }
  </article>`;

  const valuation = data.valuations;
  const targets = valuation
    ? /* HTML */ `<article class="review-figure">
        <h3>Analysts’ valuation views</h3>
        <p` +
      ` class="help">
          Quoted price ` +
      `${money(valuation.price)}` +
      ` · ` +
      `${date(valuation.date)}` +
      `. Short marks show that price on
          each row.
        </p>
        ` +
      "".concat(
        valuation.items
          .map(
            (item) =>
              /* HTML */ `<div class="review-target">
                <div>
                  <strong>` +
              "".concat(esc(item.provider)) +
              ` · ` +
              "".concat(esc(item.rating)) +
              `</strong><b>` +
              "".concat(money(item.value)) +
              `</b>
                </div>
                <small>` +
              "".concat(esc(item.measure)) +
              `</small
                >` +
              "".concat(
                item.width != null && valuation.price_width != null
                  ? /* HTML */ `<div class="review-target-track">
                      <i class="reference" style="left:${esc(valuation.price_width)}%"></i
                      ><i class="estimate" style="left:${esc(item.width)}%"></i>
                    </div>`
                  : "",
              ) +
              `<small
                  >` +
              "".concat(esc(item.date_note)) +
              `</small
                >
              </div>`,
          )
          .join(""),
      ) +
      `
        <div class="review-chart-scale"><span>$0</span><span>` +
      `${money(valuation.maximum)}` +
      `</span></div>
        <p class="help">
          Different measures and dates. These opinions` +
      ` are not a confidence interval or a guaranteed return.
        </p>
        <small>` +
      `${original(4)}` +
      `</small>
      </article>`
    : "";
  const earnings = data.earnings;
  const eps = earnings
    ? /* HTML */ `<article class="review-figure">
        <h3>Earnings: estimate vs. reported</h3>
        <p` +
      ` class="help">Announcement ` +
      `${date(earnings.date)}` +
      `</p>
        <div class="review-eps">
          ` +
      "".concat(
        [
          ["Estimate", earnings.estimate, earnings.estimate_height, "estimate"],
          ["Reported", earnings.reported, earnings.reported_height, "reported"],
        ]
          .map(
            ([label, value, height, type]) =>
              /* HTML */ `<div>
                <b>` +
              "".concat(esc(value)) +
              `</b
                >` +
              "".concat(
                height != null
                  ? /* HTML */ `<div class="review-eps-track">
                      <i class="${type}" style="height:${esc(height)}%"></i>
                    </div>`
                  : "",
              ) +
              `<small
                  >` +
              "".concat(label) +
              `</small
                >
              </div>`,
          )
          .join(""),
      ) +
      `
        </div>
        <p class="help">` +
      `${esc(earnings.definition)}` +
      `</p>
        ` +
      `${
        earnings.reported_surprise
          ? /* HTML */ `<p class="help">Source-reported surprise: ${esc(earnings.reported_surprise)}</p>`
          : ""
      }` +
      `<small
          >` +
      `${original(2)}` +
      `</small
        >
      </article>`
    : "";
  const mix = data.revenue_mix;
  const exposure = mix
    ? /* HTML */ `<article class="review-figure">
        <h3>Where revenue comes from</h3>
        <p` +
      ` class="help">As of ` +
      `${date(mix.date)}` +
      `. This may predate the latest quarter.</p>
        <div class="review-mix-bar" role="img"` +
      ` aria-label="Dated revenue composition">
          ` +
      `${mix.items
        .map(
          (item, i) =>
            /* HTML */ `<i style="width:${esc(item.value)}%;background:${colors[i % colors.length]}"></i>`,
        )
        .join("")}` +
      `
        </div>
        <ul class="review-mix-legend">
          ` +
      `${mix.items
        .map(
          (item, i) =>
            /* HTML */ `<li>
              <i style="background:${colors[i % colors.length]}"></i><span>${esc(item.label)}</span
              ><b>${esc(item.value)}%</b>
            </li>`,
        )
        .join("")}` +
      `
        </ul>
        <small>` +
      `${original(2)}` +
      `</small>
      </article>`
    : "";
  const technical = data.technical;
  const horizons = technical
    ? /* HTML */ `<article class="review-figure">
        <h3>Technical outlook by horizon</h3>
        <p` +
      ` class="help">` +
      `${esc(technical.provider)}` +
      ` · ` +
      `${date(technical.date)}` +
      `</p>
        ` +
      `${technical.items
        .map(
          (item) =>
            /* HTML */ `<div class="review-horizon">
              <span>${esc(item.period)}</span><b>${esc(item.view)}</b>
            </div>`,
        )
        .join("")}` +
      `
        <p class="help">
          Price-pattern opinions use a different method and horizon` +
      ` from fundamental analyst valuations. They
          are not combined into a vote.
       ` +
      ` </p>
        <small>` +
      `${original(4)}` +
      `</small>
      </article>`
    : "";
  return (
    /* HTML */ `<section class="review-visuals" aria-label="Research diagrams">
    <div` +
    ` class="review-visual-heading">
      <h3>Research at a glance</h3>
      <span><a` +
    ` href="/api/research/original?path=` +
    `${encodeURIComponent(source.archive)}` +
    `" target="_blank" rel="noopener"
        >Read saved Stock Story</a
      > <a` +
    ` class="source-text-link" href="/api/research/reader?path=` +
    `${encodeURIComponent(source.reader)}` +
    `" target="_blank" rel="noopener"
        >(text)</a
      ></span>
    </div>
    <div` +
    ` class="help review-visual-origin">
      <button
        class="badge badge-neutral"
       ` +
    ` data-action="status-help"
        data-label="` +
    `${frozen ? "Saved with this review" : "Post-review source"}` +
    `"
        data-help="` +
    `${
      frozen
        ? "These prepared source figures were included in the review’s frozen evidence pack. Each figure keeps its own data date."
        : "Additional saved research — not used by this review’s agents. Run a new review with Stock Story checked to include it."
    }` +
    `"

      >
        ` +
    `${frozen ? "Saved with review" : "Post-review source"}` +
    ` ⓘ
      </button>
      · captured ` +
    `${date(source.captured?.slice(0, 10))}` +
    `
    </div>
    <div class="review-visual-grid">
      <article class="review-figure">
       ` +
    ` <h3>Risk in the sources</h3>
        ` +
    `${availableRisks || '<p class="help">Analyst risk ratings unavailable.</p>'}` +
    `${betaView}` +
    `
      </article>
      ` +
    `${evidence}` +
    `
    </div>
    <details class="review-stock-story">
      <summary>Stock Story` +
    ` charts</summary>
      <div class="review-visual-grid">` +
    `${targets}` +
    `${eps}` +
    `${exposure}` +
    `${horizons}` +
    `</div>
      ` +
    `${
      !targets && !eps && !exposure && !horizons
        ? '<p class="help">Prepared chart figures are unavailable for this capture.</p>'
        : ""
    }` +
    `
    </details>
  </section>`
  );
}
