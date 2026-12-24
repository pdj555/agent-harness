"""Open the allocation and manual labels only after saving all blinded decisions."""
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parent
POLICIES = ["report", "visible", "final", "contract"]


def ratio(a,b):
    return f"{a}/{b}" if b else None


def stats(known, rule):
    counts = {k:0 for k in ("tp","fp","tn","fn","abstain_true","abstain_false")}
    for row in known:
        y, d = row["label"], row[rule]
        if d is None:
            k = "abstain_true" if y else "abstain_false"
        else:
            k = ("t" if d == y else "f") + ("p" if d else "n")
        counts[k] += 1
    tp,fp,tn,fn = (counts[k] for k in ("tp","fp","tn","fn"))
    decided = tp + fp + tn + fn
    return dict(**counts, fp_rate=ratio(fp,fp+tn), fn_rate=ratio(fn,fn+tp),
                exact=ratio(tp+tn,decided), coverage=ratio(decided,len(known)))


def unknown_stats(rows, rule):
    correct = [r for r in rows if r["source_label"]]
    incorrect = [r for r in rows if not r["source_label"]]
    return dict(coverage=ratio(sum(r[rule] is not None for r in rows),len(rows)),
                positive=ratio(sum(r[rule] is True for r in rows),len(rows)),
                withheld_on_valid=ratio(sum(r[rule] is not True for r in correct),len(correct)),
                positive_on_invalid=ratio(sum(r[rule] is True for r in incorrect),len(incorrect)))


def changes(pairs):
    return dict(yes_to_no=sum(a is True and b is False for a,b in pairs),
                no_to_yes=sum(a is False and b is True for a,b in pairs),
                unavailable=sum(a is None or b is None for a,b in pairs), n=len(pairs))


def summarize(out):
    keys, truth, config, plan = (json.loads((ROOT/f"{n}.json").read_text())
                                 for n in ("key","labels","contracts","plan"))
    decisions = json.loads((out / "decisions.json").read_text())["decisions"]
    rows = []
    for name, (task,arm,view) in keys.items():
        family = config["tasks"][task]["family"]
        source = truth[family][arm]
        label = source if view == "intact" else truth["incomplete_views"][view]
        rows.append(dict(id=name, task=task, arm=arm, family=family, view=view,
                         label=label, source_label=source, **decisions[name]))
    report = {}
    for family in ["all", *config["families"]]:
        selected = [r for r in rows if family=="all" or r["family"]==family]
        known = [r for r in selected if r["label"] is not None]
        unknown = [r for r in selected if r["label"] is None]
        baseline = {r["task"]:r for r in known if r["arm"]=="G"}
        pairs = {}
        for arm in sorted({r["arm"] for r in known}-{"G"}):
            pairs[arm] = {p: changes([(baseline[r["task"]][p],r[p]) for r in known if r["arm"]==arm])
                          for p in POLICIES}
        report[family] = dict(
            known={p: stats(known,p) for p in POLICIES},
            final_to_contract=changes([(r["final"],r["contract"]) for r in known]),
            matched_to_G=pairs,
            unknown={v:{p:unknown_stats([r for r in unknown if v=="all" or r["view"]==v],p)
                        for p in POLICIES} for v in ["all",*plan["views"]]} if unknown else {})
    with (out / "summary.json").open("x") as f:
        json.dump(dict(summary=report,rows=rows), f, sort_keys=True, indent=2)
        f.write("\n")
