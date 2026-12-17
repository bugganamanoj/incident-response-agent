from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel

from agent import analyze_alert
from memory import store_feedback

app = FastAPI(title="Incident Response Agent")
BASE = Path(__file__).parent


class Alert(BaseModel):
    alert: str


class Feedback(BaseModel):
    alert: str
    fix: str
    worked: bool
    notes: str = ""


@app.get("/")
def home():
    return FileResponse(BASE / "index.html")


@app.post("/alert")
def handle_alert(data: Alert):
    return analyze_alert(data.alert)


@app.post("/feedback")
def handle_feedback(data: Feedback):
    store_feedback(data.alert, data.fix, data.worked, data.notes)
    return {"status": "saved", "message": "The agent will use this next time."}