from __future__ import annotations

from pathlib import Path

import pytest
from harness.__main__ import main
from harness.config import Config
from harness.demo import run_demo
from tests.helpers import copy_sample, git_init


def test_deterministic_demo_fixes_sample_and_records_evidence(tmp_path: Path):
    source = copy_sample(tmp_path / "sample-repo")
    git_init(source)
    config = Config(
        host="127.0.0.1",
        port=7465,
        workspace_roots=[source],
        provider_name="deterministic",
        data_dir=tmp_path / "data",
        auto_publish=True,
    )
    result = run_demo(config, objective="Fix the failing tests and prove it.")
    assert result.status == "completed"
    assert result.verification and result.verification["passed"] is True
    assert "passed" in result.verification["output"].lower() or result.verification["exit_code"] == 0
    assert result.files_changed
    assert result.review and result.review["role"] == "reviewer"
    assert result.diff
    fixed = (source / "tracker.py").read_text(encoding="utf-8")
    assert "classify_priority" in fixed
    assert 'if impact >= 4 and urgency >= 4:\n        return "high"' in fixed
    assert 'return "low"' in fixed


def test_cli_demo_leaves_the_current_project_alone(workspace, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    Path("harness.toml").write_text('[workspace]\nroots = ["sample-repo"]\nauto_publish = true\n')
    tracker = workspace / "tracker.py"
    before = tracker.read_bytes()

    assert main(["demo"]) == 0

    assert tracker.read_bytes() == before
    assert not Path(".harness").exists()
    output = capsys.readouterr().out
    assert "Scripted demo" in output
    assert "diff --git a/tracker.py b/tracker.py" in output
    assert "4 passed" in output and "review:" in output
    assert "ready for software verification" not in output
    assert output.strip().endswith("status: completed")


@pytest.mark.parametrize(
    "args", [["--config", "project.toml", "demo"], ["demo", "--objective", "Add a timer"]]
)
def test_cli_demo_directs_custom_tasks_to_run(args, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as error:
        main(args)
    assert error.value.code == 2
    assert "harness run" in capsys.readouterr().err
    assert not Path(".harness").exists()
