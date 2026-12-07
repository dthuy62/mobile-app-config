from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .android import android_packages, configure_android_flavors, validate_android_flavors
from .ios import ios_bundle_ids, run_ios
from .podfile import check_podfile_form, ensure_podfile_map, validate_podfile_map

IGNORE_LINE = "*_configs.json"


def _ios_payload(root: Path, config: dict[str, Any]) -> dict[str, Any]:
    ids = ios_bundle_ids(root, config)
    return {
        "project": str(root / "ios" / "Runner.xcodeproj"),
        "appName": config["appName"],
        "flavors": {name: {"bundleId": ids[name], "appName": f["appName"]} for name, f in config["flavors"].items()},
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


def configure_flavors(root: Path, config: dict[str, Any]) -> list[str]:
    check_podfile_form(root)  # fail before any file is written
    configure_android_flavors(root, config)
    run_ios("flavors", _ios_payload(root, config))
    ensure_podfile_map(root, config)
    write_dart_examples(root, config)
    first = next(iter(config["flavors"]))
    packages, bundle_ids = android_packages(root, config), ios_bundle_ids(root, config)
    names = [f"{n}: {f['appName']} ({packages[n]} / {bundle_ids[n]})" for n, f in config["flavors"].items()]
    return [
        f"Configured flavors: {', '.join(config['flavors'])}",
        *names,
        f"Run: flutter run --flavor {first} --dart-define-from-file={first}_configs.json",
    ]


def validate_flavors(root: Path, config: dict[str, Any]) -> list[str]:
    result = run_ios("validate-flavors", _ios_payload(root, config))
    return validate_android_flavors(root, config) + result["errors"] + validate_podfile_map(root, config)
