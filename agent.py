import json
import os
import re
import time

import requests
from dotenv import load_dotenv

from memory import recall_context

load_dotenv()

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
MODELS = ["qwen/qwen3.8-27b", "openai/gpt-oss-20b", "openai/gpt-oss-120b"]
GROQ_TIMEOUT = 30
_GROQ_SESSION = requests.Session()

SYSTEM_PROMPT = """You are a senior SRE incident response assistant for on-call engineers.
You are given a new production alert and similar PAST incidents/feedback recalled from Hindsight memory.

Rules:
1. First check the PAST INCIDENTS FROM MEMORY:
   - If relevant past incidents exist, ground your diagnosis in them and cite their IDs/services (e.g. "INC-102 on orders-service").
   - Memories that say "Engineer feedback" are real verdicts from engineers. Rank fixes that WORKED higher, and put fixes that FAILED in "avoid". Feedback outranks older incidents.
   - Pay close attention to fixes that FAILED or only helped temporarily, and warn against them in "avoid".
2. If the past incidents are NOT a direct match for the alert (a novel incident):
   - Do NOT return empty fixes or say "insufficient data".
   - Use your own senior SRE knowledge to give the exact most likely technical root cause and 3 to 5 concrete, actionable remediation/diagnostic steps.
   - Set "based_on" to "AI SRE reasoning (no exact past incident match)" and set confidence to "medium" (or "low" if ambiguous).
3. If the input is NOT a production/infrastructure alert (e.g. a personal hardware issue like "my computer died", a greeting, or off-topic):
   - Ignore unrelated past incidents in memory; do NOT force-fit a production post-mortem.
   - Set "confidence" to "low", explain clearly in "likely_cause" that this appears to be a local/non-production issue (and ask for the service name/error if they meant a server/VM crash), and provide 2–3 practical troubleshooting steps with "based_on": "General triage (non-production query)" and "past_mttr": "N/A".
4. Always provide an exact, specific technical reason in "likely_cause" and 3 to 5 concrete steps in "ranked_fixes" (or 2–3 for non-production queries).
5. For each fix, include "runbook" (the relevant runbook/playbook name, e.g. "DB Connection Pool Runbook" or "Session Leak Hotfix Playbook") and "past_mttr" (how fast it resolved similar incidents before, e.g. "~25 min from INC-101", or "N/A" if unseen).
6. You only SUGGEST steps; you never execute commands automatically.

Reply with ONLY valid JSON in exactly this shape:
{
  "likely_cause": "exact technical explanation of what is happening and why",
  "ranked_fixes": [
    {"step": "concrete actionable step", "runbook": "runbook or playbook name", "past_mttr": "~25 min", "based_on": "INC-xxx / Engineer feedback / AI SRE reasoning", "why": "exact technical reason why this fixes or isolates the issue"}
  ],
  "avoid": ["fixes that failed or only helped temporarily before"],
  "confidence": "low | medium | high"
}"""

STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "into", "then",
    "only", "not", "did", "was", "were", "are", "all", "new", "fix", "size",
}


def _clean(text: str) -> str:
    text = text.split(" | ")[0].strip()
    text = re.sub(r"\s+on \d{4}-\d{2}-\d{2}", "", text)
    return text.rstrip(".")


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return {w for w in words if len(w) > 2 and w not in STOPWORDS}


def _parse_feedback_record(r) -> dict | None:
    """Extract structured fix/verdict info from a recalled Hindsight memory."""
    text = _clean(getattr(r, "text", "") or "")
    meta = getattr(r, "metadata", None) or {}
    tags = getattr(r, "tags", None) or []

    if meta.get("type") == "feedback" or "type:feedback" in tags or "engineer feedback" in text.lower():
        fix_text = meta.get("fix", "")
        worked = None
        if "worked" in meta:
            worked = meta["worked"] == "true"
        elif "verdict:worked" in tags or " WORKED" in text:
            worked = True
        elif "verdict:failed" in tags or " FAILED" in text:
            worked = False

        if not fix_text:
            m = re.search(r"suggested fix '([^']+)'\s+(WORKED|FAILED)", text, re.IGNORECASE)
            if m:
                fix_text = m.group(1)
                worked = m.group(2).upper() == "WORKED"

        if worked is not None and fix_text:
            return {"fix": fix_text, "worked": worked, "memory": text}
    return None


def get_past_incidents(alert: str, limit: int = 12) -> tuple[list[str], list[dict]]:
    """Recall incidents plus engineer feedback, deduplicate, and extract feedback outcomes."""
    results = recall_context(alert)

    seen, items, feedback_records = set(), [], []
    for r in results:
        text = _clean(getattr(r, "text", "") or "")
        if not text:
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        items.append(text)
        fb = _parse_feedback_record(r)
        if fb:
            feedback_records.append(fb)
        if len(items) >= limit:
            break
    return items, feedback_records


def parse_json(text: str) -> dict:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            return json.loads(match.group(0))
        raise


NO_MEMORY_SYSTEM_PROMPT = """You are an on-call incident response assistant.
Given a new production alert, provide your best likely cause and ranked remediation steps.
You only SUGGEST investigation/remediation steps; you never execute anything.
Reply with ONLY valid JSON in exactly this shape:
{
  "likely_cause": "short explanation",
  "ranked_fixes": [
    {"step": "what to do", "based_on": "general engineering knowledge", "why": "short reason"}
  ],
  "avoid": [],
  "confidence": "low | medium | high"
}"""


