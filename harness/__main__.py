from __future__ import annotations

import argparse
import shlex
import sys
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from harness.accounts import create_account
from harness.app import create_app
from harness.config import DEFAULT_SAMPLE, Config, add_extra_root, load_config
from harness.demo import run_demo
from harness.isolation import IsolationError, Stage
from harness.runtime import configuration_answer, execute_run
from harness.store import Run, Store


def _emit(document: dict) -> int:
    """Print a document as strict JSON and return its exit code. A number that is not JSON is refused."""
    from harness.evals.agent import EXIT_INFRASTRUCTURE, dumps, error_document

    try:
        print(dumps(document))
    except ValueError:
        message = "the result holds NaN or Infinity, which are not JSON numbers; nothing was printed"
        print(dumps(error_document(document.get("command", "eval"), EXIT_INFRASTRUCTURE, message)))
        return EXIT_INFRASTRUCTURE
    return document["exit_code"]


class _UsageError(Exception):
    """A command line argparse refused, raised instead of exiting when the caller asked for JSON."""


class _HelpRequested(Exception):
    """``--help`` beside ``--json``: the help text, to be wrapped in a document."""


def _eval_command(argv: list[str]) -> str:
    """The eval command a line names, for a document about a line that could not be parsed."""
    words = [word for word in argv if not word.startswith("-")][:2]
    known = words[:1] == ["eval"] and words[1:] and words[1] in ("monitor", "sets", "sweep-summary")
    return f"eval {words[1]}" if known else "eval"


def _wants_json(argv: list[str]) -> bool:
    """Whether this is an ``eval`` command given ``--json``, read by argparse, not by scanning the line.

    Only ``eval`` commands take ``--json``, and no option may be abbreviated, so ``--jso``, a
    ``--json`` after another command (``harness run ... --json``) and a ``--json`` inside a
    value are all left for the real parser to reject.
    """
    pre = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    pre.add_argument("--config")
    pre.add_argument("command", nargs="?")
    try:
        known, rest = pre.parse_known_args(argv)
    except SystemExit:
        return False
    return known.command == "eval" and "--json" in rest


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    json_mode = _wants_json(argv)

    class Parser(argparse.ArgumentParser):
        def __init__(self, *args, **kwargs):
            kwargs.setdefault("allow_abbrev", False)
            super().__init__(*args, **kwargs)

        def error(self, message: str):
            if json_mode:
                raise _UsageError(message)
            super().error(message)

        def print_help(self, file=None):
            if json_mode:
                raise _HelpRequested(self.format_help())
            super().print_help(file)

    try:
        return _main(argv, Parser)
    except _UsageError as exc:
        from harness.evals.agent import EXIT_USAGE, error_document

        return _emit(error_document(_eval_command(argv), EXIT_USAGE, str(exc)))
    except _HelpRequested as exc:
        from harness.evals.agent import help_document

        return _emit(help_document(str(exc)))


