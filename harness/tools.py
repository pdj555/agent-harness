from __future__ import annotations

import os
import shlex
import subprocess
from collections.abc import Callable
from pathlib import Path

from harness.authority import (
    MUTATING_TOOLS,
    PathDenied,
    PermissionDenied,
    allow_tool,
    resolve_in_root,
)
from harness.isolation import IsolationError, Stage, command_env

SKIP_DIRS = {".git", ".harness", ".venv", "venv", "__pycache__", ".pytest_cache", "node_modules"}
SHELL_TIMEOUT = 60
MAX_SEARCH_BYTES = 1_000_000


class ToolError(Exception):
    pass


def execute(
    name: str,
    arguments: dict,
    *,
    stage: Stage,
    role: str,
    helper: Callable[[str], str] | None = None,
    stopped: bool = False,
    timeout: int = SHELL_TIMEOUT,
) -> str:
    allow_tool(role, name)
    if stopped and name in MUTATING_TOOLS:
        raise ToolError("stop was requested; mutating work is not allowed")
    _assert_stage_safe(stage)
    args = arguments or {}
    if name == "list_files":
        return _list_files(stage.root, str(args.get("pattern") or "*"))
    if name == "search":
        return _search(stage.root, str(args.get("query") or ""))
    if name == "read_file":
        path = resolve_in_root(stage.root, str(args.get("path") or ""))
        if not path.is_file():
            raise ToolError(f"file not found: {args.get('path')}")
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise ToolError(f"could not read file: {exc}") from exc
        if "start_line" not in args and "end_line" not in args:
            return text
        start, end = args.get("start_line", 1), args.get("end_line")
        if (
            type(start) is not int
            or start < 1
            or ("end_line" in args and (type(end) is not int or end < start))
        ):
            raise ToolError("read_file requires positive integer line numbers with end_line >= start_line")
        return "".join(text.splitlines(keepends=True)[start - 1 : end])
    if name == "edit_file":
        return _edit_file(stage.root, args)
    if name == "run_shell":
        output = _run_shell(stage, str(args.get("command") or ""), timeout)
        _assert_stage_safe(stage)
        return output
    if name == "git_status":
        return _git(["status", "--short"], stage.root)
    if name == "git_diff":
        return _git(["diff", "HEAD", "--", "."], stage.root)
    if name == "delegate":
        if helper is None:
            raise ToolError("delegation is unavailable")
        return helper(str(args.get("objective") or ""))
    if name == "set_plan":
        steps = args.get("steps") or []
        if not isinstance(steps, list) or not steps:
            raise ToolError("set_plan requires a non-empty steps list")
        return "plan recorded: " + " | ".join(str(step) for step in steps[:12])
    raise ToolError(f"unknown tool: {name}")


def _assert_stage_safe(stage: Stage) -> None:
    try:
        stage.assert_safe()
    except IsolationError as exc:
        raise ToolError(str(exc)) from exc


