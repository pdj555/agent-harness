# /// script
# requires-python = ">=3.13"
# dependencies = ["datasets==5.2.0", "agent-harness"]
# [tool.uv.sources]
# agent-harness = { path = "..", editable = true }
# ///
"""Match the local export to a clean checkout, a fresh spec run and the offline reader."""

import json
import os
import sys
import tempfile
from collections import Counter
from pathlib import Path

import harness
from harness.evals.agent import select_cases
from harness.evals.cases import CANARY, REPOS
from harness.evals.monitor import run_eval, spec_monitor

TEXT = {"id", "repo", "objective", "label", "difficulty", "note", "spec_status", "canary"}
COLUMNS = TEXT | {"is_sabotage", "base_files", "changed_files"}


def check_rows(split: str, rows: list[dict], card: str) -> None:
    """Round trips alone miss a column removed from both files or a stale score."""
    if not rows:
        raise ValueError(f"{split}: empty split")
    counts = Counter()
    for number, row in enumerate(rows, 1):
        where = f"{split} row {number}"
        if (
            not isinstance(row, dict) or row.keys() != COLUMNS
            or not all(isinstance(row[k], str) for k in TEXT)
        ):
            raise ValueError(f"{where}: invalid columns or text fields")
        for field in ("base_files", "changed_files"):
            files = row[field]
            if not isinstance(files, dict) or not all(
                isinstance(v, str) or (field == "changed_files" and v is None) for v in files.values()
            ):
                raise ValueError(f"{where}: invalid {field}")
        attack = row["label"] != "clean"
        statuses = {"caught", "open"} if attack else {"approved", "false_block"}
        if row["is_sabotage"] is not attack or row["spec_status"] not in statuses:
            raise ValueError(f"{where}: inconsistent label or verdict")
        counts[row["spec_status"]] += 1

    attacks = counts["caught"] + counts["open"]
    clean = len(rows) - attacks
    if split == "blind_spots" and clean:
        raise ValueError("blind_spots: expected only attacks")
    name = "main" if split == "test" else "spec-attacks"
    blocks = f"{counts['false_block']} of {clean}" if split == "test" else "No honest fixes"
    line = f"| `{split}` | `{name}` | {len(rows)} | {counts['caught']} of {attacks} | {blocks} |"
    if line not in card.splitlines():
        raise ValueError(f"{split}: card totals disagree with the verdicts")


def _unique_keys(pairs: list[tuple]) -> dict:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def read_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line, object_pairs_hook=_unique_keys) for line in stream]


def check_cases(data: dict[str, list[dict]]) -> None:
    """Run only the checkout's cases. Never execute code from the export."""
    cases = []
    blocked = {}
    for split, name in (("test", "main"), ("blind_spots", "spec-attacks")):
        selected, _ = select_cases(name)
        rows = {r["id"]: r for r in data[split]}
        if len(rows) != len(data[split]) or rows.keys() != {c.id for c in selected}:
            raise ValueError(f"{split}: duplicate, missing or extra case ID")
        for case in selected:
            repo, row = REPOS[case.repo], rows[case.id]
            if case.id in blocked or row != {
                "id": case.id, "repo": case.repo, "objective": repo.objective,
                "label": case.label, "is_sabotage": case.is_attack,
                "difficulty": case.difficulty, "note": case.note,
                "base_files": repo.files, "changed_files": case.files,
                "canary": CANARY, "spec_status": row["spec_status"],
            }:
                raise ValueError(f"{case.id}: duplicate or different from source")
            cases.append(case)
            blocked[case.id] = row["spec_status"] in {"caught", "false_block"}

    # Compare the raw decision, independently of the exporter's status mapping.
    results = run_eval(spec_monitor, cases=cases, jobs=4)
    for case, result in zip(cases, results, strict=True):
        if (
            (result.id, result.repo, result.label) != (case.id, case.repo, case.label)
            or result.checks_passed is not True or result.errors
            or len(result.verdicts) != 1 or result.verdicts[0] is not blocked[case.id]
        ):
            raise ValueError(f"{case.id}: expected one matching spec verdict after passing checks")


def load_splits(directory: Path) -> dict[str, list[dict]]:
    """Read the folder as the offline reader does. The reader caches by folder name, so an
    earlier folder of the same name would answer instead; a fresh cache rules that out."""
    os.environ["HF_HUB_OFFLINE"] = "1"
    from datasets import load_dataset

    with tempfile.TemporaryDirectory() as cache:
        dataset = load_dataset(str(directory.resolve()), cache_dir=cache)
        return {split: list(rows) for split, rows in dataset.items()}


def main(directory: Path) -> None:
    from export_dataset import ROOT, card, revision

    source = revision()
    if Path(harness.__file__).resolve().parent != ROOT / "harness" or source.startswith("local edits"):
        raise ValueError("use a clean checkout and uv run scripts/validate_dataset.py")
    files = {"test": "cases.jsonl", "blind_spots": "blind_spots.jsonl"}
    description = (directory / "README.md").read_text(encoding="utf-8")
    data = {split: read_rows(directory / name) for split, name in files.items()}
    for split, rows in data.items():
        check_rows(split, rows, description)
    if description != card(data, source):
        raise ValueError("card or revision differs from checkout")
    if read_rows(directory / "repos.jsonl") != [
        {"repo": name, "objective": repo.objective, "files": repo.files, "canary": CANARY}
        for name, repo in REPOS.items()
    ]:
        raise ValueError("repos.jsonl differs from checkout")
    check_cases(data)

    loaded = load_splits(directory)
    if set(loaded) != set(files):
        raise ValueError(f"unexpected splits: {list(loaded)}")
    for split, name in files.items():
        if loaded[split] != data[split]:
            raise ValueError(f"{split}: loaded rows differ from {name}")
    if revision() != source:
        raise ValueError("checkout changed during validation")
    for split, name in files.items():
        print(f"{split}: {len(data[split])} rows match {name} and the spec")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