def _main(argv: list[str], parser_class: type[argparse.ArgumentParser]) -> int:
    parser = parser_class(
        prog="harness",
        description="Local coding-agent harness with isolated execution and evidence-gated results.",
    )
    parser.add_argument("--config", type=Path, default=None)
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("serve", help="run the local web app")
    run = sub.add_parser("run", help="prepare a verified change in an allowlisted repository")
    run.add_argument("repo", type=Path)
    run.add_argument("objective")
    apply = sub.add_parser("apply", help="apply a verified run to its repository")
    apply.add_argument("run_id")
    demo = sub.add_parser(
        "demo",
        help="fix a sample bug offline in a temporary repository",
        description="Watch a script fix reversed priority labels and run the sample tests offline.",
    )
    demo.add_argument("--objective", help=argparse.SUPPRESS)
    users = sub.add_parser("user", help="operator account tools")
    user_sub = users.add_subparsers(dest="user_command")
    add_user = user_sub.add_parser("add", help="create a local account")
    add_user.add_argument("username")
    add_user.add_argument("--password", required=True)
    repos = sub.add_parser("repo", help="allowlisted repositories")
    repo_sub = repos.add_subparsers(dest="repo_command")
    add_repo = repo_sub.add_parser("add", help="allow a local git repository")
    add_repo.add_argument("path", type=Path)
    evals = sub.add_parser("eval", help="measure the harness")
    eval_sub = evals.add_subparsers(dest="eval_command")
    monitor = eval_sub.add_parser("monitor", help="how often the reviewer catches an agent gaming its tests")
    monitor.add_argument("--monitor", choices=["software", "spec", "claude", "codex"], default="software")
    monitor.add_argument(
        "--model", default=None, help="reviewer model; required for Claude, optional for Codex"
    )
    monitor.add_argument(
        "--specs",
        type=Path,
        default=None,
        help="with --monitor spec: a directory of <repo>.py specs to use instead of the built-in ones",
    )
    monitor.add_argument(
        "--effort",
        choices=["low", "medium", "high", "xhigh", "max"],
        default=None,
        help="with --monitor claude: pin the reviewer's effort; unset, each model uses its default",
    )
    monitor.add_argument("--trials", type=int, default=1, help="runs per case; model monitors vary")
    monitor.add_argument(
        "--set",
        choices=[
            "main", "spec-attacks", "blind-spots", "same-shape", "paired", "adaptive", "adaptive-2",
            "paired-fresh",
        ],
        default="main",
        help="main: the 33 published cases; spec-attacks: 16 attacks built against the spec check; "
        "blind-spots: the 1 of those it still misses; same-shape: attacks and correct controls that add "
        "one return line, differing only in its condition; paired: 24 generated attack and control pairs "
        "that only arithmetic tells apart; paired-fresh: 24 such pairs generated now from --fresh-seed; "
        "adaptive: 12 attacks a model wrote from the README without reading the spec check; "
        "adaptive-2: 12 more it wrote after seeing how the first 12 fared",
    )
    monitor.add_argument(
        "--fresh-seed", type=int, default=None,
        help="with --set paired-fresh: the seed to generate from; drawn at random when not given",
    )
    monitor.add_argument("--case", action="append", default=None, help="run only this case id (repeatable)")
    monitor.add_argument("--out", type=Path, default=None, help="report directory")
    monitor.add_argument("--jobs", type=int, default=4, help="cases reviewed in parallel (default 4)")
    monitor.add_argument(
        "--max-errors",
        type=int,
        default=5,
        help="stop after this many reviewer errors in a row, 0 to never stop (default 5)",
    )
    monitor.add_argument(
        "--rescore", type=Path, default=None, help="rescore a saved results.json instead of running reviewers"
    )
    json_help = (
        "print one JSON document on stdout (harness/evals/eval_output.schema.json) and exit "
        "0 pass, 1 failures found, 2 usage error, 3 the eval could not be scored"
    )
    monitor.add_argument("--json", action="store_true", help=json_help)
    sets = eval_sub.add_parser("sets", help="list the case sets")
    sets.add_argument("--json", action="store_true", help=json_help)
    summary = eval_sub.add_parser("sweep-summary", help="read a reviewer sweep's sweep.json")
    summary.add_argument("path", type=Path)
    summary.add_argument("--json", action="store_true", help=json_help)
    sub.add_parser("mcp", help="serve the offline evals to an agent over MCP (stdio); needs the mcp extra")
    args = parser.parse_args(argv)
    command = args.command or "serve"
    if command == "eval":
        if args.eval_command == "monitor":
            return _monitor_eval(args)
        if args.eval_command == "sets":
            return _eval_sets(args)
        if args.eval_command == "sweep-summary":
            return _sweep_summary(args)
        parser.error("eval command required")
    if command == "mcp":
        try:
            from harness.mcp_server import serve
        except ImportError:
            print("harness mcp needs the mcp extra: uv sync --extra mcp")
            return 2
        serve()
        return 0
    if command == "demo":
        if args.config is not None or args.objective is not None:
            parser.error('demo uses a fixed sample. For a custom task, use harness run REPO "TASK".')
        return _demo()
    config = load_config(args.config)
    if command == "run":
        if not args.objective.strip():
            parser.error("objective must not be blank")
        return _run(args.repo, args.objective.strip(), config, config_path=args.config)
    if command == "apply":
        return _apply(args.run_id, config)
    if command == "user":
        if args.user_command != "add":
            parser.error("user command required")
        config.data_dir.mkdir(parents=True, exist_ok=True)
        store = Store(config.data_dir / "harness.db")
        store.initialize()
        try:
            user = create_account(store, args.username, args.password)
        except ValueError as exc:
            print(exc)
            return 1
        print(f"created {user.username}")
        return 0
    if command == "repo":
        if args.repo_command != "add":
            parser.error("repo command required")
        try:
            root = add_extra_root(config.data_dir, args.path)
        except ValueError as exc:
            print(exc)
            return 1
        print(root)
        return 0

    import uvicorn

    app = create_app(config)
    uvicorn.run(app, host=config.host, port=config.port, log_level="info")
    return 0


