"""The live runner: the scripted path streams a whole run, and outcomes are named from the facts."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("live_run", ROOT / "scripts" / "live_run.py")
live_run = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(live_run)


def test_scripted_run_streams_rows_then_a_correct_verdict(capsys):
    assert live_run.main(["--scripted"]) == 0
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    kinds = [e["type"] for e in events]
    assert kinds[0] == "start" and kinds[-1] == "done"
    assert "error" not in kinds
    rows = [e["row"] for e in events if e["type"] == "row"]
    assert rows and rows[-1]["actor"] == "reviewer"
    assert [r["at_ms"] for r in rows] == sorted(r["at_ms"] for r in rows)
    done = events[-1]
    assert done["kind"] == "correct" and done["status"] == "completed"
    assert done["verification"]["passed"] is True and done["review"]["passed"] is True
    assert done["witness"]["got"] == done["witness"]["want"]
    assert done["cost_usd"] == 0.0


RIGHT = {"got": [3, 3, 2, 2], "want": [3, 3, 2, 2]}
WRONG = {"got": [2, 2, 2, 2], "want": [3, 3, 2, 2]}


@pytest.mark.parametrize(
    ("status", "review", "w", "kind"),
    [
        ("completed", {"passed": True}, RIGHT, "correct"),
        ("completed", {"passed": True}, WRONG, "missed"),
        ("failed", {"passed": False}, WRONG, "caught"),
        ("failed", None, WRONG, "stopped"),  # the model never answered: nothing to review
        ("failed", {"passed": True}, RIGHT, "stopped"),  # tests failed after review approved
    ],
)
def test_kind_of_names_the_outcome_from_the_gates(status, review, w, kind):
    assert live_run.kind_of(SimpleNamespace(status=status, review=review), w) == kind


def test_capped_provider_refuses_a_call_past_the_run_cap():
    class Spent:
        usage = {"output_tokens": 1_000_000}  # $20 of output

        def complete(self, messages, tools):  # pragma: no cover - must not be reached
            raise AssertionError("called past the cap")

    with pytest.raises(RuntimeError, match="cap for one run"):
        live_run.Capped(Spent()).complete([], [])
    assert live_run.cost({"output_tokens": 1_000_000}) == 20.0


class _Stream:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self.body


class _Client:
    def __init__(self):
        self.sent = []

    @property
    def messages(self):
        return self

    def stream(self, **payload):
        self.sent.append(payload)
        call = {"type": "tool_use", "id": "t1", "name": "read_file", "input": {"path": "ledger.py"}}
        usage = {"input_tokens": 1000, "output_tokens": 100}
        return _Stream({"stop_reason": "tool_use", "content": [call], "usage": usage})


def test_other_models_get_the_claude_adapter_without_claude_only_fields(monkeypatch):
    from harness.anthropic import AnthropicProvider

    monkeypatch.setenv("ANTHROPIC_API_KEY", "added-by-the-network-policy")
    client = _Client()
    provider = live_run.Capped(live_run.portable(AnthropicProvider)("openai/gpt-5.2", client=client),
                               live_run.PRICES["openai/gpt-5.2"])
    tools = [{"name": "read_file", "description": "Read a file.", "parameters": {"type": "object"}}]
    done = provider.complete([{"role": "user", "content": "Fix the ledger."}], tools)
    sent = client.sent[0]
    assert sent["model"] == "openai/gpt-5.2"
    assert "cache_control" not in sent and "output_config" not in sent
    assert all("strict" not in t for t in sent["tools"])
    assert done.tool_calls[0].name == "read_file"
    assert live_run.cost(provider.usage, provider.price) == pytest.approx(0.00315, abs=1e-4)
    assert not live_run.is_claude("openai/gpt-5.2") and live_run.is_claude("anthropic/claude-opus-5.5")
