from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

from android_mobile_config.assets import DENSITIES, load_pillow

from .config import ConfigError
from .flavors import validate_flavors
from .ios import run_ios

ADAPTIVE_XML = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
    '    <background android:drawable="@drawable/ic_launcher_flavor" />\n'
    '    <foreground android:drawable="@android:color/transparent" />\n'
    "</adaptive-icon>\n"
)
CONTENTS_JSON = json.dumps(
    {
        "images": [{"filename": "icon.png", "idiom": "universal", "platform": "ios", "size": "1024x1024"}],
        "info": {"author": "xcode", "version": 1},
    },
    indent=2,
) + "\n"


def apply_icon_args(config: dict[str, Any], values: list[str] | None) -> bool:
    for value in values or []:
        flavor, _, path = value.partition("=")
        if flavor not in config["flavors"]:
            raise ConfigError(f"Unknown flavor {flavor!r}; expected one of: {', '.join(config['flavors'])}")
        if not path:
            raise ConfigError("--flavor must use NAME=PATH")
        config.setdefault("icons", {})[flavor] = path
    return bool(values)


def _outputs(root: Path, flavor: str, adaptive: str | None) -> dict[Path, int | None]:
    """Every file `icons` writes for a flavor -> its PNG size (None for text files)."""
    res = root / "android" / "app" / "src" / flavor / "res"
    iconset = root / "ios" / "Runner" / "Assets.xcassets" / f"AppIcon-{flavor}.appiconset"
    files: dict[Path, int | None] = {res / folder / "ic_launcher.png": size for folder, size in DENSITIES.items()}
    if adaptive:  # main's adaptive icon would win over the flavor's legacy mipmaps on API 26+
        files[res / "drawable-nodpi" / "ic_launcher_flavor.png"] = 432
        files[res / adaptive / "ic_launcher.xml"] = None
    files[iconset / "icon.png"] = 1024
    files[iconset / "Contents.json"] = None
    return files


def _adaptive(root: Path) -> str | None:
    """The folder of main's adaptive icon; the flavor's goes in the same one so it overrides it."""
    res = root / "android" / "app" / "src" / "main" / "res"
    return next((d for d in ("mipmap-anydpi-v26", "mipmap-anydpi") if (res / d / "ic_launcher.xml").exists()), None)


def write_bytes(path: Path, data: bytes) -> None:
    if not path.exists() or path.read_bytes() != data:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def _png(image: Any, size: int, *, opaque: bool) -> bytes:
    from PIL import Image

    resized = image.resize((size, size), Image.LANCZOS)
    if opaque:  # App Store rejects app icons with an alpha channel
        resized = Image.alpha_composite(Image.new("RGBA", resized.size, "white"), resized).convert("RGB")
    out = io.BytesIO()
    resized.save(out, "PNG")
    return out.getvalue()


def _open(root: Path, source: str) -> Any:
    from PIL import Image

    path = root / source
    try:
        image = Image.open(path).convert("RGBA")
    except OSError as exc:
        raise ConfigError(f"Cannot read icon {path}: {exc}") from exc
    if image.width != image.height or image.width < 1024:
        raise ConfigError(f"Icon {source} is {image.width}x{image.height}; use a square PNG of at least 1024x1024")
    return image


def _ios_payload(root: Path, config: dict[str, Any]) -> dict[str, Any]:
    return {"project": str(root / "ios" / "Runner.xcodeproj"), "flavors": list(config.get("icons", {}))}


def configure_icons(root: Path, config: dict[str, Any], bundle_ids: dict[str, str]) -> list[str]:
    icons = config.get("icons", {})
    if not icons:
        raise ConfigError("No icons configured; pass --flavor NAME=PATH")
    for flavor in icons:
        if flavor not in config["flavors"]:
            raise ConfigError(f"Unknown flavor {flavor!r} in icons; expected one of: {', '.join(config['flavors'])}")
    if validate_flavors(root, config, bundle_ids):
        raise ConfigError("Flavors are not configured; run flutter-app-config flavors first")
    load_pillow()
    images = {flavor: _open(root, source) for flavor, source in icons.items()}  # all checked before any write
    adaptive = _adaptive(root)
    for flavor, image in images.items():
        for path, size in _outputs(root, flavor, adaptive).items():
            if size is not None:
                write_bytes(path, _png(image, size, opaque=path.parent.suffix == ".appiconset"))
            else:
                write_bytes(path, (CONTENTS_JSON if path.name == "Contents.json" else ADAPTIVE_XML).encode())
    run_ios("icons", _ios_payload(root, config))
    return [f"Icons set for: {', '.join(icons)}"]


def validate_icons(root: Path, config: dict[str, Any]) -> list[str]:
    adaptive = _adaptive(root)
    missing = [
        f"Missing {path.relative_to(root)}"
        for flavor in config.get("icons", {})
        for path in _outputs(root, flavor, adaptive)
        if not path.exists()
    ]
    return missing + run_ios("validate-icons", _ios_payload(root, config))["errors"]
