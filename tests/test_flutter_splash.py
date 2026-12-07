from __future__ import annotations

import json
import subprocess

import pytest

from .flutter_helpers import copy_flutter_fixture, git_snapshot, run_flutter_cli

if subprocess.run(["ruby", "-e", 'require "xcodeproj"'], capture_output=True, check=False).returncode != 0:
    pytest.skip("Ruby with the xcodeproj gem is required: preflight calls ios_project.rb", allow_module_level=True)
Image = pytest.importorskip("PIL.Image")

RES = "android/app/src/main/res"
ASSETS = "ios/Runner/Assets.xcassets"
STORYBOARD = "ios/Runner/Base.lproj/LaunchScreen.storyboard"
DARK = [{"appearance": "luminosity", "value": "dark"}]


def project_with_logos(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    Image.new("RGBA", (400, 300), (10, 20, 30, 255)).save(project / "logo.png")
    Image.new("RGBA", (400, 300), (250, 250, 250, 255)).save(project / "dark.png")
    return project


def read(project, rel):
    return (project / rel).read_text()


def test_splash_end_to_end(tmp_path):
    project = project_with_logos(tmp_path)
    result = run_flutter_cli(project, "splash", "--image", "logo.png", "--background", "#123456")
    assert result.returncode == 0, result.stderr

    sizes = {"mdpi": (100, 75), "hdpi": (150, 112), "xhdpi": (200, 150), "xxhdpi": (300, 225), "xxxhdpi": (400, 300)}
    for density, size in sizes.items():
        assert Image.open(project / RES / f"drawable-{density}/splash_logo.png").size == size, density
    for folder in ("drawable", "drawable-v21"):
        text = read(project, f"{RES}/{folder}/launch_background.xml")
        assert 'android:color="#123456"' in text and 'android:src="@drawable/splash_logo"' in text
    assert Image.open(project / RES / "drawable-nodpi/splash_icon.png").size == (1152, 1152)
    light = read(project, f"{RES}/values-v31/styles.xml")
    assert 'parent="@android:style/Theme.Light.NoTitleBar"' in light
    assert '<item name="android:windowSplashScreenBackground">#123456</item>' in light
    assert '<item name="android:windowSplashScreenAnimatedIcon">@drawable/splash_icon</item>' in light
    # values-night beats values-v31, so dark devices on Android 12+ need values-night-v31 even without dark colors.
    night = read(project, f"{RES}/values-night-v31/styles.xml")
    assert 'parent="@android:style/Theme.Black.NoTitleBar"' in night and "#123456" in night
    assert not (project / RES / "drawable-night").exists()

    imageset = project / ASSETS / "LaunchImage.imageset"
    assert Image.open(imageset / "LaunchImage.png").size == (100, 75)
    assert Image.open(imageset / "LaunchImage@3x.png").size == (300, 225)
    assert [i["filename"] for i in json.loads((imageset / "Contents.json").read_text())["images"]] == [
        "LaunchImage.png", "LaunchImage@2x.png", "LaunchImage@3x.png"
    ]
    colors = json.loads(read(project, f"{ASSETS}/LaunchBackground.colorset/Contents.json"))["colors"]
    assert colors == [{"color": {"color-space": "srgb", "components": {
        "alpha": "1.000", "red": "0x12", "green": "0x34", "blue": "0x56"}}, "idiom": "universal"}]
    storyboard = read(project, STORYBOARD)
    assert storyboard.count('key="backgroundColor"') == 1
    assert '<color key="backgroundColor" name="LaunchBackground"/>' in storyboard
    assert '<image name="LaunchImage" width="100" height="75"/>' in storyboard
    assert '<namedColor name="LaunchBackground">' in storyboard

    assert json.loads(read(project, "flutter-app-config.json"))["splash"] == {"image": "logo.png", "background": "#123456"}
    snapshot = git_snapshot(project)
    assert run_flutter_cli(project, "splash").returncode == 0
    assert git_snapshot(project) == snapshot
    assert run_flutter_cli(project, "validate-splash").returncode == 0
    assert run_flutter_cli(project, "splash", "--dark-background", "#000000").returncode == 0
    assert json.loads(read(project, "flutter-app-config.json"))["splash"] == {
        "image": "logo.png", "background": "#123456", "darkBackground": "#000000"}


def test_splash_dark_variants(tmp_path):
    project = project_with_logos(tmp_path)
    result = run_flutter_cli(
        project, "splash", "--image", "logo.png", "--background", "#FFFFFF",
        "--dark-image", "dark.png", "--dark-background", "#000000",
    )
    assert result.returncode == 0, result.stderr
    assert 'android:color="#000000"' in read(project, f"{RES}/drawable-night/launch_background.xml")
    assert Image.open(project / RES / "drawable-night-xxxhdpi/splash_logo.png").getpixel((0, 0))[0] == 250
    assert (project / RES / "drawable-night-nodpi/splash_icon.png").exists()
    assert "#000000" in read(project, f"{RES}/values-night-v31/styles.xml")
    images = json.loads(read(project, f"{ASSETS}/LaunchImage.imageset/Contents.json"))["images"]
    assert [i["filename"] for i in images if i.get("appearances") == DARK] == [
        "LaunchImageDark.png", "LaunchImageDark@2x.png", "LaunchImageDark@3x.png"
    ]
    colors = json.loads(read(project, f"{ASSETS}/LaunchBackground.colorset/Contents.json"))["colors"]
    assert colors[1]["appearances"] == DARK and colors[1]["color"]["components"]["red"] == "0x00"


def test_splash_rejects_bad_color(tmp_path):
    project = project_with_logos(tmp_path)
    before = git_snapshot(project)
    result = run_flutter_cli(project, "splash", "--image", "logo.png", "--background", "#FFF")
    assert result.returncode == 2
    assert "expected #RRGGBB" in result.stderr
    assert git_snapshot(project) == before


def test_splash_rejects_unknown_storyboard(tmp_path):
    project = project_with_logos(tmp_path)
    path = project / STORYBOARD
    path.write_text(path.read_text().replace('key="backgroundColor"', 'key="tintColor"'))
    before = git_snapshot(project)
    result = run_flutter_cli(project, "splash", "--image", "logo.png", "--background", "#FFFFFF")
    assert result.returncode == 2
    assert "LaunchScreen.storyboard" in result.stderr
    assert git_snapshot(project) == before


def test_validate_splash_reports_missing_files(tmp_path):
    project = project_with_logos(tmp_path)
    assert run_flutter_cli(project, "splash", "--image", "logo.png", "--background", "#FFFFFF").returncode == 0
    (project / RES / "drawable-hdpi/splash_logo.png").unlink()
    result = run_flutter_cli(project, "validate-splash")
    assert result.returncode == 1
    assert "drawable-hdpi/splash_logo.png" in result.stderr


def test_splash_removing_dark_options_deletes_night_files(tmp_path):
    project = project_with_logos(tmp_path)
    args = ("splash", "--image", "logo.png", "--background", "#FFFFFF")
    assert run_flutter_cli(project, *args, "--dark-image", "dark.png", "--dark-background", "#000000").returncode == 0
    config = json.loads(read(project, "flutter-app-config.json"))
    config["splash"] = {"image": "logo.png", "background": "#FFFFFF"}
    (project / "flutter-app-config.json").write_text(json.dumps(config))
    assert run_flutter_cli(project, "splash").returncode == 0
    assert not list((project / RES).glob("drawable-night*/*"))
    assert not list((project / ASSETS / "LaunchImage.imageset").glob("LaunchImageDark*"))
    assert run_flutter_cli(project, "validate-splash").returncode == 0


def test_splash_refuses_foreign_v31_styles(tmp_path):
    project = project_with_logos(tmp_path)
    styles = project / RES / "values-v31/styles.xml"
    styles.parent.mkdir(parents=True)
    styles.write_text('<resources>\n    <style name="NormalTheme" parent="x" />\n</resources>\n')
    before = git_snapshot(project)
    result = run_flutter_cli(project, "splash", "--image", "logo.png", "--background", "#FFFFFF")
    assert result.returncode == 2
    assert "values-v31/styles.xml" in result.stderr and "NormalTheme" in result.stderr
    assert git_snapshot(project) == before


def test_validate_splash_without_storyboard_is_an_error_not_a_crash(tmp_path):
    project = project_with_logos(tmp_path)
    assert run_flutter_cli(project, "splash", "--image", "logo.png", "--background", "#FFFFFF").returncode == 0
    (project / STORYBOARD).unlink()
    result = run_flutter_cli(project, "validate-splash")
    assert result.returncode == 1
    assert "Traceback" not in result.stderr and "LaunchScreen.storyboard" in result.stderr
