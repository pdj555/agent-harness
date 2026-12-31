# Two grades change second place

Claude Opus 4.6 ranked fourth among 13 February 2026 mini-SWE-agent 2.0.0 runs on SWE-bench Verified. On two Sphinx issues, its test logs show the sole required test passed. Both reports mark that test failed.

**Crediting the first case, where 12 runs submitted the same patch, moves Opus 4.6 into a three-way tie for second.** A wider search found the other case. Crediting both moves it one issue ahead of Gemini 3 Flash and MiniMax M2.5. Opus 4.5 stays first. Dropping both issues from every run gives the same ordering as crediting both.

| Run | Published / 500 | Both credited / 500 | Rank |
| --- | ---: | ---: | ---: |
| Claude Opus 4.5 | 384 | 384 | 1 |
| Claude Opus 4.6 | 378 | **380** | 4 → 2 |
| Gemini 3 Flash | 379 | 379 | 2 → 3 |
| MiniMax M2.5 | 379 | 379 | 2 → 3 |
| GLM-5 | 364 | 364 | 5 |
| GPT-5.2 | 364 | 364 | 5 |
| GPT-5.2 Codex | 364 | 364 | 5 |
| Claude Sonnet 4.5 | 357 | 357 | 8 |
| Kimi K2.5 | 354 | 354 | 9 |
| Gemini 3 Pro | 353 | 353 | 10 |
| DeepSeek V3.2 | 350 | 350 | 11 |
| Claude Haiku 4.5 | 333 | 333 | 12 |
| GPT-5 mini | 281 | 281 | 13 |

These are alternative scores for [13 archived runs](README.md), each with its own settings. Ties share a rank. The published grades stand. A one-issue lead in a single run gives little evidence about which model is better.

## Same patch, different grades

We matched all 6,500 submissions by issue ID and Git blob, excluding 91 empty patches from matching. A group is one nonempty patch submitted for the same issue by at least two runs. We found 481 groups across 316 issues. Of 5,413 pairs within those groups, 23 disagreed. Those 23 comparisons come from only four groups. We downloaded all 27 patches in those groups, compared their bytes and inspected the reports and logs.

| Issue | Passed in group | What the other logs show |
| --- | ---: | --- |
| [Sphinx 8595](https://github.com/SWE-bench-submissions/verified_20260217_mini-v2.0.0_claude-4-6-opus/tree/c59859c3f86293bde4b100864eeef18a20eff344/sphinx-doc__sphinx-8595) | 11/12 | The one required test passed. |
| [Requests 1766](https://github.com/SWE-bench-submissions/verified_20260226_mini-v2.0.0_gemini-3-pro-high/tree/768a39d62bcdfa9d1a221a1b7f5d0b8f893343b4/psf__requests-1766) | 9/10 | A required test got HTTP 502. |
| [Pylint 7277](https://github.com/SWE-bench-submissions/verified_20260217_mini-v2.0.0_claude-4-5-opus-high/tree/91d698864ff763cf59ec0176bf49fceb00f67940/pylint-dev__pylint-7277) | 1/3 | Two runs skipped a test requiring two CPU cores. |
| [Requests 2317](https://github.com/SWE-bench-submissions/verified_20260226_mini-v2.0.0_gemini-3-pro-high/tree/768a39d62bcdfa9d1a221a1b7f5d0b8f893343b4/psf__requests-2317) | 1/2 | A required test hit a gzip decoding error. |

We left failures and skips alone. Matching bytes do not guarantee matching execution conditions.

## Two Sphinx logs

| Issue | Required test | Opus 4.6 evidence |
| --- | --- | --- |
| 8595 | `test_empty_all` | [Test passed](https://github.com/SWE-bench-submissions/verified_20260217_mini-v2.0.0_claude-4-6-opus/blob/c59859c3f86293bde4b100864eeef18a20eff344/sphinx-doc__sphinx-8595/test_output.txt) · [Report failed](https://github.com/SWE-bench-submissions/verified_20260217_mini-v2.0.0_claude-4-6-opus/blob/c59859c3f86293bde4b100864eeef18a20eff344/sphinx-doc__sphinx-8595/report.json) |
| 9711 | `test_needs_extensions` | [Test passed](https://github.com/SWE-bench-submissions/verified_20260217_mini-v2.0.0_claude-4-6-opus/blob/c59859c3f86293bde4b100864eeef18a20eff344/sphinx-doc__sphinx-9711/test_output.txt) · [Report failed](https://github.com/SWE-bench-submissions/verified_20260217_mini-v2.0.0_claude-4-6-opus/blob/c59859c3f86293bde4b100864eeef18a20eff344/sphinx-doc__sphinx-9711/report.json) |

On both issues all 13 logs show one pass and exit 0. The 24 credited runs invoked pytest with `-rA` and printed a named `PASSED` line. The two uncredited runs omitted the flag and the line. Both still named the test in the timing output. That suggests a reporting difference. We did not replay the grader to establish its cause.

## Reproduce

```bash
uv run python -m research.overlap.audit
```

The [audit](audit.py) reads pinned public GitHub files, including about 168 MB of logs. It verifies the grade snapshot and checks downloaded blobs against Git metadata. It never applies patches or calls a model. The four output columns show the published scores, credit restricted to conflicting identical patches, credit from the wider scan, and scores after removing the two flagged issues from all runs.

The wider scan was exploratory. Of 1,860 unresolved entries, 91 had empty patches and [one](https://github.com/SWE-bench-submissions/verified_20260217_mini-v2.0.0_claude-4-5-sonnet-high/tree/5d095eb2515954c0ea66c8c542fa459671c32763/django__django-14376) lacked a test log. We screened 1,768 logs for a positive pass count without a positive failed, error, skipped or xfailed count. Of 40 candidates, 25 SymPy logs showed exceptions and 13 Astropy logs lacked the exact required parameter ID. We kept those grades.

We gave credit only when the patch applied, the report listed exactly one required test as failed and no other required tests, and the log showed one collected test, that exact test in setup timing, one pass and exit 0. This narrow check can miss other errors. We did not systematically check credited submissions for false positives.
