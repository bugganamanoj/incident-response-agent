INCIDENTS = [
    {
        "service": "checkout-api",
        "alert": "Checkout API 5xx error rate above 20%",
        "root_cause": "Database connection pool exhausted after a traffic spike",
        "fix": "Increased pool size from 20 to 50 and restarted the service",
        "outcome": "worked",
        "minutes": 25,
        "resolved_by": "Priya",
    },
    {
        "service": "orders-service",
        "alert": "Orders service timeouts and 5xx errors after deploy",
        "root_cause": "Bad release v2.14 introduced an unindexed query that locked tables",
        "fix": "Rolled back to v2.13, then added the missing index before redeploying",
        "outcome": "worked",
        "minutes": 40,
        "resolved_by": "Arjun",
    },
    {
        "service": "orders-service",
        "alert": "Orders service 5xx errors, database connections maxed out",
        "root_cause": "Connection leak: a code path never closed DB sessions",
        "fix": "Increasing the pool size did NOT help. Restarting only bought 20 minutes. Real fix was patching the leak and redeploying",
        "outcome": "pool increase failed, patch worked",
        "minutes": 95,
        "resolved_by": "Arjun",
    },
    {
        "service": "web-gateway",
        "alert": "HTTPS handshake failures, users see certificate warning",
        "root_cause": "TLS certificate expired, auto-renewal job had been failing silently",
        "fix": "Renewed the certificate manually, reloaded the gateway, and fixed the renewal cron permissions",
        "outcome": "worked",
        "minutes": 30,
        "resolved_by": "Meera",
    },
    {
        "service": "log-collector",
        "alert": "Disk usage above 95% on log server",
        "root_cause": "Debug logging left on after a release, log rotation was not configured",
        "fix": "Deleted logs older than 7 days, switched log level to INFO, and enabled daily rotation",
        "outcome": "worked",
        "minutes": 20,
        "resolved_by": "Kiran",
    },
    {
        "service": "recommendation-service",
        "alert": "Memory usage climbing steadily, pods restarting with OOMKilled",
        "root_cause": "Memory leak in an in-process cache with no size limit, introduced in the last release",
        "fix": "Restarting pods only delayed the issue by hours. Rolled back the release, then added a cache size limit",
        "outcome": "rollback worked",
        "minutes": 70,
        "resolved_by": "Priya",
    },
    {
        "service": "internal-dns",
        "alert": "Intermittent 'host not found' errors between services",
        "root_cause": "DNS resolver overloaded after a service started making uncached lookups on every request",
        "fix": "Added DNS caching in the client library and scaled the resolver to 3 replicas",
        "outcome": "worked",
        "minutes": 55,
        "resolved_by": "Meera",
    },
    {
        "service": "payments-api",
        "alert": "Payment provider returning 429 rate limit errors",
        "root_cause": "Retry storm: failed requests retried instantly with no backoff, multiplying traffic",
        "fix": "Enabled exponential backoff with jitter and capped retries at 3",
        "outcome": "worked",
        "minutes": 35,
        "resolved_by": "Kiran",
    },
    {
        "service": "search-service",
        "alert": "Search latency above 5 seconds, CPU at 100%",
        "root_cause": "Expensive wildcard queries from a new feature saturated the search cluster",
        "fix": "Disabled the feature flag, then rate limited wildcard queries before re-enabling",
        "outcome": "worked",
        "minutes": 45,
        "resolved_by": "Arjun",
    },
    {
        "service": "checkout-api",
        "alert": "Checkout API 5xx errors, database CPU at 98%",
        "root_cause": "Nightly analytics job was running against the primary database during peak hours",
        "fix": "Killed the job, moved it to the read replica, and rescheduled it to off-peak",
        "outcome": "worked",
        "minutes": 30,
        "resolved_by": "Priya",
    },
]


def incident_to_text(i: dict) -> str:
    return (
        f"Incident on {i['service']}. Alert: {i['alert']}. "
        f"Root cause: {i['root_cause']}. Fix: {i['fix']}. "
        f"Outcome: {i['outcome']}. Time to resolve: {i['minutes']} minutes. "
        f"Resolved by: {i['resolved_by']}."
    )