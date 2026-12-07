from __future__ import annotations

import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any
from xml.sax.saxutils import unescape

from android_mobile_config.config import ConfigError, deep_update

__all__ = [
    "CONFIG_NAME",
    "ConfigError",
    "config_path",
    "infer_app_name",
    "load_or_infer",
    "load_or_init",
    "normalize_config",
    "persist_app_name",
    "preflight_layout",
    "write_config",
]

CONFIG_NAME = "flutter-app-config.json"
FLAVOR_NAME = re.compile(r"^[a-z][a-z0-9]*$")
# flavor -> (app name prefix, Android/iOS suffix)
DEFAULT_FLAVORS = {
    "development": ("[DEV] ", ".dev"),
    "staging": ("[STG] ", ".staging"),
    "production": ("", ""),
}


def config_path(root: Path) -> Path:
    return root / CONFIG_NAME


def default_config(app_name: str) -> dict[str, Any]:
    return {
        "appName": app_name,
        "flavors": {
            name: {"appName": prefix + app_name, "androidSuffix": suffix, "iosSuffix": suffix}
            for name, (prefix, suffix) in DEFAULT_FLAVORS.items()
        },
        "firebase": {
            "enabled": False,
            "createApps": False,
            "optionsDir": "lib",
            "googleSignIn": False,
            "flavors": {name: {"project": ""} for name in DEFAULT_FLAVORS},
        },
    }


def infer_app_name(root: Path) -> str:
    plist = root / "ios" / "Runner" / "Info.plist"
    if plist.exists():
        match = re.search(r"<key>CFBundleDisplayName</key>\s*<string>([^<]*)</string>", plist.read_text())
        if match and match.group(1).strip() and not match.group(1).startswith("$("):
            return unescape(match.group(1))
    manifest = root / "android" / "app" / "src" / "main" / "AndroidManifest.xml"
    if manifest.exists():
        match = re.search(r'android:label="([^"]*)"', manifest.read_text())
        if match and not match.group(1).startswith("@"):
            return unescape(match.group(1))
        if match and match.group(1) == "@string/app_name":
            strings = manifest.parent / "res" / "values" / "strings.xml"
            if strings.exists():
                res = re.search(r'<string\s+name="app_name"[^>]*>(.*?)</string>', strings.read_text(), re.DOTALL)
                if res:
                    return unescape(res.group(1))
    pubspec = root / "pubspec.yaml"
    if pubspec.exists():
        match = re.search(r"^name:\s*(\S+)", pubspec.read_text(), re.MULTILINE)
        if match:
            return match.group(1).strip("\"'")
    raise ConfigError("Cannot infer the app name: no android:label in AndroidManifest.xml and no name in pubspec.yaml")


def normalize_config(raw: dict[str, Any], app_name: str | None = None) -> dict[str, Any]:
    app_name = raw.get("appName") or app_name or ""
    defaults = default_config(app_name)["flavors"]
    config = default_config(app_name)
    deep_update(config, raw)
    if isinstance(raw.get("flavors"), dict) and raw["flavors"]:
        # The file decides which flavors exist; defaults only fill fields of those flavors.
        flavors = {}
        for name, flavor in raw["flavors"].items():
            fallback = defaults.get(name, {"appName": app_name, "androidSuffix": f".{name}", "iosSuffix": f".{name}"})
            flavors[name] = {**fallback, **(flavor if isinstance(flavor, dict) else {})}
        config["flavors"] = flavors
        projects = config["firebase"]["flavors"]
        config["firebase"]["flavors"] = {name: projects.get(name, {"project": ""}) for name in flavors}
    return config


def load_config(root: Path) -> dict[str, Any]:
    path = config_path(root)
    try:
        raw = json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"{path} must contain a JSON object")
    return normalize_config(raw, None if raw.get("appName") else infer_app_name(root))


def infer_config(root: Path) -> dict[str, Any]:
    return default_config(infer_app_name(root))


def load_or_infer(root: Path) -> dict[str, Any]:
    path = config_path(root)
    if path.exists():
        return load_config(root)
    return infer_config(root)


def load_or_init(root: Path, *, force: bool = False) -> tuple[dict[str, Any], bool]:
    path = config_path(root)
    if path.exists() and not force:
        return load_config(root), False
    config = infer_config(root)
    write_config(path, config)
    return config, True


def write_config(path: Path, config: dict[str, Any]) -> None:
    path.write_text(json.dumps(deepcopy(config), indent=2) + "\n")


def persist_app_name(root: Path, config: dict[str, Any]) -> bool:
    """Record the resolved appName so later runs never re-infer it; returns True if the file changed."""
    path = config_path(root)
    if not path.exists():
        write_config(path, config)
        return True
    raw = json.loads(path.read_text())
    if raw.get("appName"):
        return False
    raw["appName"] = config["appName"]
    write_config(path, raw)
    return True


def preflight_layout(root: Path, config: dict[str, Any]) -> None:
    if (root / "android" / "app" / "build.gradle").exists():
        raise ConfigError("android/app/build.gradle (Groovy) found; only Kotlin DSL (build.gradle.kts) is supported")
    required = (
        "android/app/build.gradle.kts",
        "android/settings.gradle.kts",
        "ios/Flutter/Debug.xcconfig",
        "ios/Flutter/Release.xcconfig",
        "ios/Runner.xcodeproj",
        "ios/Runner.xcodeproj/xcshareddata/xcschemes/Runner.xcscheme",
    )
    for rel in required:
        if not (root / rel).exists():
            raise ConfigError(f"{rel} not found; expected a Flutter project root with android/ and ios/")
    if not (root / "ios" / "Podfile").exists():
        raise ConfigError("ios/Podfile not found. Generate it first: flutter build ios --config-only")
    for name in config["flavors"]:
        if not FLAVOR_NAME.match(name):
            raise ConfigError(f"Invalid flavor name {name!r}: must match {FLAVOR_NAME.pattern}")
    # xcconfig values end at `//` or a newline, so such a name would be truncated silently.
    names = {"appName": config.get("appName", "")}
    names.update({f"flavors.{n}.appName": f["appName"] for n, f in config["flavors"].items()})
    for label, raw in names.items():
        value = str(raw)
        if "//" in value or "\n" in value or "\r" in value:
            raise ConfigError(f"{label} {value!r} must not contain '//' or a line break (xcconfig would truncate it)")
    from .ios import run_ios  # ios imports this module

    bases = ("Debug", "Profile", "Release")
    allowed = set(bases) | {f"{base}-{name}" for base in bases for name in config["flavors"]}
    configs = run_ios("info", {"project": str(root / "ios" / "Runner.xcodeproj")})["data"]["configurations"]
    unknown = [name for name in configs if name not in allowed]
    if unknown:
        raise ConfigError(
            f"ios/Runner.xcodeproj has build configurations {', '.join(unknown)}; only Debug/Profile/Release "
            "and <Base>-<flavor> for configured flavors are supported"
        )
