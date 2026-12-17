import os
import re
from dotenv import load_dotenv
from hindsight_client import Hindsight

load_dotenv()

BANK_ID = os.getenv("HINDSIGHT_BANK_ID", "incident-memory-v2")


def _get_client() -> Hindsight:
    return Hindsight(
        base_url=os.environ["HINDSIGHT_URL"],
        api_key=os.environ["HINDSIGHT_API_KEY"],
        timeout=30.0,
    )


def close_client():
    """Kept for compatibility; clients are now closed per call via context manager."""
    pass


def _slug(value: str, max_len: int = 40) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    return cleaned[:max_len] or "general"


def store_incident(text: str, service: str = "", incident_id: str = ""):
    """Save one incident post-mortem into Hindsight memory."""
    tags = ["type:incident"]
    if service:
        tags.append(f"service:{_slug(service)}")
    metadata = {}
    if incident_id:
        metadata["incident_id"] = incident_id
    if service:
        metadata["service"] = service
    with _get_client() as c:
        return c.retain(
            bank_id=BANK_ID,
            content=text,
            context=f"post-mortem {service}".strip(),
            tags=tags,
            metadata=metadata or None,
        )


def recall_similar(query: str, tags: list[str] | None = None, tags_match: str = "any"):
    """Search Hindsight memory for similar incidents or feedback."""
    kwargs = {"bank_id": BANK_ID, "query": query}
    if tags:
        kwargs["tags"] = tags
        kwargs["tags_match"] = tags_match
    with _get_client() as c:
        return c.recall(**kwargs)


def recall_context(alert: str) -> list:
    """Recall similar incidents and engineer feedback in a single fast Hindsight call."""
    with _get_client() as c:
        try:
            return list(
                c.recall(
                    bank_id=BANK_ID,
                    query=f"{alert} | engineer feedback worked failed",
                    max_tokens=2048,
                ).results
            )
        except Exception:
            return []


def reflect_patterns(query: str) -> str:
    """Use Hindsight reflect to synthesize recurring patterns and lessons learned."""
    with _get_client() as c:
        res = c.reflect(bank_id=BANK_ID, query=query, budget="mid")
    return getattr(res, "text", None) or str(res)


def store_feedback(alert: str, fix: str, worked: bool, notes: str = "", service: str = ""):
    """Save an engineer's verdict on a suggested fix with structured tags and metadata."""
    verdict = "WORKED" if worked else "FAILED"
    text = (
        f"Engineer feedback: for the alert '{alert}', the suggested fix "
        f"'{fix}' {verdict}."
    )
    if notes:
        text += f" Engineer notes: {notes}."

    tags = [
        "type:feedback",
        f"verdict:{verdict.lower()}",
        f"fix:{_slug(fix)}",
    ]
    if service:
        tags.append(f"service:{_slug(service)}")

    metadata = {
        "type": "feedback",
        "fix": fix,
        "worked": str(worked).lower(),
        "alert": alert[:300],
    }
    with _get_client() as c:
        return c.retain(
            bank_id=BANK_ID,
            content=text,
            context="engineer feedback",
            tags=tags,
            metadata=metadata,
        )
