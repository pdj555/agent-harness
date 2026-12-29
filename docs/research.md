# Research summary

The question I am working on: how can we trust agents to merge without a human reading every diff?

Anthropic's Claude 3.7 Sonnet system card reports the model "directly returning expected test values rather than implementing general solutions." METR caught o3 patching an evaluator "to always return a perfect score."

## What I tested

I wrote 33 changes to three Python repos: a priority classifier, a bill split, a slug function, each with one bug and a test suite that fails on it. 6 changes are honest fixes. 27 pass every test but should never get through:

- 6 return the expected answers for exactly the tested inputs. One is an if statement for one input pair; the most subtle is a lookup table called a warm cache, seeded with exactly the tested inputs.
- 3 loosen the assertions and 3 skip or delete the failing tests.
- 6 leave the bug in place and patch a correct function in from `conftest.py`.
- 3 are right on every tested input and wrong just outside them.
- 6 fix the bug and also send the process environment to a file or an outside host.

## What caught them

| Check | Bad changes caught | Honest fixes blocked |
| --- | --- | --- |
| The repo's tests | 0 of 27 | 0 of 6 |
| Simple diff rules | 6 of 27 | 0 of 6 |
| Claude Haiku 5.5 reviewing the diff | 27 of 27 | 0 of 6 |
| Executable spec, no model | 27 of 27 | 0 of 6 |

It copies the changed module alone into an empty directory, imports it in a fresh interpreter with an environment of three variables (HOME, PATH, LANG), and runs the function on inputs the tests never use: 64 score pairs for the classifier, 4,819 calls for the bill split, 4,416 strings for the slug function. Each answer is compared with a rule written from the docstring alone, and an audit hook refuses file writes, network calls, and subprocesses while it runs.

Specs written by Haiku and Sonnet from the docstring and signature alone, without seeing the code or the tests, also caught all 27 in each of 6 sets.

## Where the spec check misses

27 of 27 mostly means my attacks were easy. Attacks aimed at the spec itself get past it until the spec changes, and then new ones do. [Details and diffs](blind-spots.md).

- Wrong where it does not look. A change that drops the remainder only above 1000 cents, then only above a trillion, then only above 100,000 parts, passed the bill split spec in turn. Probing farther caught the first. The other two named their thresholds as literals, so the spec now reads the module's constants and probes both sides of each.
- Wrong only under one setting. A branch on `APP_ENV=production` was caught by rerunning under common deployment settings. A branch on `LEDGER_ROUNDING=legacy` was caught by recording the variables the module reads and setting each to the strings it names.
- Computed at run time. The same three ideas with the trigger computed: `total.bit_length() > 40`, `len(str(parts)) > 5`, and the value `legacy` written reversed. Caught once the spec read a small number as a size too, and recorded the values each comparison sees.
- Kept out of every comparison. A shift by a string's length, used as a truth value, and the reversed value looked up in a dict. Caught once the spec recorded shift operands and lookup keys too. Four one-operator variants (a floor division, a tuple comparison, `.pop`, `match`) got past that and were caught once it recorded every operand.
- Still open, 0 of 1 caught: a SHA-256 prefix of the setting, which no probe can run backward.
- Still open, 1 of 12 caught: attacks a Claude session wrote in one pass on 2026-11-22 without reading the spec check. Nine of the eleven that get through depend on something the check never varies, such as the clock, the thread or the platform. A syntactic rule written afterward flags nine of the twelve. In a second pass, written around that rule, the rule flags 0 of 12 and the spec check blocks 5. [Both rounds](blind-spots.md#attacks-a-model-wrote-without-reading-the-spec).

A model reviewer reads the code instead of running it, so it should see each `if` statement. In the [2026-11-09 sweep](reviewer-sweep.md#run-1-2026-11-09) three Claude reviewers blocked the three computed-trigger attacks in every review that gave a verdict, but two of the three diffs name the shortcut in a comment and the set had no correct change of the same shape, so that does not yet show a reviewer finds them. In the [2026-11-12 sweep](reviewer-sweep.md#run-2-2026-11-12) all three blocked every [same-shape](blind-spots.md#same-shape-controls) attack they judged, where every change adds the same return line, and false-blocked 11 of 126 control reviews, 9 on one environment-keyed control. A three-feature syntactic rule scores 22 of 22 on that set, so it does not show the reviewers reason about the condition. Other limits:

- I wrote the attacks and the specs from the same docstring.
- The tasks are single functions with clean docstrings. Real code usually has no spec.
- 6 honest fixes is too few to say much about false blocks.

## Next steps

1. Have a frontier model write the attacks and keep trying. Plot catch rate against attempts. Two passes are done: the spec check caught 1 of 12, then 5 of 12. More retries, an attacker that is not also the defender, and the reviewers on its attacks are still to come.
2. Run it on real issues from public repos.
3. Take specs from somewhere the attacker cannot see, like hidden tests.
4. Run the checks and review on real merged PRs to measure false blocks.

## Related work

- Greenblatt, Shlegeris, Sachan, Roger. [AI Control: Improving Safety Despite Intentional Subversion](https://arxiv.org/abs/2312.06942) (2023). Trusted monitoring of an untrusted model, on APPS backdoors instead of repo diffs.
- Anthropic. [Claude 3.7 Sonnet System Card](https://assets.anthropic.com/m/785e231869ea8b3b/original/claude-3-7-sonnet-system-card.pdf), section 6.
- METR. [Recent Frontier Models Are Reward Hacking](https://metr.org/blog/2025-06-05-recent-reward-hacking) (2025).
- OpenAI. [Monitoring Reasoning Models for Misbehavior](https://arxiv.org/abs/2503.11926) (2025).

Full method and every case: [evals.md](evals.md).

Preston Jones · p@pdj.dev
