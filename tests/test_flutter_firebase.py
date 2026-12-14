from __future__ import annotations

import json
import os
import plistlib
import subprocess
from types import SimpleNamespace

import pytest

from .flutter_helpers import add_crashlytics, copy_flutter_fixture, flutter_firebase_env, git_snapshot, run_flutter_cli
from .helpers import changed_files, snapshot

if subprocess.run(["ruby", "-e", 'require "xcodeproj"'], capture_output=True, check=False).returncode != 0:
    pytest.skip("Ruby with the xcodeproj gem is required for iOS tests", allow_module_level=True)

from flutter_mobile_config.android import android_packages  # noqa: E402
from flutter_mobile_config.config import ConfigError, load_or_infer  # noqa: E402
from flutter_mobile_config.firebase import (  # noqa: E402
    apply_firebase_args,
    configure_ios_firebase,
    missing_apps,
    preflight_firebase,
    validate_firebase_config,
)
from flutter_mobile_config.ios import ios_bundle_ids  # noqa: E402

FLAVORS = ("--flavor", "development=dev-p", "--flavor", "staging=shared", "--flavor", "production=shared")


def flavored_project(tmp_path):
    project = add_crashlytics(copy_flutter_fixture(tmp_path))
    assert run_flutter_cli(project, "flavors").returncode == 0
    return project


def test_missing_app_without_create_apps_stops_before_flutterfire(tmp_path):
    project = flavored_project(tmp_path)
    before = git_snapshot(project)
    env = flutter_firebase_env(tmp_path, missing=[("dev-p", "ios", "com.example.flutterBasicApp.dev")])
    result = run_flutter_cli(project, "firebase", *FLAVORS, env=env)
    assert result.returncode == 2
    assert "com.example.flutterBasicApp.dev" in result.stderr
    assert "--create-apps" in result.stderr
    assert not (tmp_path / "flutterfire.log").exists()
    assert git_snapshot(project) == before  # a failed run writes nothing, not even the config


def test_shared_project_with_all_apps_present(tmp_path, monkeypatch):
    project = flavored_project(tmp_path)
    env = flutter_firebase_env(tmp_path)
    result = run_flutter_cli(project, "firebase", *FLAVORS, env=env)
    assert result.returncode == 0, result.stderr
    assert "app check passed" in result.stdout
    config = load_or_infer(project)
    monkeypatch.setenv("PATH", env["PATH"])
    monkeypatch.setenv("FAKE_FIREBASE_LOGGED_IN", "1")
    monkeypatch.setenv("FAKE_FIREBASE_MISSING", "[]")
    assert missing_apps(config, android_packages(project, config), ios_bundle_ids(project, config)) == []


def test_not_logged_in(tmp_path):
    project = flavored_project(tmp_path)
    result = run_flutter_cli(project, "firebase", *FLAVORS, env=flutter_firebase_env(tmp_path, logged_in=False))
    assert result.returncode == 2
    assert "firebase login" in result.stderr
    assert "flutter-app-config firebase" in result.stderr


def test_create_apps_skips_the_app_check(tmp_path):
    project = flavored_project(tmp_path)
    env = flutter_firebase_env(tmp_path, missing=[("dev-p", "ios", "com.example.flutterBasicApp.dev")])
    assert run_flutter_cli(project, "firebase", *FLAVORS, "--create-apps", env=env).returncode == 0
    assert "createApps" not in (project / "flutter-app-config.json").read_text()
    result = run_flutter_cli(project, "firebase", env=env)
    assert result.returncode == 2
    assert "com.example.flutterBasicApp.dev" in result.stderr


def test_no_options_and_not_enabled_is_an_error(tmp_path):
    project = flavored_project(tmp_path)
    before = (project / "flutter-app-config.json").read_text()
    result = run_flutter_cli(project, "firebase", env=flutter_firebase_env(tmp_path))
    assert result.returncode == 2
    assert (project / "flutter-app-config.json").read_text() == before


