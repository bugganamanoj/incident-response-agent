import sys
from memory import recall_similar

query = " ".join(sys.argv[1:]) or "database errors after deploy"
result = recall_similar(query)
for r in result.results:
    print("-", r.text)