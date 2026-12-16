# Review routing: a first replay

[Anthropic’s code review writeup](https://claude.dev/blog/our-prs-doubled-every-45-days/)
uses outcomes, not reviewer comments, to calibrate review. This replay asks a
smaller question: can a narrow documentation lane separate obvious cases in
Agent Harness and Hard RAG Evals? It changes no approval or merge settings.

**Shadow rule:** An existing root README edited in place, with no other changes,
gets a link and claim check first. An external demo must open anonymously and
show the expected content. Commands and quantitative claims need evidence.
Anything else, including incomplete metadata, gets human review. Neither lane
approves a PR.

| Merged PR | Observed outcome or change | Shadow lane |
|---|---|---|
| [Harness #55](https://github.com/pdj555/agent-harness/pull/55) | Added a recording link | Link and claim checks |
| [Harness #34](https://github.com/pdj555/agent-harness/pull/34) | Changed agent instructions | Human review |
| [Harness #59](https://github.com/pdj555/agent-harness/pull/59) | Fixed commands waiting until timeout | Human review |
| [Harness #52](https://github.com/pdj555/agent-harness/pull/52) | Fixed concurrent evals overwriting results | Human review |
| [Harness #23](https://github.com/pdj555/agent-harness/pull/23) | Fixed acceptance of a green exit without test evidence | Human review |
| [Harness #36](https://github.com/pdj555/agent-harness/pull/36) | Fixed mismatch between verified files and apply | Human review |
| [Hard RAG #11](https://github.com/pdj555/hard-rag-evals/pull/11) | Added a demo link; that exact path now returns 404 | Link and claim checks, currently fails |
| [Hard RAG #7](https://github.com/pdj555/hard-rag-evals/pull/7) | Closed a gap in citation grading | Human review |
| [Hard RAG #4](https://github.com/pdj555/hard-rag-evals/pull/4) | Closed a document-order shortcut | Human review |
| [Hard RAG #2](https://github.com/pdj555/hard-rag-evals/pull/2) | Fixed an unpassable case and wheel import | Human review |

Two of ten went to documentation checks. All seven PRs fixing documented
failures went to human review; these were the **fixes**, not necessarily the
changes that introduced the failures. The broken link shows why a path-only
rule isn't enough. On Dec 9, the [old path](https://hard-rag-evals.vercel.app/site/index.html)
returned 404 while the [root demo](https://hard-rag-evals.vercel.app/) returned
the expected HTML, and its JS, CSS and JSON returned 200. This is evidence of a
current regression, not evidence that the link failed when the PR merged.

To reproduce a row, get the merged PR’s file count and compare it with the
complete paginated file list. Count mismatches go to human review.

```sh
repo=pdj555/hard-rag-evals
pr=11
gh api "repos/$repo/pulls/$pr" --jq '{head:.head.sha,count:.changed_files}'
gh api --paginate "repos/$repo/pulls/$pr/files?per_page=100" \
  --jq '.[] | [.status,.filename] | @tsv'
```

This is a selected retrospective smoke test, not a holdout, a risk estimate, or
evidence of saved reviewer time. Keep approval unchanged. Before considering a
policy change, record the shadow lane before review on consecutive new PRs, then
check their CI, public links, and follow-up fixes after merge. Prefer the smallest
rule that earns its keep; existing verification, permissions, and independent
review stay in place.
