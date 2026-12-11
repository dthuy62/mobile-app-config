from __future__ import annotations

import json
import plistlib
import subprocess

import pytest
from flutter_mobile_config.config import ConfigError, load_or_infer, preflight_layout

from .flutter_helpers import copy_flutter_fixture, git_snapshot

if subprocess.run(["ruby", "-e", 'require "xcodeproj"'], capture_output=True, check=False).returncode != 0:
    pytest.skip("Ruby with the xcodeproj gem is required for iOS tests", allow_module_level=True)

from flutter_mobile_config.firebase import configure_ios_firebase, validate_ios_firebase  # noqa: E402
from flutter_mobile_config.ios import ios_bundle_ids, run_ios  # noqa: E402

BASES = ("Debug", "Profile", "Release")


def flavors_payload(project, config):
    ids = ios_bundle_ids(project, config)
    return {
        "project": str(project / "ios" / "Runner.xcodeproj"),
        "appName": config["appName"],
        "flavors": {name: {"bundleId": ids[name], "appName": f["appName"]} for name, f in config["flavors"].items()},
    }


def target_configs(project, target):
    script = (
        'p = Xcodeproj::Project.open(ARGV[0]); '
        'puts p.native_targets.find { |t| t.name == ARGV[1] }.build_configurations.map(&:name)'
    )
    out = subprocess.run(
        ["ruby", "-rxcodeproj", "-e", script, str(project / "ios/Runner.xcodeproj"), target],
        capture_output=True, text=True, check=True,
    )
    return out.stdout.split()


