"""
Integration tests for /api/v1/dev/simulate-flow.
Covers:
- success path returns 'ok' and increments metrics exactly once
- timeout path returns 'error' and increments *failed* metrics exactly once
- invalid query params return 400
- endpoint bootstraps template and user preferences when missing
"""

import re
from typing import Optional


def _get_counter(text: str, channel: str, result: str) -> float:
    """
    Scrape Prometheus text format for:
      notification_send_total{channel="<channel>",result="<result>"} <value>
    Returns 0.0 if sample not present yet.
    """
    # Make label order irrelevant
    # e.g. notification_send_total{result="success",channel="email"} 12
    pattern = (
        r'^notification_send_total\{([^}]*)\}\s+([0-9]+\.[0-9]+|[0-9]+)$'
    )
    best: Optional[float] = None
    for line in text.splitlines():
        m = re.match(pattern, line.strip())
        if not m:
            continue
        labels_blob, value = m.group(1), m.group(2)
        want = (
            f'channel="{channel}"' in labels_blob
            and f'result="{result}"' in labels_blob
        )
        if want:
            v = float(value)
            # If multiple samples appear (shouldn't), take the latest value seen.
            best = v
    return best if best is not None else 0.0


def test_simulate_flow_success_increments_once(client):
    # read metrics before
    r0 = client.get("/metrics")
    assert r0.status_code == 200
    before = _get_counter(r0.text, channel="email", result="success")

    # run simulate-flow success
    r = client.post("/api/v1/dev/simulate-flow?channel=email&mode=success")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert "log_id" in body

    # read metrics after
    r1 = client.get("/metrics")
    assert r1.status_code == 200
    after = _get_counter(r1.text, channel="email", result="success")

    # exactly one increment
    assert after == before + 1


def test_simulate_flow_timeout_marks_failed_once(client):
    # read metrics before
    r0 = client.get("/metrics")
    assert r0.status_code == 200
    before_failed = _get_counter(r0.text, channel="email", result="failed")

    # trigger a timeout failure path
    r = client.post("/api/v1/dev/simulate-flow?channel=email&mode=timeout")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "error"
    assert "timeout" in body["error"].lower()

    # read metrics after
    r1 = client.get("/metrics")
    assert r1.status_code == 200
    after_failed = _get_counter(r1.text, channel="email", result="failed")

    # exactly one increment
    assert after_failed == before_failed + 1


def test_simulate_flow_rejects_bad_channel(client):
    r = client.post("/api/v1/dev/simulate-flow?channel=fax&mode=success")
    assert r.status_code == 400
    assert "Channel must be one of" in r.json()["detail"]


def test_simulate_flow_rejects_bad_mode(client):
    r = client.post("/api/v1/dev/simulate-flow?channel=email&mode=explode")
    assert r.status_code == 400
    assert "Mode must be one of" in r.json()["detail"]


def test_simulate_flow_bootstraps_template_and_prefs(client):
    # Pick a user id that almost certainly doesn't exist yet.
    uid = 777777

    r = client.post(f"/api/v1/dev/simulate-flow?channel=push&mode=success&user_id={uid}")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["user_id"] == uid

    # Preferences should now exist
    p = client.get(f"/api/v1/preferences/user/{uid}")
    assert p.status_code == 200

    # Template "demo_welcome" should exist (any channel); check via list API
    tlist = client.get("/api/v1/templates")
    assert tlist.status_code == 200
    items = tlist.json()["items"]
    assert any(t["name"] == "demo_welcome" for t in items)