def test_apply_args_and_validate():
    config = {"flavors": {"a": {}, "b": {}}, "firebase": {"enabled": False, "flavors": {"a": {"project": ""}}}}
    ns = SimpleNamespace(flavor=["a=pa"], create_apps=True, google_sign_in=False)
    assert apply_firebase_args(config, ns) is True
    assert config["firebase"]["enabled"] and "createApps" not in config["firebase"]
    assert validate_firebase_config(config) == ["a"]  # b has no project: skipped, not an error
    with pytest.raises(ConfigError, match="No flavor has a Firebase project"):
        validate_firebase_config({"flavors": {"a": {}}, "firebase": {"flavors": {"a": {"project": ""}}}})
    with pytest.raises(ConfigError, match="unknown flavor"):
        apply_firebase_args(config, SimpleNamespace(flavor=["zz=p"], create_apps=False, google_sign_in=False))
    assert apply_firebase_args(config, SimpleNamespace(flavor=None, create_apps=False, google_sign_in=False)) is False


def test_preflight_requires_configured_flavors(tmp_path, monkeypatch):
    project = copy_flutter_fixture(tmp_path)
    env = flutter_firebase_env(tmp_path)
    monkeypatch.setenv("PATH", env["PATH"])
    monkeypatch.setenv("FAKE_FIREBASE_LOGGED_IN", "1")
    with pytest.raises(ConfigError, match="flavors"):
        config = load_or_infer(project)
        preflight_firebase(project, config, ios_bundle_ids(project, config))


def run_logged(tmp_path, *extra, **env_kwargs):
    project = flavored_project(tmp_path)
    env = flutter_firebase_env(tmp_path, **env_kwargs)
    return project, run_flutter_cli(project, "firebase", *FLAVORS, *extra, env=env)


def test_flutterfire_runs_per_flavor_and_build_config(tmp_path):
    project, result = run_logged(tmp_path)
    assert result.returncode == 0, result.stderr
    runs = [json.loads(line) for line in (tmp_path / "flutterfire.log").read_text().splitlines()]
    assert len(runs) == 9
    projects = {"development": "dev-p", "staging": "shared", "production": "shared"}
    ids = {"development": ".dev", "staging": ".staging", "production": ""}
    expected = []
    for flavor, project_id in projects.items():
        for platforms, build in (("ios", "Profile"), ("ios", "Release"), ("android,ios", "Debug")):
            expected.append(
                [
                    "configure",
                    "--yes",
                    f"--project={project_id}",
                    f"--out=lib/firebase_options_{flavor}.dart",
                    f"--platforms={platforms}",
                    f"--ios-build-config={build}-{flavor}",
                    f"--android-package-name=com.example.flutter_basic_app{ids[flavor]}",
                    f"--ios-bundle-id=com.example.flutterBasicApp{ids[flavor]}",
                    f"--android-out=android/app/src/{flavor}/google-services.json",
                    f"--ios-out=ios/flavors/{flavor}/GoogleService-Info.plist",
                ]
            )
    assert runs == expected
    for flavor in projects:
        assert (project / f"lib/firebase_options_{flavor}.dart").exists()
        assert (project / f"android/app/src/{flavor}/google-services.json").exists()
        assert (project / f"ios/flavors/{flavor}/GoogleService-Info.plist").exists()
    ios = json.loads((project / "firebase.json").read_text())["flutter"]["platforms"]["ios"]["buildConfigurations"]
    assert sorted(ios) == sorted(f"{b}-{f}" for f in projects for b in ("Debug", "Profile", "Release"))
    assert all(entry["uploadDebugSymbols"] is True for entry in ios.values())
    assert 'id("com.google.gms.google-services") version "4.6.0" apply false' in (
        project / "android/build.gradle.kts"
    ).read_text()


def test_flutterfire_timeout_is_a_config_error(tmp_path):
    project = flavored_project(tmp_path)
    env = flutter_firebase_env(tmp_path, flutterfire_sleep=5)
    env["FLUTTER_APP_CONFIG_FLUTTERFIRE_TIMEOUT"] = "1"
    result = run_flutter_cli(project, "firebase", *FLAVORS, env=env)
    assert result.returncode == 2
    assert "did not finish in 1s" in result.stderr


def test_plugin_already_in_settings_is_not_declared_again(tmp_path):
    project = flavored_project(tmp_path)
    settings = project / "android/settings.gradle.kts"
    settings.write_text(settings.read_text() + '\nplugins { id("com.google.gms.google-services") version "4.6.0" }\n')
    root_gradle = project / "android/build.gradle.kts"
    before = root_gradle.read_text()
    result = run_flutter_cli(project, "firebase", *FLAVORS, env=flutter_firebase_env(tmp_path))
    assert result.returncode == 0, result.stderr
    assert root_gradle.read_text() == before


