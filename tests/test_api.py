"""Tests for Incident Response Agent.

Clearly separated into:
1. Simulated / Unit Tests (mocked external APIs; no network or memory mutations).
2. Live Integration Tests (uses real .env credentials; never deletes or resets memories).
"""

import json
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import agent
import band_integration
import main
import memory

BASE = Path(__file__).resolve().parent.parent
client = TestClient(main.app)


# =============================================================================
# 1. SIMULATED / UNIT TESTS
# =============================================================================

def test_sim_input_validation_rejects_blank_alert():
    r = client.post("/alert", json={"alert": "   "})
    assert r.status_code == 422


def test_sim_input_validation_rejects_blank_feedback():
    r = client.post("/feedback", json={"alert": "  ", "fix": "", "worked": True})
    assert r.status_code == 422


def test_sim_input_validation_rejects_unsupported_webhook():
    r = client.post("/webhook", json={"foo": "bar"})
    assert r.status_code == 400


def test_sim_malformed_nested_webhooks_return_400_not_500():
    bad_payloads = [
        {"alerts": [{"labels": "not-a-dict", "annotations": ["bad"]}]},
        {"event": {"data": {"service": "bad", "priority": 123, "details": ["bad"]}}},
        {"messages": ["not-a-dict"]},
        {"messages": [{"incident": "not-a-dict"}]},
    ]
    # Prometheus/PD with non-dict nested fields either safely stringify or return 400, never 500
    for payload in bad_payloads:
        if "messages" in payload:
            r = client.post("/webhook", json=payload)
            assert r.status_code == 400
        else:
            with patch("main.analyze_alert", return_value={"likely_cause": "ok", "ranked_fixes": [], "avoid": [], "confidence": "low"}):
                r = client.post("/webhook", json=payload)
                assert r.status_code in (200, 400)


def test_sim_recall_failure_never_claims_memory_used():
    with patch("memory.is_hindsight_configured", return_value=False), \
         patch("agent.call_groq", return_value={
             "likely_cause": "DB issue",
             "ranked_fixes": ["Check DB logs", {"step": "Patch leak", "why": "fix"}],
             "avoid": [],
             "confidence": "medium",
         }):
        res = agent.analyze_alert("Orders service throwing 500s")
        assert res["memory_used"] is False
        assert res["memory_status"] == "not_configured"
        assert res["memories_used"] == []
        assert len(res["ranked_fixes"]) == 2
        for fix in res["ranked_fixes"]:
            assert "Hindsight recall" not in fix["ranking_reason"]


def test_sim_missing_groq_key_returns_clear_error():
    with patch.dict("os.environ", {"GROQ_API_KEY": ""}):
        h = agent.check_groq_health()
        assert h["connected"] is False
        assert h["status"] == "not_configured"


def test_sim_missing_hindsight_keys_returns_not_configured():
    with patch.dict("os.environ", {"HINDSIGHT_URL": "", "HINDSIGHT_API_KEY": ""}):
        h = memory.check_hindsight_health()
        assert h["connected"] is False
        assert h["status"] == "not_configured"


def test_sim_band_never_fakes_connection_when_unconfigured():
    with patch.dict("os.environ", {"BAND_CHAT_ID": ""}):
        res = band_integration.notify_band_ai("alert", {"alert": "test"})
        assert res["status"] != "sent"


def test_sim_feedback_endpoint_with_mocked_retain():
    with patch("main.is_hindsight_configured", return_value=True), \
         patch("main.store_feedback", return_value={"ok": True}) as mock_store:
        r = client.post(
            "/feedback",
            json={"alert": "Orders 500", "fix": "Patch leak", "worked": True, "notes": "unit test"},
        )
        assert r.status_code == 200
        assert r.json()["status"] == "saved"
        mock_store.assert_called_once()


# =============================================================================
# 2. LIVE INTEGRATION TESTS (Read-only on existing Hindsight bank)
# =============================================================================

def test_live_home_and_results():
    r_home = client.get("/")
    assert r_home.status_code == 200
    assert "Incident Response Agent" in r_home.text

    r_res = client.get("/results")
    assert r_res.status_code == 200
    assert r_res.json().get("available") is True


def test_live_health_endpoint():
    r = client.get("/health")
    assert r.status_code == 200
    data = r.json()
    assert data["hindsight"]["connected"] is True
    assert isinstance(data["hindsight"]["indexed_count"], int)
    assert data["hindsight"]["indexed_count"] > 0
    assert data["groq"]["connected"] is True
    assert len(data["groq"]["available_models"]) > 0


def test_live_alert_with_memory():
    r = client.post(
        "/alert",
        json={"alert": "Orders service throwing 500s, database connections maxed out", "use_memory": True},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["memory_used"] is True
    assert len(data["memories_used"]) > 0
    assert len(data["ranked_fixes"]) > 0


def test_live_prometheus_webhook():
    payload = json.loads((BASE / "samples" / "prometheus_alert.json").read_text(encoding="utf-8"))
    r = client.post("/webhook", json=payload)
    assert r.status_code == 200
    data = r.json()
    assert "orders-service" in data["parsed_alert"]
    assert len(data["ranked_fixes"]) > 0


def test_live_pagerduty_webhook():
    payload = json.loads((BASE / "samples" / "pagerduty_alert.json").read_text(encoding="utf-8"))
    r = client.post("/webhook", json=payload)
    assert r.status_code == 200
    data = r.json()
    assert "checkout-api" in data["parsed_alert"]
    assert len(data["ranked_fixes"]) > 0


def test_live_reflect_endpoint():
    r = client.post(
        "/reflect",
        json={"alert": "Orders service throwing 500s, database connections maxed out"},
    )
    assert r.status_code == 200
    assert len(r.json().get("reflection", "")) > 20
