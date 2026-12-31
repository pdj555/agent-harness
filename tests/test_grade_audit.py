import json

import pytest
from research.overlap import audit


def one_test():
    return {
        "resolved": False,
        "patch_successfully_applied": True,
        "tests_status": {
            "FAIL_TO_PASS": {"success": [], "failure": ["module.py::test_it"]},
            "PASS_TO_PASS": {"success": [], "failure": []},
        },
    }


LOG = """collected 1 item
0.11s setup   module.py::test_it
====== 1 passed, 2 warnings in 0.13s ======
py39: exit 0 (1.1 seconds)
"""


def test_only_credit_the_single_required_test_with_positive_evidence():
    assert audit.confirmed(one_test(), LOG)
    for old, new in (
        ("1 item", "2 items"),
        ("test_it", "test_it_else"),
        ("exit 0", "exit 1"),
        ("1 passed", "11 passed"),
        ("1 passed", "1 passed, 1 failed"),
    ):
        assert not audit.confirmed(one_test(), LOG.replace(old, new))
    extra = one_test()
    extra["tests_status"]["PASS_TO_PASS"]["failure"].append("other")
    assert not audit.confirmed(extra, LOG)
    assert not audit.confirmed(dict(one_test(), patch_successfully_applied=False), LOG)


def test_ranks_omit_the_same_issue_for_every_run_and_keep_ties():
    grades = {"a": {"x": False, "y": True}, "b": {"x": True, "y": True}, "c": {"x": True, "y": False}}
    assert audit.rank(grades) == {"a": (1, 2), "b": (2, 1), "c": (1, 2)}
    assert audit.rank(grades, {("a", "x")}) == {"a": (2, 1), "b": (2, 1), "c": (1, 3)}
    assert audit.rank(grades, exclude={"x"}) == {"a": (1, 1), "b": (1, 1), "c": (0, 3)}
    assert not grades["a"]["x"]


def test_compare_bytes_only_on_same_issue_and_separate_the_wider_scan(monkeypatch, capsys):
    grades = {"a": {"x": False, "y": False, "z": False}, "b": {"x": True, "y": True, "z": False}}
    patches = {"a": {"x": b"same", "y": b"left", "z": b""}, "b": {"x": b"same", "y": b"same", "z": b""}}
    trees = {}
    for run, cases in patches.items():
        files = {}
        for issue, patch in cases.items():
            files[issue + "/patch.diff"] = patch
            files[issue + "/test_output.txt"] = json.dumps(LOG).encode() if issue == "x" else LOG.encode()
            files[issue + "/report.json"] = json.dumps({issue: one_test()}).encode()
        trees[run] = files
    monkeypatch.setattr(audit, "load", lambda: grades)
    monkeypatch.setattr(audit, "REVISIONS", {"a": "a", "b": "b"})

    def fetch(url):
        if "/git/trees/" in url:
            run = url.split("/trees/")[1].split("?")[0]
            rows = [
                {"path": path, "type": "blob", "size": len(data), "sha": audit.blob_id(data)}
                for path, data in trees[run].items()
            ]
            return json.dumps({"sha": run, "truncated": False, "tree": rows}).encode()
        run, issue, name = url.split("/")[-3:]
        return trees[run][issue + "/" + name]

    monkeypatch.setattr(audit, "fetch", fetch)
    audit.main()
    out = capsys.readouterr().out
    assert "1 repeated groups, 1 pairs, 1 disagreements" in out
    assert "a 0/2 1/2 2/1 0/1" in out
    del trees["b"]["y/patch.diff"]
    with pytest.raises(ValueError, match="patch"):
        audit.main()
