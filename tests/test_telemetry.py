from types import SimpleNamespace

import pytest

from homemadepi.telemetry import ai_usage, recorder


def test_secrets_and_query_strings_are_hidden(monkeypatch):
    monkeypatch.setenv("HA_TOKEN", "super-secret-token")
    recorder.load_secrets("http://calendar.test/private-abc/feed.ics")
    text = recorder.scrub("super-secret-token at /private-abc/feed.ics and http://x/y?auth=123")
    assert text == "[hidden] at [hidden] and http://x/y?[hidden]"


def test_cost_counts_cached_tokens_at_their_own_rates():
    usage = SimpleNamespace(input_tokens=1000, output_tokens=100, cache_read_input_tokens=1000,
                            cache_creation_input_tokens=1000)
    result = ai_usage("claude-haiku-5-5", usage)
    assert result["tokens_in"] == 3000
    assert result["cost"] == pytest.approx((2350 * 0.10 + 100 * 0.50) / 1_000_000)


def test_browser_events_reach_the_report(admin):
    events = [{"kind": "click", "name": "Refresh", "page": "media"}, {"kind": "made-up", "name": "x"}]
    assert admin.post("/api/telemetry", json={"visitor": "v", "events": events}).status_code == 204
    report = admin.get("/api/insights").json
    assert report["totals"]["clicks"] == 1
    assert report["clicks"] == [{"name": "Refresh", "page": "media", "count": 1}]
