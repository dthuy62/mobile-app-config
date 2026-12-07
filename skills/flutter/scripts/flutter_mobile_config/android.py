from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from android_mobile_config.gradle_kts import configure_flavors, package_names, validate_flavors


def android_config(config: dict[str, Any]) -> dict[str, Any]:
    """Map the Flutter flavors config onto the native-Android plugin's config shape."""
    return {
        "module": "app",
        "dimension": "environment",
        "flavors": {
            name: {"applicationIdSuffix": f["androidSuffix"], "appName": f["appName"], "buildConfigFields": {}}
            for name, f in config["flavors"].items()
        },
    }


LABEL = re.compile(r'(<application\b[^>]*?\bandroid:label=")([^"]*)(")')
APP_NAME_RES = re.compile(r'<string\s+name="app_name"[^>]*>')


def _main(root: Path) -> Path:
    return root / "android" / "app" / "src" / "main"


def configure_android_flavors(root: Path, config: dict[str, Any]) -> None:
    configure_flavors(root / "android", android_config(config))
    # Flavor strings.xml only win if the manifest label points at the resource.
    manifest = _main(root) / "AndroidManifest.xml"
    text = manifest.read_text()
    new = LABEL.sub(r"\g<1>@string/app_name\g<3>", text, count=1)
    if new != text:
        manifest.write_text(new)
    strings = _main(root) / "res" / "values" / "strings.xml"
    entry = f'    <string name="app_name">{escape(config["appName"])}</string>\n'
    if not strings.exists():
        strings.parent.mkdir(parents=True, exist_ok=True)
        strings.write_text(f'<?xml version="1.0" encoding="utf-8"?>\n<resources>\n{entry}</resources>\n')
    elif not APP_NAME_RES.search(strings.read_text()):
        strings.write_text(strings.read_text().replace("</resources>", entry + "</resources>", 1))


def validate_android_flavors(root: Path, config: dict[str, Any]) -> list[str]:
    errors = validate_flavors(root / "android", android_config(config))
    manifest = _main(root) / "AndroidManifest.xml"
    match = LABEL.search(manifest.read_text()) if manifest.exists() else None
    if not match or match.group(2) != "@string/app_name":
        errors.append("AndroidManifest.xml <application> android:label must be @string/app_name")
    return errors


def android_packages(root: Path, config: dict[str, Any]) -> dict[str, str]:
    return package_names(root / "android", android_config(config))
