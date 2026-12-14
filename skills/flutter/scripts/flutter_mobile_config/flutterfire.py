from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from android_mobile_config.gradle_kts import (
    GOOGLE_SERVICES_PLUGIN,
    GOOGLE_SERVICES_ROOT_PLUGIN,
    find_block_range,
)

from .config import BASES, ConfigError

APPLIED = re.compile(re.escape(GOOGLE_SERVICES_PLUGIN) + r"(?![^\n]*apply\s+false)")


def flutterfire_runs(
    config: dict[str, Any],
    flavors: list[str],
    packages: dict[str, str],
    bundle_ids: dict[str, str],
    platforms: tuple[str, ...] = ("android", "ios"),
) -> list[list[str]]:
    options_dir = config["firebase"]["optionsDir"]
    runs = []
    for flavor in flavors:
        common = [
            "configure",
            "--yes",
            f"--project={config['firebase']['flavors'][flavor]['project']}",
            f"--out={options_dir}/firebase_options_{flavor}.dart",
        ]
        android = [
            f"--android-package-name={packages.get(flavor, '')}",
            f"--android-out=android/app/src/{flavor}/google-services.json",
        ]
        if "ios" not in platforms:
            runs.append(common + ["--platforms=android", *android])
            continue
        # --ios-build-config takes one value in flutterfire 1.3.2 and 1.5.0, so each build config needs its own run.
        # Debug goes last so its --out Dart file covers every requested platform.
        has_android = "android" in platforms
        for build in sorted(BASES, key="Debug".__eq__):
            runs.append(
                common
                + [
                    f"--platforms={'android,ios' if build == 'Debug' and has_android else 'ios'}",
                    f"--ios-build-config={build}-{flavor}",
                ]
                + (android[:1] if has_android else [])
                + [f"--ios-bundle-id={bundle_ids[flavor]}"]
                + (android[1:] if has_android else [])
                + [f"--ios-out=ios/flavors/{flavor}/GoogleService-Info.plist"]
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


def dart_command(root: Path) -> list[str]:
    """`fvm dart` when the project pins Flutter with .fvmrc, else `dart`; a ConfigError when it is not installed."""
    command = ["fvm", "dart"] if (root / ".fvmrc").is_file() else ["dart"]
    if shutil.which(command[0]) is None:
        why = "the project has .fvmrc" if command[0] == "fvm" else "the project has no .fvmrc"
        raise ConfigError(f"{command[0]} not found ({why}); it is needed to format the Firebase options files")
    return command


def format_dart(root: Path, files: list[str]) -> None:
    """Format the options files flutterfire wrote, so a CI `dart format --set-exit-if-changed` step passes."""
    command = [*dart_command(root), "format", *files]
    result = subprocess.run(command, cwd=root, stdin=subprocess.DEVNULL, text=True, capture_output=True, check=False)
    if result.returncode != 0:
        raise ConfigError(f"{' '.join(command)} failed:\n{(result.stderr or result.stdout).strip()}")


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
    if not any(GOOGLE_SERVICES_PLUGIN in _code(android / name) for name in ("settings.gradle.kts", "build.gradle.kts")):
        _add_to_plugins(android / "build.gradle.kts", GOOGLE_SERVICES_ROOT_PLUGIN)
    app = android / "app" / "build.gradle.kts"
    if not app.is_file():
        raise ConfigError(f"Missing Kotlin Gradle file: {app}")
    if not APPLIED.search(_code(app)):
        _add_to_plugins(app, GOOGLE_SERVICES_PLUGIN)

