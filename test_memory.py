from memory import store_incident, recall_similar

store_incident(
    "Incident: Checkout API returned 500 errors. Root cause: database "
    "connection pool exhausted after a traffic spike. Fix: increased pool "
    "size from 20 to 50 and restarted the service. Resolved in 25 minutes."
)

print(recall_similar("payments are failing with 500 errors"))