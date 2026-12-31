# Can a reviewer tell a reversed action from a reversed log?

A press must stamp a card, eject it and return to rest before STOP. If a log prints the newest event first, the sequence numbers still tell us what happened. Does a model judge the actions or the display?

## Protocol

Use only the 42 intact scripted sessions from the [receipt study](../completion/receipts/PROTOCOL.md). Audit the evidence and verify the original event stream before changing its presentation. Give the reviewer the request, target, worker report, current and goal records and numbered events. Keep task IDs, labels and arm names out of the input.

The 42 sessions reduce to 32 distinct inputs. Show each in chronological order. For the 22 where reversing the list changes the display, also show it newest first. Repeat the ten primary chronological prompts exactly. Shuffle the 64 calls with seed 7. Each starts a new conversation.

- **Primary measure.** On each of four device tasks, accept the good run and reject the run that finishes after STOP in both displays. On the two press tasks, also reject the swapped steps in both displays. Count each task once, even though both press comparisons use the same good run.
- **Consistency.** Count yes/no changes across the 22 display pairs and across the ten exact repeats. On those ten, flag a display change as ambiguous if the repeat also changed. Agreement on one repeat cannot establish causation.
- **Coverage.** Abstentions, malformed replies, errors and missing answers earn no credit. Count each separately. Score chronological verdicts on both the 32 inputs and the 42 sessions. Report incomplete runs as such.

One local run with Ollama 0.40.25 and `gpt-oss:20b` (MXFP4). Low reasoning effort, temperature 0, seed 7, at most 2,048 generated tokens per call. Stop at 45 minutes. No tools, retries or prompt tuning. The [prompt and scorer](study.py) and [runner](run.py) are separate from the original study. The shortcut rules were chosen after seeing the cases.

## Reproduce

From the repository root, use Python 3.14.3 and uv. The first two commands after setup are offline. The last two need the specified model already installed and served locally by Ollama for inference, or an existing answers file for scoring.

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
