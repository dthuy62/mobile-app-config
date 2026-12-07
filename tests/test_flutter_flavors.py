from __future__ import annotations

import json
import re
import subprocess

import pytest

from .flutter_helpers import copy_flutter_fixture, git_snapshot, run_flutter_cli

if subprocess.run(["ruby", "-e", 'require "xcodeproj"'], capture_output=True, check=False).returncode != 0:
    pytest.skip("Ruby with the xcodeproj gem is required for iOS tests", allow_module_level=True)

from flutter_mobile_config.ios import run_ios  # noqa: E402


def configs(project):
    return run_ios("info", {"project": str(project / "ios/Runner.xcodeproj")})["data"]["configurations"]


def test_flavors_end_to_end(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    first = run_flutter_cli(project, "flavors")
    assert first.returncode == 0, first.stderr
    assert first.stdout.splitlines()[-1] == (
        "Run: flutter run --flavor development --dart-define-from-file=development_configs.json"
    )
    assert "'Profile-staging' => :release" in (project / "ios/Podfile").read_text()
    assert (project / "staging_configs.json.example").read_text() == '{\n  "BASE_URL": ""\n}\n'
    snapshot = git_snapshot(project)
    assert run_flutter_cli(project, "flavors").returncode == 0
    assert git_snapshot(project) == snapshot
    assert (project / ".gitignore").read_text().splitlines().count("*_configs.json") == 1


def test_flavors_restores_deleted_files(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    assert run_flutter_cli(project, "flavors").returncode == 0
    snapshot = git_snapshot(project)
    scheme = project / "ios/Runner.xcodeproj/xcshareddata/xcschemes/staging.xcscheme"
    xcconfig = project / "ios/Flutter/Debug-staging.xcconfig"
    scheme.unlink()
    xcconfig.unlink()
    assert run_flutter_cli(project, "flavors").returncode == 0
    assert scheme.exists() and xcconfig.exists()
    assert len(configs(project)) == 12
    assert git_snapshot(project) == snapshot


def test_validate_flavors(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    assert run_flutter_cli(project, "flavors").returncode == 0
    assert run_flutter_cli(project, "validate-flavors").returncode == 0
    podfile = project / "ios/Podfile"
    podfile.write_text("".join(l for l in podfile.read_text().splitlines(True) if "'Debug-staging'" not in l))
    result = run_flutter_cli(project, "validate-flavors")
    assert result.returncode == 1
    assert "Debug-staging" in result.stderr


def test_flavors_without_podfile(tmp_path):
    """Swift Package Manager projects (Flutter 3.44+ default) have no Podfile; none is created."""
    project = copy_flutter_fixture(tmp_path)
    (project / "ios/Podfile").unlink()
    result = run_flutter_cli(project, "flavors")
    assert result.returncode == 0, result.stderr
    assert not (project / "ios/Podfile").exists()
    assert "Release-staging" in configs(project)
    assert run_flutter_cli(project, "validate-flavors").returncode == 0


def test_malformed_podfile_writes_nothing(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    podfile = project / "ios/Podfile"
    podfile.write_text(re.sub(r"^project 'Runner', \{.*?^\}\n", "", podfile.read_text(), flags=re.S | re.M))
    snapshot = git_snapshot(project)
    result = run_flutter_cli(project, "flavors")
    assert result.returncode == 2
    assert "Podfile" in result.stderr
    assert git_snapshot(project) == snapshot


def with_resource_label(project, attrs=""):
    manifest = project / "android/app/src/main/AndroidManifest.xml"
    manifest.write_text(manifest.read_text().replace('android:label="flutter_basic_app"', 'android:label="@string/app_name"'))
    strings = project / "android/app/src/main/res/values/strings.xml"
    strings.parent.mkdir(parents=True, exist_ok=True)
    strings.write_text(f'<resources>\n    <string name="app_name"{attrs}>Other</string>\n</resources>\n')


@pytest.mark.parametrize("attrs", ["", ' translatable="false"'])
def test_flavors_rerun_keeps_resolved_app_name(tmp_path, attrs):
    project = copy_flutter_fixture(tmp_path)
    with_resource_label(project, attrs)
    first = run_flutter_cli(project, "flavors")
    assert first.returncode == 0, first.stderr
    assert "production: Flutter Basic App" in first.stdout
    snapshot = git_snapshot(project)
    second = run_flutter_cli(project, "flavors")
    assert second.returncode == 0, second.stderr
    assert "production: Flutter Basic App" in second.stdout
    assert git_snapshot(project) == snapshot
    assert json.loads((project / "flutter-app-config.json").read_text())["appName"] == "Flutter Basic App"


def test_flavors_keeps_existing_config_app_name(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    config = project / "flutter-app-config.json"
    config.write_text('{"appName": "Custom"}\n')
    result = run_flutter_cli(project, "flavors")
    assert result.returncode == 0, result.stderr
    assert "production: Custom" in result.stdout
    assert config.read_text() == '{"appName": "Custom"}\n'


def test_flavors_adds_only_app_name_to_existing_config(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    config = project / "flutter-app-config.json"
    config.write_text('{"flavors": {"production": {"appName": "Prod"}}}\n')
    assert run_flutter_cli(project, "flavors").returncode == 0
    saved = json.loads(config.read_text())
    assert saved == {"flavors": {"production": {"appName": "Prod"}}, "appName": "Flutter Basic App"}


def test_missing_base_xcconfig_is_a_config_error(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    (project / "ios/Flutter/Release.xcconfig").unlink()
    result = run_flutter_cli(project, "flavors")
    assert result.returncode == 2
    assert "Release.xcconfig" in result.stderr
