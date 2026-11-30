"""Show that every model saw the same reports. Run in the demo container, which has what suites.py needs.

    python /data/evals/code/fingerprint_reports.py

Generates the reports twice, says whether the bytes match, and prints a hash of the reports and the answers.
"""

import hashlib
import json
import sys

sys.path.insert(0, "/data/evals/code")
import suites

a, b = suites.make_reports(), suites.make_reports()
print("same bytes twice:", all(x["data"] == y["data"] and x["expected"] == y["expected"] for x, y in zip(a, b, strict=True)))
print("reports:", len(a), "values:", sum(len(x["expected"]) for x in a))
print("sha256 of all report bytes:", hashlib.sha256(b"".join(x["data"] for x in a)).hexdigest()[:16])
print("sha256 of answers:", hashlib.sha256(json.dumps([x["expected"] for x in a], sort_keys=True, default=str).encode()).hexdigest()[:16])
