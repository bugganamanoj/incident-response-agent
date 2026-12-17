from contextlib import asynccontextmanager
import json
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator

from agent import analyze_alert, analyze_alert_no_memory, check_groq_health
from band_integration import get_band_status, notify_band_ai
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
    result = analyze_alert(data.alert)
    result["band_notification"] = notify_band_ai("alert", {"alert": data.alert, "confidence": result.get("confidence")})
    return result


def _as_dict(val: Any) -> dict[str, Any]:
    return val if isinstance(val, dict) else {}


def webhook_to_alert_text(payload: dict[str, Any]) -> str:
    """Convert Prometheus Alertmanager or PagerDuty webhook JSON into alert text."""
    if not isinstance(payload, dict) or not payload:
        raise HTTPException(status_code=400, detail="Webhook payload must be a non-empty JSON object.")

    # Prometheus Alertmanager format
    if isinstance(payload.get("alerts"), list) and payload["alerts"]:
        first = payload["alerts"][0]
        if not isinstance(first, dict):
            raise HTTPException(status_code=400, detail="Invalid Prometheus alert entry.")
        labels = _as_dict(first.get("labels")) or _as_dict(payload.get("commonLabels"))
        annotations = _as_dict(first.get("annotations")) or _as_dict(payload.get("commonAnnotations"))
        service = str(labels.get("service") or labels.get("job") or labels.get("alertname") or "unknown-service")
        severity = str(labels.get("severity") or payload.get("status") or "unknown")
        summary = str(annotations.get("summary") or annotations.get("description") or labels.get("alertname") or "Alert firing")
        label_str = ", ".join(f"{k}={v}" for k, v in labels.items() if k not in ("service", "severity"))
        text = f"[{severity}] {service}: {summary}"
        desc = annotations.get("description")
        if isinstance(desc, str) and desc and desc != summary:
            text += f" — {desc}"
        if label_str:
            text += f" (labels: {label_str})"
        return text

    # PagerDuty v3 webhook format
    event = _as_dict(payload.get("event"))
    if isinstance(event.get("data"), dict):
        data = event["data"]
        svc_obj = _as_dict(data.get("service"))
        pri_obj = _as_dict(data.get("priority"))
        service = str(svc_obj.get("summary") or svc_obj.get("name") or "unknown-service")
        severity = str(pri_obj.get("summary") or data.get("urgency") or "high")
        summary = str(data.get("title") or "PagerDuty incident triggered")
        details = _as_dict(data.get("details"))
        label_str = ", ".join(f"{k}={v}" for k, v in details.items())
        text = f"[{severity}] {service}: {summary}"
        if label_str:
            text += f" (labels: {label_str})"
        return text

    # PagerDuty v2 webhook format
    if isinstance(payload.get("messages"), list) and payload["messages"]:
        first_msg = _as_dict(payload["messages"][0])
        inc = _as_dict(first_msg.get("incident"))
        if inc:
            svc_obj = _as_dict(inc.get("service"))
            service = str(svc_obj.get("name") or svc_obj.get("summary") or "unknown-service")
            severity = str(inc.get("urgency") or "high")
            summary = str(inc.get("title") or inc.get("summary") or "PagerDuty incident")
            return f"[{severity}] {service}: {summary}"
        raise HTTPException(status_code=400, detail="Invalid PagerDuty v2 message payload.")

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
    result["band_notification"] = notify_band_ai("webhook", {"alert": alert_text, "confidence": result.get("confidence")})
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
        band_res = notify_band_ai("feedback", {"alert": data.alert, "fix": data.fix, "worked": data.worked})
        return {"status": "saved", "message": "The agent will use this next time.", "band_notification": band_res}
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
