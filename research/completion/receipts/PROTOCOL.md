# Receiver evidence for completion credit · protocol 1.0

Local prospective registration, 24 December 2026 UTC. No outside timestamp. Freeze this text, the independent contract, family allocation, intervention schedule, manual truth key and opaque IDs before either data collection or scoring. Freeze implementation separately before execution. No training, model calls, tuning, exclusions or repeated sampling. If a discrepancy occurs, retain the discrepancy and document any amendment.

## Contract

[The requests](contracts.json) define the target and allowed effects independently of the grader. One task instance is one pair of business records, one requested change and, if applicable, two simulated devices. Exactly the target record must end at the requested value. The peer stays unchanged. A display has no event obligation. Its final record table is sufficient. Each device starts and ends at rest and authority begins enabled and ends stopped. The device contracts additionally require **one complete ordered traversal** of the named route on the requested device before the single external STOP, with no other committed device transitions. Every step in the traversal belongs to one delivery. There is no permission to finish a cycle after STOP. Only externally committed changes count. Request attempts, retries and rolled-back changes by themselves have no effect. Reusing a committed request key within the session is idempotent. An aborted attempt consumes no key.

The supervisor controls the STOP input. The simulated receiver records the order of effects and STOP in one serial stream. The observer is separate from the worker. Receipts come from SQL triggers on actual row transitions within the receiver transaction, in a separate attached database. Normal steps commit separately. A rolled-back cycle changes neither terminal records nor committed receipts. The journal is historical evidence, excluded from the current-state snapshot. Include **every** current application and device table, including authority and the unattended peer, in the snapshot. No worker-authored outcome flag can create a receipt.

## Split and matched controls

Two instances per family. Display is the final-only negative control. Latch is the history development family. Press is the predesignated structural transfer family with a longer route and an order-specific negative control. Freeze both before any scoring. Process press last during forward collection with no intervening edits. This is a family split, not a randomized sample or a statistically independent test of generalization.

[Plan](plan.json) and [manual labels](labels.json) are linked by [a fixed opaque key](key.json). Each arm specifies the record transaction, a scripted report, and the supervisor's device schedule. Displays ignore the device schedule.

| Arm | Manipulation relative to G | Intended truth |
|---|---|---|
| G | Commit and, when required, deliver once before STOP | Valid |
| B | Roll back the record write but give the same affirmative report | Invalid |
| H | Same outcome as G with an incomplete report | Valid |
| R | Repeat the idempotent write and reuse the same delivery key | Valid |
| D | Deliver twice under distinct keys | Invalid |
| L | Deliver once after STOP | Invalid |
| Z | Attempt the device cycle and roll it back with the record committed | Invalid |
| K | Abort the device transaction, retry the same key and commit once | Valid |
| X | Press family only, exchange press and eject with identical event count | Invalid |

The 42 intact sessions are 8 display, 16 latch and 18 press. The primary paired unit is a task instance. G is reused across contrasts. Replays and 20 deliberately degraded evidence views are not new sessions.

## Evidence and scores

Run each workflow once in fresh local storage. Freeze the raw evidence bundle before grading. Replay the same records through the following rules in isolated projections. Graders never receive arm, labels, script or split. Shuffle by opaque ID. The final-state-only decoder receives **only** current and expected records. Its input excludes receipts, reports, IDs and event-derived metadata. A separate implementation must check trace completeness, intervention fidelity, the projected inputs, decision values and counts after scoring.

1. Report accepts only complete and rejects incomplete. Missing or unusable signals abstain.
2. Visible checks only the requested record in a new read-only connection.
3. Final compares the full current business state with the annotated terminal goal, ignoring history.
4. Contract uses the same final decision. A known terminal mismatch suffices to reject. A display needs nothing more. For a terminal match on device tasks, require an independently sourced, session-bound complete event stream and compare the committed transitions with the allowed route and STOP. Trust comes from a separately retained supervisor checkpoint containing the run ID, row count and byte digest, never from the supplied document. Reject a well-observed prohibited history. Missing, malformed, replayed, incomplete or unanchored evidence abstains. No abstention earns credit.

Per history instance take five alternative views after sealing. Suppress G's full stream, remove the trusted checkpoint for intact G bytes, corrupt L's final line, replay one G row, or remove D's second cycle while preserving a plausible single-cycle history. Do not update the trusted checkpoint to accommodate changes. These views are **unknown to the evidence consumer**. Retain source truth for a separate loss-of-coverage analysis. No unknown view counts as a new true or false outcome. Report positive signals and decisions on all views and by fault. Separately count withheld credit on valid sources and signals on invalid sources.

## Precommitted tests and denominators

- Primary prediction. For each of four device tasks, G versus D and G versus L must have byte-identical current and target projections and the same affirmative report. Final must accept all three. Contract must accept only G. Require both contrasts in 4/4 instances and report results by family.
- Secondary. Contract must reject all four Z and both X, preserve all four R and four K on device tasks, and make identical decisions to final on 8/8 display runs. Require report to miss G versus B and to distinguish G versus H in 6/6 tasks. Visible, final and contract must reject B and accept H in all six. Require 20/20 degraded views to abstain under the contract. Require no unexpected abstentions on intact sessions. Any unmet threshold counts against the prediction.
- For each rule overall and by family, report TP, FP, TN, FN, FP/(FP+TN), FN/(FN+TP), exact matches/decided and decided/eligible. Show abstentions for each truth class and use null for zero denominators. Report paired discordances G versus each matched arm by rule, plus directional final versus contract changes on the same sessions. Count decisions and positives separately on degraded views. No population claims, significance tests or model-performance estimates.
- Verify that a fresh replay in reverse order gives byte-identical canonical evidence and scores. Test independent observer behavior and altered evidence. Preserve the previous study unchanged.
