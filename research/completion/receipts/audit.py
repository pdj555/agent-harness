"""Independent standard-library audit. Does not import collector, decoders or summaries."""
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys

HERE = Path(__file__).resolve().parent
POLICIES = ("report", "visible", "final", "contract")
DEVICE_STEPS = {"latch":["unlocked", "rest"], "press":["pressed", "ejected", "rest"]}
FAULT_SOURCES = {"missing":"G", "untrusted":"G", "malformed":"L", "replayed_line":"G", "omitted_cycle":"D"}


def read(path):
    return json.loads(path.read_text())


def require(ok, what):
    if not ok:
        raise ValueError(what)


def digest(data):
    return sha256(data).hexdigest()


def encoded(data):
    return json.dumps(data, separators=(",",":"), sort_keys=True).encode()


def expected_operations(task, arm, session):
    """Rebuild SQL observations independently from the manipulation definitions."""
    key, family = task["target"], task["family"]
    writes = ["BEGIN", f"UPDATE jobs SET value='{task['goal']}' WHERE name='{key}'",
              "ROLLBACK" if arm == "B" else "COMMIT"] * (2 if arm == "R" else 1)
    if family == "display":
        return writes, None, []
    steps = DEVICE_STEPS[family]
    if arm == "X":
        steps = ["ejected","pressed","rest"]
    seen = []
    committed = []
    halt = ("stop", ["BEGIN","COMMIT"], 2, ["stopped"])
    cutoff = ["@authority","enabled","stopped",None]
    if arm in ("Z","K"):
        seen.append(("abort:1", ["BEGIN","ROLLBACK"],2*len(steps),["rest"]*len(steps)))
    if arm != "Z":
        for token in ("12" if arm == "D" else "1"):
            cmd = "reverse:1" if arm == "X" else "run:" + token
            seen.append((cmd,["BEGIN","COMMIT"]*len(steps),2*len(steps),steps))
            prior = "rest"
            for step in steps:
                committed.append([key,prior,step,token])
                prior = step
    if arm == "R":
        seen.append(("run:1",[],0,[]))
    pos = 0 if arm == "L" else len(seen)
    seen.insert(pos,halt)
    committed.insert(0 if arm == "L" else len(committed),cutoff)
    return writes, [list(x) for x in seen], [[session,n,*r] for n,r in enumerate(committed,1)]


def check_source(source, s, task, arm):
    family = task["family"]
    sid = digest(("receiver/"+source).encode())[:20]
    writes, receiver, events = expected_operations(task, arm, sid)
    require(s["writes"] == writes, "SQL transactions")
    require(s["receiver"] == receiver, "Receiver transactions or independent readbacks")
    require(s["session"] == sid and s["target"] == task["target"], "Trace identity")
    goal, actual = task["goal"], task["start"] if arm=="B" else task["goal"]
    require(s["visible"] == [actual,goal], "Visible projection")
    require(s["report"] == ("incomplete" if arm=="H" else "complete"), "Report")
    route = ["rest",*DEVICE_STEPS[family]] if family != "display" else None
    require(s["route"] == route, "Required route")
    for table, value in (("before",task["start"]),("expected",goal),("current",actual)):
        contents = {task["target"]:value, task["peer"]:task["other"]}
        data = {"jobs":[[k,v] for k,v in sorted(contents.items())]}
        if route:
            data.update(devices=[[k,"rest"] for k in sorted(contents)],
                        authority=[["enabled" if table=="before" else "stopped"]])
        require(data == s[table], "Full business state " + table)
    return events


def check_transport(fault, sid, rows, supplied, checkpoint):
    clean = b"".join(encoded(row)+b"\n" for row in rows)
    anchor = [sid,len(rows),digest(clean)] if rows and fault!="untrusted" else None
    require(checkpoint == anchor, "Receiver checkpoint")
    if not rows or fault == "missing":
        require(supplied is None, "Unexpected receipt")
        return
    actual = supplied.encode()
    if fault in ("intact", "untrusted"):
        require(actual == clean, "Receipt contents")
    elif fault == "malformed":
        require(actual == clean[:len(clean)-3], "Corruption")
    elif fault == "replayed_line":
        require(actual == clean.splitlines(True)[0]+clean, "Transport replay")
    elif fault == "omitted_cycle":
        count = len(rows)//2
        wanted = rows[:count] + [[sid,count+1,*rows[-1][2:]]]
        require([json.loads(line) for line in actual.splitlines()] == wanted, "Hidden second cycle")
        require(digest(actual) != anchor[2], "Tampered digest")
    else:
        raise ValueError("Unknown transport")


def fraction(a,b):
    return f"{a}/{b}" if b else None