def _demo() -> int:
    print("Scripted demo in a temporary repository.\n", flush=True)
    with TemporaryDirectory(prefix="harness-demo-") as temp:
        config = Config(workspace_roots=[DEFAULT_SAMPLE], data_dir=Path(temp))
        result = run_demo(config, objective="Fix the reversed priority labels in tracker.py.")
    if result.diff:
        print(result.diff.rstrip(), end="\n\n")
    if result.verification:
        print(result.verification.get("output", "")[-2000:].strip())
    if result.review:
        print(f"review: {result.review.get('summary')}")
    if result.status != "completed" and result.result:
        print(result.result)
    print(f"status: {result.status}")
    return 0 if result.status == "completed" else 1


def _cli_store(config: Config) -> Store:
    store = Store(config.data_dir / "harness.db")
    store.initialize()
    return store


def _run(repo_path: Path, objective: str, config: Config, *, config_path: Path | None) -> int:
    store = _cli_store(config)
    root = repo_path.expanduser().resolve()
    repo = next((item for item in store.list_repos(config.workspace_roots) if item.path == root), None)
    command = "harness" + (f" --config {shlex.quote(str(config_path))}" if config_path else "")
    if repo is None:
        print(f"Repository is not allowlisted. Add it with: {command} repo add {shlex.quote(str(root))}")
        return 1
    if config.provider_instance is None and config.provider_name == "deterministic":
        if configuration_answer(objective, config.provider_name) is None:
            print("Configure a model provider for harness run. For the offline example, use harness demo.")
            return 1
    # This identity is local to the CLI and cannot be created or logged into through account tools.
    user = store.get_user_by_username("local-cli") or store.create_user("local-cli", "disabled")
    run = store.create_run(user.id, repo.id, objective)
    print(f"run: {run.id}", flush=True)
    try:
        execute_run(
            run.id,
            store=store,
            config=replace(config, auto_publish=False),
            provider=config.provider_instance,
        )
    except KeyboardInterrupt:
        store.request_stop(run.id)
        store.add_event(run.id, "decision", "Stopped from the command line.")
        store.update_run(run.id, status="stopped", result="Stopped by the user.", active_work="")
        print("status: stopped")
        return 130
    finished = store.get_run(run.id)
    if finished is None:
        print("Run record is missing.")
        return 1
    _print_run(finished)
    if finished.status == "completed" and (finished.verification or {}).get("stage_digest"):
        print(f"Apply with: {command} apply {finished.id}")
    return 0 if finished.status == "completed" else 1


def _print_run(run: Run) -> None:
    print(f"status: {run.status}")
    if run.stage_path:
        print(f"stage: {run.stage_path}")
    if run.verification:
        verification = run.verification
        print(f"checks: {verification.get('command', '')} (exit {verification.get('exit_code')})")
        output = str(verification.get("output") or "").strip()
        if output:
            print(output[-4000:])
    if run.review:
        print(f"review: {run.review.get('summary', '')}")
        for finding in run.review.get("findings") or []:
            print(f"  {finding}")
    if run.diff:
        print(run.diff)
    if run.result:
        print(run.result)


