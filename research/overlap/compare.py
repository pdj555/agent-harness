"""Compare published SWE-bench Verified grades. Download only the pinned JSON files."""

import json
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
from urllib.request import urlopen

REVISION = "df8439f99cfb3f0058bc71206bc294278fa68c65"
SOURCE = f"https://raw.githubusercontent.com/SWE-bench/experiments/{REVISION}/evaluation/verified"
DIGEST = "a6930b660c146a134c5959bfdbaee989f0568bfd22347617554f3c536c1b4bf4"
OPUS = "20260217_mini-v2.0.0_claude-4-6-opus"
CODEX = "20260219_mini-v2.0.0_gpt-5-2-codex"
RUNS = (
    "20260217_mini-v2.0.0_claude-4-5-haiku-high",
    "20260217_mini-v2.0.0_claude-4-5-opus-high",
    "20260217_mini-v2.0.0_claude-4-5-sonnet-high",
    OPUS,
    "20260217_mini-v2.0.0_deepseek-3-2-high",
    "20260217_mini-v2.0.0_gemini-3-flash-high",
    "20260217_mini-v2.0.0_glm-5-high",
    "20260217_mini-v2.0.0_gpt-5-2-high",
    "20260217_mini-v2.0.0_gpt-5-mini",
    "20260217_mini-v2.0.0_kimi-k2-5-high",
    "20260217_mini-v2.0.0_minimax-2-5-high",
    CODEX,
    "20260226_mini-v2.0.0_gemini-3-pro-high",
)


def load():
    results = {}
    digest = sha256()
    for run in RUNS:
        with urlopen(f"{SOURCE}/{run}/_stats/resolved.json", timeout=30) as response:
            raw = response.read()
        digest.update(run.encode() + b"\0" + raw + b"\0")
        results[run] = json.loads(raw)
    if digest.hexdigest() != DIGEST or any(len(rows) != 500 for rows in results.values()):
        raise ValueError("Unexpected SWE-bench archive contents")
    return results


def compare(a, b):
    if a.keys() != b.keys():
        raise ValueError("Issue IDs differ")
    projects = defaultdict(Counter)
    for issue, left in a.items():
        right = b[issue]
        if type(left) is not bool or type(right) is not bool:
            raise ValueError(f"Non-boolean grade for {issue}")
        projects[issue.rsplit("-", 1)[0]][left, right] += 1
    counts = Counter()
    expected = Fraction()
    for rows in projects.values():
        counts.update(rows)
        neither = rows[False, False]
        misses_a = neither + rows[False, True]
        misses_b = neither + rows[True, False]
        expected += Fraction(misses_a * misses_b, rows.total())
    return counts, expected


def report(runs, first, second):
    counts, expected = compare(runs[first], runs[second])
    both, neither = counts[True, True], counts[False, False]
    left, right = counts[True, False], counts[False, True]
    target = "Improvement is impossible."
    if left and right:
        target = f"To improve, get at least {max(left, right) + 1} of {left + right} split outcomes right."
    excess = 0
    for a, b in combinations(runs.values(), 2):
        observed, reference = compare(a, b)
        excess += observed[False, False] > reference
    pairs = len(runs) * (len(runs) - 1) // 2
    return (
        f"{counts.total()} issues. Both {both}, first only {left}, second only {right}, neither {neither}.\n"
        f"Second resolved {right} of {neither + right} first-run misses. "
        f"First resolved {left} of {neither + left} second-run misses.\n"
        f"Best single run {both + max(left, right)}. Perfect selection {both + left + right}.\n"
        f"Expected joint misses under within-repository shuffling {float(expected):.1f}.\n"
        f"{target}\n"
        f"More joint misses than expected in {excess} of {pairs} pairs."
    )


def main():
    runs = load()
    print(f"First {OPUS}\nSecond {CODEX}\n")
    print(report(runs, OPUS, CODEX))
    without = {
        name: {k: v for k, v in grades.items() if not k.startswith("django__django-")}
        for name, grades in runs.items()
    }
    print("\nWithout Django")
    print(report(without, OPUS, CODEX))


if __name__ == "__main__":
    main()
