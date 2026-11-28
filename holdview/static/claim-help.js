export const CLAIM_HELP = {
  fact: {
    label: "Fact",
    definition:
      "A statement reported by a source. This label alone does not mean it was independently verified.",
    example: "The company reported $100 million in revenue last quarter.",
    explanation:
      "You should be able to open the cited filing and check that statement. If management predicts" +
      " future growth, the fact is that management made the prediction; the growth has not happened" +
      " yet.",
    check: "Check the original source, its date and what it actually says.",
  },
  opinion: {
    label: "Analyst opinion",
    definition: "An analyst’s estimate or judgment. It depends on the analyst’s assumptions.",
    example: "A broker’s analyst estimates that the shares are worth $50.",
    explanation:
      "The $50 value is the analyst’s assessment, not a guaranteed future price. Another analyst could" +
      " use different assumptions and reach a different value.",
    check: "Look at who made the estimate, when they made it and the assumptions behind it.",
  },
  inference: {
    label: "Inference",
    definition:
      "A conclusion the reviewer draws from the evidence. A source may supply the facts; the reviewer makes the connection.",
    example: "Spending is rising faster than cash receipts, so the company may need more financing.",
    explanation:
      "The spending and cash-receipt figures need sources. The possible need for financing is the" +
      " reviewer’s judgment; it is not something those figures prove on their own.",
    check:
      "Check whether the cited evidence supports the conclusion and whether another explanation could fit.",
  },
};

export function claimHelp(kind, esc) {
  const help = CLAIM_HELP[kind];
  if (!help) return null;
  return {
    title: help.label + ": what it means",
    body:
      `<div class="claim-help"><p class="claim-help-definition">` +
      `${esc(help.definition)}` +
      `</p><div class="claim-help-example"><h3>Hypothetical example</h3><blockquote>` +
      `${esc(help.example)}` +
      `</blockquote><p>` +
      `${esc(help.explanation)}` +
      `</p></div><p><strong>How to use this label:</strong> ` +
      `${esc(help.check)}` +
      `</p></div>`,
  };
}