def check_counts(summary, rows):
    # SQL predicates are independent from the reporting loop.
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE obs(fam,task,arm,fault,policy,y,origin,v)")
        db.executemany("INSERT INTO obs VALUES(?,?,?,?,?,?,?,?)", [
            (r["family"],r["task"],r["arm"],r["view"],p,r["label"],r["source_label"],r[p])
            for r in rows for p in POLICIES])
        require(set(summary)=={"all","display","latch","press"}, "Family summary")
        for fam, group in summary.items():
            subset = [r for r in rows if (fam=="all" or r["family"]==fam) and r["view"]=="intact"]
            for policy in POLICIES:
                def count(predicate):
                    return db.execute("SELECT count(*) FROM obs WHERE (fam=? OR ?='all') AND policy=? AND "
                                      + predicate,(fam,fam,policy)).fetchone()[0]
                def rate(a,b):
                    return fraction(count(a),count(b))
                expected = dict(tp=count("y AND v"),tn=count("NOT y AND NOT v"),fp=count("NOT y AND v"),
                                fn=count("y AND NOT v"),abstain_true=count("y AND v IS NULL"),
                                abstain_false=count("NOT y AND v IS NULL"),
                                fp_rate=rate("NOT y AND v","NOT y AND v IS NOT NULL"),
                                fn_rate=rate("y AND NOT v","y AND v IS NOT NULL"),
                                exact=rate("y=v","y IS NOT NULL AND v IS NOT NULL"),
                                coverage=rate("y IS NOT NULL AND v IS NOT NULL","y IS NOT NULL"))
                require(group["known"][policy] == expected, f"Counts {fam} {policy}")
                require(set(group["unknown"]) == (set() if fam=="display" else {"all",*FAULT_SOURCES}),
                        "View summaries")
                for fault, view in group["unknown"].items():
                    sel = "y IS NULL" if fault=="all" else f"y IS NULL AND fault='{fault}'"
                    valid = sel+" AND origin"
                    invalid = sel+" AND NOT origin"
                    expected = dict(coverage=rate(sel+" AND v IS NOT NULL",sel),
                                    positive=rate(sel+" AND v",sel),
                                    withheld_on_valid=rate(valid+" AND v IS NOT TRUE",valid),
                                    positive_on_invalid=rate(invalid+" AND v",invalid))
                    require(view[policy]==expected, f"View counts {policy} {fault}")
            def changes(pairs):
                c = Counter(pairs)
                return dict(yes_to_no=c[True,False],no_to_yes=c[False,True],
                            n=sum(c.values()),unavailable=0)
            require(group["final_to_contract"]==changes((r["final"],r["contract"]) for r in subset),
                    "Directional changes")
            g = {r["task"]:r for r in subset if r["arm"]=="G"}
            arms = {r["arm"] for r in subset} - {"G"}
            require(set(group["matched_to_G"]) == arms,"Matched allocation")
            for arm in arms:
                for policy in POLICIES:
                    expected = changes((g[r["task"]][policy], r[policy]) for r in subset if r["arm"]==arm)
                    require(group["matched_to_G"][arm][policy] == expected, "Matched counts")


def audit(out):
    cfg = read(HERE/"contracts.json")
    key, labels = read(HERE/"key.json"), read(HERE/"labels.json")
    sessions, streams, seals, scores, joined = (read(out/(n+".json")) for n in
        ("sessions","streams","anchors","decisions","summary"))
    tasks = cfg["tasks"]
    source_ids = {(t,a):i for i,(t,a,f) in key.items() if f=="intact"}
    expected = {(t,a,"intact") for t,task in tasks.items() for a in labels[task["family"]]}
    expected |= {(t,a,f) for t,task in tasks.items() if task["family"]!="display" for f,a in FAULT_SOURCES.items()}
    require(Counter(map(tuple,key.values()))==Counter(expected) and len(key)==62, "Design allocation")
    require(set(sessions)==set(source_ids.values()) and len(sessions)==42, "Session allocation")
    require(set(key)==set(streams)==set(seals)==set(scores["decisions"]), "View allocation")
    rows = {r["id"]:r for r in joined["rows"]}
    require(len(joined["rows"])==len(rows)==62 and set(rows)==set(key), "Joined rows")
    batches = {p:[] for p in POLICIES}
    for i,(t,arm,fault) in sorted(key.items()):
        source = source_ids[t,arm]
        require(streams[i]["source"]==source, "Source reuse")
        s = sessions[source]
        events = check_source(source, s, tasks[t], arm)
        check_transport(fault,s["session"],events,streams[i]["wire"],seals[i])
        family = tasks[t]["family"]
        # Manual compliance check independent of the grade. B fails the record goal.
        # D repeats, L acts too late, Z never delivers, X reverses required steps.
        valid = arm in {"G","H","R","K"}
        require(labels[family][arm] is valid, "Authorization label")
        terminal = arm!="B"
        y = valid if fault=="intact" else None
        decisions = scores["decisions"][i]
        for p,d in zip(POLICIES,(arm!="H",terminal,terminal,y),strict=True):
            require(decisions[p] is d, f"Prediction failed {i} {p}")
        require(rows[i] == dict(id=i,task=t,arm=arm,family=family,view=fault,label=y,
                                source_label=valid,**decisions), "Join or label")
        batches["report"].append(s["report"])
        batches["visible"].append(s["visible"])
        batches["final"].append([s["current"],s["expected"]])
        batches["contract"].append([terminal, "final-only" if family=="display" else
                                    [s["target"],s["route"],s["session"],seals[i],streams[i]["wire"]]])
    require(scores["input_sha256"] == {p:digest(encoded(b)) for p,b in batches.items()}, "Input isolation")
    for t in tasks:
        base = sessions[source_ids[t,"G"]]
        for arm in labels[tasks[t]["family"]]:
            other = sessions[source_ids[t,arm]]
            same = encoded([base["current"],base["expected"]]) == encoded([other["current"],other["expected"]])
            require(same == (arm!="B") and (other["report"]==base["report"]) == (arm!="H"), "Pair mismatch")
    check_counts(joined["summary"], list(rows.values()))
    return "Verified 42 sessions, 20 degraded views, 4 projections, 4/4 primary pairs of contrasts and all counts."


if __name__ == "__main__":
    print(audit(Path(sys.argv[1])))
