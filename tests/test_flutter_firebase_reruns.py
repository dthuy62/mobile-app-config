"""firebase: options files are dart-formatted, reruns skip flutterfire per platform, and one iOS bundle id
can serve every flavor."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from .flutter_helpers import add_crashlytics, copy_flutter_fixture, flutter_firebase_env, git_snapshot, run_flutter_cli

if subprocess.run(["ruby", "-e", 'require "xcodeproj"'], capture_output=True, check=False).returncode != 0:
    pytest.skip("Ruby with the xcodeproj gem is required for iOS tests", allow_module_level=True)

from flutter_mobile_config.config import ConfigError  # noqa: E402
from flutter_mobile_config.flutterfire import dart_command  # noqa: E402

FLAVORS = ("--flavor", "development=dev-p", "--flavor", "staging=stg-p", "--flavor", "production=prod-p")
OPTIONS = [f"lib/firebase_options_{flavor}.dart" for flavor in ("development", "staging", "production")]


def flavored_project(tmp_path, *flavor_args):
    project = add_crashlytics(copy_flutter_fixture(tmp_path))
    result = run_flutter_cli(project, "flavors", *flavor_args)
    assert result.returncode == 0, result.stderr
    return project


def lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def test_firebase_formats_exactly_the_options_files_it_wrote(tmp_path):
    project = flavored_project(tmp_path)
    env = flutter_firebase_env(tmp_path)
    result = run_flutter_cli(project, "firebase", *FLAVORS, env=env)
    assert result.returncode == 0, result.stderr
    assert lines(tmp_path / "dart.log") == [["format", *OPTIONS]]

    # With .fvmrc the project's pinned SDK formats them: `fvm dart format`.
    (project / ".fvmrc").write_text('{"flutter": "3.50.3"}\n')
    (tmp_path / "bin" / "fvm").write_text((tmp_path / "bin" / "dart").read_text())
    (tmp_path / "bin" / "fvm").chmod(0o755)
    result = run_flutter_cli(project, "firebase", "--flavor", "staging=other-p", env=env)
    assert result.returncode == 0, result.stderr
    assert lines(tmp_path / "dart.log")[1] == ["dart", "format", "lib/firebase_options_staging.dart"]


def test_missing_dart_is_a_clear_error(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))  # neither fvm nor dart
    with pytest.raises(ConfigError, match=r"dart not found \(the project has no \.fvmrc\)"):
        dart_command(tmp_path)
    (tmp_path / ".fvmrc").write_text("{}")
    with pytest.raises(ConfigError, match=r"fvm not found \(the project has \.fvmrc\)"):
        dart_command(tmp_path)


@pytest.mark.skipif(shutil.which("dart") is None, reason="needs the Dart SDK")
def test_options_files_pass_dart_format_and_a_rerun_keeps_them(tmp_path):
    project = flavored_project(tmp_path)
    env = flutter_firebase_env(tmp_path, real_dart=True)
    result = run_flutter_cli(project, "firebase", *FLAVORS, env=env)
    assert result.returncode == 0, result.stderr
    check = subprocess.run(
        ["dart", "format", "--output=none", "--set-exit-if-changed", *OPTIONS],
        cwd=project, capture_output=True, text=True, check=False,
    )
    assert check.returncode == 0, check.stdout + check.stderr

    before = git_snapshot(project)
    (project / "ios/flavors/staging/GoogleService-Info.plist").unlink()  # makes flutterfire rerun staging
    result = run_flutter_cli(project, "firebase", env=env)
    assert result.returncode == 0, result.stderr
    assert "flutterfire configured (android, ios): staging" in result.stdout
    assert git_snapshot(project) == before  # flutterfire output formatted again: byte-identical


def test_platform_android_rerun_skips_flutterfire(tmp_path):
    project = flavored_project(tmp_path)
    env = flutter_firebase_env(tmp_path)
    first = run_flutter_cli(project, "firebase", "--platform", "android", *FLAVORS, env=env)
    assert first.returncode == 0, first.stderr
    assert "flutterfire configured (android): development, staging, production" in first.stdout
    calls = len(lines(tmp_path / "flutterfire.log"))
    assert calls == 3

    before = git_snapshot(project)
    second = run_flutter_cli(project, "firebase", "--platform", "android", env=env)
    assert second.returncode == 0, second.stderr
    assert len(lines(tmp_path / "flutterfire.log")) == calls
    assert "flutterfire skipped (outputs up to date): development, staging, production" in second.stdout
    assert "flutterfire configured" not in second.stdout
    assert git_snapshot(project) == before

    # The Android entries do not cover iOS: a run for all platforms still configures it.
    third = run_flutter_cli(project, "firebase", env=env)
    assert third.returncode == 0, third.stderr
    assert len(lines(tmp_path / "flutterfire.log")) == calls + 9


def test_one_ios_bundle_id_for_every_flavor(tmp_path):
    project = add_crashlytics(copy_flutter_fixture(tmp_path))
    assert run_flutter_cli(project, "init").returncode == 0
    path = project / "flutter-app-config.json"
    config = json.loads(path.read_text())
    for flavor in config["flavors"].values():
        flavor["iosSuffix"] = ""
    path.write_text(json.dumps(config))
    assert run_flutter_cli(project, "flavors", "--ios-bundle-id", "app.example.real").returncode == 0

    env = flutter_firebase_env(tmp_path, ios_base="app.example.real")
    result = run_flutter_cli(project, "firebase", *FLAVORS, env=env)
    assert result.returncode == 0, result.stderr
    runs = lines(tmp_path / "flutterfire.log")
    assert len(runs) == 9 and all("--ios-bundle-id=app.example.real" in run for run in runs)
    assert run_flutter_cli(project, "validate-firebase").returncode == 0
    assert run_flutter_cli(project, "validate-firebase", "--platform", "ios").returncode == 0