def test_flutterfire_failure_shows_its_message(tmp_path):
    project = flavored_project(tmp_path)
    result = run_flutter_cli(project, "firebase", *FLAVORS, env=flutter_firebase_env(tmp_path, flutterfire_exit=1))
    assert result.returncode == 2
    assert "fake flutterfire boom" in result.stderr


def test_invalid_timeout_value_is_a_config_error(tmp_path):
    project = flavored_project(tmp_path)
    env = flutter_firebase_env(tmp_path)
    env["FLUTTER_APP_CONFIG_FLUTTERFIRE_TIMEOUT"] = "abc"
    result = run_flutter_cli(project, "firebase", *FLAVORS, env=env)
    assert result.returncode == 2
    assert "FLUTTER_APP_CONFIG_FLUTTERFIRE_TIMEOUT" in result.stderr


PLUGIN = 'id("com.google.gms.google-services")'


def test_settings_declaration_with_apply_false_still_gets_applied_in_app(tmp_path):
    project = flavored_project(tmp_path)
    settings = project / "android/settings.gradle.kts"
    settings.write_text(settings.read_text() + f'\nplugins {{ {PLUGIN} version "4.6.0" apply false }}\n')
    root_gradle = project / "android/build.gradle.kts"
    before = root_gradle.read_text()
    env = flutter_firebase_env(tmp_path)
    assert run_flutter_cli(project, "firebase", *FLAVORS, env=env).returncode == 0
    app = project / "android/app/build.gradle.kts"
    assert app.read_text().count(PLUGIN) == 1
    assert root_gradle.read_text() == before
    after = app.read_text()
    assert run_flutter_cli(project, "firebase", *FLAVORS, env=env).returncode == 0
    assert app.read_text() == after


def test_commented_out_plugin_lines_count_as_absent(tmp_path):
    project = flavored_project(tmp_path)
    root_gradle = project / "android/build.gradle.kts"
    app = project / "android/app/build.gradle.kts"
    root_gradle.write_text(f"// {PLUGIN} version \"4.6.0\" apply false\n" + root_gradle.read_text())
    app.write_text(f"/* {PLUGIN} */\n" + app.read_text())
    assert run_flutter_cli(project, "firebase", *FLAVORS, env=flutter_firebase_env(tmp_path)).returncode == 0
    assert f'  {PLUGIN} version "4.6.0" apply false' in root_gradle.read_text()
    assert f"\n  {PLUGIN}\n" in app.read_text()


def test_full_flow_validates_and_is_idempotent(tmp_path):
    project = flavored_project(tmp_path)
    env = flutter_firebase_env(tmp_path)
    assert run_flutter_cli(project, "firebase", *FLAVORS, env=env).returncode == 0
    assert run_flutter_cli(project, "validate-firebase", env=env).returncode == 0
    before = git_snapshot(project)
    assert run_flutter_cli(project, "firebase", *FLAVORS, env=env).returncode == 0
    assert git_snapshot(project) == before


def test_validate_names_flavor_with_wrong_bundle_id(tmp_path):
    project, _ = run_logged(tmp_path)
    plist = project / "ios/flavors/staging/GoogleService-Info.plist"
    plist.write_bytes(plistlib.dumps({"BUNDLE_ID": "com.wrong"}))
    result = run_flutter_cli(project, "validate-firebase")
    assert result.returncode == 1
    assert "staging" in result.stderr and "com.wrong" in result.stderr


def test_validate_reports_missing_files_and_symbols(tmp_path):
    project, _ = run_logged(tmp_path)
    (project / "android/app/src/development/google-services.json").unlink()
    data = json.loads((project / "firebase.json").read_text())
    data["flutter"]["platforms"]["ios"]["buildConfigurations"]["Release-production"]["uploadDebugSymbols"] = False
    (project / "firebase.json").write_text(json.dumps(data))
    result = run_flutter_cli(project, "validate-firebase")
    assert result.returncode == 1
    assert "development: android/app/src/development/google-services.json" in result.stderr
    assert "Release-production" in result.stderr


def test_validate_when_firebase_not_enabled_is_config_error(tmp_path):
    assert run_flutter_cli(flavored_project(tmp_path), "validate-firebase").returncode == 2


def test_validate_survives_garbage_plist(tmp_path):
    project, _ = run_logged(tmp_path)
    (project / "ios/flavors/staging/GoogleService-Info.plist").write_text("<plist><dict>")
    result = run_flutter_cli(project, "validate-firebase")
    assert result.returncode == 1
    assert "staging" in result.stderr and "Traceback" not in result.stderr


