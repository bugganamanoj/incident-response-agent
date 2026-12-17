# Why My Incident Agent Kept Recommending a Fix That Failed Last Month

At 3 AM, an alert fires: `orders-service` is throwing HTTP 500s and every Postgres connection slot is maxed out.

If you paste that alert into a stateless LLM, it gives you textbook advice: *"Check application logs for connection timeout or too many clients errors."* You spend fifteen minutes debugging, or worse, bump the database connection pool size—only to watch the pool max out again because last month on that exact service, the real bug was an unclosed database session leak in the refund handler (`INC-102`).

Stateless agents forget the most expensive lessons an engineering team learns. So I built an on-call Incident Response Agent using FastAPI, Groq, and [Hindsight agent memory](https://vectorize.io/what-is-agent-memory) that remembers past post-mortems, tracks which runbooks actually worked or failed, and re-ranks its own suggestions from engineer feedback.

You can read the full source code in [the incident-response-agent repository](https://github.com/bugganamanoj/incident-response-agent).

---

## How the System Hangs Together

The architecture is intentionally small: a single-page UI and webhook receiver in FastAPI, a memory layer backed by [the Hindsight open-source memory system](https://github.com/vectorize-io/hindsight), and an LLM reasoning + outcome-ranking layer on Groq (`qwen/qwen3.8-27b` primary, `openai/gpt-oss-20b` and `openai/gpt-oss-120b` fallbacks).

```text
Alert / Webhook (UI, Prometheus Alertmanager, or PagerDuty)
  -> Hindsight recall (past post-mortems + engineer feedback)
  -> Groq reasoning + worked/failed outcome ranker
  -> Briefing UI (cause, runbook, past MTTR, Avoid list, confidence)
  -> Engineer clicks "Fix worked" / "Fix failed" -> Hindsight retain
```

Instead of treating memory as a static vector lookup, the agent uses all three Hindsight primitives documented in [the Hindsight documentation](https://hindsight.vectorize.io/):

1. **`retain`**: Stores 50 structured post-mortems (`INC-101` through `INC-150`, tagged by `type:incident` and `service:<name>`) plus live engineer verdicts (`type:feedback`, `verdict:worked|failed`, `fix:<slug>`).
2. **`recall`**: Fetches similar past incidents and past verdicts in a single query whenever an alert arrives or a Prometheus/PagerDuty webhook hits `POST /webhook`.
3. **`reflect`**: Synthesizes cross-incident patterns and anti-patterns on demand (`POST /reflect`) when an engineer clicks **Synthesize lessons (Hindsight Reflect)**.

---

## Before vs After: Seeing Memory Change the Answer

Here is the exact difference on `Orders service returning 5xx errors, Postgres connection slots maxed out`:

- **Before (Groq with No Memory):** Generic advice—check logs for `connection timeout` or `too many clients`.
- **After (With Hindsight Memory):** Immediately recalls `INC-102`, identifies the unclosed DB session leak in the refund handler with **high confidence**, and ranks patching the leak #1.

*[Drop Screenshot: Demo Mode Before vs After Hindsight Memory]*

---

## The Core Technical Problem: Outcome Beats Similarity

Semantic similarity alone is dangerous in incident response. Look at two real-world failure modes that look nearly identical in logs:

- **`checkout-api`** throwing 5xx with DB connections maxed out during a flash sale → increasing the pool from 20 to 50 fixed it in 25 minutes.
- **`orders-service`** throwing 5xx with DB connections maxed out after a release → increasing the pool *failed*; patching the unclosed session leak fixed it in 95 minutes.

If an agent only retrieves similar text, it can still rank *"Increase the pool size"* at #1. To fix that, `agent.py` extracts structured verdicts from recalled Hindsight feedback memories and combines `worked_count` and `failed_count` with recall relevance before returning the briefing:

```python
outcome_score = (worked_count * 2) - (failed_count * 3)
base_relevance = len(fixes) - idx
combined_score = outcome_score * 10 + base_relevance
```

Each suggested fix displays its **Runbook**, **Past resolution time** (`~25 min from INC-102`), **Outcome history** (`worked 2 times, failed 1 times`), and a **Why this ranking** citation, while failed fixes are pushed into an **Avoid** warning card.

*[Drop Screenshot: Ranked Fixes with worked/failed history & Memories recalled]*

*[Drop Screenshot: Avoid warning card]*

---

## Two Bugs I Hit Building It

### 1. Thread-Safety with `aiohttp` Inside FastAPI
My first optimization tried running two `recall()` calls in parallel using `ThreadPoolExecutor`. Under FastAPI's worker threads, `hindsight-client` shares an internal `aiohttp.ClientSession` bound to a specific event loop. Across threads, calls intermittently failed and silently returned empty memories.

The fix in `memory.py` was opening a fresh context-managed client per request and combining incident and feedback recall into one call:

```python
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
```

That eliminated the `Unclosed client session` warnings and cut end-to-end `/alert` latency from 5.8s down to **3.1 seconds**.

### 2. Automated Code Review & Malformed LLM Shapes
Running an automated code review in Band AI Desktop caught two subtle edge cases: non-dict items in `ranked_fixes` crashing `_score_and_rank_fixes()`, and `/feedback` accepting empty strings that could pollute Hindsight memory. Both were fixed with type normalization and input validation.

*[Drop Screenshot: Band AI Desktop review confirming no remaining findings]*

---

## Measuring Memory Impact (`evaluate.py`)

To avoid guessing whether memory actually helped, I wrote `evaluate.py` with 10 unseen alerts worded differently from the 50 seeded post-mortems and measured how often the known correct fix ranked **#1**:

- **Groq with No Memory:** `1 / 10 (10.0%)` — returned generic diagnostic commands.
- **With Seeded Hindsight Memory:** `9 / 10 (90.0%)` — identified the exact runbook and root fix on 9 out of 10 unseen alerts.
- **After Recording Feedback:** `8 / 10 (80.0%)` — `log-disk-full` improved from fail to pass after feedback, while one confusable `checkout-api` near-duplicate shifted because two `checkout-api` incidents shared the exact same `DB CPU 98%` symptom.

At ~$150/minute of production downtime, saving 25 minutes per outage saves **~$3,750 per incident**—making a $50/month tool an easy ROI.

---

## 4 Lessons Learned

1. **Separate "worked" from "similar."** Similarity search tells you what happened before; tracking explicit `worked` / `failed` outcomes tells you what not to repeat at 3 AM.
2. **Expect a 30–60s indexing window.** Newly retained memories aren't searchable instantaneously; designing the UI to update local counts immediately while `retain` persists in the background keeps the feedback loop snappy.
3. **Keep an honest baseline.** Measuring `evaluate.py` across 10 rephrased alerts immediately exposed where confusable near-duplicates compete—which is far more useful than cherry-picking a single happy-path demo.
4. **Never execute blindly.** Keeping the agent strictly suggestion-only—with source memories, runbook names, past resolution times, and confidence—is what makes engineers actually trust it during an outage.