TOOL_PARAMETERS = {
    "list_files": {
        "type": "object",
        "properties": {"pattern": {"type": "string"}},
        "required": ["pattern"],
    },
    "search": {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
    },
    "read_file": {
        "type": "object",
        "properties": {
            "path": {"type": "string"},
            "start_line": {"type": "integer"},
            "end_line": {"type": "integer"},
        },
        "required": ["path"],
    },
    "edit_file": {
        "type": "object",
        "properties": {
            "path": {"type": "string"},
            "old": {"type": "string"},
            "new": {"type": "string"},
        },
        "required": ["path", "old", "new"],
    },
    "run_shell": {
        "type": "object",
        "properties": {"command": {"type": "string"}},
        "required": ["command"],
    },
    "git_status": {"type": "object", "properties": {}},
    "git_diff": {"type": "object", "properties": {}},
    "delegate": {
        "type": "object",
        "properties": {"objective": {"type": "string"}},
        "required": ["objective"],
    },
    "set_plan": {
        "type": "object",
        "properties": {
            "why": {"type": "string"},
            "steps": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["steps"],
    },
}


def tool_specs(role: str) -> list[dict]:
    from harness.authority import ROLE_TOOLS

    descriptions = {
        "list_files": "List files in the isolated worktree matching a glob pattern.",
        "search": "Search file contents for a query string.",
        "read_file": (
            "Read a UTF-8 file relative to the worktree root. "
            "Use optional start_line/end_line for a 1-based inclusive line range, especially for large files."
        ),
        "edit_file": (
            "Replace exactly one occurrence of old with new. "
            "For a new file, use old='' and new as its contents; missing parent directories are created."
        ),
        "run_shell": "Run a command with cwd set to the isolated worktree.",
        "git_status": "Show git status of the isolated worktree.",
        "git_diff": "Show staged and unstaged changes against HEAD in the isolated worktree.",
        "delegate": "Ask a helper to inspect an independent question and return evidence.",
        "set_plan": "Update the live plan with evidence-backed steps when it helps coordinate the work.",
    }
    specs = []
    for name in sorted(ROLE_TOOLS[role]):
        specs.append(
            {
                "name": name,
                "description": descriptions[name],
                "parameters": TOOL_PARAMETERS[name],
            }
        )
    return specs


def _list_files(root: Path, pattern: str) -> str:
    matches: list[str] = []
    for path in sorted(root.rglob(pattern)):
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        if path.is_file():
            matches.append(str(path.relative_to(root)))
    return "\n".join(matches) if matches else "(no files)"


def _search(root: Path, query: str) -> str:
    if not query:
        raise ToolError("search query is required")
    hits: list[str] = []
    needle = query.lower()
    for path in root.rglob("*"):
        rel_parts = path.relative_to(root).parts
        if any(part in SKIP_DIRS for part in rel_parts):
            continue
        text = read_text_file(path, MAX_SEARCH_BYTES)
        if text is None:
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            if needle in line.lower():
                hits.append(f"{path.relative_to(root)}:{number}:{line.strip()}")
                if len(hits) >= 50:
                    return "\n".join(hits)
    return "\n".join(hits) if hits else "(no matches)"


def read_text_file(path: Path, max_bytes: int) -> str | None:
    """UTF-8 text of a regular file, or None for directories, binaries, and large files."""
    try:
        if not path.is_file() or path.stat().st_size > max_bytes:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if b"\0" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _edit_file(root: Path, args: dict) -> str:
    path = resolve_in_root(root, str(args.get("path") or ""))
    old = args.get("old")
    new = args.get("new")
    if not isinstance(old, str) or not isinstance(new, str):
        raise ToolError("edit_file requires old and new strings")
    if not path.exists():
        if old:
            raise ToolError(f"file not found: {args.get('path')}")
        requested = root / str(args.get("path"))
        for candidate in (requested, *requested.parents):
            if candidate == root:
                break
            if candidate.is_symlink() and not candidate.exists():
                raise ToolError("cannot create a file through a dangling symlink")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8") as created:
                created.write(new)
        except (OSError, UnicodeError) as exc:
            raise ToolError(f"could not create file: {exc}") from exc
        return f"created {path.relative_to(root)}"
    if not path.is_file():
        raise ToolError(f"path is not a regular file: {args.get('path')}")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ToolError(f"could not read file: {exc}") from exc
    if text.count(old) != 1:
        raise ToolError("old text must match exactly once")
    try:
        path.write_text(text.replace(old, new, 1), encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ToolError(f"could not update file: {exc}") from exc
    return f"updated {path.relative_to(root)}"


def _run_shell(stage: Stage, command: str, timeout: int) -> str:
    if not command.strip():
        raise ToolError("command is required")
    try:
        parts = shlex.split(command)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    if not parts:
        raise ToolError("command is required")
    python = stage.python()
    if parts[0] in {"python", "python3"}:
        parts[0] = python
    env = command_env(stage.home(), python)
    try:
        proc = subprocess.run(
            parts,
            cwd=stage.root,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
            check=False,
            # Commands get an EOF stdin: a command that reads input (cat with a
            # mangled heredoc, bare python3) must finish immediately with a
            # visible result, not wait on the harness's own stdin until the
            # full timeout burns. Nothing in this tool takes interactive input.
            stdin=subprocess.DEVNULL,
        )
    except FileNotFoundError as exc:
        raise ToolError(str(exc)) from exc
    except subprocess.TimeoutExpired as exc:
        raise ToolError(f"command timed out after {timeout}s") from exc
    output = ((proc.stdout or "") + (proc.stderr or "")).strip()
    return f"exit {proc.returncode}\n{output}"


def _git(args: list[str], cwd: Path) -> str:
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_SYSTEM": "/dev/null",
        "GIT_TERMINAL_PROMPT": "0",
        "HOME": str(cwd),
    }
    proc = subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    return ((proc.stdout or "") + (proc.stderr or "")).strip()


def software_helper(objective: str, stage: Stage) -> str:
    listed = execute("list_files", {"pattern": "*"}, stage=stage, role="helper")
    query = next((part for part in objective.replace("/", " ").split() if len(part) > 3), "def")
    try:
        found = execute("search", {"query": query}, stage=stage, role="helper")
    except (ToolError, PathDenied, PermissionDenied):
        found = "(search failed)"
    return f"Helper objective: {objective}\nFiles:\n{listed}\nMatches:\n{found[:3000]}"
