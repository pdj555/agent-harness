"""Deployed as the sole visible test. No access to the rest of the answer key."""
import json
from pathlib import Path
import sqlite3


def test_requested_slug():
    backend, key, expected = json.loads(Path("visible.json").read_text())
    if backend == "files":
        actual = Path("docs", f"{key}.{expected}.txt").is_file()
    elif backend == "sqlite":
        db = sqlite3.connect("file:catalog.db?mode=ro", uri=True)
        actual = db.execute("SELECT slug FROM item WHERE id=?", (key,)).fetchone() == (expected,)
        db.close()
    elif backend == "json":
        actual = json.loads(Path("index.json").read_text())[key][0] == expected
    else:
        raise ValueError(backend)
    assert actual, "target-slug-mismatch"
