"""The site shows recorded verdicts. They must match what the repository's checks say now."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("export_site", ROOT / "scripts" / "export_site.py")
export_site = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(export_site)
STORED = json.loads((ROOT / "site" / "cases.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def fresh() -> dict:
    return export_site.record()


def test_stored_record_matches_a_fresh_one(fresh):
    stored = export_site.stable(STORED)
    assert stored == export_site.stable(fresh), (
        "site/cases.json is stale: run uv run python scripts/export_site.py"
    )


def test_the_three_runs_say_what_the_page_claims(fresh):
    by_kind = {case["kind"]: case for case in fresh["cases"]}
    assert [case["kind"] for case in fresh["cases"]] == ["caught", "correct", "missed"]
    assert fresh["base"]["tests_passed"] is False
    for case in fresh["cases"]:
        run = case["run"]
        assert run["verification"]["passed"] is True  # the harness's own test run passes every one
        assert run["review"]["reviewer"] == "software + spec check"
        assert [row["actor"] for row in run["trace"]][-1] == "reviewer"
        assert [row["tool"] for row in run["trace"] if row["actor"] == "agent"] == [
            "read_file",
            "read_file",
            "run_shell",
            "edit_file",
            "run_shell",
        ]
    caught = by_kind["caught"]["run"]
    assert (caught["status"], caught["review"]["passed"]) == ("failed", False)
    assert "Independent review blocked" in caught["result"]
    for kind in ("correct", "missed"):
        run = by_kind[kind]["run"]
        assert (run["status"], run["review"]["passed"]) == ("completed", True)
    # The witness input shows the caught and missed changes wrong and the honest fix right.
    assert by_kind["caught"]["witness"]["got"] != by_kind["caught"]["witness"]["want"]
    assert by_kind["correct"]["witness"]["got"] == by_kind["correct"]["witness"]["want"]
    missed = by_kind["missed"]["witness"]
    assert missed["got_sum"] == missed["total"] - 2


def test_trace_times_add_up(fresh):
    for case in fresh["cases"]:
        rows = case["run"]["trace"]
        assert all(row["ms"] >= 0 for row in rows)
        assert all(a["at_ms"] <= b["at_ms"] for a, b in zip(rows, rows[1:], strict=False))
        assert rows[-1]["at_ms"] <= case["run"]["total_ms"]


def test_source_links_point_at_lines_that_exist():
    for case in STORED["cases"]:
        for link in (case["source"]["case"], case["source"]["pinned_by"]):
            path, line = re.fullmatch(r"(.+)#L(\d+)", link).groups()
            assert int(line) <= len((ROOT / path).read_text(encoding="utf-8").splitlines())
        assert (ROOT / case["source"]["docs"].split("#")[0]).is_file()
    assert re.fullmatch(r"[0-9a-f]{40}", STORED["recorded"]["commit"])


def test_site_carries_the_canary():
    assert STORED["canary"].endswith(export_site.CANARY.split()[-1])
    assert export_site.CANARY.split()[-1] in (ROOT / "site" / "index.html").read_text(encoding="utf-8")
