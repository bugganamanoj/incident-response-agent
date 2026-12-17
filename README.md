# Incident Response Agent

An on-call engineering assistant that remembers every past incident and learns from engineer feedback using **Hindsight** (retain / recall / reflect), **Groq** (`qwen/qwen3.8-27b` with `openai/gpt-oss-20b` and `openai/gpt-oss-120b` fallbacks), and **FastAPI**.

> **Suggestion-only by design:** The agent only suggests remediation steps with source memories and confidence. It never executes commands or modifies production systems.

## The Problem
At 3 AM during a production outage, on-call engineers waste critical minutes searching Slack threads, old tickets, and scattered post-mortems. Worse, generic AI assistants suggest textbook fixes (like *"increase the DB connection pool"*) even when that exact fix **failed** on the same service last month.

## The Solution
1. **Alert Intake**: Accepts alerts from the web UI (`POST /alert`) or real monitoring webhooks (`POST /webhook` for Prometheus Alertmanager and PagerDuty).
2. **Hindsight Memory Recall**: Searches Hindsight for similar post-mortems and past engineer feedback (`worked` / `failed`).
3. **Outcome-Ranked Briefing**: Returns likely cause, ranked fixes with `worked N times, failed M times` badges, a **"Why this ranking"** explanation citing the memories, fixes to avoid, and confidence.
4. **Continuous Learning**: Engineers click **Fix worked** or **Fix failed**, storing tagged feedback back into Hindsight so the next similar alert ranks the right fix first.

## Architecture

```mermaid
flowchart LR
    A[Alert / Webhook\nPrometheus or PagerDuty] --> B[FastAPI\nmain.py]
    B --> C[Hindsight Recall\nmemory.py]
    C --> D[Groq LLM + Outcome Ranker\nagent.py]
    D --> E[Briefing UI\nindex.html]
    E -->|Fix worked / failed| F[Hindsight Retain\nmemory.py]
    F --> C
    B -.->|TODO placeholder| G[Band AI Desktop\nband_integration.py]
```

## How Hindsight Memory Is Used
This project uses all three Hindsight primitives:
1. **`retain`**: Stores 50 structured post-mortems (`type:incident`, `service:<name>`) via `reset_demo.py`, and stores live engineer verdicts (`type:feedback`, `verdict:worked|failed`, `fix:<slug>`) when an engineer clicks **Fix worked** or **Fix failed**.
2. **`recall`**: Searches Hindsight for similar past incidents and engineer feedback for every incoming alert or webhook, deduplicating memories and computing per-fix `worked` / `failed` counts.
3. **`reflect`**: `POST /reflect` (triggered via **Synthesize lessons (Hindsight Reflect)** in the UI) synthesizes recurring root causes, proven fixes, and anti-patterns across past incidents.

## Why Memory Matters (Before vs After)
- **Without memory (generic LLM):** Sees *"Orders service 5xx, Postgres connections maxed out"* and recommends *"Increase the database connection pool size"*.
- **With Hindsight memory:** Recalls `INC-102` and engineer feedback showing that increasing the pool size **failed** for `orders-service` (it was an unclosed session leak), puts pool increase in **Avoid**, and ranks *"Patch the unclosed DB session leak and redeploy"* #1.

## Setup
1. Install Python 3.11+ (tested on Python 3.15), create a virtual environment, and install dependencies:
   ```bash
   python -m venv .venv
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and fill in your keys:
   ```bash
   HINDSIGHT_URL=...
   HINDSIGHT_API_KEY=...
   GROQ_API_KEY=...
   HINDSIGHT_BANK_ID=incident-memory-v2
   ```
3. Load the 50 realistic post-mortems once into a clean bank (refuses to load twice):
   ```bash
   python reset_demo.py
   ```
4. Start the server:
   ```bash
   python -m uvicorn main:app --port 8080
   ```
5. Open `http://127.0.0.1:8080/` (check `GET /health` for live Hindsight, Groq, and Band AI status).

## Testing
Run simulated unit tests and live API tests (live tests use `.env` credentials without deleting or resetting existing memories):
```bash
pytest -v
```

## Real Alert Webhooks (`POST /webhook`)
Send a Prometheus Alertmanager payload:
```bash
curl -X POST http://127.0.0.1:8080/webhook \
  -H "Content-Type: application/json" \
  -d @samples/prometheus_alert.json
```

Send a PagerDuty v3 webhook payload:
```bash
curl -X POST http://127.0.0.1:8080/webhook \
  -H "Content-Type: application/json" \
  -d @samples/pagerduty_alert.json
```

## Measuring Memory Impact (`evaluate.py`)
Run the 10-alert evaluation across 3 conditions (No Memory, Seeded Memory, After Engineer Feedback):
```bash
python evaluate.py
```
This prints a Rank-1 accuracy table and writes `results.json` (also exposed via `GET /results`).

## Band AI Integration
[band_integration.py](band_integration.py) connects to the local Band AI CLI (`band daemon status` and `band room send`) when Band AI Desktop is installed and `BAND_CHAT_ID` is configured in `.env`. `POST /alert`, `POST /webhook`, and `POST /feedback` call `notify_band_ai()`, and `GET /health` reports live Band daemon and configuration status without simulating a connection.

## Tech Stack
- **Memory:** Hindsight (`hindsight-client`)
- **LLM:** Groq (`qwen/qwen3.8-27b`, fallback `openai/gpt-oss-20b` and `openai/gpt-oss-120b`)
- **Backend:** Python, FastAPI, Uvicorn
- **Frontend:** Vanilla HTML/CSS/JS

## Business Case
If an engineering team's downtime costs \$150/minute and memory-backed triage saves 25 minutes per incident, that is an estimated **\$3,750 saved per incident**—easily justifying \$50/month for an on-call team.

## Limitations
- New Hindsight memories take ~30–60 seconds to become searchable in recall.
- Outcome matching uses keyword/token overlap on recalled feedback memories; phrasing that is completely unrelated may not match without tags.
- `band_integration.py` requires `BAND_CHAT_ID` in `.env` (plus a running Band daemon) to deliver room notifications.
