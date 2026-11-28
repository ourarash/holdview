from datetime import timedelta

import pytest

from holdview.market import decision_scorecard
from holdview.portfolio import portfolio


def decision(store, reason="Synthetic test"):
    return store.log_decision({"ticker": "NVDA", "action": "hold", "reason": reason,
                               "recheck": (store.today() + timedelta(days=30)).isoformat()}, portfolio(store))


def test_void_excludes_every_default_consumer_and_preserves_originals(demo):
    old = decision(demo)
    original = demo.path("journal/decisions.csv").read_bytes()
    with pytest.raises(ValueError, match="reason"):
        demo.void_decision({"void_of": old["id"], "reason": " "})
    correction = decision(demo, "Corrected rationale")
    before = demo.path("journal/decisions.csv").read_bytes()
    record = demo.void_decision({"void_of": old["id"], "reason": "Development entry",
                                 "replaced_by": correction["id"]})
    assert record["replaced_by"] == correction["id"]
    assert demo.path("journal/decisions.csv").read_bytes() == before
    assert before.startswith(original)
    assert [j["id"] for j in demo.journal()] == [correction["id"]]
    assert len(demo.journal(include_voided=True)) == 2
    assert demo.journal(include_voided=True)[-1]["void"]["reason"] == "Development entry"
    assert len(decision_scorecard(demo)["records"]) == 1
    with pytest.raises(ValueError, match="already voided"):
        demo.void_decision({"void_of": old["id"], "reason": "Again"})
    with pytest.raises(ValueError, match="Unknown"):
        demo.void_decision({"void_of": "missing", "reason": "Mistake"})


def test_replacement_must_be_a_different_active_decision_for_same_ticker(demo):
    entry = decision(demo)
    for ident in (entry["id"], "missing"):
        with pytest.raises(ValueError, match="replacement"):
            demo.void_decision({"void_of": entry["id"], "reason": "Correction", "replaced_by": ident})
    assert demo.journal()[0]["void"] is None
