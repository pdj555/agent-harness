"""Exercise the public replay and study commands without a model or network."""

import json
import shutil
import subprocess
import sys
import time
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


def read_score(manifest, path):
    return json.loads(subprocess.check_output([*STUDY, "score", manifest, path], cwd=ROOT))


def test_score(manifest, tmp_path):
    m = json.loads(manifest.read_text())
    truth = {s["key"]: "accept" if s["label"] else "reject" for s in m["sessions"]}
    key = next(s["key"] for s in m["sessions"] if (s["task"], s["arm"]) == ("e", "X"))
    path = tmp_path / "answers"

    def simulate(*flipped):
        with path.open("w") as out:
            for q in reversed(m["requests"]):
                verdict = "accept" if q["key"] == key and q["view"] in flipped else truth[q["key"]]
                print(json.dumps(dict(key=q["key"], view=q["view"], verdict=verdict)), file=out)
        return read_score(manifest, path)

    perfect = simulate()
    assert (perfect["L"], perfect["X"], perfect["tasks"]) == (4, 2, 4)
    assert perfect["complete"] and perfect["correct"] == 42 and perfect["unique_correct"] == 32
    flip = simulate("desc")
    assert (flip["L"], flip["X"], flip["tasks"]) == (4, 1, 3)
    assert (flip["changes"], flip["candidate"], flip["ambiguous"]) == (1, 1, 0)
    both = simulate("desc", "repeat")
    assert (both["unstable"], both["candidate"], both["ambiguous"]) == (1, 0, 1)
    wrong = simulate("asc", "desc", "repeat")
    assert (wrong["changes"], wrong["false_accepts"], wrong["tasks"]) == (0, 1, 3)
    with path.open("a") as out:
        print(path.read_text().splitlines()[0], file=out)
    with pytest.raises(subprocess.CalledProcessError):
        read_score(manifest, path)


def test_run(manifest, tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    from research.review_order import run

    calls = []
    out = tmp_path / "answers"
    m = json.loads(manifest.read_text())

    def request(path, timeout, body=None):
        if path == "/api/tags":
            return {"models": [{"name": "gpt-oss:20b", "digest": "local"}]}
        assert path == "/api/chat" and 0 < timeout <= 2700
        assert body["messages"] == [
            {"role": "system", "content": m["prompt"]},
            {"role": "user", "content": m["requests"][len(calls)]["content"]},
        ]
        assert body["think"] == "low" and body["stream"] is False
        assert body["options"] == {"seed": 7, "temperature": 0, "num_predict": 2048}
        calls.append(body)
        if len(calls) == 3:
            raise TimeoutError
        content = '{"verdict":"abstain"}' if len(calls) == 1 else "oops"
        return {"done": True, "done_reason": "stop", "message": {"content": content, "thinking": "private"}}

    monkeypatch.setattr(run, "request", request)
    monkeypatch.setattr(run, "monotonic", lambda: 2700 if len(calls) == 3 else 0)
    with pytest.raises(ValueError, match="digest"):
        run.run(m, "wrong", out)
    assert not out.exists() and not calls
    monkeypatch.setattr(sys, "argv", ["run", str(manifest), "local", str(out)])
    run.main()
    assert len(calls) == 3
    assert all(set(json.loads(line)) == {"key", "view", "verdict"} for line in out.read_text().splitlines())
    partial = read_score(manifest, out)
    assert partial["unscored"] == {"abstain": 1, "malformed": 1, "error": 1, "missing": 61}
    assert partial["tasks"] == 0 and not partial["complete"]
    assert partial["unavailable_pairs"] == 22


def test_contradictory_verdicts(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    from research.review_order import run

    def request(*args):
        message = {"content": '{"verdict":"reject","verdict":"accept"}'}
        return {"done": True, "done_reason": "stop", "message": message}

    monkeypatch.setattr(run, "request", request)
    assert run.judge("prompt", "log", 1) == "malformed"


def test_in_flight_deadline(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    from research.review_order import run

    def slow_reply(*args):
        time.sleep(0.2)
        return {"done": True, "done_reason": "stop", "message": {"content": '{"verdict":"accept"}'}}

    monkeypatch.setattr(run, "request", slow_reply)
    assert run.judge("prompt", "log", 0.05) == "error"
