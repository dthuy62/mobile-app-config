from __future__ import annotations

import json
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Any

from android_mobile_config.config import ConfigError

SCRIPT = Path(__file__).resolve().parents[1] / "ios" / "ios_project.rb"


@lru_cache(maxsize=None)
def check_xcodeproj() -> None:
    try:
        ok = subprocess.run(["ruby", "-e", 'require "xcodeproj"'], capture_output=True, check=False).returncode == 0
    except FileNotFoundError:
        ok = False
    if not ok:
        raise ConfigError("xcodeproj gem not found. Run: gem install xcodeproj")


def run_ios(command: str, payload: dict[str, Any]) -> dict[str, Any]:
    check_xcodeproj()
    with tempfile.NamedTemporaryFile("w", suffix=".json") as handle:
        json.dump(payload, handle)
        handle.flush()
        proc = subprocess.run(["ruby", str(SCRIPT), command, handle.name], text=True, capture_output=True, check=False)
    if proc.returncode != 0:
        raise ConfigError(f"ios_project.rb {command} failed: {proc.stderr.strip() or proc.stdout.strip()}")
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"ios_project.rb {command} printed non-JSON output: {proc.stdout!r}") from exc


def ios_bundle_ids(root: Path, config: dict[str, Any]) -> dict[str, str]:
    """Base + iosSuffix per flavor; the base is iosBundleId when set, else Runner's Release bundle id."""
    base = config.get("iosBundleId") or run_ios("info", {"project": str(root / "ios" / "Runner.xcodeproj")})["data"]["bundleId"]
    if not base:
        raise ConfigError("Runner Release configuration has no PRODUCT_BUNDLE_IDENTIFIER")
    return {name: base + flavor["iosSuffix"] for name, flavor in config["flavors"].items()}
