from __future__ import annotations

import json
import subprocess

import pytest

from .flutter_helpers import copy_flutter_fixture, git_snapshot, run_flutter_cli

if subprocess.run(["ruby", "-e", 'require "xcodeproj"'], capture_output=True, check=False).returncode != 0:
    pytest.skip("Ruby with the xcodeproj gem is required for iOS tests", allow_module_level=True)
Image = pytest.importorskip("PIL.Image")

MIPMAPS = {"mipmap-mdpi": 48, "mipmap-hdpi": 72, "mipmap-xhdpi": 96, "mipmap-xxhdpi": 144, "mipmap-xxxhdpi": 192}


def flavored(tmp_path, size=(1024, 1024)):
    project = copy_flutter_fixture(tmp_path)
    assert run_flutter_cli(project, "flavors").returncode == 0
    image = Image.new("RGBA", size, (200, 30, 30, 255))
    image.putpixel((0, 0), (0, 0, 0, 0))  # alpha the App Store rejects
    image.save(project / "icon.png")
    return project


def appicon_settings(project):
    script = (
        't = Xcodeproj::Project.open(ARGV[0]).native_targets.find { |x| x.name == "Runner" }; '
        'puts JSON.generate(t.build_configurations.to_h { |c| [c.name, c.build_settings["ASSETCATALOG_COMPILER_APPICON_NAME"]] })'
    )
    out = subprocess.run(
        ["ruby", "-rjson", "-rxcodeproj", "-e", script, str(project / "ios/Runner.xcodeproj")],
        capture_output=True, text=True, check=True,
    )
    return json.loads(out.stdout)


def test_icons_end_to_end(tmp_path):
    project = flavored(tmp_path)
    result = run_flutter_cli(project, "icons", "--flavor", "staging=icon.png")
    assert result.returncode == 0, result.stderr

    res = project / "android/app/src/staging/res"
    for folder, size in MIPMAPS.items():
        assert Image.open(res / folder / "ic_launcher.png").size == (size, size), folder
    assert not (res / "mipmap-anydpi-v26").exists()
    assert not (project / "android/app/src/development/res/mipmap-mdpi").exists()

    iconset = project / "ios/Runner/Assets.xcassets/AppIcon-staging.appiconset"
    ios_icon = Image.open(iconset / "icon.png")
    assert ios_icon.size == (1024, 1024) and ios_icon.mode == "RGB"
    assert json.loads((iconset / "Contents.json").read_text())["images"] == [
        {"filename": "icon.png", "idiom": "universal", "platform": "ios", "size": "1024x1024"}
    ]
    for base in ("Debug", "Profile", "Release"):
        text = (project / f"ios/Flutter/{base}-staging.xcconfig").read_text()
        assert "ASSETCATALOG_COMPILER_APPICON_NAME = AppIcon-staging\n" in text
        assert "ASSETCATALOG_COMPILER_APPICON_NAME" not in (project / f"ios/Flutter/{base}-production.xcconfig").read_text()
    settings = appicon_settings(project)
    assert settings["Release-staging"] is None and settings["Debug-staging"] is None
    assert settings["Release-production"] == "AppIcon" and settings["Release"] == "AppIcon"

    assert json.loads((project / "flutter-app-config.json").read_text())["icons"] == {"staging": "icon.png"}
    snapshot = git_snapshot(project)
    assert run_flutter_cli(project, "icons").returncode == 0
    assert git_snapshot(project) == snapshot
    assert run_flutter_cli(project, "flavors").returncode == 0
    assert git_snapshot(project) == snapshot
    assert run_flutter_cli(project, "validate-icons").returncode == 0


@pytest.mark.parametrize("folder", ["mipmap-anydpi-v26", "mipmap-anydpi"])
def test_icons_adaptive_when_main_has_one(tmp_path, folder):
    project = flavored(tmp_path)
    main = project / "android/app/src/main/res" / folder / "ic_launcher.xml"
    main.parent.mkdir(parents=True)
    main.write_text("<adaptive-icon />\n")
    assert run_flutter_cli(project, "icons", "--flavor", "development=icon.png").returncode == 0
    res = project / "android/app/src/development/res"
    assert "@drawable/ic_launcher_flavor" in (res / folder / "ic_launcher.xml").read_text()
    assert Image.open(res / "drawable-nodpi/ic_launcher_flavor.png").size == (432, 432)


@pytest.mark.parametrize("size", [(512, 512), (1024, 1000)])
def test_icons_rejects_small_or_non_square_image(tmp_path, size):
    project = flavored(tmp_path, size)
    before = git_snapshot(project)
    result = run_flutter_cli(project, "icons", "--flavor", "staging=icon.png")
    assert result.returncode == 2
    assert "square PNG of at least 1024x1024" in result.stderr
    assert git_snapshot(project) == before


def test_icons_rejects_unknown_flavor(tmp_path):
    project = flavored(tmp_path)
    result = run_flutter_cli(project, "icons", "--flavor", "qa=icon.png")
    assert result.returncode == 2
    assert "Unknown flavor 'qa'" in result.stderr


def test_icons_requires_flavors(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    Image.new("RGB", (1024, 1024)).save(project / "icon.png")
    before = git_snapshot(project)
    result = run_flutter_cli(project, "icons", "--flavor", "staging=icon.png")
    assert result.returncode == 2
    assert "run flutter-app-config flavors first" in result.stderr
    assert git_snapshot(project) == before


def test_validate_icons_reports_missing_files(tmp_path):
    project = flavored(tmp_path)
    assert run_flutter_cli(project, "icons", "--flavor", "staging=icon.png").returncode == 0
    (project / "android/app/src/staging/res/mipmap-hdpi/ic_launcher.png").unlink()
    result = run_flutter_cli(project, "validate-icons")
    assert result.returncode == 1
    assert "mipmap-hdpi/ic_launcher.png" in result.stderr


def test_icons_rejects_icon_for_removed_flavor(tmp_path):
    project = flavored(tmp_path)
    config = json.loads((project / "flutter-app-config.json").read_text())
    config["icons"] = {"qa": "icon.png"}
    (project / "flutter-app-config.json").write_text(json.dumps(config))
    before = git_snapshot(project)
    result = run_flutter_cli(project, "icons")
    assert result.returncode == 2
    assert "Unknown flavor 'qa'" in result.stderr
    assert git_snapshot(project) == before
