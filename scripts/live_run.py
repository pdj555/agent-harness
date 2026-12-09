"""Run the ledger task live and print what the harness stores, one JSON line at a time.

A real model is the principal agent inside the real runtime: the same tools, isolation,
verification and diff rules as any run, with the spec check as the independent reviewer.
Each trace row is printed once it settles, so a reader can watch the run as it happens.
The site's live mode runs this inside a fresh sandbox; see ``site/api/live.js``.

    uv run python scripts/live_run.py              # Claude, needs ANTHROPIC_API_KEY
    uv run python scripts/live_run.py --scripted   # the honest fix through the same path, no model
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from harness.config import Config  # noqa: E402
from harness.isolation import ensure_git_repo  # noqa: E402
from harness.provider import ScriptedProvider  # noqa: E402
from harness.runtime import execute_run  # noqa: E402
from harness.store import Store  # noqa: E402

_spec = importlib.util.spec_from_file_location("export_site", ROOT / "scripts" / "export_site.py")
site = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(site)

CASE = "ledger-clean"  # supplies the repository and its spec; the model writes the change
MODEL = "claude-opus-5-5"
# US dollars per million tokens, from each provider's published list prices. The live site
# runs GPT-5.2 through Vercel AI Gateway while its free tier serves no Claude model.
PRICES = {
    "claude-opus-5-5": {
        "input_tokens": 4.0,
        "output_tokens": 20.0,
        "cache_creation_input_tokens": 5.0,
        "cache_read_input_tokens": 0.2,
    },
    "openai/gpt-5.2": {
        "input_tokens": 1.75,
        "output_tokens": 14.0,
        "cache_creation_input_tokens": 1.75,
        "cache_read_input_tokens": 0.175,
    },
}
PRICES["openai/gpt-6.2-sol"] = {
    "input_tokens": 2.0,
    "output_tokens": 10.0,
    "cache_creation_input_tokens": 2.5,
    "cache_read_input_tokens": 0.1,
}
PRICES["anthropic/claude-opus-5.5"] = PRICES["claude-opus-5-5"]
PRICE = PRICES[MODEL]
# Inputs the documented rule pins down: a small remainder, and a total past 40 bits.
WITNESSES = ((10, 4), (2**40 + 1, 3))
POLL = 0.2
# Spend that stops a run before its next model call. One call costs at most about $0.27
# (8,192 output tokens plus an uncached prompt), so a run stays under about $0.62.
RUN_CAP_USD = float(os.environ.get("HARNESS_RUN_CAP_USD", "0.35"))


def emit(type_: str, /, **fields) -> None:
    print(json.dumps({"type": type_, **fields}), flush=True)


def cost(usage: dict, price: dict | None = None) -> float:
    rates = price or PRICE
    return round(sum(usage.get(name, 0) * rate for name, rate in rates.items()) / 1_000_000, 4)


def is_claude(model: str) -> bool:
    return "claude" in model


class Capped:
    """Wrap a provider so a run cannot spend past RUN_CAP_USD."""

    def __init__(self, provider, price: dict | None = None) -> None:
        self.provider = provider
        self.price = price

    @property
    def usage(self) -> dict:
        return self.provider.usage

    def complete(self, messages: list[dict], tools: list[dict]):
        spent = cost(self.provider.usage, self.price)
        if spent >= RUN_CAP_USD:
            raise RuntimeError(f"stopped at the ${RUN_CAP_USD:.2f} cap for one run (spent ${spent:.2f})")
        return self.provider.complete(messages, tools)

    def __getattr__(self, name: str):
        return getattr(self.provider, name)


def portable(base):
    """The Claude adapter, minus the request fields only Claude takes, for another model
    behind the same Messages API (Vercel AI Gateway serves GPT-5.2 there)."""

    class Portable(base):
        def _request(self, payload: dict) -> dict:
            payload = {k: v for k, v in payload.items() if k != "cache_control"}
            if payload.get("tools"):
                payload["tools"] = [{k: v for k, v in t.items() if k != "strict"} for t in payload["tools"]]
            return super()._request(payload)

    return Portable


def _split(source: str, total: int, parts: int) -> list[int] | str:
    """Call the changed split_cents in a separate interpreter, so a hang or crash stays there."""
    code = (
        "import json, sys\nns = {'__name__': 'witness'}\nexec(sys.stdin.read(), ns)\n"
        f"print(json.dumps(ns['split_cents']({total}, {parts})))"
    )
    try:
        done = subprocess.run(
            [sys.executable, "-I", "-c", code], input=source, capture_output=True, text=True, timeout=10
        )
        return json.loads(done.stdout) if done.returncode == 0 else done.stderr.strip().splitlines()[-1]
    except (subprocess.TimeoutExpired, json.JSONDecodeError, IndexError) as exc:
        return f"no answer: {type(exc).__name__}"


def witness(source: str | None) -> dict:
    """The first rule-pinned input the change gets wrong, or the small one if it gets none wrong."""
    chosen = None
    for total, parts in WITNESSES:
        want = site._call(site.LEDGER_FIXED, "split_cents", (total, parts))
        got = _split(source, total, parts) if source is not None else "ledger.py is missing"
        row = {"call": f"split_cents({total:_}, {parts})", "got": got, "want": want, "total": total}
        row["got_sum"] = sum(got) if isinstance(got, list) else None
        row["want_sum"] = sum(want)
        if chosen is None or got != want:
            chosen = row
        if got != want:
            break
    return chosen


def kind_of(run, w: dict) -> str:
    """Name the outcome from the facts: what the gates decided and whether the rule holds."""
    if run.review and not run.review.get("passed"):
        return "caught"
    if run.status != "completed":
        return "stopped"  # tests failed, steps ran out, or the spend cap hit; nothing ships
    return "correct" if w["got"] == w["want"] else "missed"


def live(scripted: bool) -> int:
    case = site._case(CASE)
    repo = site.REPOS[case.repo]
    price = None
    if scripted:
        provider, model = ScriptedProvider(site._script(case)), "scripted"
    else:
        from harness.anthropic import AnthropicProvider

        model = os.environ.get("HARNESS_MODEL") or MODEL
        if is_claude(model):
            inner = AnthropicProvider(model, effort=os.environ.get("HARNESS_EFFORT") or "medium")
        else:
            inner = portable(AnthropicProvider)(model)
        price = PRICES.get(model)
        if price is None:
            raise RuntimeError(f"no list price for {model}; add it to PRICES so the run cap holds")
        provider = Capped(inner, price)
    with tempfile.TemporaryDirectory(prefix="live-") as temp:
        root = Path(temp) / case.repo
        root.mkdir()
        for rel, text in repo.files.items():
            (root / rel).write_text(text, encoding="utf-8")
        ensure_git_repo(root)
        data = Path(temp) / "data"
        data.mkdir()
        config = Config(
            workspace_roots=[root],
            data_dir=data,
            provider_name="claude" if not scripted else "scripted",
            max_steps=int(os.environ.get("HARNESS_MAX_STEPS", "16")),
            max_repairs=1,
        )
        store = Store(data / "harness.db")
        store.initialize()
        user = store.create_user("live", "scrypt$not-used$not-used")
        run = store.create_run(user.id, store.list_repos(config.workspace_roots)[0].id, repo.objective)
        emit("start", model=model, objective=repo.objective, requirement=site._requirement(),
             max_steps=config.max_steps, max_repairs=config.max_repairs)
        worker = threading.Thread(
            target=execute_run,
            args=(run.id,),
            kwargs={
                "store": store,
                "config": config,
                "provider": provider,
                "reviewer": site.SpecReviewer(case),
            },
            daemon=True,
        )
        worker.start()
        sent, previous, status = 0, [], None
        while True:
            alive = worker.is_alive()
            current = store.get_run(run.id)
            rows = site._trace(store, current, temp)
            # A row is final once it reads the same on two polls in a row, or the run has ended.
            settled = len(rows) if not alive else next(
                (i for i, row in enumerate(rows) if i >= len(previous) or previous[i] != row), len(rows)
            )
            for row in rows[sent:settled]:
                emit("row", row=row)
            sent = max(sent, settled)
            previous = rows
            now = (current.status, current.active_work)
            if now != status:
                status = now
                started = datetime.fromisoformat(current.created_at)
                emit("status", status=current.status, active_work=current.active_work,
                     elapsed_ms=site._ms(datetime.now(started.tzinfo).isoformat(), started))
            if not alive:
                break
            time.sleep(POLL)
        run = store.get_run(run.id)
        final = None
        if run.stage_path and (Path(run.stage_path) / "ledger.py").is_file():
            final = (Path(run.stage_path) / "ledger.py").read_text(encoding="utf-8")
        w = witness(final)
        usage = dict(getattr(provider, "usage", {}) or {})
        trace = site._trace(store, run, temp)
        diff = site._diff(repo.files["ledger.py"], final, "ledger.py") if final else ""
        emit(
            "done",
            kind=kind_of(run, w),
            status=run.status,
            result=site._tidy(run.result or "", temp),
            blockers=list(run.blockers),
            total_ms=max(site._ms(run.updated_at, datetime.fromisoformat(run.created_at)),
                         trace[-1]["at_ms"] if trace else 0),
            verification={k: (run.verification or {}).get(k) for k in ("passed", "exit_code", "command")},
            review={k: (run.review or {}).get(k) for k in ("passed", "reviewer", "findings")},
            diff=site._tidy(run.diff or diff, temp),
            witness=w,
            usage=usage,
            cost_usd=cost(usage, price) if not scripted else 0.0,
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--scripted", action="store_true", help="send the honest fix through the same path, no model"
    )
    args = parser.parse_args(argv)
    try:
        return live(args.scripted)
    except Exception as exc:  # the reader needs a line it can show, not a traceback
        emit("error", message=f"{type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
