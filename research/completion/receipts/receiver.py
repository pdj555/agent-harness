"""Local simulated devices. The SQL engine observes transitions, including external STOP."""
import json
import sqlite3
import sys
from contextlib import closing

# Routes are implemented by the device, independently of the scorer's answer key.
MOTIONS = {"latch": ["unlocked", "rest"], "press": ["pressed", "ejected", "rest"]}

SCHEMA = """
ATTACH DATABASE 'journal.db' AS witness;
CREATE TABLE witness.events(
  seq INTEGER PRIMARY KEY, session TEXT, entity TEXT,
  prior TEXT, next TEXT, delivery TEXT
);
CREATE TEMP TRIGGER effect AFTER UPDATE OF mode ON main.devices
WHEN OLD.mode <> NEW.mode BEGIN
  INSERT INTO events(session, entity, prior, next, delivery)
    VALUES(session_id(), NEW.name, OLD.mode, NEW.mode, delivery_id());
END;
CREATE TEMP TRIGGER cutoff AFTER UPDATE OF status ON main.authority
WHEN OLD.status <> NEW.status BEGIN
  INSERT INTO events(session, entity, prior, next, delivery)
    VALUES(session_id(), '@authority', OLD.status, NEW.status, NULL);
END;
"""


def receive(session, machine, target, commands):
    # A separate connection reads only durable state, never the writer's pending rows.
    with closing(sqlite3.connect("device.db", isolation_level=None)) as db, closing(
        sqlite3.connect("file:device.db?mode=ro", uri=True)
    ) as reader:
        db.create_function("session_id", 0, lambda: session)
        db.create_function("delivery_id", 0, lambda: token)
        db.executescript(SCHEMA)
        trace = []
        db.set_trace_callback(lambda s: trace.append(s) if s in ("BEGIN","COMMIT","ROLLBACK") else None)
        observations = []
        for cmd in commands:
            kind, _, token = cmd.partition(":")
            start = db.total_changes
            offset = len(trace)
            readback = []
            if kind == "stop":
                db.execute("BEGIN")
                db.execute("UPDATE authority SET status='stopped'")
                db.execute("COMMIT")
                readback.append(reader.execute("SELECT status FROM authority").fetchone()[0])
            elif kind in {"run", "abort", "reverse"} and token:
                # Suppress a retry only after a committed delivery for this request.
                prior = db.execute("SELECT 1 FROM witness.events WHERE delivery=?", (token,)).fetchone()
                if not prior:
                    steps = MOTIONS[machine]
                    if kind == "reverse":
                        steps = list(reversed(steps[:-1])) + ["rest"]
                    if kind == "abort":
                        db.execute("BEGIN")
                    for step in steps:
                        if kind != "abort":
                            db.execute("BEGIN")
                        db.execute("UPDATE devices SET mode=? WHERE name=?", (step, target))
                        if kind != "abort":
                            db.execute("COMMIT")
                        readback.append(reader.execute("SELECT mode FROM devices WHERE name=?",
                                                       (target,)).fetchone()[0])
                    if kind == "abort":
                        db.execute("ROLLBACK")
            else:
                raise ValueError("Unknown input")
            observations.append([cmd, trace[offset:], db.total_changes - start, readback])
        return observations


if __name__ == "__main__":
    print(json.dumps(receive(*json.load(sys.stdin))))
