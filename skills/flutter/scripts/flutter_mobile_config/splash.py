from __future__ import annotations

import io
import json
import re
from pathlib import Path
from typing import Any

from android_mobile_config.assets import load_pillow, padded, validate_color

from .config import ConfigError
from .icons import write_bytes

RES = Path("android/app/src/main/res")
ASSETS = Path("ios/Runner/Assets.xcassets")
STORYBOARD = Path("ios/Runner/Base.lproj/LaunchScreen.storyboard")
# The source logo is drawn at 4x (xxxhdpi); other densities and iOS @1x-@3x scale down from it.
ANDROID_SCALES = {"mdpi": 1, "hdpi": 1.5, "xhdpi": 2, "xxhdpi": 3, "xxxhdpi": 4}
IOS_SCALES = (1, 2, 3)
VIEW_BACKGROUND = re.compile(r'(<view key="view".*?)<color key="backgroundColor"[^>]*/>', re.S)
RESOURCES = re.compile(r"<resources>.*?</resources>", re.S)
INFO = {"author": "xcode", "version": 1}
DARK = [{"appearance": "luminosity", "value": "dark"}]


def apply_splash_args(config: dict[str, Any], args: Any) -> bool:
    values = {"image": args.image, "background": args.background, "darkImage": args.dark_image,
              "darkBackground": args.dark_background}
    if not any(values.values()):
        return False
    config["splash"] = {**config.get("splash", {}), **{key: value for key, value in values.items() if value}}
    return True


def _image(root: Path, source: str) -> Any:
    from PIL import Image

    try:
        return Image.open(root / source).convert("RGBA")
    except OSError as exc:
        raise ConfigError(f"Cannot read splash image {root / source}: {exc}") from exc


def _encode(image: Any) -> bytes:
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def _png(image: Any, size: tuple[int, int]) -> bytes:
    from PIL import Image

    return _encode(image.resize(size, Image.LANCZOS))


def _scaled(image: Any, scale: float) -> tuple[int, int]:
    return max(1, int(image.width * scale / 4)), max(1, int(image.height * scale / 4))


def _layer_list(color: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<layer-list xmlns:android="http://schemas.android.com/apk/res/android">\n'
        f'    <item><shape><solid android:color="{color}" /></shape></item>\n'
        '    <item><bitmap android:gravity="center" android:src="@drawable/splash_logo" /></item>\n'
        "</layer-list>\n"
    ).encode()


def _v31_styles(parent: str, color: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<resources>\n"
        f'    <style name="LaunchTheme" parent="{parent}">\n'
        '        <item name="android:windowBackground">@drawable/launch_background</item>\n'
        f'        <item name="android:windowSplashScreenBackground">{color}</item>\n'
        '        <item name="android:windowSplashScreenAnimatedIcon">@drawable/splash_icon</item>\n'
        "    </style>\n"
        "</resources>\n"
    ).encode()


def _launch_parent(root: Path, folder: str, fallback: str) -> str:
    path = root / RES / folder / "styles.xml"
    match = re.search(r'<style name="LaunchTheme" parent="([^"]+)"', path.read_text()) if path.exists() else None
    return match.group(1) if match else fallback


def _components(color: str) -> dict[str, str]:
    return {"alpha": "1.000", "red": f"0x{color[1:3].upper()}", "green": f"0x{color[3:5].upper()}",
            "blue": f"0x{color[5:7].upper()}"}


def _storyboard(text: str, color: str, size: tuple[int, int]) -> str:
    if not VIEW_BACKGROUND.search(text) or not RESOURCES.search(text):
        raise ConfigError(f"{STORYBOARD} is not Flutter's template layout (view backgroundColor and <resources>)")
    rgb = " ".join(f'{name}="{int(color[i:i + 2], 16) / 255:.3f}"' for name, i in (("red", 1), ("green", 3), ("blue", 5)))
    # shortcut: regenerates <resources> with only LaunchImage and LaunchBackground, as in Flutter's template.
    resources = (
        f'<resources>\n        <image name="LaunchImage" width="{size[0]}" height="{size[1]}"/>\n'
        f'        <namedColor name="LaunchBackground">\n'
        f'            <color {rgb} alpha="1" colorSpace="custom" customColorSpace="sRGB"/>\n'
        "        </namedColor>\n    </resources>"
    )
    text = VIEW_BACKGROUND.sub(lambda m: m.group(1) + '<color key="backgroundColor" name="LaunchBackground"/>', text, 1)
    return RESOURCES.sub(lambda _m: resources, text, 1)