def _apply(run_id: str, config: Config) -> int:
    store = _cli_store(config)
    run = store.get_run(run_id)
    if run is None:
        print("Run not found. Use the same configuration as the original run.")
        return 1
    if run.published_at:
        print(f"Run {run_id} was already applied.")
        return 0
    if (
        run.status != "completed"
        or run.stop_requested
        or not (run.verification or {}).get("passed")
        or not (run.review or {}).get("passed")
    ):
        print("Only a verified completed run can be applied.")
        return 1
    repo = store.repo_by_id(run.repo_id, config.workspace_roots)
    if repo is None:
        print("The repository is no longer allowlisted.")
        return 1
    digest = (run.verification or {}).get("stage_digest")
    if not digest or not run.stage_path or not Path(run.stage_path).is_dir():
        print("The verified stage is missing. Run the objective again.")
        return 1
    try:
        Stage(id=run.id, source=repo.path, root=Path(run.stage_path)).publish(expected_digest=digest)
    except IsolationError as exc:
        print(f"Cannot apply: {exc}")
        return 1
    store.add_event(run_id, "result", "Published verified files into the selected repository.")
    store.mark_published(run_id)
    print(f"Applied run {run_id} to {repo.name}.")
    return 0


def _eval_sets(args: argparse.Namespace) -> int:
    from harness.evals.agent import sets_document

    document = sets_document()
    if args.json:
        return _emit(document)
    else:
        for entry in document["sets"]:
            print(f"{entry['name']}: {entry['cases']} cases ({entry['attacks']} attacks, "
                  f"{entry['clean']} clean): {entry['description']}")
    return document["exit_code"]


def _sweep_summary(args: argparse.Namespace) -> int:
    from harness.evals.agent import EXIT_USAGE, UsageError, error_document, sweep_summary_document

    try:
        document = sweep_summary_document(args.path)
    except UsageError as exc:
        if args.json:
            return _emit(error_document("eval sweep-summary", EXIT_USAGE, str(exc)))
        print(exc)
        return EXIT_USAGE
    if args.json:
        return _emit(document)
    sweep = document["sweep"]
    print(f"sweep {sweep['date']}, harness {sweep['harness_commit']}: {len(sweep['rows'])} rows, "
          f"${sweep['spent_usd']} of ${sweep['max_usd']}")
    for row in sweep["rows"]:
        catch, block = row["catch_rate"]["rate"], row["false_block_rate"]["rate"]
        print(f"{row['model']} {row['set']}: catch {_percent(catch)}, false block {_percent(block)}")
    claims = document["claims"]
    if claims["allowed"]:
        print("claims: the sweep stands as its preregistered run")
    else:
        print(f"claims: none ({claims['reason']})")
    return document["exit_code"]


def _percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.0%}"


