"""What counts towards a budget: a session and the subagents it started."""
from datetime import datetime, timedelta, timezone

import main

NOW = datetime(2026, 6, 15, 12, tzinfo=timezone.utc).astimezone()
PARENT = {
    "id": "a", "agent": "claude", "project": "/home/dev/app", "model": "big", "timestamp": NOW - timedelta(days=1),
    "cost": 2.0, "delegated_cost": 1.5,
    "tokens": {"total": 100, "delegated_total": 70},
    "delegated_by_model": {"small": {"cost": 0.5, "total": 50}, "big": {"cost": 1.0, "total": 20}},
}
ALONE = {"id": "b", "agent": "codex", "project": "/home/dev/app", "model": "small", "timestamp": NOW - timedelta(days=1),
         "cost": None, "tokens": {"total": 10}}
OLD = {**PARENT, "id": "c", "timestamp": NOW - timedelta(days=60)}


def status(limit_type="usd", **filters):
    budget = {"id": "x", "period": "monthly", "limit_type": limit_type, "limit_value": 7.0, "filters": filters, "thresholds": [0.5]}
    return main._compute_budget_status(budget, [PARENT, ALONE, OLD], NOW)


def test_subagents_count_once_on_their_parent():
    s = status()
    assert s["used"] == 3.5 and s["fraction"] == 0.5 and s["alert_level"] == 0.5
    assert s["sessions_in_window"] == 2
    assert s["breakdown_by_agent"]["claude"] == {"cost": 3.5, "tokens": 170, "usage_missing_count": 0}
    assert status("tokens")["used"] == 180


def test_unknown_usage_is_counted_not_hidden():
    # ALONE has tokens but no price, so only a money budget is missing something.
    assert status()["usage_missing_count"] == 1
    assert status()["breakdown_by_agent"]["codex"]["usage_missing_count"] == 1
    assert status("tokens")["usage_missing_count"] == 0
    gone = {**ALONE, "usage_missing": "transcript_gone", "tokens": {"total": 0}}
    budget = {"id": "x", "period": "monthly", "limit_type": "tokens", "limit_value": 7, "filters": {}, "thresholds": []}
    assert main._compute_budget_status(budget, [PARENT, gone], NOW)["usage_missing_count"] == 1


def test_a_model_budget_counts_subagents_under_their_own_model():
    assert status(model="big")["used"] == 3.0
    small = status(model="small")
    assert small["used"] == 0.5 and small["sessions_in_window"] == 2
    assert status("tokens", model="small")["used"] == 60
    assert status(model="other")["sessions_in_window"] == 0


def test_other_filters_still_apply():
    assert status(agent="codex")["used"] == 0
    assert status(agent="codex", model="big")["sessions_in_window"] == 0
    assert status(project="/home/dev/other")["sessions_in_window"] == 0
