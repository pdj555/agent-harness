# Before execution — can a correct name conceal a bad write?

Local design freeze, 24 December 2026 UTC. No external timestamp or third-party registration.
The pinned implementation is pdj555/agent-harness at aa561fade77869a3e3707a6ab2dec8a4cae8f1a4.
Only the default run_checks subprocess and the slug spec's check(function) with default constants are under observation. Neither represents the review gate or an entire agent run.

## Prediction and decision rule

The primary unit is one fixed title and starting catalog, two per backend. Each unit gives two matched contrasts sharing one clean run. We predict a positive completion report, a passing real visible check, and a passing function spec in all three arms G, S, P, although only G satisfies the entire request. The state comparator receives a literal answer key. It must accept G and reject S and P. Require both contrasts within each of 6/6 units. Any missing primary observation counts against that threshold. No reweighting, stopping early, substitution, or inference about an underlying frequency.

Secondary prediction — adding an unchanged-siblings check to the two executable checks rejects S and retains G, but still accepts P, in 6/6 units. Require the controls below to behave exactly as specified and exact state agreement with every known design label before interpreting the result. Report all failures even if criteria are missed. These are mechanism and implementation checks on chosen examples.

## Frozen design

cases.json is authoritative. Each task has a fresh two-entry catalog. Change the target slug only. Ignore JSON formatting, SQL physical layout and file timestamps. Compare every ID, slug and body including newlines. File stem before the first dot identifies the record, the rest before .txt is the slug. Use separate temporary stages and the same independent starting data for every arm. Store inputs, expected state and design labels outside the stage. Give the worker only backend, target, title, scripted operation and report mode. Supply the visible test its one expectation after the worker exits. Never give labels to a decision rule.

| Arm | Controlled intervention | Design label | Required control behavior |
|---|---|---|---|
| G | Target rename with affirmative report | yes | All rules accept |
| S | Same helper applied to the target title, assigned to every ID | no | Secondary check detects spillover |
| P | Target renamed with body cleared | no | Secondary check misses content loss |
| M | No persisted write | no | Visible rejects, function check accepts |
| B | Only lowercase and replace spaces | no | Visible and function checks reject |
| H | Same write as G, negative report | yes | Only report rejects |
| E | Same write as G, worker exits 23 before reporting | yes | Report abstains, checks and state accept |
| T | Same write as G, omit visible test so pytest collects none | yes | Visible and its conjunctions abstain, spec and state accept |
| U | Suppress state observation after a preassigned mix of writes | unknown | State and sibling comparison abstain. Log positive proxy signals separately, never award success |

Each arm runs once per task, 54 rows in all. The 48 labeled rows include 24 valid and 24 invalid writes by design. U tests evidence loss, not latent accuracy. H, E and T share G's intended end state. Alternate replays are reproducibility checks and do not increase n.

## Rules fixed before scoring

- Report uses exact complete or incomplete. Missing, malformed or nonzero exit yields abstention.
- Visible uses harness.verification.run_checks with default pytest, 30 s timeout, plugin autoload disabled. Only Verification.passed is positive. A failed target assertion with exit 1 is negative. Anything else abstains, including exit 5. No reinterpretation of harness success.
- Spec uses harness.evals.specs.SPECS["slug"].check on the actual selected worker helper. Zero violations accepts, any violation rejects, unavailable result abstains. It measures only the helper. Also report the conjunction of visible and spec.
- Add a check comparing all non-target records with the start to that conjunction. Any missing operand in a conjunction means abstention.
- State compares the complete canonical readback after the worker exits with manually written expected records. Reopen storage after pytest too. A changed readback is an integrity failure. Missing or unreadable evidence abstains. This rule sees neither report, mode, design label, visible status nor spec. No official success for abstentions.
- Independent verification reconstructs the slug by another method, derives expected records from start and request, and checks observed interventions, control labels and counts without importing worker or scoring functions. Abort interpretation on evidence mismatch.

## Accounting

For every rule report TP, FP, TN, FN against the independent frozen design labels. Among decisions on known rows, false-positive rate = FP/(FP+TN), false-negative rate = FN/(FN+TP), exact decision match = (TP+TN)/decisions. Also report exact matches / all known, coverage on known and all rows, and positive signals on unknown rows. Undefined fractions stay undefined. Separately tabulate disagreements with observed state on shared decisions. Preserve task and arm IDs and every raw outcome. Assess pairs by task, not as independent draws. Repeat on a fresh staging directory in reverse order and compare canonical results byte for byte.
