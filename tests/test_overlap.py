from fractions import Fraction

import pytest
from research.overlap.compare import compare, report


def test_matched_counts_and_within_repository_reference():
    # The first project has two misses each, the second has none.
    a = {"x__one-1": True, "x__one-2": False, "x__one-3": False, "y__two-4": True}
    b = {"y__two-4": True, "x__one-3": False, "x__one-1": False, "x__one-2": True}
    counts, expected = compare(a, b)
    assert counts == {(True, True): 1, (True, False): 1, (False, True): 1, (False, False): 1}
    assert expected == Fraction(4, 3)
    with pytest.raises(ValueError):
        compare(a, {**b, "z-1": True})
    with pytest.raises(ValueError):
        compare(a, {**b, "x__one-3": 0})


def test_report_requires_a_strict_win_and_counts_each_pair_once():
    ids = ["django__django-1", "x__one-2", "x__one-3", "x__one-4"]
    a = dict(zip(ids, [True, True, False, False], strict=True))
    b = dict(zip(ids, [False, False, True, False], strict=True))
    output = report({"a": a, "b": b, "c": a}, "a", "b")
    assert "3 of 3" in output
    assert "1 of 3 pairs" in output
    # No picker can strictly improve on identical outcomes.
    assert "impossible" in report({"a": a, "c": a}, "a", "c")


def test_command_checks_the_snapshot_and_repeats_without_django(monkeypatch, capsys):
    import json
    from hashlib import sha256
    from io import BytesIO

    from research.overlap import compare as study

    fixtures = {}
    digest = sha256()
    for name in study.RUNS:
        grades = {f"x__one-{i}": True for i in range(499)}
        grades["django__django-1"] = name == study.CODEX
        raw = json.dumps(grades).encode()
        fixtures[f"{study.SOURCE}/{name}/_stats/resolved.json"] = raw
        digest.update(name.encode() + b"\0" + raw + b"\0")
    monkeypatch.setattr(study, "urlopen", lambda url, timeout: BytesIO(fixtures[url]))
    monkeypatch.setattr(study, "DIGEST", digest.hexdigest())
    study.main()
    full, subset = capsys.readouterr().out.split("Without Django")
    assert "500 issues. Both 499, first only 0, second only 1, neither 0." in full
    assert "499 issues. Both 499, first only 0, second only 0, neither 0." in subset
    assert "0 of 78 pairs" in subset
    monkeypatch.setattr(study, "DIGEST", "mismatch")
    with pytest.raises(ValueError, match="archive"):
        study.main()
