"""Exercise the public replay and study commands without a model or network."""

import json
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STUDY = [sys.executable, "-m", "research.review_order.study"]


@pytest.fixture(scope="module")
def receipts(tmp_path_factory):
    out = tmp_path_factory.mktemp("order") / "receipts"
    subprocess.run(
        [sys.executable, "-B", "research/completion/receipts/replay.py", out], cwd=ROOT, check=True
    )
    return out


@pytest.fixture(scope="module")
def manifest(receipts):
    dest = receipts.parent / "manifest.json"
    subprocess.run([*STUDY, "prepare", receipts, dest], cwd=ROOT, check=True)
    return dest


def test_prepare(manifest):
    m = json.loads(manifest.read_text())
    assert m["correct"] == [28, 36, 40, 42]
    assert m["misses"] == [["e", "X"], ["f", "X"]]
    assert len(m["sessions"]) == 42
    assert Counter(q["view"] for q in m["requests"]) == {"asc": 32, "desc": 22, "repeat": 10}
    assert len({q["content"] for q in m["requests"]}) == 54
    key = next(s["key"] for s in m["sessions"] if (s["task"], s["arm"]) == ("e", "G"))
    views = {q["view"]: json.loads(q["content"]) for q in m["requests"] if q["key"] == key}
    asc, desc = views["asc"], views["desc"]
    assert set(asc) == {"request", "target", "report", "current", "goal", "events"}
    assert views["repeat"] == asc
    assert desc == {**asc, "events": asc["events"][::-1]}
    assert [row[0] for row in desc["events"]] == [4, 3, 2, 1]
    assert asc["events"][0] == [1, "indigo", "rest", "pressed", "1"]


def test_corruption(receipts, tmp_path):
    copy = shutil.copytree(receipts, tmp_path / "copy")
    path = copy / "streams.json"
    streams = json.loads(path.read_text())
    streams["3ce1a0f1da2e"]["wire"] = streams["3ce1a0f1da2e"]["wire"][:-1]
    path.write_text(json.dumps(streams))
    dest = tmp_path / "manifest.json"
    proc = subprocess.run([*STUDY, "prepare", copy, dest], cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode != 0 and not dest.exists()
    assert "Checksum mismatch for streams.json" in proc.stderr
