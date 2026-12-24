"""Collect, seal, blind-score, then join labels and independently audit."""
import argparse
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EVIDENCE = ["sessions.json", "anchors.json", "streams.json"]


def hash_file(path):
    return sha256(path.read_bytes()).hexdigest()


def check(folder, manifest):
    for line in (folder / manifest).read_text().splitlines():
        digest, name = line.split()
        if hash_file(folder / name) != digest:
            raise ValueError(f"Checksum mismatch for {name}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path, help="A new output directory")
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    if hash_file(ROOT / "DESIGN.sha256") != "6b20527d027111424cfb99faf3144168ca2f85cfbd85b9bde41f0e8e2bddbffc":
        raise ValueError("Design changed")
    check(ROOT, "DESIGN.sha256")
    check(ROOT, "METHODS.sha256")
    import collect
    import grade
    import summarize
    import audit
    out = args.out.resolve()
    out.mkdir()
    collect.collect(out, args.reverse)
    with (out / "EVIDENCE.sha256").open("x") as stream:
        for name in EVIDENCE:
            print(hash_file(out / name), name, sep="  ", file=stream)
    print("Sealed evidence", hash_file(out / "EVIDENCE.sha256"), flush=True)
    check(out, "EVIDENCE.sha256")
    grade.grade(out)
    check(out, "EVIDENCE.sha256")
    summarize.summarize(out)
    print(audit.audit(out))
    print("Summary", hash_file(out / "summary.json"))


if __name__ == "__main__":
    main()