def call_groq(alert: str, incidents: list[str], system_prompt: str = SYSTEM_PROMPT) -> dict:
    if incidents:
        user_content = f"NEW ALERT:\n{alert}\n\nPAST INCIDENTS FROM MEMORY:\n" + "\n".join(f"- {t}" for t in incidents)
    else:
        user_content = f"NEW ALERT:\n{alert}"
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_content},
    ]
    headers = {"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"}
    last_error = None

    for model in MODELS:
        for attempt in range(3):
            try:
                resp = _GROQ_SESSION.post(
                    GROQ_URL,
                    headers=headers,
                    json={"model": model, "messages": messages, "temperature": 0.2},
                    timeout=GROQ_TIMEOUT,
                )
                resp.raise_for_status()
                content = resp.json()["choices"][0]["message"]["content"]
                parsed = parse_json(content)
                parsed.setdefault("ranked_fixes", [])
                parsed.setdefault("avoid", [])
                parsed.setdefault("confidence", "low")
                parsed.setdefault("likely_cause", "")
                return parsed
            except requests.HTTPError as e:
                last_error = e
                code = e.response.status_code if e.response is not None else 0
                if code in (400, 401, 403, 404):
                    break  # Non-transient client/model error: immediately try next model
                if code == 429 and e.response is not None and "per day" in e.response.text.lower():
                    break  # Daily RPD exhausted: immediately fall back to next model
                time.sleep(attempt + 1)
            except Exception as e:
                last_error = e
                time.sleep(attempt + 1)

    raise RuntimeError(f"Groq failed after retries and fallback: {last_error}")


def _score_and_rank_fixes(fixes: list[dict], feedback_records: list[dict]) -> tuple[list[dict], str]:
    """Compute worked/failed counts from Hindsight feedback and re-rank fixes visibly."""
    enriched = []
    citing_notes = []

    for idx, raw_fix in enumerate(fixes):
        if isinstance(raw_fix, str):
            fix = {
                "step": raw_fix.strip(),
                "runbook": "General SRE Playbook",
                "past_mttr": "N/A",
                "based_on": "Groq LLM",
                "why": "",
            }
        elif isinstance(raw_fix, dict):
            fix = raw_fix
        else:
            continue
        step = str(fix.get("step") or "").strip()
        if not step:
            continue
        step_toks = _tokens(step)
        worked_count = 0
        failed_count = 0
        matched_memories = []

        for fb in feedback_records:
            fb_toks = _tokens(fb["fix"])
            if not step_toks or not fb_toks:
                continue
            overlap = len(step_toks & fb_toks) / max(1, min(len(step_toks), len(fb_toks)))
            if overlap >= 0.4 or fb["fix"].lower() in step.lower() or step.lower() in fb["fix"].lower():
                if fb["worked"]:
                    worked_count += 1
                else:
                    failed_count += 1
                matched_memories.append(fb["memory"])

        # Combine outcome history with original recall/LLM rank
        outcome_score = (worked_count * 2) - (failed_count * 3)
        base_relevance = len(fixes) - idx
        combined_score = outcome_score * 10 + base_relevance

        if matched_memories:
            reason = (
                f"Outcome history: worked {worked_count}x, failed {failed_count}x "
                f"(cited: {matched_memories[0][:110]}...)"
            )
            citing_notes.append(f"'{step[:50]}' ({worked_count} worked, {failed_count} failed)")
        else:
            reason = "Ranked by Hindsight recall relevance (no prior engineer feedback on this step yet)"

        item = dict(fix)
        item["worked_count"] = worked_count
        item["failed_count"] = failed_count
        item["ranking_reason"] = reason
        item["_score"] = combined_score
        enriched.append(item)

    enriched.sort(key=lambda x: x["_score"], reverse=True)
    for item in enriched:
        item.pop("_score", None)

    if citing_notes:
        why_ranking = "Adjusted by engineer feedback memories: " + "; ".join(citing_notes)
    else:
        why_ranking = "Ordered by Hindsight semantic recall relevance (no direct fix feedback recorded yet)."

    return enriched, why_ranking


def analyze_alert_no_memory(alert: str) -> dict:
    """Baseline LLM response without Hindsight memory (for before/after comparison)."""
    try:
        briefing = call_groq(alert, [], system_prompt=NO_MEMORY_SYSTEM_PROMPT)
    except Exception as e:
        briefing = {
            "likely_cause": "AI briefing unavailable",
            "ranked_fixes": [],
            "avoid": [],
            "confidence": "low",
            "error": str(e),
        }
    briefing["memories_used"] = []
    briefing["why_ranking"] = "No memory used (baseline LLM only)."
    briefing["suggestion_only"] = True
    return briefing


def analyze_alert(alert: str) -> dict:
    incidents, feedback_records = get_past_incidents(alert)
    try:
        briefing = call_groq(alert, incidents)
    except Exception as e:
        briefing = {
            "likely_cause": "AI briefing unavailable, showing raw memories only",
            "ranked_fixes": [],
            "avoid": [],
            "confidence": "low",
            "error": str(e),
        }

    ranked, why_ranking = _score_and_rank_fixes(briefing.get("ranked_fixes") or [], feedback_records)
    briefing["ranked_fixes"] = ranked
    briefing["why_ranking"] = why_ranking
    briefing["memories_used"] = incidents
    briefing["suggestion_only"] = True
    return briefing
