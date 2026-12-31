# Contributing

Changes should make the agent more capable or the code easier to understand.

## Setup

```bash
uv sync --extra dev
uv run pytest
uv run ruff check harness tests scripts
uv run python scripts/scan_secrets.py
```

`uv run harness demo` fixes the priority labels in a temporary copy of `examples/sample-repo`. It runs offline, ignores local settings and should end with `status: completed`. For a custom task, use `harness run REPO "TASK"`.

## What a good change looks like

- Tests drive the real entry points (`execute_run`, the HTTP API, the CLI) and fail if the behavior breaks.
- Nothing lets model output set a verdict or skip a permission check. See [AGENTS.md](AGENTS.md).
- One principal agent does the work. New helpers have to earn their place.
- User-facing copy says what happened and what to do next.

## What not to send

Secrets, credentials, private endpoints, personal paths, customer data, or recorded runs. CI scans for some of this. Reviewers look for the rest.

## Pull requests

Keep them focused. Say what changed and how you verified it. CI runs lint, tests, a secret scan, `pip-audit`, a wheel build, and the demo from the built wheel.
