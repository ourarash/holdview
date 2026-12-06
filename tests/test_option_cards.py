import json

from holdview.onboarding import save_goals, setup_state
from holdview.option_cards import unpack, verify
from holdview.server import App
from holdview.workflows import Jobs
from test_workflows import wait


def test_option_cards_verify_quotes_and_run_pretrade(demo):
    raw = (
        "# NVDA\n\n## What's new\n\nData center revenue grew cleanly and IRA shares remain tax-free.\n\n"
        "```holdview-options\n"
        + json.dumps([
            {
                "id": "A",
                "title": "Trim 20 NVDA shares in Rollover IRA",
                "action": "trim",
                "why": "Reduces single-stock concentration with zero immediate capital gains tax.",
                "invalidation": "Gross margins fall below 72%.",
                "recheck_days": 30,
                "recommended": True,
                "source_label": "Brief takeaway",
                "source_quote": "Data center revenue grew cleanly and IRA shares remain tax-free.",
                "trade": {
                    "action": "sell",
                    "broker": "Merrill",
                    "account": "Rollover IRA",
                    "shares": 20,
                    "price": 148,
                },
            },
            {
                "id": "B",
                "title": "Sell too many shares",
                "action": "sell",
                "why": "Tests pretrade rejection handling.",
                "source_quote": "This fabricated quote is not in the document.",
                "trade": {
                    "action": "sell",
                    "broker": "Merrill",
                    "account": "Rollover IRA",
                    "shares": 9999,
                    "price": 148,
                },
            },
        ])
        + "\n```"
    )
    body, raw_options, note = unpack(raw)
    assert note is None
    assert "holdview-options" not in body
    pack = {"attachments": []}
    cards, notes = verify(demo, raw_options, body, pack, demo.snapshot()["id"], "NVDA")
    assert len(cards) == 2
    opt_a, opt_b = cards
    assert opt_a["source_verified"] is True
    assert opt_a["pretrade"]["shares"] == 20.0
    assert opt_a["pretrade"]["after_weight"] < opt_a["pretrade"]["before_weight"]
    assert opt_b["source_verified"] is False
    assert "trade_error" in opt_b and "Not enough shares" in opt_b["trade_error"]
    assert any("could not be matched" in n for n in notes)


def test_brief_strips_options_before_overview_hash_and_exposes_metadata(demo):
    class BriefOptionsRunner:
        def run(self, agent, prompt, **kwargs):
            text = (
                "# NVDA\n\n## What's new (2026-12-05)\n\n"
                "Data center demand remains strong while concentration exceeds 15 percent.\n\n"
                "## Core Thesis\n\n"
                "Blackwell demand sustains margins but single-stock risk is elevated.\n\n"
                "```holdview-overview\n"
                + json.dumps({
                    "title": "NVDA: Strong demand, elevated weight",
                    "summary": "Demand stays resilient, though position sizing warrants attention.",
                    "view": "Consider trimming IRA shares",
                    "support": {"text": "Data center demand remains strong.", "quote": "Data center demand remains strong"},
                    "concern": {"text": "Concentration exceeds 15 percent.", "quote": "concentration exceeds 15 percent."},
                    "test": {"text": "Can margins hold during ramp?", "quote": "Blackwell demand sustains margins"},
                    "watch": [{"label": "Margins", "text": "Watch gross margin stability", "quote": "Blackwell demand sustains margins"}],
                    "chart": None,
                })
                + "\n```\n\n"
                "```holdview-options\n"
                + json.dumps([
                    {
                        "id": "A",
                        "title": "Trim 15 NVDA in Rollover IRA",
                        "action": "trim",
                        "why": "Cuts concentration without taxable gain.",
                        "invalidation": "Weight drops under 12%.",
                        "recheck_days": 45,
                        "recommended": True,
                        "trade": {"action": "sell", "broker": "Merrill", "account": "Rollover IRA", "shares": 15, "price": 148},
                    },
                    {
                        "id": "B",
                        "title": "Hold full position",
                        "action": "hold",
                        "why": "Maintain AI exposure if comfortable with volatility.",
                    },
                ])
                + "\n```"
            )
            return {"text": text, "agent": agent, "model": "test-model", "thread_id": "t1"}

    jobs = Jobs(demo, BriefOptionsRunner())
    try:
        job = jobs.submit("brief", {"ticker": "NVDA", "agent": "codex", "attachments": []})
        done = wait(jobs, job["id"])
        assert done["status"] == "completed", done
        assert done["brief_overview"] is not None
        assert len(done["options"]) == 2
        assert done["options"][0]["pretrade"]["shares"] == 15.0
        app = App(demo)
        # Re-read via saved brief frontmatter
        from holdview.store import read_record
        meta, body = read_record(demo.path("briefs/NVDA.md"))
        assert len(meta["options"]) == 2
        assert "holdview-options" not in body
        assert app.state()["setup"]["ready"] is True
    finally:
        jobs.close()


def test_save_goals_updates_tax_preference_without_reconfirming_accounts(demo):
    updated = save_goals(demo, {"tax_preference": "ira_first", "position_cap_pct": "12"})
    assert updated["tax_preference"] == "ira_first"
    assert updated["caps"]["position_cap_pct"] == "12"
    assert updated["ready"] is True
    assert setup_state(demo)["tax_preference"] == "ira_first"
