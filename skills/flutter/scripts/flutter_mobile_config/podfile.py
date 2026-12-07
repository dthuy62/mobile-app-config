from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .config import BASES, ConfigError

# No Podfile means Swift Package Manager (Flutter 3.44+ default): nothing to map. Rerun `flavors` once Flutter
# writes a Podfile, since its template map only lists Debug/Profile/Release.
# shortcut: only matches the single-hash form of Flutter's template, not a hand-rewritten project line.
PROJECT = re.compile(r"^project 'Runner', \{.*?^\}", re.S | re.M)


def expected_map(config: dict[str, Any]) -> dict[str, str]:
    names = list(BASES) + [f"{base}-{flavor}" for flavor in config["flavors"] for base in BASES]
    return {name: ":debug" if name.startswith("Debug") else ":release" for name in names}


def _podfile(root: Path) -> Path:
    return root / "ios" / "Podfile"


def check_podfile_form(root: Path) -> None:
    path = _podfile(root)
    if path.exists() and not PROJECT.search(path.read_text()):
        raise ConfigError("ios/Podfile has no `project 'Runner', {...}` map")


def ensure_podfile_map(root: Path, config: dict[str, Any]) -> None:
    """Rewrite the map; check_podfile_form has already confirmed a Podfile has one."""
    path = _podfile(root)
    if not path.exists():
        return
    text = path.read_text()
    body = "".join(f"  '{name}' => {mode},\n" for name, mode in expected_map(config).items())
    new = PROJECT.sub(lambda _m: f"project 'Runner', {{\n{body}}}", text, count=1)
    if new != text:
        path.write_text(new)


def validate_podfile_map(root: Path, config: dict[str, Any]) -> list[str]:
    path = _podfile(root)
    if not path.exists():
        return []
    match = PROJECT.search(path.read_text())
    if not match:
        return ["ios/Podfile has no `project 'Runner', {...}` map"]
    actual = dict(re.findall(r"'([^']+)'\s*=>\s*(:\w+)", match.group(0)))
    return [
        f"ios/Podfile project map must contain '{name}' => {mode}"
        for name, mode in expected_map(config).items()
        if actual.get(name) != mode
    ]