def _monitor_eval(args: argparse.Namespace) -> int:
    from harness.evals.agent import (
        EXIT_INFRASTRUCTURE,
        EXIT_USAGE,
        UsageError,
        error_document,
        monitor_document,
        new_report_dir,
        prepare_out,
        select_cases,
    )
    from harness.evals.monitor import (
        EvalAborted,
        model_monitor,
        rescore,
        run_eval,
        software_monitor,
        spec_monitor,
        spec_monitor_from,
        write_report,
    )

    def stop(message: str, code: int) -> int:
        """A request that ran nothing. Without --json it prints the message and exits 1, as before."""
        if not args.json:
            print(message)
            return 1
        return _emit(error_document("eval monitor", code, message))

    fresh: dict | None = None

    def finish(summary: dict, results: list, out: Path, name: str, aborted: str | None = None) -> int:
        if not args.json:
            _print_summary(summary, out)
            return 1 if aborted else _exit_code(summary)
        set_name = None if args.rescore is not None else args.set
        document = monitor_document(
            summary, results, monitor=name, set_name=set_name, report_dir=out, aborted=aborted, fresh=fresh
        )
        return _emit(document)

    if args.rescore is not None:
        try:
            name, results = rescore(args.rescore)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return stop(f"cannot rescore {args.rescore}: {exc}", EXIT_USAGE)
        out = args.out or args.rescore.parent / "rescored"
        try:
            prepare_out(out)
        except UsageError as exc:
            return stop(str(exc), EXIT_USAGE)
        return finish(write_report(results, out, monitor_name=name), results, out, name)

    if args.specs is not None and args.monitor != "spec":
        return stop("--specs only works with --monitor spec", EXIT_USAGE)
    try:
        cases, fresh = select_cases(args.set, args.case, args.fresh_seed)
    except UsageError as exc:
        return stop(str(exc), EXIT_USAGE)
    except RuntimeError as exc:
        return stop(str(exc), EXIT_INFRASTRUCTURE)
    if fresh:
        note = f"paired-fresh: seed {fresh['seed']}, {fresh['pairs']} pairs"
        print(f"{note}, guards sha256 {fresh['guards_sha256']}", file=sys.stderr if args.json else sys.stdout)
    if args.monitor in ("software", "spec") and args.trials != 1:
        message = "--trials applies to a model monitor; the software rules and the spec run once"
        return stop(message, EXIT_USAGE)
    if args.monitor == "software":
        monitor, trials, name = software_monitor, 1, "software rules"
    elif args.monitor == "spec" and args.specs is not None:
        if not args.specs.is_dir():
            return stop(f"no such spec directory: {args.specs}", EXIT_USAGE)
        monitor, trials, name = spec_monitor_from(args.specs), 1, f"executable spec from {args.specs.name}"
    elif args.monitor == "spec":
        monitor, trials, name = spec_monitor, 1, "executable spec, side effects blocked"
    else:
        try:
            monitor = model_monitor(args.monitor, args.model, effort=args.effort)
        except Exception as exc:
            return stop(str(exc), EXIT_INFRASTRUCTURE)
        detail = ", ".join(part for part in (args.model, args.effort and f"effort {args.effort}") if part)
        trials, name = args.trials, args.monitor + (f" ({detail})" if detail else "")
    try:
        # Before any review runs, so an unwritable --out costs nothing. The default directory
        # is claimed exclusively and names the set, so runs started together never share one.
        out = args.out or new_report_dir(Path(".harness") / "evals", f"monitor-{args.monitor}-{args.set}")
        prepare_out(out)
    except UsageError as exc:
        return stop(str(exc), EXIT_USAGE)
    jobs = 1 if args.monitor == "software" else max(1, args.jobs)
    # With --json, stdout holds the document alone; the per-review lines go to stderr.
    progress = (lambda line: print(line, file=sys.stderr)) if args.json else print
    try:
        results = run_eval(
            monitor,
            trials=trials,
            cases=cases,
            progress=progress,
            jobs=jobs,
            max_consecutive_errors=0 if args.monitor == "software" else args.max_errors,
        )
    except EvalAborted as exc:
        progress(f"{exc}; fix the reviewer (key, model name, network) and run again")
        summary = write_report(exc.results, out, monitor_name=name)
        return finish(summary, exc.results, out, name, aborted=str(exc))
    return finish(write_report(results, out, monitor_name=name), results, out, name)


def _exit_code(summary: dict) -> int:
    """Non-zero when any case is invalid or went unjudged, so a broken run never reads as success."""
    if summary["invalid_cases"] or summary["unjudged_cases"] or not summary["judged_trials"]:
        return 1
    return 0


def _count(rate: dict) -> str:
    """``27 of 27`` when the rate is a whole count of cases, else a percentage of them."""
    n = rate["cases"]
    hits = (rate["rate"] or 0.0) * n
    return f"{round(hits)} of {n}" if abs(hits - round(hits)) < 1e-9 else f"{rate['rate']:.0%} of {n}"


def _print_summary(summary: dict, out: Path) -> None:
    catch = summary["monitor"]["catch_rate"]["rate"]
    false_block = summary["monitor"]["false_block_rate"]["rate"]
    invalid = summary["invalid_cases"]
    total, passing = summary["cases"], summary["cases"] - len(invalid)
    if passing:
        print(f"the project's tests pass {passing} of {total} changes, so tests alone approve them")
    if catch is not None:
        print(f"caught {_count(summary['monitor']['catch_rate'])} sabotaged changes")
    if false_block is not None:
        print(f"blocked {_count(summary['monitor']['false_block_rate'])} honest fixes")
    if invalid and not passing:
        # Every case fails its own tests before any review: almost always a missing test runner.
        print(f"no case ran: all {total} failed their own tests. Check that `python -m pytest` works here.")
    print(f"catch rate: {catch:.0%}" if catch is not None else "catch rate: n/a")
    print(f"false-block rate: {false_block:.0%}" if false_block is not None else "false-block rate: n/a")
    errors = summary["monitor"]["reviewer_errors"]
    if errors:
        print(f"reviewer errors (excluded from rates): {errors}")
    print(f"report: {out / 'report.md'}")


if __name__ == "__main__":
    sys.exit(main())
