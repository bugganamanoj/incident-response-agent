"""Load the clean demo seed bank once and refuse to load twice."""

import sys
from pathlib import Path

from memory import BANK_ID, close_client, recall_similar, store_incident
from seed_incidents import INCIDENTS, incident_to_text

MARKER = Path(__file__).parent / f".demo_loaded_{BANK_ID}"


def main():
    if MARKER.exists():
        print(
            f"Refusing to load twice: marker {MARKER.name} already exists for bank '{BANK_ID}'.\n"
            f"To start a fresh demo bank, set a new HINDSIGHT_BANK_ID in .env."
        )
        sys.exit(1)

    try:
        existing = recall_similar("Post-mortem incident")
    except Exception:
        existing = None
    if getattr(existing, "results", None):
        MARKER.write_text(f"already_populated:{len(existing.results)}\n", encoding="utf-8")
        print(
            f"Refusing to load twice: bank '{BANK_ID}' already contains {len(existing.results)} memories.\n"
            f"To start a fresh demo bank, set a new HINDSIGHT_BANK_ID in .env."
        )
        close_client()
        sys.exit(1)

    print(f"Seeding {len(INCIDENTS)} post-mortems into clean bank '{BANK_ID}'...")
    for inc in INCIDENTS:
        store_incident(
            incident_to_text(inc),
            service=inc["service"],
            incident_id=inc["id"],
        )
        print(f"  Stored {inc['id']}: {inc['service']} - {inc['alert']}")

    MARKER.write_text(f"loaded:{len(INCIDENTS)}\n", encoding="utf-8")
    close_client()
    print(f"Done. Bank '{BANK_ID}' seeded with {len(INCIDENTS)} post-mortems.")


if __name__ == "__main__":
    main()
