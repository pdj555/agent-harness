from __future__ import annotations

import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEMO_FILES = {
    "harness/sample-repo/README.md",
    "harness/sample-repo/test_tracker.py",
    "harness/sample-repo/tracker.py",
}


def test_direct_wheel_includes_only_allowlisted_demo_files(tmp_path: Path):
    source = tmp_path / "source"
    shutil.copytree(
        ROOT,
        source,
        ignore=shutil.ignore_patterns(
            ".git", ".harness", ".venv", "__pycache__", "build", "dist"
        ),
    )
    ignored_env = source / "examples" / "sample-repo" / ".env"
    ignored_env.write_text("API_KEY=must-not-enter-wheel\n", encoding="utf-8")
    output = tmp_path / "dist"

    built = subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(output)],
        cwd=source,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert built.returncode == 0, built.stdout + built.stderr
    wheel = next(output.glob("*.whl"))
    with zipfile.ZipFile(wheel) as archive:
        packaged_demo = {
            name for name in archive.namelist() if name.startswith("harness/sample-repo/")
        }
        names = set(archive.namelist())
    assert packaged_demo == DEMO_FILES
    # the schema of `harness eval ... --json` is packaged with the code that prints it
    assert "harness/evals/eval_output.schema.json" in names

    # The system temp directory can be a symlink, as on macOS.
    alias = tmp_path / "temp"
    alias.symlink_to(output, target_is_directory=True)
    smoke = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "smoke_wheel.py"), str(wheel)],
        cwd=tmp_path,
        env={**os.environ, "TMPDIR": str(alias)},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert smoke.returncode == 0, smoke.stdout + smoke.stderr


def test_secret_scan_rejects_sensitive_file_in_wheel(tmp_path: Path):
    wheel = tmp_path / "unsafe.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("harness/sample-repo/.env", "API_KEY=must-not-ship\n")

    scanned = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "scan_secrets.py"), str(wheel)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert scanned.returncode == 1
    assert "harness/sample-repo/.env" in scanned.stdout
