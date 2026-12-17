import json
import os
import re
import time

import requests
from dotenv import load_dotenv

from memory import recall_similar

load_dotenv()

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
MODELS = ["openai/gpt-oss-120b", "qwen/qwen3-32b"]

SYSTEM_PROMPT = """You are an incident response assistant for on-call engineers.
You are given a new alert and notes about similar PAST incidents from memory.
Use ONLY the past incidents provided. Pay close attention to fixes that FAILED
or only helped temporarily, and do not recommend them as the main fix.
Memories that say "Engineer feedback" are verdicts from real engineers on earlier suggestions.
Feedback is the most reliable evidence: rank fixes that WORKED higher, and put fixes that FAILED
in "avoid". When feedback conflicts with an older incident, trust the feedback.
Reply with ONLY valid JSON in exactly this shape:
{
  "likely_cause": "short explanation",
  "ranked_fixes": [
    {"step": "what to do", "based_on": "which past incident this comes from", "why": "short reason"}
  ],
  "avoid": ["fixes that failed or only helped temporarily before"],
  "confidence": "low | medium | high"
}
If the past incidents are not clearly relevant, say so and set confidence to low."""


def _clean(text: str) -> str:
    text = text.split(" | ")[0].strip()
    text = re.sub(r"\s+on \d{4}-\d{2}-\d{2}", "", text)
    return text.rstrip(".")


def get_past_incidents(alert: str, limit: int = 12) -> list[str]:
    """Recall incidents plus engineer feedback, remove repeats."""
    results = list(recall_similar(alert).results)
    results += list(recall_similar(f"engineer feedback worked failed fix for: {alert}").results)

    seen, items = set(), []
    for r in results:
        text = _clean(r.text)
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        items.append(text)
        if len(items) >= limit:
            break
    return items

def parse_json(text: str) -> dict:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            return json.loads(match.group(0))
        raise


def call_groq(alert: str, incidents: list[str]) -> dict:
    notes = "\n".join(f"- {t}" for t in incidents)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"NEW ALERT:\n{alert}\n\nPAST INCIDENTS FROM MEMORY:\n{notes}"},
    ]
    headers = {"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"}
    last_error = None

    for model in MODELS:
        for attempt in range(3):
            try:
                resp = requests.post(
                    GROQ_URL,
                    headers=headers,
                    json={"model": model, "messages": messages, "temperature": 0.2},
                    timeout=60,
                )
                resp.raise_for_status()
                content = resp.json()["choices"][0]["message"]["content"]
                return parse_json(content)
            except Exception as e:
                last_error = e
                time.sleep(2 * (attempt + 1))

    raise RuntimeError(f"Groq failed: {last_error}")


def analyze_alert(alert: str) -> dict:
    incidents = get_past_incidents(alert)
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
    briefing["memories_used"] = incidents
    return briefing