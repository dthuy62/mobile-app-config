from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .android import configure_android_flavors, validate_android_flavors
from .ios import run_ios
from .podfile import check_podfile_form, ensure_podfile_map, validate_podfile_map

IGNORE_LINE = "*_configs.json"


def _ios_payload(root: Path, config: dict[str, Any], bundle_ids: dict[str, str]) -> dict[str, Any]:
    return {
        "project": str(root / "ios" / "Runner.xcodeproj"),
        "appName": config["appName"],
        # None keeps the Runner and RunnerTests bundle ids as they are (2.0.0 behaviour).
        "baseBundleId": config.get("iosBundleId"),
        "flavors": {name: {"bundleId": bundle_ids[name], "appName": f["appName"]} for name, f in config["flavors"].items()},
    }


def write_dart_examples(root: Path, config: dict[str, Any]) -> None:
    for flavor in config["flavors"]:
        example = root / f"{flavor}_configs.json.example"
        if not example.exists():
            example.write_text(json.dumps({"BASE_URL": ""}, indent=2) + "\n")
    ignore = root / ".gitignore"
    text = ignore.read_text() if ignore.exists() else ""
    if IGNORE_LINE not in text.splitlines():
        ignore.write_text(text + ("" if not text or text.endswith("\n") else "\n") + IGNORE_LINE + "\n")


def configure_flavors(
    root: Path, config: dict[str, Any], packages: dict[str, str], bundle_ids: dict[str, str]
) -> list[str]:
    check_podfile_form(root)  # fail before any file is written
    configure_android_flavors(root, config)
    run_ios("flavors", _ios_payload(root, config, bundle_ids))
    ensure_podfile_map(root, config)
    write_dart_examples(root, config)
    first = next(iter(config["flavors"]))
    names = [f"{n}: {f['appName']} ({packages[n]} / {bundle_ids[n]})" for n, f in config["flavors"].items()]
    return [
        f"Configured flavors: {', '.join(config['flavors'])}",
        *names,
        f"Run: flutter run --flavor {first} --dart-define-from-file={first}_configs.json",
    ]


def validate_flavors(
    root: Path, config: dict[str, Any], bundle_ids: dict[str, str], platforms: tuple[str, ...] = ("android", "ios")
) -> list[str]:
    errors = validate_android_flavors(root, config) if "android" in platforms else []
    if "ios" in platforms:
        errors += run_ios("validate-flavors", _ios_payload(root, config, bundle_ids))["errors"]
        errors += validate_podfile_map(root, config)
    return errors
