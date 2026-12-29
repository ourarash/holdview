"""Unified /api/settings persistence and validation."""
from __future__ import annotations

import pytest

from holdview.onboarding import save_settings


def test_save_settings_updates_thresholds_and_preferences(store):
    res = save_settings(store, {
        "first_review_per_session": 3,
        "max_review_days": 60,
        "minor_position_pct": 2.5,
        "tax_long_term_notice_days": 45,
        "price_move_pct": 7.5,
        "default_agent": "claude",
        "price_source": "yahoo",
        "timezone": "America/New_York",
        "sec_user_agent": "Jane Doe jane@example.com",
        "horizon": "10+ years",
        "tax_preference": "ira_first",
        "position_cap_pct": "12",
    })
    assert res["ok"] is True
    cfg = store.settings()
    assert cfg["first_review_per_session"] == 3
    assert cfg["max_review_days"] == 60
    assert cfg["minor_position_pct"] == 2.5
    assert cfg["tax_long_term_notice_days"] == 45
    assert cfg["price_move_pct"] == 7.5
    assert cfg["default_agent"] == "claude"
    assert cfg["price_source"] == "yahoo"
    assert cfg["timezone"] == "America/New_York"
    assert cfg["sec_user_agent"] == "Jane Doe jane@example.com"
    assert str(cfg["position_cap_pct"]) == "12"
    assert res["setup"]["policy"]["horizon"] == "10+ years"
    assert res["setup"]["tax_preference"] == "ira_first"


def test_save_settings_allows_clearing_sec_contact(store):
    save_settings(store, {"sec_user_agent": "Jane Doe jane@example.com"})
    assert store.settings()["sec_user_agent"] == "Jane Doe jane@example.com"
    save_settings(store, {"sec_user_agent": ""})
    assert store.settings()["sec_user_agent"] == ""


@pytest.mark.parametrize("payload, match", [
    ({"first_review_per_session": 0}, "first reviews per session"),
    ({"max_review_days": 9999}, "max review days"),
    ({"minor_position_pct": -1}, "minor position threshold"),
    ({"tax_long_term_notice_days": 0}, "long-term tax notice days"),
    ({"price_move_pct": 0}, "price move alert"),
    ({"default_agent": "unknown"}, "default agent"),
    ({"price_source": "invalid"}, "price source"),
    ({"timezone": "Not/A_Zone"}, "time zone"),
    ({"sec_user_agent": "just-a-name"}, "SEC requests"),
])
def test_save_settings_rejects_invalid_values(store, payload, match):
    with pytest.raises(ValueError, match=match):
        save_settings(store, payload)
