"""Audit pinned grades and public test logs. Submitted code is never executed."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from math import comb
from time import sleep
from urllib.request import urlopen

from research.overlap.compare import RUNS, load

REVISIONS = dict(
    zip(
        RUNS,
        (
            "23f10e539468a2d97df4fbb065902f78790adee0",  # claude-4-5-haiku-high
            "91d698864ff763cf59ec0176bf49fceb00f67940",  # claude-4-5-opus-high
            "5d095eb2515954c0ea66c8c542fa459671c32763",  # claude-4-5-sonnet-high
            "c59859c3f86293bde4b100864eeef18a20eff344",  # claude-4-6-opus
            "33b79307e9ea919d81038a079ad7aba6dfa3396a",  # deepseek-3-2-high
            "dad1a94dcf57c0e5e9c61050c2dfe00b4ecc823b",  # gemini-3-flash-high
            "a4198f7bdfd6277559b3da1ba47d312fbb670ce6",  # glm-5-high
            "c0a8d71f90bfe72bb7f539b39c127aaf1f7b3fea",  # gpt-5-2-high
            "65663c7091aa21f9add40410d5d52649abd9f3b4",  # gpt-5-mini
            "6513f875ad4b54f9e2579c4e49ff8855cbd8f660",  # kimi-k2-5-high
            "2a2f74eec4fdd9309a88fea3de9b8ba36fb73c2f",  # minimax-2-5-high
            "c65c84d64da987a10df2383c6b49c07157d1fe0f",  # gpt-5-2-codex
            "768a39d62bcdfa9d1a221a1b7f5d0b8f893343b4",  # gemini-3-pro-high
        ),
        strict=True,
    )
)


def fetch(url):
    for attempt in range(3):
        try:
            with urlopen(url, timeout=45) as response:
                return response.read()
        except OSError:
            if attempt == 2:
                raise
            sleep(2**attempt)


def blob_id(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()


def tree(run, issues):
    revision = REVISIONS[run]
    repo = f"SWE-bench-submissions/verified_{run}"
    data = json.loads(fetch(f"https://api.github.com/repos/{repo}/git/trees/{revision}?recursive=1"))
    if data["truncated"] or data["sha"] != revision:
        raise ValueError(f"Incomplete tree for {run}")
    files = {x["path"]: x for x in data["tree"] if x["type"] == "blob"}
    if {path for path in files if path.endswith("/patch.diff")} != {f"{i}/patch.diff" for i in issues}:
        raise ValueError(f"Unmatched patches for {run}")
    return files


def read(files, run, path):
    repo = f"SWE-bench-submissions/verified_{run}"
    data = fetch(f"https://raw.githubusercontent.com/{repo}/{REVISIONS[run]}/{path}")
    if blob_id(data) != files[run][path]["sha"]:
        raise ValueError(f"Unexpected content for {run}/{path}")
    return data


def confirmed(report, log):
    """Conservative sensitivity check for a single required test recorded as failed."""
    if report["resolved"] or not report["patch_successfully_applied"]:
        return False
    required = [report["tests_status"][k] for k in ("FAIL_TO_PASS", "PASS_TO_PASS")]
    failures = [name for tests in required for name in tests["failure"]]
    if len(failures) != 1 or any(tests["success"] for tests in required):
        return False
    return all(
        (
            re.findall(r"(?m)^collected (\d+) items?$", log) == ["1"],
            re.findall(r"(?m)^\d+\.\d+s setup\s+(\S+)$", log) == failures,
            re.findall(r"(?m)^=+ (\d+) passed\b", log) == ["1"],
            re.findall(r"(?m)^py\d+: exit (\d+)\b", log) == ["0"],
            not re.search(r"\b[1-9]\d* (?:failed|errors?|skipped|xfailed|exceptions?)\b", log),
        )
    )


def scan(files, run, issue):
    path = f"{issue}/test_output.txt"
    if path not in files[run]:
        return "missing"
    log = read(files, run, path).decode(errors="replace")
    if log.lstrip().startswith('"'):
        log = json.loads(log)
    log = re.sub(r"(?:\x1b|\^\[)\[[\d;]*m", "", log)
    if not re.search(r"\b[1-9]\d* passed\b", log) or re.search(
        r"\b[1-9]\d* (?:failed|errors?|skipped|xfailed)\b", log
    ):
        return "outside screen"
    report = json.loads(read(files, run, f"{issue}/report.json"))
    if confirmed(report.get(issue, report), log):
        return "credit"
    return "other candidate"


def rank(grades, credit=(), exclude=()):
    scores = {
        run: sum(passed or (run, i) in credit for i, passed in rows.items() if i not in exclude)
        for run, rows in grades.items()
    }
    return {r: (n, 1 + sum(m > n for m in scores.values())) for r, n in scores.items()}


def main():
    grades = load()
    if any(rows.keys() != next(iter(grades.values())).keys() for rows in grades.values()):
        raise ValueError("Issue IDs differ")
    files = {r: tree(r, rows) for r, rows in grades.items()}
    groups = defaultdict(dict)
    misses = []
    empty = 0
    for run, rows in grades.items():
        for issue, passed in rows.items():
            patch = files[run][f"{issue}/patch.diff"]
            if not patch["size"]:
                empty += 1
                continue
            groups[issue, patch["sha"]][run] = passed
            if not passed:
                misses.append((run, issue))

    repeated = pairs = disagreements = 0
    mixed = set()
    for (issue, _), rows in sorted(groups.items()):
        if len(rows) < 2:
            continue
        repeated += 1
        pairs += comb(len(rows), 2)
        splits = sum(rows.values()) * (len(rows) - sum(rows.values()))
        if splits:
            if len({read(files, r, f"{issue}/patch.diff") for r in rows}) != 1:
                raise ValueError(f"Different bytes for {issue}")
            print(issue, len(rows), "submissions,", splits, "disagreements")
            disagreements += splits
            mixed.update((r, issue) for r in rows)
    print(f"{repeated} repeated groups, {pairs} pairs, {disagreements} disagreements, {empty} empty patches")

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = dict(zip(misses, pool.map(lambda key: scan(files, *key), misses), strict=True))
    print(dict(Counter(results.values())))
    for key, result in results.items():
        if result != "outside screen":
            print(result, *key)
    credit = {k for k, result in results.items() if result == "credit"}
    columns = (
        rank(grades),
        rank(grades, mixed & credit),
        rank(grades, credit),
        rank(grades, exclude={issue for _, issue in credit}),
    )
    print("Run (score/rank)   published   identical only   wider scan   omit flagged issues")
    for run in sorted(grades, key=lambda r: columns[2][r][1]):
        print(run, *(f"{scores[run][0]}/{scores[run][1]}" for scores in columns))


if __name__ == "__main__":
    main()
