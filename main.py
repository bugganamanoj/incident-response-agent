from fastapi import FastAPI
from pydantic import BaseModel

from agent import analyze_alert

app = FastAPI(title="Incident Response Agent")


class Alert(BaseModel):
    alert: str


@app.post("/alert")
def handle_alert(data: Alert):
    return analyze_alert(data.alert)