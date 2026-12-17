# 60–90 Second Demo Script

## 0:00–0:15 — The 3 AM Story
> "Imagine it's 3 AM. You're on call and PagerDuty wakes you up: **Orders service is throwing 5xx errors and Postgres connection slots are maxed out.**
> A generic AI tells you: *'Increase the DB connection pool.'* You try it, it fails, and you burn 45 minutes of downtime."

## 0:15–0:35 — Demo Mode (Before vs After)
1. Click **Demo mode (Before / After)** in the UI.
2. Point at the **Before: Groq (No Memory)** card:
   > "Without memory, the LLM gives generic advice—increase the pool size."
3. Point at the **After: With Hindsight Memory** card:
   > "With Hindsight memory, our agent recalls past post-mortems, warns us that increasing the pool size **failed** last time in **Avoid**, and ranks *'Patch the unclosed DB session leak'* #1—citing the exact source memory and confidence."

## 0:35–0:55 — Live Learning from Feedback
1. On one of the suggested fixes, type a short note (e.g., *"Tried restarting pods, broke again in 15m"*) and click **Fix failed** (or **Fix worked** on the real fix).
2. Point out the confirmation:
   > "That verdict is retained in Hindsight with service and fix tags. After Hindsight indexes it (~30–60s), re-analyzing the alert updates the **worked N times, failed M times** counter and **Why this ranking** explanation."

## 0:55–1:15 — Business Value & Proof
1. Mention the benchmark results from `evaluate.py` / `results.json` (also available at `GET /results`):
   > "We didn't just eyeball this—we benchmarked 10 unseen alerts with different wording: Rank-1 accuracy jumped from **10% (No Memory)** to **90% (Seeded Memory)**."
2. Close with the business case:
   > "At \$150/minute of downtime, saving 25 minutes per incident is ~\$3,750 saved per outage. Teams will happily pay \$50/month for an assistant that never forgets a 3 AM lesson."
