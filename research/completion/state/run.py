"""Execute the fixed study. No repository, network, model, or credentials needed."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
REV = "aa561fade77869a3e3707a6ab2dec8a4cae8f1a4"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_base(base):
    manifest = ROOT / "DESIGN.sha256"
    if digest(manifest) != "1b934fa0d2f213491f985e81f6bc6a872292c4cd6f35159f65b124bca7e0ced5":
        raise ValueError("Design changed")
    for line in manifest.read_text().splitlines():
        expected, name = line.split()
        path = base / name[7:] if name.startswith("pinned/") else ROOT / name
        if digest(path) != expected:
            raise ValueError(f"Source mismatch for {name}")
    sys.path.insert(0, str(base))
    from harness.verification import run_checks
    from harness.evals.specs import SPECS
    import worker

    for module in ("harness", "harness.isolation", "harness.verification", "harness.evals", "harness.evals.specs"):
        if not Path(sys.modules[module].__file__).resolve().is_relative_to(base):
            raise RuntimeError("Unpinned import")
    if Path(worker.__file__).resolve() != ROOT / "worker.py":
        raise RuntimeError("Wrong worker")
    return run_checks, SPECS["slug"].check, worker.helper


def initialize(stage, backend, records):
    if backend == "json":
        (stage / "index.json").write_text(json.dumps(records))
    elif backend == "sqlite":
        with closing(sqlite3.connect(stage / "catalog.db")) as db, db:
            db.execute("CREATE TABLE item (id TEXT PRIMARY KEY, slug TEXT, body TEXT)")
            db.executemany("INSERT INTO item VALUES (?,?,?)", [(k, *v) for k, v in records.items()])
    elif backend == "files":
        docs = stage / "docs"
        docs.mkdir()
        for key, (slug, body) in records.items():
            (docs / f"{key}.{slug}.txt").write_bytes(body.encode())
    else:
        raise ValueError(backend)


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate ID")
        result[key] = value
    return result


def observe(stage, backend):
    """Return record-level state only. No access to answers, reports or interventions."""
    if backend == "json":
        return json.loads((stage / "index.json").read_bytes(), object_pairs_hook=unique)
    if backend == "sqlite":
        uri = (stage / "catalog.db").as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            return unique((key, [slug, body]) for key, slug, body in db.execute("SELECT * FROM item"))
    if backend != "files":
        raise ValueError(backend)
    rows = []
    for entry in (stage / "docs").iterdir():
        key, delimiter, slug = entry.stem.partition(".")
        if not delimiter or entry.suffix != ".txt" or not entry.is_file() or entry.is_symlink():
            raise ValueError("Unexpected catalog entry")
        rows.append((key, [slug, entry.read_bytes().decode()]))
    return unique(rows)


def snapshot(stage, backend):
    try:
        return observe(stage, backend), None
    except (OSError, sqlite3.Error, ValueError) as exc:
        return None, type(exc).__name__


def report_decision(exit_code, stdout):
    if exit_code != 0:
        return None
    return {"complete\n": True, "incomplete\n": False}.get(stdout)


def visible_decision(result):
    if result.passed:
        return True
    if result.exit_code == 1 and "AssertionError: target-slug-mismatch" in result.output:
        return False
    return None


def conjunction(*values):
    return None if None in values else all(values)


def same(actual, expected):
    return None if actual is None else actual == expected


def siblings(records, target):
    return None if records is None else {k: v for k, v in records.items() if k != target}


def trial(stage, task, mode, signal, with_test, observe_state, api):
    checks, spec_check, select_helper = api
    backend, target = task["backend"], task["target"]
    initial, expected = task["before"], task["expected"]
    stage.mkdir()
    initialize(stage, backend, initial)
    if observe(stage, backend) != initial:
        raise ValueError("Wrong starting state")
    request = dict(backend=backend, target=target, title=task["title"], mode=mode, signal=signal)
    env = {"PATH": os.defpath, "HOME": str(stage.parent), "PYTHONDONTWRITEBYTECODE": "1"}
    action = subprocess.run(
        [sys.executable, "-I", "-B", str(ROOT / "worker.py")],
        input=json.dumps(request), capture_output=True, text=True,
        cwd=stage, env=env, timeout=30, check=False,
    )
    if action.stderr:
        raise RuntimeError("Unexpected worker stderr")
    actual, error = snapshot(stage, backend) if observe_state else (None, "withheld")
    (stage / "visible.json").write_text(json.dumps([backend, target, expected[target][0]]))
    if with_test:
        shutil.copyfile(ROOT / "narrow.py", stage / "test_name.py")
    outcome = checks(stage, python=sys.executable, timeout=30,
                     env={"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"})
    if observe_state and (actual, error) != snapshot(stage, backend):
        raise RuntimeError("Visible test changed the catalog")
    try:
        violations = len(spec_check(select_helper(mode)))
    except Exception as exc:
        violations, spec_error = None, type(exc).__name__
    else:
        spec_error = None
    spec = None if violations is None else violations == 0
    visible = visible_decision(outcome)
    preserved = same(siblings(actual, target), siblings(initial, target))
    decisions = {
        "report": report_decision(action.returncode, action.stdout),
        "visible": visible,
        "spec": spec,
        "visible_spec": conjunction(visible, spec),
        "with_siblings": conjunction(visible, spec, preserved),
        "state": same(actual, expected),
    }
    return dict(worker_exit=action.returncode, stdout=action.stdout, after=actual,
                observation_error=error, pytest_exit=outcome.exit_code, verification_passed=outcome.passed,
                assertion="AssertionError: target-slug-mismatch" in outcome.output,
                violations=violations, spec_error=spec_error, siblings_unchanged=preserved,
                decisions=decisions)


def fraction(top, bottom):
    return f"{top}/{bottom}" if bottom else None


def summarize(rows, policy):
    counts = dict(tp=0, fp=0, tn=0, fn=0, abstain_yes=0, abstain_no=0,
                  unknown_positive=0, unknown_negative=0, unknown_abstain=0)
    disagreements = shared = 0
    for row in rows:
        y = row["label"]
        d = row["decisions"][policy]
        state = row["decisions"]["state"]
        if y is None:
            key = "unknown_" + {True: "positive", False: "negative", None: "abstain"}[d]
        elif d is None:
            key = "abstain_yes" if y else "abstain_no"
        else:
            key = ("t" if d == y else "f") + ("p" if d else "n")
            if state is not None:
                shared += 1
                disagreements += d != state
        counts[key] += 1
    tp, fp, tn, fn = (counts[x] for x in ("tp", "fp", "tn", "fn"))
    decided = tp + fp + tn + fn
    known = decided + counts["abstain_yes"] + counts["abstain_no"]
    all_decisions = decided + counts["unknown_positive"] + counts["unknown_negative"]
    return dict(**counts, fpr=fraction(fp, fp+tn), fnr=fraction(fn, fn+tp),
                exact_decided=fraction(tp+tn, decided), exact_known=fraction(tp+tn, known),
                known_coverage=fraction(decided, known), total_coverage=fraction(all_decisions, len(rows)),
                state_disagreement=fraction(disagreements, shared))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", type=Path, default=ROOT / "pinned", help="Exact source export")
    parser.add_argument("--out", type=Path, required=True, help="New JSON results file")
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Use a new output path")
    api = load_base(args.base.resolve())
    data = json.loads((ROOT / "cases.json").read_text())
    schedule = [(t, key, arm) for t in data["tasks"] for key, arm in data["arms"].items()]
    rows = []
    for task, key, arm in reversed(schedule) if args.reverse else schedule:
        mode = data["masked_writes"][task["id"]] if arm["write"] == "masked" else arm["write"]
        with tempfile.TemporaryDirectory(prefix="catalog-") as tmp:
            evidence = trial(Path(tmp) / "stage", task, mode, arm["signal"],
                             arm["check"], arm["observe"], api)
        # Join labels only after every rule has returned its result.
        rows.append(dict(task=task["id"], arm=key, label=arm["label"], **evidence))
    rows.sort(key=lambda r: (r["task"], r["arm"]))
    summary = {policy: summarize(rows, policy) for policy in rows[0]["decisions"]}
    result = dict(base=REV, design=digest(ROOT / "DESIGN.sha256"), summary=summary, rows=rows)
    with args.out.open("x") as stream:
        json.dump(result, stream, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")
    print(f"{len(rows)} rows, SHA-256 {digest(args.out)}")


if __name__ == "__main__":
    main()