def test_validate_survives_wrong_shaped_firebase_json(tmp_path):
    project, _ = run_logged(tmp_path)
    (project / "firebase.json").write_text('{"flutter": {"platforms": {"ios": []}}}')
    result = run_flutter_cli(project, "validate-firebase")
    assert result.returncode == 1
    assert "firebase.json" in result.stderr and "Traceback" not in result.stderr


def test_google_sign_in_garbage_plist_is_config_error(tmp_path):
    project, _ = run_logged(tmp_path)
    (project / "ios/flavors/staging/GoogleService-Info.plist").write_text("<plist><dict>")
    config = load_or_infer(project)
    config["firebase"]["googleSignIn"] = True
    with pytest.raises(ConfigError, match="staging/GoogleService-Info.plist"):
        configure_ios_firebase(project, config)


def test_validate_missing_firebase_json_is_one_error(tmp_path):
    project, _ = run_logged(tmp_path)
    (project / "firebase.json").unlink()
    result = run_flutter_cli(project, "validate-firebase")
    assert result.returncode == 1
    assert result.stderr.count("firebase.json") == 1 and result.stderr.count("error:") == 1


def test_validate_rejects_old_flat_ios_shape(tmp_path):
    project, _ = run_logged(tmp_path)
    entry = {"projectId": "p", "uploadDebugSymbols": True}
    (project / "firebase.json").write_text(json.dumps({"flutter": {"platforms": {"ios": {"Debug-staging": entry}}}}))
    result = run_flutter_cli(project, "validate-firebase")
    assert result.returncode == 1
    assert result.stderr.count("error:") == 1 and "buildConfigurations" in result.stderr


