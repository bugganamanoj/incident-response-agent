"""Placeholder integration for Band AI desktop (band.ai).

TODO: Inspect the Band AI desktop app (IPC/local HTTP/CLI/webhook interface) and
wire up the real integration here. Do not assume an API until verified.
"""


def is_band_configured() -> bool:
    """Return True once Band AI desktop connection details are configured."""
    return False


def notify_band_ai(event_type: str, payload: dict) -> dict:
    """TODO: Send an incident briefing or feedback event to Band AI desktop.

    Planned hook points:
    - Called when a new alert briefing is generated.
    - Called when an engineer records fix worked / failed feedback.
    """
    return {
        "status": "not_configured",
        "event_type": event_type,
        "message": "Band AI integration is a placeholder. See band_integration.py TODO.",
    }
