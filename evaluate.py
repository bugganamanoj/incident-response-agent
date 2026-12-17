import json
import time
from datetime import datetime, timezone
from pathlib import Path

from agent import analyze_alert, analyze_alert_no_memory
from memory import close_client, store_feedback

RESULTS_PATH = Path(__file__).parent / "results.json"

# 10 test alerts with wording that differs from seed_incidents.py.
# Each entry has required_any: a list of keyword groups; the #1 ranked fix
# passes if at least one group's keywords all appear in ranked_fixes[0]["step"].
TEST_ALERTS = [
    {
        "id": "checkout-pool",
        "alert": "Customers failing at checkout with HTTP 502/503, app logs show DB connection acquisition timeout",
        "expected_fix": "Increase DB connection pool size to 50 and restart checkout-api",
        "match_groups": [["pool", "50"], ["pool", "increase"], ["pool", "size"]],
        "feedback_if_needed": {
            "worked": "Increase checkout-api DB connection pool size from 20 to 50 and restart",
            "failed": "Restart checkout-api pods without changing pool size",
            "notes": "Pool size 50 resolved acquisition timeouts immediately",
        },
    },
    {
        "id": "orders-bad-deploy",
        "alert": "Order placement hanging and timing out right after pushing a new build",
        "expected_fix": "Roll back orders-service to v2.13 and add the missing DB index",
        "match_groups": [["roll back"], ["rollback"], ["v2.13"], ["index"]],
        "feedback_if_needed": {
            "worked": "Roll back orders-service to v2.13 and add the missing index before redeploying",
            "failed": "Scale up orders-service replicas without rolling back",
            "notes": "Rollback cleared table locks immediately",
        },
    },
    {
        "id": "orders-conn-leak",
        "alert": "Orders backend dropping requests and saturating all Postgres connection slots",
        "expected_fix": "Patch the unclosed DB session leak and redeploy orders-service",
        "match_groups": [["leak"], ["patch"], ["close", "session"]],
        "feedback_if_needed": {
            "worked": "Patch the unclosed DB session leak in orders-service and redeploy",
            "failed": "Increase database connection pool size",
            "notes": "Increasing pool size failed; patching the session leak fixed it",
        },
    },
    {
        "id": "gateway-tls",
        "alert": "Edge proxy rejecting TLS connections, browsers showing expired security warning",
        "expected_fix": "Renew TLS certificate, reload web-gateway, and fix renewal cron permissions",
        "match_groups": [["renew", "cert"], ["certificate", "reload"], ["tls", "renew"]],
        "feedback_if_needed": {
            "worked": "Renew TLS certificate manually, reload web-gateway, and fix renewal cron permissions",
            "failed": "Restart web-gateway pods without renewing certificate",
            "notes": "Cert was expired; renewal + cron fix required",
        },
    },
    {
        "id": "log-disk-full",
        "alert": "Logging host filesystem almost full, alerts firing for /var/log",
        "expected_fix": "Delete logs older than 7 days, switch log level to INFO, enable daily rotation",
        "match_groups": [["rotation"], ["log level", "info"], ["delete", "log"]],
        "feedback_if_needed": {
            "worked": "Delete logs older than 7 days, switch log level to INFO, and enable daily rotation",
            "failed": "Expand disk volume without fixing debug logging",
            "notes": "Debug logging was filling disk",
        },
    },
    {
        "id": "rec-oom",
        "alert": "Recommendation workers keep crashing with exit code 137 as RAM grows",
        "expected_fix": "Roll back release and add a cache size limit",
        "match_groups": [["cache", "limit"], ["roll back"], ["rollback"]],
        "feedback_if_needed": {
            "worked": "Roll back the release and add a size limit to the in-process cache",
            "failed": "Restart pods or increase memory limit only",
            "notes": "Restarting only delayed OOMKilled by a few hours",
        },
    },
    {
        "id": "dns-overload",
        "alert": "Microservices intermittently failing to resolve internal service hostnames",
        "expected_fix": "Enable DNS caching in the client library and scale resolver to 3 replicas",
        "match_groups": [["dns", "cach"], ["resolver", "replica"], ["client", "cach"]],
        "feedback_if_needed": {
            "worked": "Add DNS caching in the client library and scale internal-dns resolver to 3 replicas",
            "failed": "Restart CoreDNS pods only",
            "notes": "Uncached per-request lookups overloaded the resolver",
        },
    },
    {
        "id": "payments-429",
        "alert": "Payment gateway throttling our requests with Too Many Requests errors",
        "expected_fix": "Enable exponential backoff with jitter and cap retries at 3",
        "match_groups": [["backoff"], ["jitter"], ["cap", "retr"]],
        "feedback_if_needed": {
            "worked": "Enable exponential backoff with jitter and cap retries at 3 in payments-api",
            "failed": "Increase request timeout to payment provider",
            "notes": "Instant retries caused a retry storm",
        },
    },
    {
        "id": "search-wildcard",
        "alert": "Product search taking over 5s per query and pinning cluster CPUs",
        "expected_fix": "Disable the feature flag and rate limit wildcard queries",
        "match_groups": [["feature flag"], ["wildcard"], ["rate limit"]],
        "feedback_if_needed": {
            "worked": "Disable the new feature flag and rate limit wildcard queries before re-enabling",
            "failed": "Add more CPU to search nodes without disabling wildcard queries",
            "notes": "Wildcard queries saturated the cluster",
        },
    },
    {
        "id": "checkout-analytics",
        "alert": "Checkout throwing 500s while primary Postgres CPU is pegged near 100%",
        "expected_fix": "Kill the analytics job, move it to the read replica, reschedule off-peak",
        "match_groups": [["analytics"], ["read replica"], ["replica"]],
        "feedback_if_needed": {
            "worked": "Kill the nightly analytics job, move it to the read replica, and reschedule off-peak",
            "failed": "Increase checkout-api connection pool size",
            "notes": "Analytics job on primary DB caused 98% CPU",
        },
    },
]