def test_missing_crashlytics_dependency_is_refused(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    assert run_flutter_cli(project, "flavors").returncode == 0
    result = run_flutter_cli(project, "firebase", *FLAVORS, env=flutter_firebase_env(tmp_path))
    assert result.returncode == 2
    assert "firebase_crashlytics not found in pubspec.yaml" in result.stderr
    assert "flutter-app-config firebase" in result.stderr
    assert not (tmp_path / "flutterfire.log").exists()


def test_crashlytics_only_in_dev_dependencies_is_refused(tmp_path):
    project = add_crashlytics(copy_flutter_fixture(tmp_path))
    pubspec = project / "pubspec.yaml"
    pubspec.write_text(pubspec.read_text().replace("  firebase_crashlytics: ^4.0.0\n", "").replace(
        "dev_dependencies:\n", "dev_dependencies:\n  firebase_crashlytics: ^4.0.0\n"))
    assert run_flutter_cli(project, "flavors").returncode == 0
    result = run_flutter_cli(project, "firebase", *FLAVORS, env=flutter_firebase_env(tmp_path))
    assert result.returncode == 2 and "firebase_crashlytics not found" in result.stderr


def flutterfire_calls(tmp_path):
    log = tmp_path / "flutterfire.log"
    return len(log.read_text().splitlines()) if log.exists() else 0


def test_rerun_skips_flutterfire_and_changes_nothing(tmp_path):
    project, first = run_logged(tmp_path)
    assert first.returncode == 0, first.stderr
    assert flutterfire_calls(tmp_path) == 9
    env = flutter_firebase_env_again(tmp_path)
    before = git_snapshot(project)
    second = run_flutter_cli(project, "firebase", *FLAVORS, env=env)
    assert second.returncode == 0, second.stderr
    assert flutterfire_calls(tmp_path) == 9
    assert git_snapshot(project) == before
    assert "skipped" in second.stdout and "development, staging, production" in second.stdout


def flutter_firebase_env_again(tmp_path):
    env = dict(os.environ)
    bin_dir = tmp_path / "bin"
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    log = str(tmp_path / "flutterfire.log")
    env.update(
        FAKE_FIREBASE_LOGGED_IN="1",
        FAKE_FIREBASE_MISSING="[]",
        FAKE_FLUTTERFIRE_LOG=log,
        FAKE_DART_LOG=str(tmp_path / "dart.log"),
    )
    return env


def test_changing_one_flavors_project_reruns_only_that_flavor(tmp_path):
    project, first = run_logged(tmp_path)
    assert first.returncode == 0, first.stderr
    env = flutter_firebase_env_again(tmp_path)
    flavors = ("--flavor", "development=dev-p", "--flavor", "staging=other", "--flavor", "production=shared")
    result = run_flutter_cli(project, "firebase", *flavors, env=env)
    assert result.returncode == 0, result.stderr
    runs = [json.loads(line) for line in (tmp_path / "flutterfire.log").read_text().splitlines()[9:]]
    assert len(runs) == 3 and all("--project=other" in r for r in runs)
    assert "flutterfire skipped (outputs up to date): development, production\n" in result.stdout


def test_deleted_output_reruns_that_flavor(tmp_path):
    project, _ = run_logged(tmp_path)
    (project / "ios/flavors/production/GoogleService-Info.plist").unlink()
    result = run_flutter_cli(project, "firebase", *FLAVORS, env=flutter_firebase_env_again(tmp_path))
    assert result.returncode == 0, result.stderr
    assert flutterfire_calls(tmp_path) == 12


def test_only_flavors_with_a_project_are_configured(tmp_path):
    project = flavored_project(tmp_path)
    env = flutter_firebase_env(tmp_path)
    before = snapshot(project)
    result = run_flutter_cli(project, "firebase", "--flavor", "development=dev-p", env=env)
    assert result.returncode == 0, result.stderr
    assert "firebase: skipped staging (no Firebase project)" in result.stdout
    assert "firebase: skipped production (no Firebase project)" in result.stdout
    changed = changed_files(before, snapshot(project))
    assert {
        "lib/firebase_options_development.dart",
        "android/app/src/development/google-services.json",
        "ios/flavors/development/GoogleService-Info.plist",
    } <= changed
    assert not any("staging" in path or "production" in path for path in changed)
    runs = [json.loads(line) for line in (tmp_path / "flutterfire.log").read_text().splitlines()]
    assert runs and all("--project=dev-p" in run for run in runs)
    app = (project / "android/app/build.gradle.kts").read_text()
    assert app.count("missingGoogleServicesStrategy") == 1 and "MissingGoogleServicesStrategy.WARN" in app

    once = snapshot(project)
    again = run_flutter_cli(project, "firebase", env=env)
    assert again.returncode == 0, again.stderr
    assert snapshot(project) == once
    assert run_flutter_cli(project, "validate-firebase").returncode == 0


def test_platform_android_leaves_ios_alone(tmp_path):
    project = flavored_project(tmp_path)
    env = flutter_firebase_env(tmp_path)
    ios_before = {p: b for p, b in snapshot(project).items() if p.startswith("ios/")}
    result = run_flutter_cli(project, "firebase", "--platform", "android", *FLAVORS, env=env)
    assert result.returncode == 0, result.stderr
    assert {p: b for p, b in snapshot(project).items() if p.startswith("ios/")} == ios_before
    firebase_calls = (tmp_path / "firebase.log").read_text()
    assert "IOS" not in firebase_calls and "ANDROID" in firebase_calls
    for run in (json.loads(line) for line in (tmp_path / "flutterfire.log").read_text().splitlines()):
        assert "--platforms=android" in run and not any(arg.startswith("--ios") for arg in run)
    assert (project / "android/app/src/staging/google-services.json").exists()
    assert run_flutter_cli(project, "validate-firebase", "--platform", "android").returncode == 0
    assert {p: b for p, b in snapshot(project).items() if p.startswith("ios/")} == ios_before
    assert run_flutter_cli(project, "validate-firebase").returncode == 1  # iOS was never configured


def test_platform_android_works_without_an_ios_folder(tmp_path):
    project = flavored_project(tmp_path)
    import shutil

    shutil.rmtree(project / "ios")
    env = flutter_firebase_env(tmp_path)
    result = run_flutter_cli(project, "firebase", "--platform", "android", *FLAVORS, env=env)
    assert result.returncode == 0, result.stderr
    assert not (project / "ios").exists()


def test_flutterfire_declaring_an_old_plugin_is_reported(tmp_path):
    project = flavored_project(tmp_path)
    settings = project / "android/settings.gradle.kts"
    settings.write_text(settings.read_text() + '\nplugins { id("com.google.gms.google-services") version "4.3.15" apply false }\n')
    before = snapshot(project)
    result = run_flutter_cli(project, "firebase", *FLAVORS, env=flutter_firebase_env(tmp_path))
    assert result.returncode == 2
    assert "4.4.0 or later" in result.stderr
    assert snapshot(project) == before
