from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="Incident Response Agent")


class Alert(BaseModel):
    alert: str


@app.post("/alert")
def handle_alert(data: Alert):
    return {"received": data.alert, "message": "Agent not built yet"}
