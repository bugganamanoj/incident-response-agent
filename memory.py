import os
from dotenv import load_dotenv
from hindsight_client import Hindsight

load_dotenv()

BANK_ID = "incident-memory"

client = Hindsight(
    base_url=os.environ["HINDSIGHT_URL"],
    api_key=os.environ["HINDSIGHT_API_KEY"],
)


def store_incident(text: str):
    """Save one incident into memory."""
    return client.retain(bank_id=BANK_ID, content=text)


def recall_similar(query: str):
    """Search memory for similar incidents."""
    return client.recall(bank_id=BANK_ID, query=query)

def store_feedback(alert: str, fix: str, worked: bool, notes: str = ""):
    """Save an engineer's verdict on a suggested fix."""
    verdict = "WORKED" if worked else "FAILED"
    text = (
        f"Engineer feedback: for the alert '{alert}', the suggested fix "
        f"'{fix}' {verdict}."
    )
    if notes:
        text += f" Engineer notes: {notes}."
    return client.retain(bank_id=BANK_ID, content=text)