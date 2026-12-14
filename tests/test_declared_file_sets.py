"""Rules shared by every command: it changes only its declared files, a rerun changes nothing, and its
validate command passes after it and fails after a hand edit to one of those files."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path
from typing import Callable

import pytest

from .flutter_helpers import add_crashlytics, copy_flutter_fixture, flutter_firebase_env, run_flutter_cli
from .helpers import changed_files, copy_fixture, run_cli, snapshot
from .test_firebase import firebase_env

Image = pytest.importorskip("PIL.Image")
HAS_XCODEPROJ = subprocess.run(["ruby", "-e", 'require "xcodeproj"'], capture_output=True, check=False).returncode == 0


def png(path: Path, size: tuple[int, int] = (1024, 1024)) -> None:
    Image.new("RGBA", size, (200, 30, 30, 255)).save(path)


def android_project(tmp_path: Path, fixture: str = "kotlin_existing_flavors_app") -> Path:
    project = copy_fixture(tmp_path, fixture)
    assert run_cli(project, "init").returncode == 0
    return project


def with_network_security(tmp_path: Path) -> Path:
    project = android_project(tmp_path)
    path = project / "android-app-config.json"
    config = json.loads(path.read_text())
    config["networkSecurity"] = {"enabled": True, "targetFlavors": ["dev"]}
    path.write_text(json.dumps(config))
    return project


def with_logo(tmp_path: Path) -> Path:
    project = android_project(tmp_path)
    png(project / "logo.png")
    return project


def flutter_project(tmp_path: Path) -> Path:
    project = add_crashlytics(copy_flutter_fixture(tmp_path))
    assert run_flutter_cli(project, "flavors").returncode == 0
    png(project / "icon.png")
    png(project / "logo.png", (300, 300))
    return project


def replace_in(rel: str, old: str, new: str) -> Callable[[Path], None]:
    def edit(project: Path) -> None:
        path = project / rel
        text = path.read_text()
        assert old in text, f"{old!r} not in {rel}"
        path.write_text(text.replace(old, new, 1))

    return edit


def delete(rel: str) -> Callable[[Path], None]:
    return lambda project: (project / rel).unlink()


@dataclass
class Case:
    name: str
    setup: Callable[[Path], Path]
    args: tuple[str, ...]
    declared: tuple[str, ...]  # glob patterns of the files the command may change
    validate: tuple[str, ...]
    hand_edit: Callable[[Path], None]
    flutter: bool = False
    env: Callable[[Path], dict[str, str]] | None = None


CASES = [
    Case(
        "android flavors",
        android_project,
        ("flavors",),
        ("app/build.gradle.kts", "app/src/*/res/values/strings.xml"),
        ("validate-flavors",),
        delete("app/src/dev/res/values/strings.xml"),
    ),
    Case(
        "android network-security",
        with_network_security,
        ("network-security",),
        ("app/src/dev/res/xml/network_security_config.xml", "app/src/dev/AndroidManifest.xml"),
        ("validate-network-security",),
        delete("app/src/dev/res/xml/network_security_config.xml"),
    ),
    Case(
        "android assets",
        with_logo,
        ("assets", "--type", "all", "--image", "logo.png", "--background-color", "#FFFFFF"),
        (
            "android-app-config.json",
            "app/src/main/AndroidManifest.xml",
            "app/src/main/res/drawable/*",
            "app/src/main/res/mipmap-*/ic_launcher*",
            "app/src/main/res/values/colors.xml",
            "app/src/main/res/values/themes.xml",
            "app/src/main/res/values-v31/themes.xml",
        ),
        ("validate-assets", "--type", "all"),
        delete("app/src/main/res/mipmap-hdpi/ic_launcher.png"),
    ),
    Case(
        "android package-name",
        android_project,
        ("package-name", "--application-id", "com.acme.demo"),
        ("android-app-config.json", "app/build.gradle.kts"),
        ("validate-package-name",),
        replace_in("app/build.gradle.kts", 'applicationId = "com.acme.demo"', 'applicationId = "com.acme.other"'),
    ),
    Case(
        "android firebase per-flavor",
        lambda tmp: android_project(tmp, "kotlin_no_flavors_app"),
        ("firebase", "--mode", "per-flavor", "--flavor", "dev=dev-project"),
        ("android-app-config.json", "build.gradle.kts", "app/build.gradle.kts", "app/src/dev/google-services.json"),
        ("validate-firebase",),
        delete("app/src/dev/google-services.json"),
        env=lambda tmp: firebase_env(tmp),
    ),
    Case(
        "flutter flavors",
        lambda tmp: copy_flutter_fixture(tmp),
        ("flavors",),
        (
            ".gitignore",
            "flutter-app-config.json",
            "*_configs.json.example",
            "android/app/build.gradle.kts",
            "android/app/src/main/AndroidManifest.xml",
            "android/app/src/*/res/values/strings.xml",
            "ios/Flutter/*.xcconfig",
            "ios/Podfile",
            "ios/Runner.xcodeproj/project.pbxproj",
            "ios/Runner.xcodeproj/xcshareddata/xcschemes/*.xcscheme",
            "ios/Runner/Info.plist",
        ),
        ("validate-flavors",),
        delete("ios/Runner.xcodeproj/xcshareddata/xcschemes/staging.xcscheme"),
        flutter=True,
    ),
    Case(
        "flutter flavors --ios-bundle-id",
        flutter_project,
        ("flavors", "--ios-bundle-id", "app.example.real"),
        ("flutter-app-config.json", "ios/Flutter/*-*.xcconfig", "ios/Runner.xcodeproj/project.pbxproj"),
        ("validate-flavors",),
        replace_in(
            "ios/Flutter/Release-staging.xcconfig",
            "PRODUCT_BUNDLE_IDENTIFIER = app.example.real.staging",
            "PRODUCT_BUNDLE_IDENTIFIER = app.example.other",
        ),
        flutter=True,
    ),
    Case(
        "flutter icons",
        flutter_project,
        ("icons", "--flavor", "development=icon.png"),
        (
            "flutter-app-config.json",
            "android/app/src/development/res/mipmap-*/ic_launcher.png",
            "ios/Flutter/*-development.xcconfig",
            "ios/Runner.xcodeproj/project.pbxproj",
            "ios/Runner/Assets.xcassets/AppIcon-development.appiconset/*",
        ),
        ("validate-icons",),
        delete("android/app/src/development/res/mipmap-hdpi/ic_launcher.png"),
        flutter=True,
    ),
    Case(
        "flutter splash",
        flutter_project,
        ("splash", "--image", "logo.png", "--background", "#FFFFFF"),
        (
            "flutter-app-config.json",
            "android/app/src/main/res/drawable*/splash_*.png",
            "android/app/src/main/res/drawable*/launch_background.xml",
            "android/app/src/main/res/values*-v31/styles.xml",
            "ios/Runner/Assets.xcassets/LaunchBackground.colorset/*",
            "ios/Runner/Assets.xcassets/LaunchImage.imageset/*",
            "ios/Runner/Base.lproj/LaunchScreen.storyboard",
        ),
        ("validate-splash",),
        delete("ios/Runner/Assets.xcassets/LaunchImage.imageset/LaunchImage@2x.png"),
        flutter=True,
    ),
    Case(
        "flutter firebase android only",
        flutter_project,
        ("firebase", "--platform", "android", "--flavor", "development=dev-p"),
        (
            "flutter-app-config.json",
            "firebase.json",
            "lib/firebase_options_development.dart",
            "android/build.gradle.kts",
            "android/app/build.gradle.kts",
            "android/app/src/development/google-services.json",
        ),
        ("validate-firebase", "--platform", "android"),
        delete("android/app/src/development/google-services.json"),
        flutter=True,
        env=lambda tmp: flutter_firebase_env(tmp),
    ),
    Case(
        "flutter firebase",
        flutter_project,
        ("firebase", "--flavor", "development=dev-p"),
        (
            "flutter-app-config.json",
            "firebase.json",
            "lib/firebase_options_development.dart",
            "android/build.gradle.kts",
            "android/app/build.gradle.kts",
            "android/app/src/development/google-services.json",
            "ios/flavors/development/GoogleService-Info.plist",
            "ios/Runner.xcodeproj/project.pbxproj",
        ),
        ("validate-firebase",),
        delete("ios/flavors/development/GoogleService-Info.plist"),
        flutter=True,
        env=lambda tmp: flutter_firebase_env(tmp),
    ),
]


@pytest.mark.parametrize("case", CASES, ids=[case.name for case in CASES])
def test_command_keeps_to_its_declared_files(tmp_path, case: Case) -> None:
    if case.flutter and not HAS_XCODEPROJ:
        pytest.skip("Ruby with the xcodeproj gem is required for iOS tests")
    run = run_flutter_cli if case.flutter else run_cli
    project = case.setup(tmp_path / "project")
    env = case.env(tmp_path) if case.env else None

    before = snapshot(project)
    first = run(project, *case.args, env=env)
    assert first.returncode == 0, first.stderr
    changed = changed_files(before, snapshot(project))
    assert changed, "the command changed nothing; the case does not exercise it"
    outside = sorted(path for path in changed if not any(fnmatch(path, pattern) for pattern in case.declared))
    assert outside == [], f"{case.name} changed files outside its declared set"

    once = snapshot(project)
    second = run(project, *case.args, env=env)
    assert second.returncode == 0, second.stderr
    assert sorted(changed_files(once, snapshot(project))) == [], "a rerun changed files"

    assert run(project, *case.validate, env=env).returncode == 0
    case.hand_edit(project)
    assert run(project, *case.validate, env=env).returncode == 1
