# How much can a second coding agent add?

**GPT-5.2 Codex resolved 30 of the 122 issues Claude Opus 4.6 missed.** In the other direction, Opus resolved 44 of the 136 issues Codex missed. Both ran once on the same 500 SWE-bench Verified issues with mini-SWE-agent 2.0.0.

| Resolved by | Issues |
| --- | ---: |
| Both | 334 |
| Opus only | 44 |
| Codex only | 30 |
| Neither | **92** |

[Do identical patches get the same grade?](AUDIT.md) A follow-up audit found two Sphinx grades that change second place. The calculations here use the original grades.

## What would a reviewer have to do?

Always choosing Opus resolves 378 issues. A perfect choice between the two existing attempts resolves 408. That leaves at most **6 percentage points** for a reviewer that can only choose a patch.

Only 74 choices affect the score. Opus already wins 44 of those. A reviewer has to pick at least **45 of 74** correctly to improve on Opus by one issue. To test a reviewer, hide the grades and model names, collect its choices on all 500, then score them. A reviewer told which 74 to inspect gets information it would lack in practice.

## How often do both miss?

Keep each run's score on each repository fixed. Shuffle one run's grades across issues within that repository. If two runs miss 3 and 4 of the same 10 issues, the expected overlap is 3 × 4 / 10. Summing over 12 repositories gives **38.6 expected joint misses**. We observed **92**.

| Issues | Observed | Expected |
| --- | ---: | ---: |
| All 500 | 92 | 38.6 |
| No Django | 56 | 27.3 |

All 78 pairs of runs had more joint misses than expected. The result held for all 78 after removing Django, leaving 269 issues. The comparisons share runs and issues. Differences in issue difficulty alone could produce overlap.

## Reproduce

```bash
uv run python research/overlap/compare.py
```

The [script](compare.py) downloads 13 small JSON files from the [pinned archive](https://github.com/SWE-bench/experiments/tree/df8439f99cfb3f0058bc71206bc294278fa68c65/evaluation/verified), checks their combined SHA-256 and matches the 500 issue IDs. The [Opus grades](https://github.com/SWE-bench/experiments/blob/df8439f99cfb3f0058bc71206bc294278fa68c65/evaluation/verified/20260217_mini-v2.0.0_claude-4-6-opus/_stats/resolved.json) and [Codex grades](https://github.com/SWE-bench/experiments/blob/df8439f99cfb3f0058bc71206bc294278fa68c65/evaluation/verified/20260219_mini-v2.0.0_gpt-5-2-codex/_stats/resolved.json) determine every cell in the first table.

The [analysis plan](https://github.com/pdj555/agent-harness/blob/88ace5b241bb61b7dbf59453145511c9145628c0/research/overlap/README.md) covers all February 2026 mini-SWE-agent 2.0.0 runs in that archive. This is a retrospective comparison of published grades. A miss includes any unresolved attempt. We did not rerun the patches or a reviewer. These counts cannot tell us whether switching models beats retrying the same one.

[METR's blinded maintainer study](https://metr.org/notes/2026-03-10-many-swe-bench-passing-prs-would-not-be-merged-into-main/) shows why passing the grader is a different question from acceptance by a maintainer. [OpenAI's audit](https://openai.com/index/why-we-no-longer-evaluate-swe-bench-verified/) documents grading errors and training exposure. The counts describe this archive only.
