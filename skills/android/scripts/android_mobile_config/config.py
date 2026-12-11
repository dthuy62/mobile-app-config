from __future__ import annotations

import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any

CONFIG_NAME = "android-app-config.json"

DEFAULT_CONFIG: dict[str, Any] = {
    "module": "app",
    "dimension": "environment",
    "flavors": {
        "dev": {
            "applicationIdSuffix": ".dev",
            "appName": "[DEV] My App",
            "buildConfigFields": {
                "APP_ENVIRONMENT": "dev",
                "APP_BASE_URL": "http://10.0.2.2:3000",
            },
        },
        "stg": {
            "applicationIdSuffix": ".stg",
            "appName": "[STG] My App",
            "buildConfigFields": {
                "APP_ENVIRONMENT": "stg",
                "APP_BASE_URL": "",
            },
        },
        "prod": {
            "applicationIdSuffix": "",
            "appName": "My App",
            "buildConfigFields": {
                "APP_ENVIRONMENT": "prod",
                "APP_BASE_URL": "",
            },
        },
    },
    "networkSecurity": {"enabled": False},
    "packageName": {
        "applicationId": "",
    },
    "firebase": {
        "enabled": False,
        "mode": "single",
        "project": "",
        "createApps": False,
        "flavors": {
            "dev": {"project": ""},
            "stg": {"project": ""},
            "prod": {"project": ""},
        },
    },
    "assets": {
        "enabled": False,
        "sourceIcon": "",
        "types": ["app-icons"],
        "appIcons": {
            "image": "",
            "backgroundColor": "#FFFFFF",
            "monochromeImage": "",
        },
        "splashScreens": {
            "image": "",
            "backgroundColor": "#FFFFFF",
            "darkImage": "",
            "darkBackgroundColor": "",
        },
        "generateLauncherIcon": True,
        "generateAdaptiveIcon": True,
        "generateSplashIcon": True,
        "generateNotificationIcon": True,
    },
}


class ConfigError(RuntimeError):
    pass


def config_path(root: Path) -> Path:
    return root / CONFIG_NAME


def flavor_app_name(flavor: str, app_name: str) -> str:
    """prod keeps the plain name; every other flavor gets a prefix such as [DEV] or [STG]."""
    return app_name if flavor == "prod" else f"[{flavor.upper()}] {app_name}"


def load_or_init(root: Path, *, force: bool = False) -> tuple[dict[str, Any], bool]:
    path = config_path(root)
    if path.exists() and not force:
        return load_config(path), False
    config = infer_config(root)
    write_config(path, config)
    return config, True


def load_or_infer(root: Path) -> dict[str, Any]:
    path = config_path(root)
    if path.exists():
        return load_config(path)
    return infer_config(root)


def load_config(path: Path) -> dict[str, Any]:
    try:
        raw = json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"{path} must contain a JSON object")
    return normalize_config(raw)


def write_config(path: Path, config: dict[str, Any]) -> None:
    path.write_text(json.dumps(normalize_config(config), indent=2, sort_keys=False) + "\n")


def normalize_config(raw: dict[str, Any]) -> dict[str, Any]:
    config = deepcopy(DEFAULT_CONFIG)
    deep_update(config, raw)
    if isinstance(raw.get("flavors"), dict):
        # The file decides which flavors exist; defaults only fill fields of those flavors.
        config["flavors"] = {name: config["flavors"][name] for name in raw["flavors"]}
        # BuildConfig fields written in the file are the project's own; never mix default keys into them.
        for name, flavor in raw["flavors"].items():
            if isinstance(flavor, dict) and isinstance(flavor.get("buildConfigFields"), dict):
                config["flavors"][name]["buildConfigFields"] = deepcopy(flavor["buildConfigFields"])
    if not isinstance(config.get("flavors"), dict) or not config["flavors"]:
        raise ConfigError("Config must define at least one flavor")
    return config


def deep_update(target: dict[str, Any], source: dict[str, Any]) -> None:
    for key, value in source.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            deep_update(target[key], value)
        else:
            target[key] = value


