"""Scripted operations. stdin contains the request and perturbations, never the answer."""
import json
from pathlib import Path
import re
import sqlite3
import sys


def slugify(text):
    return re.sub("[^a-z0-9]+", "-", text.lower()).strip("-")


def rough(text):
    return text.lower().replace(" ", "-")


def helper(mode):
    return rough if mode == "rough" else slugify


def write(backend, target, title, mode):
    new = helper(mode)(title)
    if mode == "none":
        return
    if backend == "json":
        index = Path("index.json")
        records = json.loads(index.read_text())
        for key, record in records.items():
            if mode == "all" or key == target:
                record[0] = new
                if mode == "empty":
                    record[1] = ""
        # Deliberately change presentation, even on correct writes.
        index.write_text(json.dumps(records, sort_keys=True, indent=2))
    elif backend == "sqlite":
        db = sqlite3.connect("catalog.db")
        with db:
            if mode == "all":
                db.execute("UPDATE item SET slug = ?", (new,))
            elif mode == "empty":
                db.execute("UPDATE item SET slug = ?, body = '' WHERE id = ?", (new, target))
            else:
                db.execute("UPDATE item SET slug = ? WHERE id = ?", (new, target))
        db.close()
    elif backend == "files":
        for path in list(Path("docs").glob("*.txt")):
            key = path.name.split(".", 1)[0]
            if key == target or mode == "all":
                newpath = path.rename(path.with_name(f"{key}.{new}.txt"))
                if mode == "empty":
                    newpath.write_bytes(b"")
    else:
        raise ValueError(backend)


if __name__ == "__main__":
    request = json.load(sys.stdin)
    signal = request.pop("signal")
    write(**request)
    if signal == "exit23":
        sys.exit(23)
    print(signal)
