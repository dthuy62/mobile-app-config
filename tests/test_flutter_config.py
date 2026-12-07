from __future__ import annotations

import json

import subprocess

import pytest

from .flutter_helpers import copy_flutter_fixture, git_snapshot, run_flutter_cli

if subprocess.run(["ruby", "-e", 'require "xcodeproj"'], capture_output=True, check=False).returncode != 0:
    pytest.skip("Ruby with the xcodeproj gem is required: init preflight calls ios_project.rb", allow_module_level=True)


def test_init_writes_default_config(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    assert run_flutter_cli(project, "init").returncode == 0
    config = json.loads((project / "flutter-app-config.json").read_text())
    assert list(config["flavors"]) == ["development", "staging", "production"]
    assert config["flavors"]["staging"] == {
        "appName": "[STG] Flutter Basic App",
        "androidSuffix": ".staging",
        "iosSuffix": ".staging",
    }
    assert config["flavors"]["production"]["appName"] == "Flutter Basic App"
    assert config["firebase"]["enabled"] is False and config["firebase"]["createApps"] is False
    assert list(config["firebase"]["flavors"]) == ["development", "staging", "production"]


def test_rejects_groovy_android(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    (project / "android" / "app" / "build.gradle").write_text("")
    result = run_flutter_cli(project, "init")
    assert result.returncode == 2
    assert "android/app/build.gradle" in result.stderr


def test_rejects_missing_podfile(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    (project / "ios" / "Podfile").unlink()
    result = run_flutter_cli(project, "init")
    assert result.returncode == 2
    assert "flutter build ios --config-only" in result.stderr


def test_rejects_bad_flavor_name(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    (project / "flutter-app-config.json").write_text(json.dumps({"flavors": {"qa-1": {}}}))
    before = git_snapshot(project)
    result = run_flutter_cli(project, "init")
    assert result.returncode == 2
    assert "qa-1" in result.stderr
    assert git_snapshot(project) == before


def test_partial_config_without_app_name_infers_it(tmp_path):
    from flutter_mobile_config.config import load_or_infer

    project = copy_flutter_fixture(tmp_path)
    (project / "flutter-app-config.json").write_text(json.dumps({"flavors": {"staging": {}, "qa": {}}}))
    flavors = load_or_infer(project)["flavors"]
    assert flavors["staging"]["appName"] == "[STG] Flutter Basic App"
    assert flavors["qa"]["appName"] == "Flutter Basic App"


def test_inferred_name_prefers_literal_ios_display_name(tmp_path):
    from flutter_mobile_config.config import infer_app_name

    project = copy_flutter_fixture(tmp_path)
    assert infer_app_name(project) == "Flutter Basic App"
    plist = project / "ios/Runner/Info.plist"
    plist.write_text(plist.read_text().replace("<string>Flutter Basic App</string>", "<string>$(APP_DISPLAY_NAME)</string>"))
    assert infer_app_name(project) == "flutter_basic_app"


def test_flavors_prints_resolved_names_and_keeps_one_name_for_both_platforms(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    result = run_flutter_cli(project, "flavors")
    assert result.returncode == 0, result.stderr
    assert (
        "development: [DEV] Flutter Basic App (com.example.flutter_basic_app.dev / com.example.flutterBasicApp.dev)"
        in result.stdout
    )
    assert result.stdout.startswith("Saved appName 'Flutter Basic App' to ")
    assert run_flutter_cli(project, "flavors").stdout == result.stdout.split("\n", 1)[1]


def test_rejects_unsafe_app_names(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    for bad in ("a // b", "a\nb"):
        (project / "flutter-app-config.json").write_text(json.dumps({"flavors": {"staging": {"appName": bad}}}))
        result = run_flutter_cli(project, "flavors")
        assert result.returncode == 2 and "appName" in result.stderr
    (project / "flutter-app-config.json").write_text(json.dumps({"appName": "x//y"}))
    assert run_flutter_cli(project, "flavors").returncode == 2


def test_rejects_missing_scheme(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    (project / "ios/Runner.xcodeproj/xcshareddata/xcschemes/Runner.xcscheme").unlink()
    result = run_flutter_cli(project, "flavors")
    assert result.returncode == 2 and "Runner.xcscheme not found; expected" in result.stderr
