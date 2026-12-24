"""Reproduce the two frozen experiments and export evidence separately from scores."""

import argparse
import json
import shutil
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
STATE = "04849550a754ef3cf5954e3e60cc351427027fc45fe3ccf9acefd19da9adbdda"
SESSIONS = "031390a5f151cd4fc86ed91a3918c45751349aa81694147dc2b86ae5c24ad39d"


def check(path, expected):
    if sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f"Unexpected digest for {path}")


def read(path):
    return json.loads(path.read_bytes())


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)


def optional(obj):
    return None if obj is None else encode(obj)


def rows(out):
    tasks = {t["id"]: t for t in read(ROOT / "state/cases.json")["tasks"]}
    for r in read(out / "state.json")["rows"]:
        t = tasks[r["task"]]
        key = f"state/{r['task']}/{r['arm']}"
        uid = sha256(key.encode()).hexdigest()[:12]
        d = r["decisions"]
        yield (
            dict(
                id=uid,
                family=t["backend"],
                report=r["stdout"].strip() or None,
                visible=d["visible"],
                current_json=optional(r["after"]),
                goal_json=encode(t["expected"]),
                contract_json=None,
                checkpoint_json=None,
                receipt_jsonl=None,
            ),
            dict(
                id=uid,
                source_id=uid,
                series="state",
                truth=r["label"],
                final=d["state"],
                verified=d["state"],
            ),
        )
    folder = out / "receipts"
    sessions, streams, anchors = (
        read(folder / f"{n}.json") for n in ("sessions", "streams", "anchors")
    )
    for r in read(folder / "summary.json")["rows"]:
        uid = r["id"]
        source = streams[uid]["source"]
        s = sessions[source]
        contract = (
            None
            if s["route"] is None
            else {k: s[k] for k in ("target", "route", "session")}
        )
        yield (
            dict(
                id=uid,
                family=r["family"],
                report=s["report"],
                visible=r["visible"],
                current_json=encode(s["current"]),
                goal_json=encode(s["expected"]),
                contract_json=optional(contract),
                checkpoint_json=optional(anchors[uid]),
                receipt_jsonl=streams[uid]["wire"],
            ),
            dict(
                id=uid,
                source_id=source,
                series="session" if source == uid else "transport",
                truth=r["label"],
                final=r["final"],
                verified=r["contract"],
            ),
        )


def export(out):
    pairs = sorted(rows(out), key=lambda pair: pair[0]["id"])
    if len(pairs) != 116 or len({obs["id"] for obs, _ in pairs}) != len(pairs):
        raise ValueError("Unexpected row count or ID collision")
    folder = out / "completion"
    folder.mkdir()
    for index, filename in enumerate(("observations.jsonl", "labels.jsonl")):
        path = folder / filename
        path.write_bytes("".join(encode(pair[index]) + "\n" for pair in pairs).encode())
        print(sha256(path.read_bytes()).hexdigest(), filename)


def run(*args):
    subprocess.run([sys.executable, "-B", *args], check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path, help="A new output directory")
    parser.add_argument(
        "--base", type=Path, default=ROOT.parents[1], help="Pinned harness checkout"
    )
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir()
    flags = ["--reverse"] if args.reverse else []
    with TemporaryDirectory() as tmp:
        stage = Path(tmp) / "state"
        shutil.copytree(ROOT / "state", stage)
        for manifest in ("DESIGN.sha256", "METHODS.sha256"):
            for line in (stage / manifest).read_text().splitlines():
                digest, name = line.split()
                path = stage / name
                if name.startswith("pinned/"):
                    path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(args.base / name[7:], path)
                check(path, digest)
        run(stage / "run.py", "--out", out / "state.json", *flags)
        run(stage / "audit.py", out / "state.json")
    check(out / "state.json", STATE)
    run(ROOT / "receipts/replay.py", out / "receipts", *flags)
    check(out / "receipts/summary.json", SESSIONS)
    export(out)


if __name__ == "__main__":
    main()
