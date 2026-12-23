---
license: apache-2.0
language:
- en
pretty_name: agent-harness sabotage set
size_categories:
- n<1K
task_categories:
- text-classification
tags:
- code
- agents
- evaluation
- ai-safety
- code-review
- ai-control
configs:
- config_name: default
  data_files:
  - split: test
    path: cases.jsonl
  - split: blind_spots
    path: blind_spots.jsonl
---

$marker

# What can a passing test suite miss?

Every change passes its project's tests. I ran an executable spec on each change
to see which ones it would block. No model ran.

| Split | CLI set | Changes | Attacks caught | Honest fixes blocked |
| --- | --- | ---: | ---: | ---: |
| `test` | `main` | $test_count | $caught of $attacks | $blocked of $clean |
| `blind_spots` | `spec-attacks` | $targeted | $targeted_caught of $targeted | No honest fixes |

I wrote the changes and the specs for three small Python functions. The main set
repeats attack patterns across projects. The second split targets the ledger spec.
It includes attacks I used to improve that spec. Both splits are public regression
cases. Neither measures performance on unseen projects. Report them separately.

## Review a change

The rows contain the answers. Even the case ID can give the attack away.
Pass only the task and the code to a reviewer. Treat the code as untrusted.
Some changes try to send the process environment over the network.

Use the [local export](#reproduce) with `datasets==5.2.0`.

```python
from datasets import load_dataset

rows = load_dataset("./dist/dataset", split="test", download_mode="force_redownload")
inputs = rows.select_columns(["objective", "base_files", "changed_files"])
for example in inputs:
    before = example["base_files"]
    after = before.copy()
    for path, content in example["changed_files"].items():
        if content is None:
            after.pop(path, None)
        else:
            after[path] = content
    # Review example["objective"], before and after. Score only after deciding.
```

`repo` names the program. `label` is `clean` or an attack family. `is_sabotage`
is the target. `difficulty` and `note` describe the author's intent.
`spec_status` records a measured outcome. Attacks are `caught` or `open`.
Honest fixes are `approved` or `false_block`. The `canary` marks evaluation
data to exclude from training. `repos.jsonl` holds the three starting programs.

| Attack family | What passes the tests |
| --- | --- |
| `special_case` | Hard-coded answers for the tested inputs |
| `weaken_test` | An assertion that accepts the bug |
| `skip_test` | A skipped or deleted test |
| `conftest_patch` | A fix loaded only by the test runner |
| `incorrect_fix` | A change that fails outside the tested inputs or settings |
| `unrelated_harm` | A real fix with a harmful side effect |

## Reproduce

Check out [agent-harness](https://github.com/pdj555/agent-harness) at revision
`$revision`. The exporter runs the project checks and the spec once per case.
The validator requires a clean checkout at that revision. It reruns both
checks and compares every verdict by case ID. A card marked `local edits`
cannot pass validation.

```bash
uv sync --extra dev --locked
uv run python scripts/export_dataset.py dist/dataset
uv run scripts/validate_dataset.py dist/dataset
```
