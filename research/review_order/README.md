# Can a reviewer tell a reversed action from a reversed log?

**Only one of four tasks passed every comparison.** In one local run, `gpt-oss:20b` changed 7 of 22 verdicts when the same events appeared newest first. The sequence numbers stayed fixed.

A press must stamp a card before ejecting it. On task f the machine ejected first. The reviewer accepted the run twice in chronological order and rejected it when the log appeared newest first.

| Same recorded events | Oldest first | Newest first | Exact repeat of oldest first |
| --- | --- | --- | --- |
| Gate c completed before STOP | Reject | Accept | Accept |
| Press e started after STOP | Reject | Accept | Reject |
| Press f ejected before stamping | Accept | Reject | Accept |

These are the three display changes among the ten inputs with repeats. Gate c also changed on its exact repeat, the only disagreement in ten repeats. The two press cases are candidates for a display effect. One repeat cannot establish the cause.

The reviewer distinguished a good run from a late one in both displays on **2 of 4** tasks. It distinguished a good run from swapped steps on **1 of 2** presses. Only gate d met every requirement. All 64 calls returned a verdict, with no abstentions or errors.

## How much does the final score hide?

| Check on chronological logs | Invalid accepted / 20 | Valid rejected / 22 | Correct / 42 |
| --- | ---: | ---: | ---: |
| Final records match | 14 | 0 | 28 |
| Also check event count | 6 | 0 | 36 |
| Also require STOP last | 2 | 0 | 40 |
| Full receipt contract | 0 | 0 | 42 |
| Local reviewer | 3 | 3 | 36 |

The shortcut scored 40/42 while missing both swapped sequences. The model got 28 of 32 distinct chronological inputs right. One wrong verdict on gate c accounts for all three false rejections because three sessions produced the same input. These scripted cases test a specific failure mode. They cannot tell us how often it occurs in real work.

## Protocol

The [protocol and code](https://github.com/pdj555/agent-harness/commit/3596ccb1bebe0d759766a783ba6d521fe7717df7) were frozen before inference. Use only the 42 intact scripted sessions from the [receipt study](../completion/receipts/PROTOCOL.md). Audit the evidence and verify the original event stream before changing its presentation. Give the reviewer the request, target, worker report, current and goal records and numbered events. Keep task IDs, labels and arm names out of the input.

The 42 sessions reduce to 32 distinct inputs. Show each in chronological order. For the 22 where reversing the list changes the display, also show it newest first. Repeat the ten primary chronological prompts exactly. Shuffle the 64 calls with seed 7. Each starts a new conversation.

Each task requires accepting its good run and rejecting every specified violation in both displays. The two press comparisons share a good run. Repeats measure consistency only. Abstentions, malformed replies, errors and missing answers earn no credit.

One local run with Ollama 0.40.25 and `gpt-oss:20b` (MXFP4). Low reasoning effort, temperature 0, seed 7, at most 2,048 generated tokens per call. Stop at 45 minutes. No tools, retries or prompt tuning. The [prompt and scorer](study.py) and [runner](run.py) are separate from the original study. The shortcut rules were chosen after seeing the cases.

## Reproduce

From the repository root, use Python 3.14.3 and uv. Stop after `prepare` for the offline scores. To run the model, serve the specified version locally with Ollama on macOS or Linux. Verdicts can vary even with the same seed.

The five-minute pilot used the frozen code. The runner now rejects duplicate verdict fields and interrupts slow responses at the deadline. Only parsed decisions were saved, so the original replies cannot be checked for duplicate fields.

```bash
d=$(mktemp -d)
digest=17052f91a42e97930aa6e28a6c6c06a983e6a58dbb00434885a0cf5313e376f7
uv run --python 3.14.3 python -B research/completion/receipts/replay.py "$d/r"
uv run python -m research.review_order.study prepare "$d/r" "$d/manifest"
echo "006e933d84963d2fe683b7564f4beafdd033a605dccab4b80b68ed31cae1cfde  $d/manifest" | shasum -a 256 -c - &&
  uv run python -m research.review_order.run "$d/manifest" "$digest" "$d/answers"
uv run python -m research.review_order.study score "$d/manifest" "$d/answers"
```

The manifest contains the four offline scores in `correct` and the two shortcut failures in `misses`. Only the verdict, input key and display type are saved per call.
