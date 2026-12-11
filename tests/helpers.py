from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "skills" / "android" / "scripts" / "mobile-app-config"


def copy_fixture(tmp_path: Path, name: str) -> Path:
    source = ROOT / "tests" / "fixtures" / name
    target = tmp_path / name
    shutil.copytree(source, target)
    return target


def run_cli(project: Path, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CLI), "--root", str(project), *args],
        cwd=project,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def read_config(project: Path) -> dict:
    return json.loads((project / "android-app-config.json").read_text())


def snapshot(project: Path) -> dict[str, bytes]:
    """Every file's bytes by relative path, to assert exactly which files a command changed."""
    return {str(p.relative_to(project)): p.read_bytes() for p in sorted(project.rglob("*")) if p.is_file()}


def changed_files(before: dict[str, bytes], after: dict[str, bytes]) -> set[str]:
    return {path for path in before.keys() | after.keys() if before.get(path) != after.get(path)}
