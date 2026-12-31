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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["prepare"])
    parser.add_argument("receipts", type=Path)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    manifest = prepare(args.receipts)
    with args.manifest.open("x") as out:
        print(canonical(manifest), file=out)


if __name__ == "__main__":
    main()
