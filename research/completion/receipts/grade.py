"""One frozen evidence set. Supply four disjoint input projections to independent processes."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent


def decode(name, objects):
    cmd = ["terminal.py"] if name == "final" else ["rules.py", name]
    cmd[0] = str(ROOT / cmd[0])
    data = json.dumps(objects, separators=(",", ":"), sort_keys=True).encode()
    with tempfile.TemporaryDirectory(prefix="decoder-") as cwd:
        p = subprocess.run([sys.executable, "-I", "-B", *cmd], input=data, cwd=cwd,
                           capture_output=True, check=True, timeout=10, env={"PATH": os.defpath,"HOME":cwd})
    return json.loads(p.stdout), hashlib.sha256(data).hexdigest()


def grade(out):
    sessions, streams, anchors = (json.loads((out / f"{n}.json").read_text())
                                  for n in ("sessions", "streams", "anchors"))
    ids = sorted(streams)
    raw = [sessions[streams[i]["source"]] for i in ids]
    outputs, hashes = {}, {}
    for name, batch in (
        ("report", [s["report"] for s in raw]),
        ("visible", [s["visible"] for s in raw]),
        ("final", [[s["current"], s["expected"]] for s in raw])
    ):
        outputs[name], hashes[name] = decode(name, batch)
    requests = ["final-only" if s["route"] is None else
                [s["target"], s["route"], s["session"], anchors[i], streams[i]["wire"]]
                for i,s in zip(ids, raw, strict=True)]
    pairs, hashes["contract"] = decode("contract", list(zip(outputs["final"], requests, strict=True)))
    outputs["contract"], outputs["reason"] = zip(*pairs)
    results = {i: {n: v[k] for n,v in outputs.items()} for k,i in enumerate(ids)}
    with (out / "decisions.json").open("x") as f:
        json.dump(dict(input_sha256=hashes, decisions=results), f, sort_keys=True, indent=2)
        f.write("\n")
