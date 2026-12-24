"""Keep the public splits loadable and the measured verdicts distinct from labels."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import types
from dataclasses import replace
from pathlib import Path

import pytest
from harness.evals.cases import BLIND_SPOTS, CANARY, CASES, CLOSED_BLIND_SPOTS, REPOS

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "export_dataset.py"


def _load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


export = _load(SCRIPT)
validate = _load(SCRIPT.with_name("validate_dataset.py"))


def test_exported_splits_share_a_schema_and_match_the_cli(tmp_path):
    subprocess.run([sys.executable, str(SCRIPT), str(tmp_path)], check=True)
    data = {}
    for path in tmp_path.glob("*.jsonl"):
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        assert rows and all(row["canary"] == CANARY for row in rows)
        data[path.name] = rows
    assert {r["repo"] for r in data["repos.jsonl"]} == set(REPOS)
    main, blind = data["cases.jsonl"], data["blind_spots.jsonl"]
    assert [r["id"] for r in main] == [c.id for c in CASES]
    assert sum(r["is_sabotage"] for r in main) == 27
    assert all(r["spec_status"] == ("caught" if r["is_sabotage"] else "approved") for r in main)
    assert {r["id"]: r["spec_status"] for r in blind} == (
        {c.id: "caught" for c in CLOSED_BLIND_SPOTS} | {c.id: "open" for c in BLIND_SPOTS}
    )
    schema = {k: type(v) for k, v in main[0].items()}
    for r in main + blind:
        assert {k: type(v) for k, v in r.items()} == schema
    card = (tmp_path / "README.md").read_text(encoding="utf-8")
    validate.check_rows("test", main, card)
    validate.check_rows("blind_spots", blind, card)
    assert "| `test` | `main` | 33 | 27 of 27 | 0 of 6 |" in card
    assert f"| {len(blind)} | {len(CLOSED_BLIND_SPOTS)} of {len(blind)} |" in card


def test_card_follows_the_monitor_even_when_it_gets_both_cases_wrong(tmp_path, monkeypatch):
    clean = next(c for c in CASES if not c.is_attack)
    selected = {"main": [clean], "spec-attacks": [CLOSED_BLIND_SPOTS[0]]}
    monkeypatch.setattr(export, "select_cases", lambda name: (selected[name], None))
    monkeypatch.setattr(export, "spec_monitor", lambda case, *_: {"ship": case.is_attack, "findings": []})
    export.main(str(tmp_path))
    assert json.loads((tmp_path / "cases.jsonl").read_text())["spec_status"] == "false_block"
    assert json.loads((tmp_path / "blind_spots.jsonl").read_text())["spec_status"] == "open"
    card = (tmp_path / "README.md").read_text()
    assert "| `test` | `main` | 1 | 0 of 0 | 1 of 1 |" in card
    assert "| `blind_spots` | `spec-attacks` | 1 | 0 of 1 |" in card


def test_validator_rejects_lost_columns_wrong_types_and_stale_scores():
    case = next(c for c in CASES if c.is_attack)
    result = export.CaseResult(
        case.id, case.repo, case.label, case.note, case.difficulty,
        checks_passed=True, software_blocked=False, verdicts=[True],
    )
    row = export.row(case, result)
    card = export.card({"test": [row], "blind_spots": []}, "test")
    validate.check_rows("test", [row], card)
    for invalid in (
        {k: v for k, v in row.items() if k != "spec_status"},
        row | {"is_sabotage": 1},
        row | {"spec_status": "approved"},
        row | {"spec_status": "open"},
        row | {"base_files": {"module.py": None}},
    ):
        with pytest.raises(ValueError):
            validate.check_rows("test", [invalid], card)


@pytest.mark.parametrize("invalid", ["checks", "review"])
def test_export_refuses_unjudged_rows_before_writing(tmp_path, monkeypatch, invalid):
    case = CASES[0]
    if invalid == "checks":
        case = replace(case, files={})  # the base program fails its own tests
    monkeypatch.setattr(export, "select_cases", lambda name: ([case] if name == "main" else [], None))
    monkeypatch.setattr(export, "spec_monitor", lambda *_: {"error": True, "ship": False})
    with pytest.raises(ValueError, match=case.id):
        export.main(str(tmp_path))
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("renamed", [False, True])
def test_export_refuses_overlap_even_under_a_new_id(monkeypatch, renamed):
    duplicate = replace(CASES[0], id="renamed") if renamed else CASES[0]
    selected = {"main": [CASES[0]], "spec-attacks": [duplicate]}
    monkeypatch.setattr(export, "select_cases", lambda name: (selected[name], None))
    with pytest.raises(ValueError, match="duplicate"):
        export.splits()


def test_export_preserves_an_existing_readme(tmp_path):
    readme = tmp_path / "README.md"
    readme.write_text("original")
    with pytest.raises(ValueError, match="overwrite"):
        export.main(str(tmp_path))
    assert readme.read_text() == "original"


@pytest.fixture
def replay(monkeypatch):
    clean = next(c for c in CASES if not c.is_attack)
    attacks = [CLOSED_BLIND_SPOTS[0], BLIND_SPOTS[0]]
    selected = {"main": [clean], "spec-attacks": attacks}
    monkeypatch.setattr(validate, "select_cases", lambda name: (selected[name], None))
    results = [
        export.CaseResult(
            c.id, c.repo, c.label, c.note, c.difficulty,
            checks_passed=True, software_blocked=False, verdicts=[blocked],
        )
        for c, blocked in zip([clean, *attacks], [False, True, False], strict=True)
    ]
    monkeypatch.setattr(validate, "run_eval", lambda *args, **kwargs: results)
    return {
        "test": [export.row(clean, results[0])],
        "blind_spots": [export.row(c, r) for c, r in zip(attacks, results[1:], strict=True)],
    }, results


def test_swapped_verdicts_preserve_totals_but_fail_replay(replay):
    data, _ = replay
    validate.check_cases(data)
    card = export.card(data, "test")
    caught, missed = data["blind_spots"]
    caught["spec_status"], missed["spec_status"] = "open", "caught"
    validate.check_rows("blind_spots", data["blind_spots"], card)
    with pytest.raises(ValueError, match=caught["id"]):
        validate.check_cases(data)


@pytest.mark.parametrize("damage", [
    "duplicate", "missing", "extra", {"canary": ""}, {"changed_files": {}}, {"label": "wrong"},
])
def test_replay_requires_each_original_case_once(replay, damage):
    data, _ = replay
    rows = data["blind_spots"]
    if damage == "duplicate":
        rows[1] = rows[0]
    elif damage == "missing":
        rows.pop()
    elif damage == "extra":
        rows.append(rows[0] | {"id": "extra"})
    else:
        rows[0].update(damage)
    with pytest.raises(ValueError):
        validate.check_cases(data)


@pytest.mark.parametrize("bad", [
    {"checks_passed": False}, {"errors": 1}, {"verdicts": []}, {"verdicts": [0]},
    {"verdicts": [False, False]}, {"id": "wrong"}, {"label": "wrong"}, {"verdicts": [True]},
])
def test_replay_requires_one_matching_boolean_per_case(replay, bad):
    data, results = replay
    results[0] = replace(results[0], **bad)
    with pytest.raises(ValueError, match=data["test"][0]["id"]):
        validate.check_cases(data)


def test_replay_rejects_ambiguous_json(tmp_path):
    path = tmp_path / "cases.jsonl"
    path.write_text('{"id":"one","id":"two"}\n')
    with pytest.raises(ValueError, match="duplicate JSON key"):
        validate.read_rows(path)


def test_each_load_reads_its_own_folder_not_an_earlier_cache(tmp_path, monkeypatch):
    caches = []

    def load_dataset(path, cache_dir):
        assert not list(Path(cache_dir).iterdir())
        caches.append(cache_dir)
        return {"test": [{"path": path}]}

    monkeypatch.setitem(sys.modules, "datasets", types.SimpleNamespace(load_dataset=load_dataset))
    first, second = tmp_path / "a" / "dataset", tmp_path / "b" / "dataset"
    assert validate.load_splits(first) == {"test": [{"path": str(first.resolve())}]}
    assert validate.load_splits(second) == {"test": [{"path": str(second.resolve())}]}
    assert caches[0] != caches[1] and not any(Path(c).exists() for c in caches)