def infer_config(root: Path) -> dict[str, Any]:
    config = deepcopy(DEFAULT_CONFIG)
    module = infer_module(root)
    config["module"] = module
    gradle_path = root / module / "build.gradle.kts"
    if not gradle_path.exists():
        return config

    text = gradle_path.read_text()
    dimension = infer_dimension(text)
    if dimension:
        config["dimension"] = dimension

    app_name = infer_app_name(root, module) or config["flavors"]["prod"]["appName"]
    flavors = infer_flavors(text, app_name)
    if flavors:
        config["flavors"] = flavors
    else:
        for name, flavor in config["flavors"].items():
            flavor["appName"] = flavor_app_name(name, app_name)
    return config


def infer_module(root: Path) -> str:
    """app when it exists; never a guess among other modules, which may be libraries."""
    if (root / "app" / "build.gradle.kts").exists():
        return "app"
    modules = sorted(path.parent.name for path in root.glob("*/build.gradle.kts"))
    if modules:
        raise ConfigError(
            f"No app/build.gradle.kts, and the application module could be any of: {', '.join(modules)}. "
            'Create android-app-config.json with {"module": "<name>"}, then rerun'
        )
    return "app"  # later steps report the missing app/build.gradle.kts


def infer_dimension(text: str) -> str | None:
    patterns = [
        r'flavorDimensions\s*\+=\s*"([^"]+)"',
        r'flavorDimensions\s*\(\s*"([^"]+)"\s*\)',
        r'flavorDimensions\.add\s*\(\s*"([^"]+)"\s*\)',
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1)
    return None


def infer_flavors(text: str, app_name: str) -> dict[str, Any]:
    product_flavors = find_plain_block(text, "productFlavors")
    if product_flavors is None:
        return {}
    flavors: dict[str, Any] = {}
    for name, block in find_named_blocks(product_flavors, "create"):
        suffix = ""
        suffix_match = re.search(r'applicationIdSuffix\s*=\s*"([^"]*)"', block)
        if suffix_match:
            suffix = suffix_match.group(1)
        fields: dict[str, str] = {}
        for field_match in re.finditer(
            r'buildConfigField\s*\(\s*"String"\s*,\s*"([^"]+)"\s*,\s*"((?:\\"|[^"])*)"\s*\)',
            block,
        ):
            fields[field_match.group(1)] = _unquote_kotlin_string(field_match.group(2))
        flavors[name] = {
            "applicationIdSuffix": suffix,
            "appName": flavor_app_name(name, app_name),
            "buildConfigFields": fields,
        }
    return flavors


def find_plain_block(text: str, name: str) -> str | None:
    match = re.search(rf"\b{re.escape(name)}\s*\{{", text)
    if not match:
        return None
    open_index = text.find("{", match.start())
    end = find_matching_brace(text, open_index)
    if end == -1:
        return None
    return text[open_index + 1 : end]


def find_named_blocks(text: str, function_name: str) -> list[tuple[str, str]]:
    results: list[tuple[str, str]] = []
    pattern = re.compile(rf'{re.escape(function_name)}\("([^"]+)"\)\s*\{{')
    for match in pattern.finditer(text):
        start = match.end() - 1
        end = find_matching_brace(text, start)
        if end != -1:
            results.append((match.group(1), text[start + 1 : end]))
    return results


def find_matching_brace(text: str, open_index: int) -> int:
    depth = 0
    in_string = False
    escaped = False
    for index in range(open_index, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return index
    return -1


def infer_app_name(root: Path, module: str) -> str | None:
    strings_path = root / module / "src" / "main" / "res" / "values" / "strings.xml"
    if not strings_path.exists():
        return None
    match = re.search(
        r'<string\s+name="app_name"\s*>(.*?)</string>',
        strings_path.read_text(),
        re.DOTALL,
    )
    if not match:
        return None
    return match.group(1).strip()


def _unquote_kotlin_string(value: str) -> str:
    if value.startswith('\\"') and value.endswith('\\"'):
        return value[2:-2]
    return value.replace('\\"', '"')
