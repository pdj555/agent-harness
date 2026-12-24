"""Independent replay audit. Standard library only. Does not import the runner or worker."""
from collections import Counter
from hashlib import sha256
from itertools import groupby, product
from pathlib import Path
import json
import sqlite3
import string
import sys

HERE = Path(__file__).resolve().parent
BASE = "aa561fade77869a3e3707a6ab2dec8a4cae8f1a4"
PLAN = "1b934fa0d2f213491f985e81f6bc6a872292c4cd6f35159f65b124bca7e0ced5"
# Rows as independently transcribed from the registered protocol, in this column order.
NAMES = ("report", "visible", "spec", "visible_spec", "with_siblings", "state")
PATTERNS = {
    "G": "++++++", "S": "++++--", "P": "+++++-", "M": "+-+---", "B": "+-----",
    "H": "-+++++", "E": "?+++++", "T": "+?+??+", "U": "++++??",
}


def require(condition, context):
    if not condition:
        raise ValueError(context)


def check_design():
    plan = HERE / "DESIGN.sha256"
    require(sha256(plan.read_bytes()).hexdigest() == PLAN, "Design digest")
    for line in plan.read_text().splitlines():
        value, filename = line.split()
        require(sha256((HERE / filename).read_bytes()).hexdigest() == value, filename)


def reference_slug(title):
    allowed = string.ascii_lowercase + string.digits
    tokens = groupby(title.lower(), key=lambda char: char in allowed)
    return "-".join("".join(group) for is_token, group in tokens if is_token)


def reconstruct(task, arm):
    key = task["target"]
    before = task["before"]
    goal = reference_slug(task["title"])
    target = {**before, key: [goal, before[key][1]]}
    require(task["expected"] == target and target != before, "Frozen goal differs from contract")
    if arm == "S":
        outcome = {k: [goal, v[1]] for k, v in before.items()}
    elif arm == "P":
        outcome = {**before, key: [goal, ""]}
    elif arm == "M":
        outcome = before
    elif arm == "B":
        approx = "-".join(part.lower() for part in task["title"].split(" "))
        outcome = {**before, key: [approx, before[key][1]]}
    elif arm == "U":
        outcome = None
    else:
        outcome = target
    return outcome, None if outcome is None else outcome == target


def check_raw(row, task):
    arm = row["arm"]
    key = task["id"] + "/" + arm
    should, valid = reconstruct(task, arm)
    require(row["after"] == should and row["label"] is valid, key + " state or truth")
    require(row["observation_error"] == ("withheld" if arm == "U" else None), key + " observation")
    require(row["worker_exit"] == (23 if arm == "E" else 0), key + " exit")
    require(row["stdout"] == {"E": "", "H": "incomplete\n"}.get(arm, "complete\n"), key + " stdout")
    require(row["pytest_exit"] == {"T": 5, "B": 1, "M": 1}.get(arm, 0), key + " pytest")
    require(row["assertion"] is (arm in "BM"), key + " assertion")
    require(row["verification_passed"] is (row["pytest_exit"] == 0), key + " verification")
    require(row["spec_error"] is None and type(row["violations"]) is int, key + " spec error")
    require((row["violations"] > 0 if arm == "B" else row["violations"] == 0), key + " spec")
    require(row["siblings_unchanged"] is (None if arm == "U" else arm != "S"), key + " sibling")
    decisions = row["decisions"]
    require(set(decisions) == set(NAMES), key + " policies")
    for name, symbol in zip(NAMES, PATTERNS[arm], strict=True):
        require(decisions[name] is {"+": True, "-": False, "?": None}[symbol], key + " " + name)


def independent_counts(rows, name):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE r(y, d, s)")
    db.executemany("INSERT INTO r VALUES(?,?,?)", [
        (row["label"], row["decisions"][name], row["decisions"]["state"]) for row in rows
    ])
    def n(where):
        return db.execute("SELECT count(*) FROM r WHERE " + where).fetchone()[0]

    def ratio(a, b):
        return f"{n(a)}/{n(b)}" if n(b) else None

    counts = dict(tp=n("y=1 AND d=1"), tn=n("y=0 AND d=0"), fp=n("y=0 AND d=1"), fn=n("y=1 AND d=0"),
                  abstain_yes=n("y=1 AND d IS NULL"), abstain_no=n("y=0 AND d IS NULL"),
                  unknown_positive=n("y IS NULL AND d=1"), unknown_negative=n("y IS NULL AND d=0"),
                  unknown_abstain=n("y IS NULL AND d IS NULL"),
                  fpr=ratio("y=0 AND d=1", "y=0 AND d IS NOT NULL"),
                  fnr=ratio("y=1 AND d=0", "y=1 AND d IS NOT NULL"),
                  exact_decided=ratio("y=d", "y IS NOT NULL AND d IS NOT NULL"),
                  exact_known=ratio("y=d", "y IS NOT NULL"),
                  known_coverage=ratio("d IS NOT NULL AND y IS NOT NULL", "y IS NOT NULL"),
                  total_coverage=ratio("d IS NOT NULL", "1"),
                  state_disagreement=ratio("d<>s", "d IS NOT NULL AND s IS NOT NULL"))
    db.close()
    return counts


def audit(doc):
    check_design()
    require(doc["base"] == BASE and doc["design"] == PLAN, "Source or design mismatch")
    frozen = json.loads((HERE / "cases.json").read_text())
    tasks = {t["id"]: t for t in frozen["tasks"]}
    require(Counter(t["backend"] for t in tasks.values()) ==
            {"json": 2, "sqlite": 2, "files": 2}, "Backend coverage")
    rows = doc["rows"]
    require(Counter((r["task"],r["arm"]) for r in rows) ==
            Counter(product(tasks, PATTERNS)), "Incomplete or repeated trials")
    by_id = {}
    for row in rows:
        require(row["label"] is frozen["arms"][row["arm"]]["label"], "Changed label")
        check_raw(row, tasks[row["task"]])
        by_id[row["task"], row["arm"]] = row["decisions"]
    require(set(doc["summary"]) == set(NAMES), "Missing policy")
    for name in NAMES:
        require(doc["summary"][name] == independent_counts(rows, name), "Wrong counts for " + name)
    primary, secondary = [], []
    for key in tasks:
        triplet = [by_id[key, arm] for arm in "GSP"]
        if all(d[n] is True for d in triplet for n in NAMES[:4]) and [d["state"] for d in triplet] == [True, False, False]:
            primary.append(key)
        if [d["with_siblings"] for d in triplet] == [True, False, True]:
            secondary.append(key)
    require(len(primary) == len(secondary) == 6, "Paired criterion failed")
    return f"Verified {len(rows)} rows and {len(NAMES)} summaries. Primary {len(primary)}/6, secondary {len(secondary)}/6."


if __name__ == "__main__":
    print(audit(json.loads(Path(sys.argv[1]).read_text())))