def top1_matches(briefing: dict, match_groups: list[list[str]]) -> tuple[bool, str]:
    fixes = briefing.get("ranked_fixes") or []
    if not fixes:
        return False, "(no fix returned)"
    top1 = (fixes[0].get("step") or "").strip()
    low = top1.lower()
    for group in match_groups:
        if all(kw.lower() in low for kw in group):
            return True, top1
    return False, top1


def run_condition(name: str, use_memory: bool) -> list[dict]:
    rows = []
    for item in TEST_ALERTS:
        if use_memory:
            briefing = analyze_alert(item["alert"])
        else:
            briefing = analyze_alert_no_memory(item["alert"])
        passed, top1 = top1_matches(briefing, item["match_groups"])
        rows.append({
            "id": item["id"],
            "alert": item["alert"],
            "expected": item["expected_fix"],
            "top1": top1,
            "pass": passed,
        })
        mark = "PASS" if passed else "FAIL"
        print(f"  [{name}] {item['id']:20s} -> {mark} | {top1[:70]}")
    return rows


def main():
    print("1/3 Running Condition A: Groq with NO memory...")
    no_mem = run_condition("no_memory", use_memory=False)

    print("\n2/3 Running Condition B: Agent with seeded memory...")
    seeded = run_condition("seeded_memory", use_memory=True)

    print("\nRecording engineer feedback for failed/missed cases...")
    recorded = 0
    for item, res in zip(TEST_ALERTS, seeded):
        fb = item["feedback_if_needed"]
        # Record feedback for failed cases plus key confusable cases so learning is tested
        if not res["pass"] or item["id"] == "orders-conn-leak":
            store_feedback(item["alert"], fb["worked"], worked=True, notes=fb["notes"])
            store_feedback(item["alert"], fb["failed"], worked=False, notes=fb["notes"])
            recorded += 1
    print(f"Stored worked/failed feedback pairs for {recorded} alerts. Waiting 40s for Hindsight indexing...")
    time.sleep(40)

    print("\n3/3 Running Condition C: Agent AFTER engineer feedback...")
    after_fb = run_condition("after_feedback", use_memory=True)

    total = len(TEST_ALERTS)
    a_hits = sum(r["pass"] for r in no_mem)
    b_hits = sum(r["pass"] for r in seeded)
    c_hits = sum(r["pass"] for r in after_fb)

    summary = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "total_alerts": total,
        "conditions": {
            "no_memory": {"rank_1_correct": a_hits, "accuracy_pct": round(100 * a_hits / total, 1)},
            "seeded_memory": {"rank_1_correct": b_hits, "accuracy_pct": round(100 * b_hits / total, 1)},
            "after_feedback": {"rank_1_correct": c_hits, "accuracy_pct": round(100 * c_hits / total, 1)},
        },
        "per_alert": [
            {
                "id": a["id"],
                "alert": a["alert"],
                "expected": a["expected"],
                "no_memory_top1": a["top1"],
                "no_memory_pass": a["pass"],
                "seeded_top1": b["top1"],
                "seeded_pass": b["pass"],
                "after_feedback_top1": c["top1"],
                "after_feedback_pass": c["pass"],
            }
            for a, b, c in zip(no_mem, seeded, after_fb)
        ],
    }

    RESULTS_PATH.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("\n=== EVALUATION SUMMARY (Rank-1 Correct Fix) ===")
    print(f"{'Condition':<25} {'Correct':<10} {'Accuracy':<10}")
    print("-" * 45)
    print(f"{'A: Groq (No Memory)':<25} {f'{a_hits}/{total}':<10} {summary['conditions']['no_memory']['accuracy_pct']}%")
    print(f"{'B: Seeded Memory':<25} {f'{b_hits}/{total}':<10} {summary['conditions']['seeded_memory']['accuracy_pct']}%")
    print(f"{'C: After Feedback':<25} {f'{c_hits}/{total}':<10} {summary['conditions']['after_feedback']['accuracy_pct']}%")
    print(f"\nSaved detailed results to {RESULTS_PATH}")
    close_client()


if __name__ == "__main__":
    main()
