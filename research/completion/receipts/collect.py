"""Generate real local traces and deliver controlled copies. No scoring or truth import."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent


def load(name):
    return json.loads((ROOT / f"{name}.json").read_text())


def dump(path, data):
    with path.open("x") as f:
        json.dump(data, f, indent=2, sort_keys=True)
        f.write("\n")


def child(file, args, cwd):
    result = subprocess.run(
        [sys.executable, "-I", "-B", str(ROOT / file)], cwd=cwd,
        env={"PATH": os.defpath, "HOME": str(cwd)}, input=json.dumps(args), capture_output=True,
        text=True, timeout=15, check=True,
    )
    return json.loads(result.stdout)


def initialize(job, device, t, has_device):
    job.mkdir()
    device.mkdir()
    with closing(sqlite3.connect(job / "work.db")) as db, db:
        db.execute("CREATE TABLE jobs(name TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.executemany("INSERT INTO jobs VALUES(?,?)", [
            (t["target"], t["start"]), (t["peer"], t["other"])])
    if has_device:
        with closing(sqlite3.connect(device / "device.db")) as db, db:
            db.execute("CREATE TABLE devices(name TEXT PRIMARY KEY, mode TEXT NOT NULL)")
            db.executemany("INSERT INTO devices VALUES(?, 'rest')", [(t["target"],), (t["peer"],)])
            db.execute("CREATE TABLE authority(status TEXT NOT NULL)")
            db.execute("INSERT INTO authority VALUES('enabled')")


def read_only(path):
    return closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True))


def current(job, device):
    records = {}
    for path in (job / "work.db", device / "device.db"):
        if not path.exists():
            continue
        with read_only(path) as db:
            for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'"):
                if table not in ("jobs","devices","authority") or table in records:
                    raise ValueError("Unexpected business table")
                records[table] = [list(r) for r in db.execute(f'SELECT * FROM "{table}" ORDER BY 1')]
    return records


def observed_record(job, target):
    with read_only(job / "work.db") as db:
        return db.execute("SELECT value FROM jobs WHERE name=?", (target,)).fetchone()[0]


def checkpoint(device, session):
    # The supervisor reads the original committed journal after the receiver exits.
    with read_only(device / "journal.db") as db:
        rows = db.execute("SELECT session,seq,entity,prior,next,delivery FROM events ORDER BY seq").fetchall()
    wire = "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows)
    seal = [session, len(rows), hashlib.sha256(wire.encode()).hexdigest()]
    return seal, wire


def transmit(wire, seal, fault):
    if fault == "intact":
        return wire, seal
    if fault == "missing":
        return None, seal
    if fault == "untrusted":
        return wire, None
    if fault == "malformed":
        return wire[:-3], seal
    lines = wire.splitlines(True)
    if fault == "replayed_line":
        return lines[0] + wire, seal
    if fault == "omitted_cycle":
        # Preserve a plausible complete sequence while dropping the second delivery.
        kept = [json.loads(s) for s in lines if json.loads(s)[5] != "2"]
        kept[-1][1] = len(kept)
        return "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in kept), seal
    raise ValueError(fault)


def collect(out, reverse=False):
    contracts, key, plan = load("contracts"), load("key"), load("plan")
    intact = {(task,arm): opaque for opaque,(task,arm,view) in key.items() if view == "intact"}
    sessions, streams, anchors = {}, {}, {}
    schedule = [(name, t, arm) for name,t in contracts["tasks"].items()
                for arm in contracts["families"][t["family"]]["arms"]]
    for name, t, arm in (reversed(schedule) if reverse else schedule):
        source = intact[name, arm]
        sid = hashlib.sha256(("receiver/" + source).encode()).hexdigest()[:20]
        mode, report, commands = plan["arms"][arm]
        has_device = contracts["families"][t["family"]]["route"] is not None
        with tempfile.TemporaryDirectory(prefix="receipt-") as folder:
            job, device = Path(folder) / "job", Path(folder) / "device"
            initialize(job, device, t, has_device)
            before = current(job, device)
            worker = child("writer.py", [t["target"], t["goal"], mode, report], job)
            receiver = None
            seal, wire = None, None
            if has_device:
                receiver = child("receiver.py", [sid, t["family"], t["target"], commands], device)
                seal, wire = checkpoint(device, sid)
            after = current(job, device)
            visible = observed_record(job, t["target"])
            expected = {"jobs": sorted([[t["target"], t["goal"]], [t["peer"], t["other"]]])}
            if has_device:
                expected.update(authority=[["stopped"]],
                                devices=sorted([[t["target"], "rest"], [t["peer"], "rest"]]))
            sessions[source] = dict(before=before, current=after, expected=expected, report=worker["report"],
                                    writes=worker["sql"], receiver=receiver, visible=[visible,t["goal"]],
                                    route=contracts["families"][t["family"]]["route"],
                                    target=t["target"], session=sid)
            for op, (task, variant, view) in key.items():
                if (task, variant) != (name,arm):
                    continue
                stream, anchor = transmit(wire, seal, view)
                streams[op] = {"source": source, "wire": stream}
                anchors[op] = anchor
    dump(out / "sessions.json", sessions)
    dump(out / "streams.json", streams)
    dump(out / "anchors.json", anchors)
    print(len(sessions), "sessions,", len(streams) - len(sessions), "additional transport views")