def _outputs(root: Path, splash: dict[str, Any], light: Any = None, dark: Any = None) -> dict[Path, Any]:
    """Every file `splash` writes -> its bytes (None when only listing paths for validation)."""
    def png(image: Any, size: Any) -> Any:
        return None if image is None else _png(image, size)

    background = splash["background"]
    night = splash.get("darkBackground") or background
    has_dark = bool(splash.get("darkImage") or splash.get("darkBackground"))
    files: dict[Path, Any] = {}
    for folder in ("drawable", "drawable-v21"):
        files[root / RES / folder / "launch_background.xml"] = _layer_list(background)
    for density, scale in ANDROID_SCALES.items():
        files[root / RES / f"drawable-{density}" / "splash_logo.png"] = png(light, light and _scaled(light, scale))
    # Android 12+ masks the icon to a 192dp circle inside 288dp: 0.47 keeps a square logo's corners.
    files[root / RES / "drawable-nodpi" / "splash_icon.png"] = None if light is None else _encode(padded(light, 1152, 0.47))
    files[root / RES / "values-v31" / "styles.xml"] = _v31_styles(
        _launch_parent(root, "values", "@android:style/Theme.Light.NoTitleBar"), background)
    # values-night outranks values-v31, so dark devices need values-night-v31 even with no dark colors.
    files[root / RES / "values-night-v31" / "styles.xml"] = _v31_styles(
        _launch_parent(root, "values-night", "@android:style/Theme.Black.NoTitleBar"), night)
    if has_dark:
        files[root / RES / "drawable-night" / "launch_background.xml"] = _layer_list(night)
    if splash.get("darkImage"):
        for density, scale in ANDROID_SCALES.items():
            files[root / RES / f"drawable-night-{density}" / "splash_logo.png"] = png(dark, dark and _scaled(dark, scale))
        files[root / RES / "drawable-night-nodpi" / "splash_icon.png"] = None if dark is None else _encode(
            padded(dark, 1152, 0.47))

    imageset = root / ASSETS / "LaunchImage.imageset"
    images = []
    for variant, image, appearance in (("LaunchImage", light, None), ("LaunchImageDark", dark, DARK)):
        if variant == "LaunchImageDark" and not splash.get("darkImage"):
            continue
        for scale in IOS_SCALES:
            name = f"{variant}{'' if scale == 1 else f'@{scale}x'}.png"
            files[imageset / name] = png(image, image and _scaled(image, scale))
            entry = {"filename": name, "idiom": "universal", "scale": f"{scale}x"}
            images.append({**entry, "appearances": appearance} if appearance else entry)
    files[imageset / "Contents.json"] = (json.dumps({"images": images, "info": INFO}, indent=2) + "\n").encode()
    colors = [{"color": {"color-space": "srgb", "components": _components(background)}, "idiom": "universal"}]
    if has_dark:
        colors.append({"appearances": DARK, "color": {"color-space": "srgb", "components": _components(night)},
                       "idiom": "universal"})
    files[root / ASSETS / "LaunchBackground.colorset" / "Contents.json"] = (
        json.dumps({"colors": colors, "info": INFO}, indent=2) + "\n").encode()
    return files


def _checked(config: dict[str, Any]) -> dict[str, Any]:
    splash = config.get("splash") or {}
    if not splash.get("image") or not splash.get("background"):
        raise ConfigError("Splash needs --image PATH and --background #RRGGBB")
    for key in ("background", "darkBackground"):
        if splash.get(key):
            validate_color(splash[key])
    return splash


def _read_storyboard(root: Path) -> str:
    try:
        return (root / STORYBOARD).read_text()
    except OSError as exc:
        raise ConfigError(f"Cannot read {STORYBOARD}: {exc}") from exc


def _stale_night_files(root: Path) -> list[Path]:
    """Dark-mode files a run with dark options writes; a run without them must remove them."""
    res, imageset = root / RES, root / ASSETS / "LaunchImage.imageset"
    names = ("launch_background.xml", "splash_logo.png", "splash_icon.png")
    return [p for name in names for p in res.glob(f"drawable-night*/{name}")] + list(imageset.glob("LaunchImageDark*.png"))


def configure_splash(root: Path, config: dict[str, Any]) -> list[str]:
    splash = _checked(config)
    load_pillow()
    light = _image(root, splash["image"])
    dark = _image(root, splash["darkImage"]) if splash.get("darkImage") else None
    # Refuse before any write: an unknown storyboard, or v31 styles this command would overwrite.
    text = _storyboard(_read_storyboard(root), splash["background"], _scaled(light, 1))
    for folder in ("values-v31", "values-night-v31"):
        path = root / RES / folder / "styles.xml"
        others = sorted(set(re.findall(r'<style name="([^"]+)"', path.read_text())) - {"LaunchTheme"}) if path.exists() else []
        if others:
            raise ConfigError(f"{path.relative_to(root)} also defines {', '.join(others)}; move them out, then rerun splash")
    outputs = _outputs(root, splash, light, dark)
    for path in _stale_night_files(root):
        if path not in outputs:
            path.unlink()
    for path, data in outputs.items():
        write_bytes(path, data)
    write_bytes(root / STORYBOARD, text.encode())
    return ["Splash screen set for all flavors"]


def validate_splash(root: Path, config: dict[str, Any]) -> list[str]:
    splash = _checked(config)
    errors = [f"Missing {path.relative_to(root)}" for path in _outputs(root, splash) if not path.exists()]
    storyboard = root / STORYBOARD
    if not storyboard.exists() or 'name="LaunchBackground"' not in storyboard.read_text():
        errors.append(f"{STORYBOARD} does not use the LaunchBackground color")
    return errors
