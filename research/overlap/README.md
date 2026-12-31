# How much can a second coding agent add?

## Analysis plan

Use the [SWE-bench Verified archive](https://github.com/SWE-bench/experiments/tree/df8439f99cfb3f0058bc71206bc294278fa68c65/evaluation/verified). Include every February 2026 directory matching `202602DD_mini-v2.0.0_*`. Require 13 runs with boolean grades for the same 500 issue IDs. Read only `_stats/resolved.json`. Count every false grade as unresolved, whatever the reason.

Start with Claude Opus 4.6 and ask how many of its misses GPT-5.2 Codex resolved. Report all four joint counts and the reverse comparison. A selector that could see the grades would take either success. A real selector must beat always taking the higher-scoring run. On issues where exactly one run succeeded, calculate the minimum correct choices to beat that baseline by one issue.

For comparison, randomly reassign one run's grades within each repository, preserving both runs' scores there. The exact expected count of joint misses in each repository is the product of its two miss counts divided by its issue count. Sum over repositories. Compare the observed and expected counts for all 78 unordered pairs and repeat without Django, the largest repository. The pairs reuse the same issues and runs.

This is a retrospective analysis. The grades were already public. The plan fixes the comparisons before computing the totals. No models or patches run here.
