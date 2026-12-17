from seed_incidents import INCIDENTS, incident_to_text
from memory import store_incident

for i in INCIDENTS:
    store_incident(incident_to_text(i))
    print("Stored:", i["service"], "-", i["alert"])

print("Done.")