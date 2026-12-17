import os
import re
from dotenv import load_dotenv
from hindsight_client import Hindsight

load_dotenv()

BANK_ID = os.getenv("HINDSIGHT_BANK_ID", "incident-memory-v2")


def is_hindsight_configured() -> bool:
    """Return True when both HINDSIGHT_URL and HINDSIGHT_API_KEY are set."""
    return bool(os.getenv("HINDSIGHT_URL", "").strip() and os.getenv("HINDSIGHT_API_KEY", "").strip())


def _get_client() -> Hindsight:
    url = os.getenv("HINDSIGHT_URL", "").strip()
    key = os.getenv("HINDSIGHT_API_KEY", "").strip()
    if not url or not key:
        raise RuntimeError("Hindsight credentials missing (set HINDSIGHT_URL and HINDSIGHT_API_KEY in .env).")
    return Hindsight(base_url=url, api_key=key, timeout=25.0)


def close_client():
    """Kept for compatibility; clients are closed per call via context manager."""
    pass


def _slug(value: str, max_len: int = 40) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    return cleaned[:max_len] or "general"


def check_hindsight_health() -> dict:
    """Verify live Hindsight connectivity and return the actual indexed memory count."""
    if not is_hindsight_configured():
        return {
            "connected": False,
            "status": "not_configured",
            "bank_id": BANK_ID,
            "indexed_count": None,
            "error": "HINDSIGHT_URL or HINDSIGHT_API_KEY not set.",
        }
    try:
        with _get_client() as c:
            res = c.list_memories(bank_id=BANK_ID, limit=1)
            total = getattr(res, "total", None)
            if total is None:
                total = len(getattr(res, "items", []) or [])
        return {
            "connected": True,
            "status": "connected",
            "bank_id": BANK_ID,
            "indexed_count": int(total),
            "error": None,
        }
    except Exception as e:
        return {
            "connected": False,
            "status": "error",
            "bank_id": BANK_ID,
            "indexed_count": None,
            "error": str(e),
        }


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


def recall_context(alert: str) -> tuple[list, dict]:
    """Recall similar incidents and feedback, returning (results, status_dict)."""
    if not is_hindsight_configured():
        return [], {"ok": False, "status": "not_configured", "error": "Hindsight API credentials not configured."}
    try:
        with _get_client() as c:
            res = c.recall(
                bank_id=BANK_ID,
                query=f"{alert} | engineer feedback worked failed",
                max_tokens=2048,
            )
            return list(getattr(res, "results", []) or []), {"ok": True, "status": "connected", "error": None}
    except Exception as e:
        return [], {"ok": False, "status": "error", "error": str(e)}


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
