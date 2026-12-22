# /// script
# requires-python = ">=3.13"
# dependencies = ["datasets==5.2.0"]
# ///
"""Check the public row format and card, then read both splits without Hub access."""

import json
import os
import sys
from collections import Counter
from pathlib import Path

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


def main(directory: Path) -> None:
    os.environ["HF_HUB_OFFLINE"] = "1"
    from datasets import load_dataset

    files = {"test": "cases.jsonl", "blind_spots": "blind_spots.jsonl"}
    card = (directory / "README.md").read_text(encoding="utf-8")
    dataset = load_dataset(str(directory.resolve()))
    if set(dataset) != set(files):
        raise ValueError(f"unexpected splits: {list(dataset)}")
    for split, name in files.items():
        lines = (directory / name).read_text(encoding="utf-8").splitlines()
        rows = [json.loads(line) for line in lines]
        check_rows(split, rows, card)
        if list(dataset[split]) != rows:
            raise ValueError(f"{split}: loaded rows differ from {name}")
        print(f"{split}: {len(rows)} rows match {name}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
