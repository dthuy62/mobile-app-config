from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Any

from android_mobile_config.gradle_kts import (
    GOOGLE_SERVICES_PLUGIN,
    GOOGLE_SERVICES_ROOT_PLUGIN,
    find_block_range,
)

from .android import android_packages
from .config import ConfigError
from .ios import ios_bundle_ids

PLUGIN_ID_CALL = GOOGLE_SERVICES_PLUGIN
APPLIED = re.compile(re.escape(GOOGLE_SERVICES_PLUGIN) + r"(?![^\n]*apply\s+false)")
# --ios-build-config takes one value in flutterfire 1.3.2 and 1.5.0, so each build config needs its own run.
# Debug (android+ios) goes last so its --out Dart file covers both platforms.
BUILD_CONFIGS = (("ios", "Profile"), ("ios", "Release"), ("android,ios", "Debug"))


def flutterfire_runs(root: Path, config: dict[str, Any], flavors: list[str] | None = None) -> list[list[str]]:
    packages, bundle_ids = android_packages(root, config), ios_bundle_ids(root, config)
    options_dir = config["firebase"]["optionsDir"]
    runs = []
    for flavor in config["flavors"] if flavors is None else flavors:
        for platforms, build in BUILD_CONFIGS:
            runs.append(
                [
                    "configure",
                    "--yes",
                    f"--project={config['firebase']['flavors'][flavor]['project']}",
                    f"--out={options_dir}/firebase_options_{flavor}.dart",
                    f"--platforms={platforms}",
                    f"--ios-build-config={build}-{flavor}",
                    f"--android-package-name={packages[flavor]}",
                    f"--ios-bundle-id={bundle_ids[flavor]}",
                    f"--android-out=android/app/src/{flavor}/google-services.json",
                    f"--ios-out=ios/flavors/{flavor}/GoogleService-Info.plist",
                ]
            )
    return runs


def run_flutterfire(root: Path, args: list[str]) -> None:
    raw = os.environ.get("FLUTTER_APP_CONFIG_FLUTTERFIRE_TIMEOUT", "300")
    try:
        timeout = float(raw)
    except ValueError as exc:
        raise ConfigError(f"FLUTTER_APP_CONFIG_FLUTTERFIRE_TIMEOUT must be a number of seconds, got {raw!r}") from exc
    try:
        result = subprocess.run(
            ["flutterfire", *args],
            cwd=root,
            env={**os.environ, "CI": "true"},
            stdin=subprocess.DEVNULL,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ConfigError(
            f"flutterfire did not finish in {timeout:g}s; run it once by hand to answer any prompt, then rerun"
        ) from exc
    if result.returncode != 0:
        raise ConfigError(f"flutterfire {' '.join(args)} failed:\n{(result.stderr or result.stdout).strip()}")


def _code(path: Path) -> str:
    """File text without comments; empty when the file does not exist."""
    if not path.is_file():
        return ""
    return re.sub(r"//[^\n]*", "", re.sub(r"/\*.*?\*/", "", path.read_text(), flags=re.DOTALL))


def _add_to_plugins(path: Path, line: str) -> None:
    if not path.is_file():
        raise ConfigError(f"Missing Kotlin Gradle file: {path}")
    text = path.read_text()
    block = find_block_range(text, "plugins")
    if block is None:
        path.write_text(f"plugins {{\n  {line}\n}}\n\n{text}")
        return
    _start, open_index, close_index = block
    body = text[open_index + 1 : close_index].rstrip()
    path.write_text(text[: open_index + 1] + body + f"\n  {line}\n" + text[close_index:])


def ensure_google_services_once(root: Path) -> None:
    """Declare the plugin once (settings or root, flutterfire may have done it) and apply it in the app module."""
    android = root / "android"
    if not any(PLUGIN_ID_CALL in _code(android / name) for name in ("settings.gradle.kts", "build.gradle.kts")):
        _add_to_plugins(android / "build.gradle.kts", GOOGLE_SERVICES_ROOT_PLUGIN)
    app = android / "app" / "build.gradle.kts"
    if not app.is_file():
        raise ConfigError(f"Missing Kotlin Gradle file: {app}")
    if not APPLIED.search(_code(app)):
        _add_to_plugins(app, GOOGLE_SERVICES_PLUGIN)

