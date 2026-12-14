"""flavors --ios-bundle-id: the saved iOS base bundle id reaches Runner, RunnerTests and every flavor xcconfig."""

from __future__ import annotations

import json
import re
import subprocess

import pytest

from .flutter_helpers import copy_flutter_fixture, git_snapshot, run_flutter_cli

if subprocess.run(["ruby", "-e", 'require "xcodeproj"'], capture_output=True, check=False).returncode != 0:
    pytest.skip("Ruby with the xcodeproj gem is required for iOS tests", allow_module_level=True)

BASES = ("Debug", "Profile", "Release")
FLAVORS = ("development", "staging", "production")
OLD = "com.example.flutterBasicApp"


def target_bundle_ids(project):
    """{target: {config: PRODUCT_BUNDLE_IDENTIFIER or None}} from the Xcode project."""
    script = (
        "p = Xcodeproj::Project.open(ARGV[0]); "
        "puts JSON.generate(p.native_targets.to_h { |t| "
        '[t.name, t.build_configurations.to_h { |c| [c.name, c.build_settings["PRODUCT_BUNDLE_IDENTIFIER"]] }] })'
    )
    out = subprocess.run(
        ["ruby", "-rxcodeproj", "-rjson", "-e", script, str(project / "ios/Runner.xcodeproj")],
        capture_output=True, text=True, check=True,
    )
    return json.loads(out.stdout)


def xcconfig_ids(project):
    ids = {}
    for flavor in FLAVORS:
        for base in BASES:
            text = (project / f"ios/Flutter/{base}-{flavor}.xcconfig").read_text()
            ids[f"{base}-{flavor}"] = re.search(r"^PRODUCT_BUNDLE_IDENTIFIER = (.*)$", text, re.M).group(1)
    return ids


def set_suffixes(project, suffixes):
    path = project / "flutter-app-config.json"
    config = json.loads(path.read_text())
    for flavor, suffix in suffixes.items():
        config["flavors"][flavor]["iosSuffix"] = suffix
    path.write_text(json.dumps(config, indent=2) + "\n")


def configured(tmp_path, suffixes):
    project = copy_flutter_fixture(tmp_path)
    assert run_flutter_cli(project, "init").returncode == 0
    set_suffixes(project, suffixes)
    result = run_flutter_cli(project, "flavors", "--ios-bundle-id", "app.example.real")
    assert result.returncode == 0, result.stderr
    assert "Saved iosBundleId 'app.example.real'" in result.stdout
    assert json.loads((project / "flutter-app-config.json").read_text())["iosBundleId"] == "app.example.real"
    return project


@pytest.mark.parametrize(
    "suffixes",
    [
        {"development": "", "staging": "", "production": ""},
        {"development": ".dev", "staging": ".staging", "production": ""},
    ],
    ids=["one-id", "suffixes"],
)
def test_ios_bundle_id_sets_every_id_and_validates(tmp_path, suffixes):
    project = configured(tmp_path, suffixes)
    ids = target_bundle_ids(project)
    assert {name: ids["Runner"][name] for name in BASES} == dict.fromkeys(BASES, "app.example.real")
    assert all(ids["Runner"][f"{b}-{f}"] is None for b in BASES for f in FLAVORS)  # the xcconfig decides
    assert set(ids["RunnerTests"].values()) == {"app.example.real.RunnerTests"}
    assert xcconfig_ids(project) == {f"{b}-{f}": "app.example.real" + suffixes[f] for f in FLAVORS for b in BASES}
    assert run_flutter_cli(project, "validate-flavors").returncode == 0

    snapshot = git_snapshot(project)
    for args in (("flavors",), ("flavors", "--ios-bundle-id", "app.example.real")):
        rerun = run_flutter_cli(project, *args)
        assert rerun.returncode == 0, rerun.stderr
        assert "Saved iosBundleId" not in rerun.stdout
        assert git_snapshot(project) == snapshot


@pytest.mark.parametrize(
    "rel, old, new, message",
    [
        (
            "ios/Runner.xcodeproj/project.pbxproj",
            "PRODUCT_BUNDLE_IDENTIFIER = app.example.real.RunnerTests;",
            "PRODUCT_BUNDLE_IDENTIFIER = app.example.other.RunnerTests;",
            "RunnerTests",
        ),
        (
            "ios/Runner.xcodeproj/project.pbxproj",
            "PRODUCT_BUNDLE_IDENTIFIER = app.example.real;",
            "PRODUCT_BUNDLE_IDENTIFIER = app.example.other;",
            "PRODUCT_BUNDLE_IDENTIFIER is not app.example.real",
        ),
        (
            "ios/Flutter/Release-staging.xcconfig",
            "PRODUCT_BUNDLE_IDENTIFIER = app.example.real",
            "PRODUCT_BUNDLE_IDENTIFIER = app.example.other",
            "Release-staging.xcconfig",
        ),
    ],
    ids=["runner-tests", "runner", "flavor-xcconfig"],
)
def test_validate_catches_a_hand_edited_id(tmp_path, rel, old, new, message):
    project = configured(tmp_path, {"development": "", "staging": "", "production": ""})
    path = project / rel
    path.write_text(path.read_text().replace(old, new, 1))
    result = run_flutter_cli(project, "validate-flavors")
    assert result.returncode == 1
    assert message in result.stderr


def test_without_ios_bundle_id_the_project_ids_are_kept(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    before = target_bundle_ids(project)
    assert run_flutter_cli(project, "flavors").returncode == 0
    after = target_bundle_ids(project)
    assert {n: after["Runner"][n] for n in BASES} == {n: before["Runner"][n] for n in BASES} == dict.fromkeys(BASES, OLD)
    assert set(after["RunnerTests"].values()) == {f"{OLD}.RunnerTests"}
    assert xcconfig_ids(project)["Debug-staging"] == f"{OLD}.staging"
    assert "iosBundleId" not in (project / "flutter-app-config.json").read_text()


def test_invalid_ios_bundle_id_writes_nothing(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    snapshot = git_snapshot(project)
    result = run_flutter_cli(project, "flavors", "--ios-bundle-id", "not a bundle id")
    assert result.returncode == 2
    assert "--ios-bundle-id 'not a bundle id' is not a valid bundle id" in result.stderr
    assert git_snapshot(project) == snapshot
