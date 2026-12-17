from contextlib import asynccontextmanager
import json
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator

from agent import analyze_alert, analyze_alert_no_memory, check_groq_health
from band_integration import get_band_status
from memory import (
    check_hindsight_health,
    close_client,
    is_hindsight_configured,
    reflect_patterns,
    store_feedback,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    close_client()


app = FastAPI(title="Incident Response Agent", lifespan=lifespan)
BASE = Path(__file__).parent


class Alert(BaseModel):
    alert: str = Field(..., min_length=1, max_length=4000)
    use_memory: bool = True

    @field_validator("alert")
    @classmethod
    def alert_not_blank(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Alert text cannot be empty.")
        return cleaned


class Feedback(BaseModel):
    alert: str = Field(..., min_length=1, max_length=4000)
    fix: str = Field(..., min_length=1, max_length=2000)
    worked: bool
    notes: str = Field(default="", max_length=2000)
    service: str = Field(default="", max_length=200)

    @field_validator("alert", "fix")
    @classmethod
    def fields_not_blank(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty.")
        return cleaned


@app.get("/")
def home():
    return FileResponse(BASE / "index.html")


@app.get("/health")
def health():
    hs = check_hindsight_health()
    gq = check_groq_health()
    bd = get_band_status()
    overall = "ok" if (hs.get("connected") and gq.get("connected")) else "degraded"
    return {
        "status": overall,
        "hindsight": hs,
        "groq": gq,
        "band": bd,
    }


@app.post("/alert")
def handle_alert(data: Alert):
    if not data.use_memory:
        return analyze_alert_no_memory(data.alert)
    return analyze_alert(data.alert)


def webhook_to_alert_text(payload: dict[str, Any]) -> str:
    """Convert Prometheus Alertmanager or PagerDuty webhook JSON into alert text."""
    if not isinstance(payload, dict) or not payload:
        raise HTTPException(status_code=400, detail="Webhook payload must be a non-empty JSON object.")

    # Prometheus Alertmanager format
    if isinstance(payload.get("alerts"), list) and payload["alerts"]:
        first = payload["alerts"][0]
        if not isinstance(first, dict):
            raise HTTPException(status_code=400, detail="Invalid Prometheus alert entry.")
        labels = first.get("labels") or payload.get("commonLabels") or {}
        annotations = first.get("annotations") or payload.get("commonAnnotations") or {}
        service = labels.get("service") or labels.get("job") or labels.get("alertname") or "unknown-service"
        severity = labels.get("severity") or payload.get("status") or "unknown"
        summary = annotations.get("summary") or annotations.get("description") or labels.get("alertname") or "Alert firing"
        label_str = ", ".join(f"{k}={v}" for k, v in labels.items() if k not in ("service", "severity"))
        text = f"[{severity}] {service}: {summary}"
        if annotations.get("description") and annotations.get("description") != summary:
            text += f" — {annotations['description']}"
        if label_str:
            text += f" (labels: {label_str})"
        return text

    # PagerDuty v3 webhook format
    if isinstance(payload.get("event"), dict) and isinstance(payload["event"].get("data"), dict):
        data = payload["event"]["data"]
        service = (data.get("service") or {}).get("summary") or "unknown-service"
        severity = (data.get("priority") or {}).get("summary") or data.get("urgency") or "high"
        summary = data.get("title") or "PagerDuty incident triggered"
        details = data.get("details") or {}
        label_str = ", ".join(f"{k}={v}" for k, v in details.items())
        text = f"[{severity}] {service}: {summary}"
        if label_str:
            text += f" (labels: {label_str})"
        return text

    # PagerDuty v2 webhook format
    if isinstance(payload.get("messages"), list) and payload["messages"]:
        inc = payload["messages"][0].get("incident") or {}
        service = (inc.get("service") or {}).get("name") or (inc.get("service") or {}).get("summary") or "unknown-service"
        severity = inc.get("urgency") or "high"
        summary = inc.get("title") or inc.get("summary") or "PagerDuty incident"
        return f"[{severity}] {service}: {summary}"

    if isinstance(payload.get("alert"), str) and payload["alert"].strip():
        return payload["alert"].strip()

    raise HTTPException(
        status_code=400,
        detail="Unsupported webhook payload. Expected Prometheus Alertmanager or PagerDuty JSON.",
    )


@app.post("/webhook")
def handle_webhook(payload: dict[str, Any] = Body(...)):
    alert_text = webhook_to_alert_text(payload)
    result = analyze_alert(alert_text)
    result["parsed_alert"] = alert_text
    return result


@app.post("/feedback")
def handle_feedback(data: Feedback):
    if not is_hindsight_configured():
        raise HTTPException(status_code=503, detail="Hindsight API credentials are not configured.")
    try:
        store_feedback(
            data.alert,
            data.fix,
            data.worked,
            data.notes.strip(),
            service=data.service.strip(),
        )
        return {"status": "saved", "message": "The agent will use this next time."}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Could not save feedback to Hindsight: {e}")


@app.get("/results")
def get_results():
    results_file = BASE / "results.json"
    if not results_file.exists():
        return {"available": False}
    try:
        data = json.loads(results_file.read_text(encoding="utf-8"))
        data["available"] = True
        return data
    except Exception as e:
        return {"available": False, "error": str(e)}


@app.post("/reflect")
def handle_reflect(data: Alert):
    if not is_hindsight_configured():
        raise HTTPException(status_code=503, detail="Hindsight API credentials are not configured.")
    try:
        summary = reflect_patterns(
            f"Based on past incidents and engineer feedback, what are the recurring root causes, "
            f"proven fixes, and fixes to avoid for: {data.alert}"
        )
        return {"reflection": summary}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Hindsight reflect failed: {e}")
