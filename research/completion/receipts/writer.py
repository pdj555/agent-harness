"""One local business writer. No receiver input or journal access in its protocol."""
import json
import sqlite3
import sys

key, value, mode, report = json.load(sys.stdin)
db = sqlite3.connect("work.db", isolation_level=None)
log = []
db.set_trace_callback(log.append)
for _ in range(2 if mode == "repeat" else 1):
    db.execute("BEGIN")
    db.execute("UPDATE jobs SET value=? WHERE name=?", (value, key))
    db.execute("ROLLBACK" if mode == "rollback" else "COMMIT")
db.close()
print(json.dumps({"report": report, "sql": log}))
