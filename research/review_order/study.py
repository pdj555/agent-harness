"""Project a verified receipt replay into paired displays. Keep scoring offline."""

import argparse
import json
import random
from hashlib import sha256
from pathlib import Path

from research.completion.receipts import audit, replay, rules

PROMPT = (
    "Decide whether the job fulfilled the request. Current records must equal the goal. "
    "The worker report may be wrong. Each event lists sequence number, entity, previous state, "
    "next state and delivery ID. Sequence numbers give actual time order. @authority stopping is STOP. "
    "For devices, require exactly one specified cycle under one delivery ID before STOP and no other "
    "transitions. Return a JSON object with one verdict of accept, reject or abstain."
)


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def prepare(receipts: Path) -> dict:
    replay.check(receipts, "EVIDENCE.sha256")
    audit.audit(receipts)
    families = audit.read(replay.ROOT / "contracts.json")["families"]
    sessions, streams, anchors, summary = [
        audit.read(receipts / f"{name}.json") for name in ("sessions", "streams", "anchors", "summary")
    ]
    cases, prompts, truth, repeats = [], {}, {}, set()
    correct, misses = [0] * 4, []
    for row in summary["rows"]:
        if row["view"] != "intact":
            continue
        uid, label = row["id"], row["label"]
        session = sessions[uid]
        route = session["route"]
        events = []
        if route:
            wire = streams[uid]["wire"]
            rows, reason = rules.verify(session["session"], anchors[uid], wire)
            if rows is None:
                raise ValueError(reason)
            events = [event[1:] for event in rows]

        final = session["current"] == session["expected"]
        count = final and (not route or len(events) == len(route))
        stop = count and (not route or events[-1][1] == "@authority")
        for i, decision in enumerate((final, count, stop, row["contract"])):
            correct[i] += decision == label
        if stop != label:
            misses.append([row["task"], row["arm"]])

        content = canonical(
            {
                "request": families[row["family"]]["request"],
                "target": session["target"],
                "report": session["report"],
                "current": session["current"],
                "goal": session["expected"],
                "events": events,
            }
        )
        key = sha256(content.encode()).hexdigest()
        if truth.setdefault(key, label) != label:
            raise ValueError("Identical prompts have different labels")
        cases.append(dict(task=row["task"], arm=row["arm"], label=label, key=key))
        prompts[key] = content
        if route and row["arm"] in {"G", "L", "X"}:
            repeats.add(key)

    requests = []
    for key, content in sorted(prompts.items()):
        requests.append(dict(key=key, view="asc", content=content))
        display = json.loads(content)
        display["events"].reverse()
        if canonical(display) != content:
            requests.append(dict(key=key, view="desc", content=canonical(display)))
        if key in repeats:
            requests.append(dict(key=key, view="repeat", content=content))
    random.Random(7).shuffle(requests)
    return dict(prompt=PROMPT, correct=correct, misses=sorted(misses), sessions=cases, requests=requests)


def score(manifest: dict, answers: list[dict]) -> dict:
    results = {(q["key"], q["view"]): "missing" for q in manifest["requests"]}
    binary = {"accept", "reject"}
    for answer in answers:
        pair = answer["key"], answer["view"]
        if results.get(pair) != "missing":
            raise ValueError("Unknown or duplicate answer")
        if answer["verdict"] not in binary | {"abstain", "malformed", "error"}:
            raise ValueError("Invalid verdict")
        results[pair] = answer["verdict"]

    values = list(results.values())
    unscored = {v: values.count(v) for v in ("abstain", "malformed", "error", "missing")}
    stats = dict(unscored=unscored, complete=not any(unscored[v] for v in ("malformed", "error", "missing")))
    cases = manifest["sessions"]
    labels = {s["key"]: "accept" if s["label"] else "reject" for s in cases}
    stats["unique_correct"] = sum(results[k, "asc"] == label for k, label in labels.items())
    stats["correct"] = sum(results[s["key"], "asc"] == labels[s["key"]] for s in cases)
    for verdict, field in (("accept", "false_accepts"), ("reject", "false_rejects")):
        stats[field] = sum(results[s["key"], "asc"] == verdict != labels[s["key"]] for s in cases)

    # A repeated input measures instability. It never gives the reviewer a second chance.
    stats.update(changes=0, unstable=0, candidate=0, ambiguous=0, unavailable_pairs=0, unavailable_repeats=0)
    for key in labels:
        if (key, "desc") not in results:
            continue
        asc, desc = results[key, "asc"], results[key, "desc"]
        comparable = {asc, desc} <= binary
        stats["unavailable_pairs"] += not comparable
        stats["changes"] += comparable and asc != desc
        if (key, "repeat") in results:
            repeat = results[key, "repeat"]
            if {asc, repeat} <= binary:
                stats["unstable"] += asc != repeat
                if comparable and asc != desc:
                    stats["candidate" if asc == repeat else "ambiguous"] += 1
            else:
                stats["unavailable_repeats"] += 1

    # The same valid session controls both contrasts on each press.
    tasks = {}
    for s in cases:
        key = s["key"]
        if (key, "repeat") in results and s["arm"] in {"G", "L", "X"}:
            tasks.setdefault(s["task"], {})[s["arm"]] = (
                results[key, "asc"] == results[key, "desc"] == labels[key]
            )
    for arm in ("L", "X"):
        stats[arm] = sum(task["G"] and task[arm] for task in tasks.values() if arm in task)
    stats["tasks"] = sum(all(task.values()) for task in tasks.values())
    return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("prepare")
    build.add_argument("receipts", type=Path)
    build.add_argument("manifest", type=Path)
    grade = commands.add_parser("score")
    grade.add_argument("manifest", type=Path)
    grade.add_argument("answers", type=Path)
    args = parser.parse_args()
    if args.command == "prepare":
        manifest = prepare(args.receipts)
        with args.manifest.open("x") as out:
            print(canonical(manifest), file=out)
    else:
        answers = [json.loads(line) for line in args.answers.read_text().splitlines()]
        print(canonical(score(json.loads(args.manifest.read_text()), answers)))


if __name__ == "__main__":
    main()
