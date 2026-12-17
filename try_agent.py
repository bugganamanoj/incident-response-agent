import json
import sys
from agent import analyze_alert

alert = " ".join(sys.argv[1:]) or "Orders service 500 errors, DB connections maxed out"
print(json.dumps(analyze_alert(alert), indent=2))