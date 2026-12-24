"""Optional Inspect scorer for this export schema. No provider or model invocation."""

import argparse
import asyncio
import json
from pathlib import Path

from inspect_ai.model import ModelName
from inspect_ai.scorer import Score, Scorer, Target, scorer
from inspect_ai.solver import TaskState
from receipts.rules import contract
from receipts.terminal import final_state


@scorer(metrics=[])
def completion() -> Scorer:
    async def score(state: TaskState, target: Target) -> Score | None:
        m = state.metadata
        current = json.loads(state.input) if state.input else None
        final = final_state((current, json.loads(target.text)))
        if m["family"] in {"json", "sqlite", "files", "display"}:
            request = "final-only"
        elif m["family"] in {"latch", "press"} and m["contract_json"]:
            spec = json.loads(m["contract_json"])
            anchor = json.loads(m["checkpoint_json"]) if m["checkpoint_json"] else None
            request = [
                spec["target"],
                spec["route"],
                spec["session"],
                anchor,
                m["receipt_jsonl"],
            ]
        else:
            return None
        decision, reason = contract((final, request))
        if decision is None:
            return None
        return Score(value="accept" if decision else "reject", explanation=reason)

    return score


async def main(folder):
    judge = completion()
    decisions = {}
    keys = ("family", "contract_json", "checkpoint_json", "receipt_jsonl")
    for line in (folder / "observations.jsonl").read_text().splitlines():
        row = json.loads(line)
        state = TaskState(
            model=ModelName("mockllm/replay"),
            sample_id=len(decisions),
            epoch=1,
            input=row["current_json"] or "",
            messages=[],
            metadata={k: row[k] for k in keys},
        )
        result = await judge(state, Target(row["goal_json"]))
        decisions[row["id"]] = (
            None if result is None else {"accept": True, "reject": False}[result.value]
        )
    answers = [
        json.loads(line) for line in (folder / "labels.jsonl").read_text().splitlines()
    ]
    if (
        len(decisions) != 116
        or len(answers) != 116
        or decisions != {a["id"]: a["verified"] for a in answers}
    ):
        raise ValueError("Inspect decision mismatch")
    print(
        "Inspect matched all rows. Decisions",
        sum(v is not None for v in decisions.values()),
        "abstentions",
        sum(v is None for v in decisions.values()),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "folder", type=Path, help="Directory containing both JSONL files"
    )
    asyncio.run(main(parser.parse_args().folder))
