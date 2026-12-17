# 3-Minute Demo Video Script (1080p Screen Recording + Voiceover)

> **Recording tip:** Open **http://127.0.0.1:8081/** in your browser and `C:\Users\bugga\opencode` in VS Code / terminal. Increase terminal/browser zoom to ~110% so text is easy to read.

---

## 1. Quick Intro (0:00 – 0:30)
`[On Screen: Show http://127.0.0.1:8081/ ("Incident Response Agent")]`

> "Hey everyone, I'm **Manoj**, and this is my **Incident Response Agent**—an on-call engineering assistant built with **Hindsight**, **Groq**, and **FastAPI**.
>
> I built this because when production breaks at 3 AM, engineers lose critical minutes digging through old Slack threads and post-mortems—and generic AI chatbots keep suggesting textbook fixes that already failed last month."

---

## 2. The Problem — Without Memory (0:30 – 1:00)
`[On Screen: Click "Demo mode (Before / After)" at http://127.0.0.1:8081/ and point to the left "Before: Groq (No Memory)" card]`

> "Let's look at what happens without memory. Suppose PagerDuty wakes you up with: **'Orders service returning 5xx errors, Postgres connection slots maxed out.'**
>
> On the left, under **Before: Groq (No Memory)**, a stateless LLM gives generic diagnostic advice—check connection pool metrics or increase the pool size. On `orders-service`, we actually tried increasing the pool size before and it **failed**, because the real issue was an unclosed database session leak."

---

## 3. Live Demo — Hindsight Memory in Action (1:00 – 2:30)
`[On Screen: Point to the right "After: With Hindsight Memory" card, then scroll through Likely Cause, Suggested Fixes, Avoid, and Memories Recalled]`

> "Now look at the right side—**With Hindsight Memory**.
>
> In `memory.py`, `recall_context()` pulls matching post-mortems and past engineer feedback from our `incident-memory-v2` bank—which holds 50 structured post-mortems (`seed_incidents.py`).
>
> Immediately, the agent puts *'Increase database connection pool size'* into **Avoid**, and ranks **'Patch the unclosed DB session leak'** #1—showing the exact **Runbook**, **Past resolution time**, **high confidence**, and **worked / failed** counts computed in `agent.py`."

`[On Screen: Type a quick note on a fix, click "Fix worked" or "Fix failed", then click "Synthesize lessons (Hindsight Reflect)"]`

> "When an engineer resolves the outage and clicks **Fix worked** or **Fix failed**, `POST /feedback` calls Hindsight **`retain`** with service and fix tags, updating the outcome counter so future alerts rank proven fixes even higher.
>
> And clicking **Synthesize lessons** calls Hindsight **`reflect`** (`POST /reflect`) to summarize recurring root causes and anti-patterns across all past incidents."

`[On Screen: Click "Prometheus Webhook" button, then briefly show evaluate.py / results.json in VS Code or terminal]`

> "In real production setups, engineers don't paste alerts manually—our `POST /webhook` endpoint in `main.py` ingests **Prometheus Alertmanager** and **PagerDuty** JSON payloads directly.
>
> We also benchmarked 10 unseen alerts phrased differently from the seed data in `evaluate.py` (`results.json`): Rank-1 accuracy jumped from **10% without memory** to **90% with Hindsight memory**."

---

## 4. Wrap Up & Key Takeaway (2:30 – 3:00)
`[On Screen: Show the top status pills or README.md]`

> "The biggest surprise building this was how dangerous pure semantic similarity can be in DevOps—two incidents can look identical in logs (`checkout-api` vs `orders-service`) while having opposite fixes. Separating *similar* from *worked vs failed* using Hindsight memory is what makes the agent actually trustworthy at 3 AM.
>
> Check out the full code on GitHub—the link is in the description. Thanks for watching!"