def test_info_reads_bundle_id_and_configs(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    data = run_ios("info", {"project": str(project / "ios/Runner.xcodeproj")})["data"]
    assert data == {"bundleId": "com.example.flutterBasicApp", "configurations": ["Debug", "Release", "Profile"]}


def test_ios_bundle_ids(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    assert ios_bundle_ids(project, load_or_infer(project)) == {
        "development": "com.example.flutterBasicApp.dev",
        "staging": "com.example.flutterBasicApp.staging",
        "production": "com.example.flutterBasicApp",
    }


def test_flavors_configures_xcode_project(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    config = load_or_infer(project)
    payload = flavors_payload(project, config)
    result = run_ios("flavors", payload)
    assert result["changed"] is True and result["errors"] == []

    flavor_configs = {f"{base}-{flavor}" for flavor in config["flavors"] for base in BASES}
    configs = run_ios("info", {"project": payload["project"]})["data"]["configurations"]
    assert set(configs) == set(BASES) | flavor_configs and len(configs) == 12
    assert set(target_configs(project, "RunnerTests")) == set(BASES) | flavor_configs

    xcconfig = (project / "ios/Flutter/Release-production.xcconfig").read_text()
    assert xcconfig == (
        '#include? "Pods/Target Support Files/Pods-Runner/Pods-Runner.release-production.xcconfig"\n'
        '#include "Generated.xcconfig"\n'
        "PRODUCT_BUNDLE_IDENTIFIER = com.example.flutterBasicApp\n"
        "APP_DISPLAY_NAME = Flutter Basic App\n"
    )
    assert "PRODUCT_BUNDLE_IDENTIFIER = com.example.flutterBasicApp.staging" in (
        project / "ios/Flutter/Debug-staging.xcconfig"
    ).read_text()
    scheme = (project / "ios/Runner.xcodeproj/xcshareddata/xcschemes/staging.xcscheme").read_text()
    assert 'buildConfiguration = "Debug-staging"' in scheme
    assert 'buildConfiguration = "Profile-staging"' in scheme
    assert 'buildConfiguration = "Release-staging"' in scheme
    plist = (project / "ios/Runner/Info.plist").read_text()
    assert "<key>CFBundleDisplayName</key>\n\t<string>$(APP_DISPLAY_NAME)</string>" in plist

    assert run_ios("validate-flavors", payload)["errors"] == []
    subprocess.run(["ruby", "-rxcodeproj", "-e", "Xcodeproj::Project.open(ARGV[0])", payload["project"]], check=True)
    preflight_layout(project, config)


def test_flavors_is_idempotent(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    payload = flavors_payload(project, load_or_infer(project))
    run_ios("flavors", payload)
    first = git_snapshot(project)
    assert run_ios("flavors", payload)["changed"] is False
    assert git_snapshot(project) == first


def test_validate_flavors_reports_unconfigured_project(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    before = git_snapshot(project)
    errors = run_ios("validate-flavors", flavors_payload(project, load_or_infer(project)))["errors"]
    assert any("Debug-staging" in e for e in errors)
    assert any("staging.xcscheme" in e for e in errors)
    assert git_snapshot(project) == before


def test_preflight_refuses_unknown_xcode_config(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    script = 'p = Xcodeproj::Project.open(ARGV[0]); p.add_build_configuration("Beta", :release); p.save'
    subprocess.run(["ruby", "-rxcodeproj", "-e", script, str(project / "ios/Runner.xcodeproj")], check=True)
    with pytest.raises(ConfigError, match="Beta"):
        preflight_layout(project, load_or_infer(project))


def test_run_ios_raises_on_crash(tmp_path):
    with pytest.raises(ConfigError):
        run_ios("info", {"project": str(tmp_path / "missing.xcodeproj")})


def flavored_project(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    config = load_or_infer(project)
    config["firebase"]["flavors"] = {name: {"project": f"{name}-project"} for name in config["flavors"]}
    run_ios("flavors", flavors_payload(project, config))
    return project, config


def firebase_payload(project, config, google_sign_in=False, client_ids=None):
    return {
        "project": str(project / "ios/Runner.xcodeproj"),
        "flavors": list(config["flavors"]),
        "googleSignIn": google_sign_in,
        "clientIds": client_ids or {},
    }


def runner_state(project):
    script = """
    t = Xcodeproj::Project.open(ARGV[0]).native_targets.find { |x| x.name == "Runner" }
    puts JSON.generate(
      "phases" => t.build_phases.map { |p| [p.display_name, p.respond_to?(:shell_script) ? p.shell_script : nil] },
      "out_of_date" => t.shell_script_build_phases.to_h { |p| [p.name, p.always_out_of_date] },
      "inputs" => t.shell_script_build_phases.to_h { |p| [p.name, p.input_paths] })
    """
    out = subprocess.run(
        ["ruby", "-rjson", "-rxcodeproj", "-e", script, str(project / "ios/Runner.xcodeproj")],
        capture_output=True, text=True, check=True,
    )
    return json.loads(out.stdout)


COPY_SCRIPT = (
    'case "$CONFIGURATION" in *-*) ;; *) echo "error: build with --flavor <name>"; exit 1 ;; esac\n'
    'FLAVOR="${CONFIGURATION##*-}"\n'
    'SRC="${SRCROOT}/flavors/${FLAVOR}/GoogleService-Info.plist"\n'
    '# Like Android\'s missingGoogleServicesStrategy WARN: a flavor without a Firebase project builds without Firebase.\n'
    '[ -f "$SRC" ] || { echo "warning: no $SRC; ${FLAVOR} builds without Firebase"; exit 0; }\n'
    'cp -f "$SRC" "${BUILT_PRODUCTS_DIR}/${PRODUCT_NAME}.app/GoogleService-Info.plist"\n'
)

CRASHLYTICS_SCRIPT = (
    'case "$CONFIGURATION" in Debug*) exit 0 ;; esac\n'
    'if [ -n "$PODS_ROOT" ] && [ -x "$PODS_ROOT/FirebaseCrashlytics/run" ]; then\n'
    '  RUN="$PODS_ROOT/FirebaseCrashlytics/run"\n'
    'else\n'
    '  DERIVED_DATA_PATH=$(echo "$BUILD_ROOT" | sed -E \'s|(.*DerivedData/[^/]+).*|\\1|\')\n'
    '  RUN="${DERIVED_DATA_PATH}/SourcePackages/checkouts/firebase-ios-sdk/Crashlytics/run"\n'
    'fi\n'
    '[ -x "$RUN" ] || { echo "warning: Crashlytics run script not found; dSYM not uploaded"; exit 0; }\n'
    'PLIST="${BUILT_PRODUCTS_DIR}/${PRODUCT_NAME}.app/GoogleService-Info.plist"\n'
    '[ -f "$PLIST" ] || { echo "warning: no GoogleService-Info.plist in the app; dSYM not uploaded"; exit 0; }\n'
    '"$RUN" -gsp "$PLIST" -p ios\n'
)


def test_copy_phase_warns_and_succeeds_for_a_flavor_without_a_plist(tmp_path):
    env = {"PATH": "/usr/bin:/bin", "CONFIGURATION": "Release-staging", "SRCROOT": str(tmp_path),
           "BUILT_PRODUCTS_DIR": str(tmp_path), "PRODUCT_NAME": "Runner"}
    result = subprocess.run(["/bin/sh", "-c", COPY_SCRIPT], env=env, capture_output=True, text=True, check=False)
    assert result.returncode == 0
    assert "warning:" in result.stdout and "staging builds without Firebase" in result.stdout


def add_runner_phases(project, phases, front=False):
    """Add (name, script) shell phases to Runner, appended or at the front of its build phases."""
    lines = ['p = Xcodeproj::Project.open(ARGV[0]); t = p.native_targets.find { |x| x.name == "Runner" }']
    for index, (name, script) in enumerate(phases):
        lines.append(f"ph = t.new_shell_script_build_phase({json.dumps(name)}); ph.shell_script = {json.dumps(script)}")
        if front:
            lines.append(f"t.build_phases.delete(ph); t.build_phases.insert({index}, ph)")
    lines.append("p.save")
    subprocess.run(["ruby", "-rjson", "-rxcodeproj", "-e", "; ".join(lines), str(project / "ios/Runner.xcodeproj")], check=True)


def test_firebase_configures_build_settings(tmp_path):
    project, config = flavored_project(tmp_path)
    payload = firebase_payload(project, config)
    before = git_snapshot(project)
    assert any("Copy GoogleService-Info.plist" in e for e in run_ios("validate-firebase", payload)["errors"])
    assert git_snapshot(project) == before

    assert run_ios("firebase", payload)["changed"] is True
    first = git_snapshot(project)
    assert run_ios("firebase", payload) == {"changed": False, "errors": [], "data": {}}
    assert git_snapshot(project) == first
    assert run_ios("validate-firebase", payload)["errors"] == []

    state = runner_state(project)
    names = [name for name, _ in state["phases"]]
    copies = [script for name, script in state["phases"] if name == "Copy GoogleService-Info.plist"]
    assert copies == [COPY_SCRIPT]
    assert names.index("Copy GoogleService-Info.plist") == names.index("Resources") + 1
    assert names[-1] == "Upload Crashlytics symbols"
    assert [s for n, s in state["phases"] if n == "Upload Crashlytics symbols"] == [CRASHLYTICS_SCRIPT]
    assert not any("flutterfire" in (s or "") for _, s in state["phases"])

    assert state["out_of_date"]["Copy GoogleService-Info.plist"] == "1"
    assert "${DWARF_DSYM_FOLDER_PATH}/${DWARF_DSYM_FILE_NAME}" in state["inputs"]["Upload Crashlytics symbols"]
    assert "$(TARGET_BUILD_DIR)/$(EXECUTABLE_PATH)" in state["inputs"]["Upload Crashlytics symbols"]

    assert "GID_CLIENT_ID" not in (project / "ios/Flutter/Debug-staging.xcconfig").read_text()
    assert "GID_CLIENT_ID" not in (project / "ios/Runner/Info.plist").read_text()
    subprocess.run(["ruby", "-rxcodeproj", "-e", "Xcodeproj::Project.open(ARGV[0])", payload["project"]], check=True)


def test_firebase_replaces_flutterfire_build_phases(tmp_path):
    project, config = flavored_project(tmp_path)
    add_runner_phases(project, [
        ("Upload Crashlytics symbols", "echo old"),
        ('FlutterFire: "flutterfire upload-crashlytics-symbols"', "flutterfire upload-crashlytics-symbols --platform=ios"),
        ('FlutterFire: "flutterfire bundle-service-file"', "flutterfire bundle-service-file --plist-destination=x"),
    ], front=True)
    payload = firebase_payload(project, config)
    errors = run_ios("validate-firebase", payload)["errors"]
    assert any("flutterfire" in e for e in errors)

    assert run_ios("firebase", payload)["changed"] is True
    state = runner_state(project)
    names = [n for n, _ in state["phases"]]
    assert names.count("Upload Crashlytics symbols") == 1 and names[-1] == "Upload Crashlytics symbols"
    assert not any("flutterfire" in (s or "") for _, s in state["phases"])
    assert run_ios("firebase", payload) == {"changed": False, "errors": [], "data": {}}
    assert run_ios("validate-firebase", payload)["errors"] == []


def test_firebase_keeps_unrelated_flutterfire_phase(tmp_path):
    project, config = flavored_project(tmp_path)
    add_runner_phases(project, [("Lint", "flutterfire --version")])
    run_ios("firebase", firebase_payload(project, config))
    assert ["Lint", "flutterfire --version"] in runner_state(project)["phases"]


def write_fake_plists(project, config):
    for flavor in config["flavors"]:
        path = project / "ios/flavors" / flavor / "GoogleService-Info.plist"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(plistlib.dumps({
            "CLIENT_ID": f"123-{flavor}.apps.googleusercontent.com",
            "REVERSED_CLIENT_ID": f"com.googleusercontent.apps.123-{flavor}",
        }))


def test_firebase_google_sign_in(tmp_path):
    project, config = flavored_project(tmp_path)
    config["firebase"]["googleSignIn"] = True
    write_fake_plists(project, config)
    assert validate_ios_firebase(project, config)

    assert configure_ios_firebase(project, config) is True
    xcconfig = (project / "ios/Flutter/Debug-staging.xcconfig").read_text()
    assert "GID_CLIENT_ID = 123-staging.apps.googleusercontent.com\n" in xcconfig
    assert "REVERSED_CLIENT_ID = com.googleusercontent.apps.123-staging\n" in xcconfig
    assert "GID_CLIENT_ID = 123-production" in (project / "ios/Flutter/Release-production.xcconfig").read_text()
    plist = (project / "ios/Runner/Info.plist").read_text()
    assert "<key>GIDClientID</key>\n\t<string>$(GID_CLIENT_ID)</string>" in plist
    assert "<string>$(REVERSED_CLIENT_ID)</string>" in plist
    parsed = plistlib.loads((project / "ios/Runner/Info.plist").read_bytes())
    assert parsed["GIDClientID"] == "$(GID_CLIENT_ID)"
    assert ["$(REVERSED_CLIENT_ID)"] in [t["CFBundleURLSchemes"] for t in parsed["CFBundleURLTypes"]]

    first = git_snapshot(project)
    assert configure_ios_firebase(project, config) is False
    assert validate_ios_firebase(project, config) == []
    # flavors keeps the sign-in keys, so the two commands do not undo each other
    assert run_ios("flavors", flavors_payload(project, config))["changed"] is False
    assert run_ios("validate-flavors", flavors_payload(project, config))["errors"] == []
    assert git_snapshot(project) == first


def test_validate_ios_firebase_reports_missing_plist(tmp_path):
    project, config = flavored_project(tmp_path)
    config["firebase"]["googleSignIn"] = True
    assert any("ios/flavors/staging/GoogleService-Info.plist" in e for e in validate_ios_firebase(project, config))


def test_copy_script_refuses_plain_configuration(tmp_path):
    project, config = flavored_project(tmp_path)
    run_ios("firebase", firebase_payload(project, config))
    script = next(s for n, s in runner_state(project)["phases"] if n == "Copy GoogleService-Info.plist")
    env = {"PATH": "/usr/bin:/bin", "CONFIGURATION": "Debug"}
    proc = subprocess.run(["/bin/sh", "-c", script], env=env, capture_output=True, text=True, check=False)
    assert proc.returncode == 1
    assert "build with --flavor <name>" in proc.stdout


def test_existing_copy_phase_gets_always_out_of_date(tmp_path):
    project, config = flavored_project(tmp_path)
    payload = firebase_payload(project, config)
    run_ios("firebase", payload)
    script = (
        'p = Xcodeproj::Project.open(ARGV[0]); t = p.native_targets.find { |x| x.name == "Runner" }; '
        'ph = t.shell_script_build_phases.find { |x| x.name == "Copy GoogleService-Info.plist" }; '
        "ph.always_out_of_date = nil; p.save"
    )
    subprocess.run(["ruby", "-rxcodeproj", "-e", script, str(project / "ios/Runner.xcodeproj")], check=True)
    assert any("always" in e for e in run_ios("validate-firebase", payload)["errors"])
    run_ios("firebase", payload)
    assert runner_state(project)["out_of_date"]["Copy GoogleService-Info.plist"] == "1"
    assert run_ios("validate-firebase", payload)["errors"] == []


def test_plain_xcconfigs_keep_a_display_name(tmp_path):
    project, config = flavored_project(tmp_path)
    for base in ("Debug", "Release"):
        text = (project / f"ios/Flutter/{base}.xcconfig").read_text()
        assert text.count("APP_DISPLAY_NAME = Flutter Basic App\n") == 1 and text.startswith("#include")
    payload = flavors_payload(project, config)
    (project / "ios/Flutter/Debug.xcconfig").write_text("APP_DISPLAY_NAME = Old\n")
    assert any("Debug.xcconfig" in e for e in run_ios("validate-flavors", payload)["errors"])
    run_ios("flavors", payload)
    assert (project / "ios/Flutter/Debug.xcconfig").read_text() == "APP_DISPLAY_NAME = Flutter Basic App\n"
