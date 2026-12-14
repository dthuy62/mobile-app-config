from __future__ import annotations

import json
import plistlib
import re
import shutil
from pathlib import Path
from typing import Any
from xml.parsers.expat import ExpatError

from android_mobile_config.firebase import preflight_firebase as preflight_firebase_cli
from android_mobile_config.firebase import run_firebase
from android_mobile_config.gradle_kts import MISSING_STRATEGY_BLOCK, check_google_services_version, ensure_missing_strategy

from .config import BASES, ConfigError
from .flavors import validate_flavors
from .flutterfire import dart_command, ensure_google_services_once, flutterfire_runs, format_dart, run_flutterfire

PLATFORMS = ("android", "ios")


def platforms_for(value: str) -> tuple[str, ...]:
    """--platform android|ios|all as the platforms it covers."""
    return PLATFORMS if value == "all" else (value,)
from .ios import run_ios


def apply_firebase_args(config: dict[str, Any], args: Any) -> bool:
    """Apply explicit CLI options to config; True when config should be written."""
    if not (args.flavor or args.google_sign_in):
        return False
    firebase = config.setdefault("firebase", {})
    firebase["enabled"] = True
    if args.google_sign_in:
        firebase["googleSignIn"] = True
    projects = firebase.setdefault("flavors", {})
    for value in args.flavor or []:
        flavor, _, project = value.partition("=")
        if not flavor or not project:
            raise ConfigError("--flavor must use flavor=project")
        if flavor not in config["flavors"]:
            known = ", ".join(config["flavors"])
            raise ConfigError(f"--flavor {flavor}: unknown flavor; configured flavors: {known}")
        projects.setdefault(flavor, {})["project"] = project
    return True


def configured_flavors(config: dict[str, Any]) -> list[str]:
    """Flavors with a Firebase project; the others are skipped."""
    projects = config.get("firebase", {}).get("flavors", {})
    return [flavor for flavor in config["flavors"] if projects.get(flavor, {}).get("project")]


def validate_firebase_config(config: dict[str, Any]) -> list[str]:
    """The configured flavors; at least one is required."""
    flavors = configured_flavors(config)
    if not flavors:
        raise ConfigError("No flavor has a Firebase project; pass --flavor NAME=PROJECT or set firebase.flavors")
    return flavors


def preflight_firebase(
    root: Path, config: dict[str, Any], bundle_ids: dict[str, str], platforms: tuple[str, ...] = PLATFORMS
) -> None:
    if "android" in platforms:
        check_google_services_version(_gradle_declarations(root))
    preflight_firebase_cli("flutter-app-config firebase")
    if shutil.which("flutterfire") is None:
        raise ConfigError("flutterfire CLI not found. Run: dart pub global activate flutterfire_cli")
    dart_command(root)  # fail before flutterfire writes anything
    errors = validate_flavors(root, config, bundle_ids, platforms)
    if errors:
        raise ConfigError("Flavors are not configured; run flutter-app-config flavors first:\n" + "\n".join(errors))
    if not _crashlytics_declared(root):
        raise ConfigError(
            "firebase_crashlytics not found in pubspec.yaml. Add firebase_core and firebase_crashlytics, "
            "run flutter pub get, then rerun: flutter-app-config firebase"
        )


def _existing_ids(project: str, platform: str, key: str) -> set[str]:
    result = run_firebase(["apps:list", platform, "--project", project, "--json"])
    if result.returncode != 0:
        raise ConfigError(f"Cannot access Firebase project {project}")
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise ConfigError("Firebase CLI returned invalid JSON") from exc
    apps = data.get("result", data) if isinstance(data, dict) else data
    return {app.get(key) for app in apps if isinstance(app, dict)}


def _gradle_declarations(root: Path) -> list[Path]:
    return [root / "android" / "settings.gradle.kts", root / "android" / "build.gradle.kts"]


def missing_apps(
    config: dict[str, Any],
    packages: dict[str, str],
    bundle_ids: dict[str, str],
    platforms: tuple[str, ...] = PLATFORMS,
) -> list[tuple[str, str, str]]:
    """(project, platform, id) for every configured flavor app the Firebase project lacks."""
    projects = {name: config["firebase"]["flavors"][name]["project"] for name in configured_flavors(config)}
    wanted = {("android", "ANDROID", "packageName"): packages, ("ios", "IOS", "bundleId"): bundle_ids}
    cache: dict[tuple[str, str], set[str]] = {}
    missing: list[tuple[str, str, str]] = []
    for (platform, cli_platform, key), ids in wanted.items():
        if platform not in platforms:
            continue
        for flavor in projects:
            app_id, project = ids[flavor], projects[flavor]
            if (project, platform) not in cache:
                cache[(project, platform)] = _existing_ids(project, cli_platform, key)
            entry = (project, platform, app_id)
            if app_id not in cache[(project, platform)] and entry not in missing:
                missing.append(entry)
    return missing


def check_apps(
    config: dict[str, Any], packages: dict[str, str], bundle_ids: dict[str, str], platforms: tuple[str, ...]
) -> None:
    missing = missing_apps(config, packages, bundle_ids, platforms)
    if missing:
        lines = [f"  {project}: {platform} {app_id}" for project, platform, app_id in missing]
        raise ConfigError(
            "Firebase apps missing:\n" + "\n".join(lines) + "\nCreate them in the console or rerun with --create-apps"
        )


def _ios_firebase_payload(root: Path, config: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Payload for the Ruby firebase commands, plus one error per unreadable flavor plist."""
    google_sign_in = bool(config["firebase"].get("googleSignIn"))
    client_ids: dict[str, dict[str, str]] = {}
    errors: list[str] = []
    for flavor in configured_flavors(config) if google_sign_in else []:
        rel = f"ios/flavors/{flavor}/GoogleService-Info.plist"
        try:
            data = plistlib.loads((root / rel).read_bytes())
            if not isinstance(data, dict):
                raise KeyError("not a dictionary")
            client_ids[flavor] = {"GID_CLIENT_ID": data["CLIENT_ID"], "REVERSED_CLIENT_ID": data["REVERSED_CLIENT_ID"]}
        except (OSError, plistlib.InvalidFileException, ExpatError, ValueError, KeyError) as exc:
            errors.append(
                f"{rel}: cannot read CLIENT_ID / REVERSED_CLIENT_ID ({exc}); enable Google Sign-In in Firebase"
            )
    payload = {
        "project": str(root / "ios" / "Runner.xcodeproj"),
        "flavors": configured_flavors(config),
        "googleSignIn": google_sign_in,
        "clientIds": client_ids,
    }
    return payload, errors


def configure_ios_firebase(root: Path, config: dict[str, Any]) -> bool:
    """Copy phase, Crashlytics phase and Google Sign-In settings; True when files changed."""
    payload, errors = _ios_firebase_payload(root, config)
    if errors:
        raise ConfigError("\n".join(errors))
    return bool(run_ios("firebase", payload)["changed"])


def validate_ios_firebase(root: Path, config: dict[str, Any]) -> list[str]:
    payload, errors = _ios_firebase_payload(root, config)
    if errors:
        return errors
    return list(run_ios("validate-firebase", payload)["errors"])


def _crashlytics_declared(root: Path) -> bool:
    """True when pubspec.yaml lists firebase_crashlytics under dependencies (not dev_dependencies)."""
    try:
        lines = (root / "pubspec.yaml").read_text().splitlines()
    except OSError:
        return False
    in_dependencies = False
    for line in lines:
        if line and not line[0].isspace() and not line.startswith("#"):
            in_dependencies = line.split("#")[0].strip() == "dependencies:"
        elif in_dependencies and re.match(r"\s+firebase_crashlytics\s*:", line):
            return True
    return False


def _build_configurations(root: Path, platform: str = "ios") -> dict[str, Any] | None:
    """flutter.platforms.<platform>.buildConfigurations from firebase.json; None when missing or malformed."""
    try:
        found = json.loads((root / "firebase.json").read_text())["flutter"]["platforms"][platform]["buildConfigurations"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return found if isinstance(found, dict) else None


def _flavor_errors(
    root: Path,
    config: dict[str, Any],
    flavor: str,
    packages: dict[str, str],
    bundle_ids: dict[str, str],
    builds: dict[str, Any] | None,
    platforms: tuple[str, ...] = PLATFORMS,
) -> list[str]:
    """Problems with one flavor's flutterfire outputs; builds=None skips the firebase.json entries."""
    errors: list[str] = []
    options = f"{config['firebase']['optionsDir']}/firebase_options_{flavor}.dart"
    if not (root / options).is_file():
        errors.append(f"{flavor}: missing {options}")
    if "android" in platforms:
        errors += _android_errors(root, flavor, packages[flavor])
    if "ios" in platforms:
        errors += _ios_errors(root, flavor, bundle_ids[flavor], builds)
    return errors


def _android_errors(root: Path, flavor: str, package: str) -> list[str]:
    errors: list[str] = []
    rel = f"android/app/src/{flavor}/google-services.json"
    try:
        clients = json.loads((root / rel).read_text())["client"]
        names = {c["client_info"]["android_client_info"]["package_name"] for c in clients}
        if package not in names:
            errors.append(f"{flavor}: {rel} has no client for package {package}")
    except (OSError, ValueError, KeyError, TypeError):
        errors.append(f"{flavor}: {rel} is missing or unreadable")
    return errors


def _ios_errors(root: Path, flavor: str, bundle_id: str, builds: dict[str, Any] | None) -> list[str]:
    errors: list[str] = []
    rel = f"ios/flavors/{flavor}/GoogleService-Info.plist"
    try:
        data = plistlib.loads((root / rel).read_bytes())
        found = data.get("BUNDLE_ID") if isinstance(data, dict) else None
        if found != bundle_id:
            errors.append(f"{flavor}: {rel} BUNDLE_ID is {found!r}, expected {bundle_id}")
    except (OSError, plistlib.InvalidFileException, ExpatError, ValueError):
        errors.append(f"{flavor}: {rel} is missing or unreadable")
    for build in BASES if builds is not None else ():
        entry = builds.get(f"{build}-{flavor}")
        if not isinstance(entry, dict) or entry.get("uploadDebugSymbols") is not True:
            errors.append(
                f"{flavor}: firebase.json lacks ios build configuration {build}-{flavor} with uploadDebugSymbols true"
            )
    return errors


def up_to_date_flavors(
    root: Path,
    config: dict[str, Any],
    packages: dict[str, str],
    bundle_ids: dict[str, str],
    platforms: tuple[str, ...] = PLATFORMS,
) -> list[str]:
    """Flavors whose outputs for these platforms validate and were generated for the configured Firebase project."""
    # The firebase.json entries flutterfire writes: android per output folder, ios per build configuration.
    builds = {platform: _build_configurations(root, platform) for platform in platforms}
    keys = {"android": lambda flavor: [f"src/{flavor}"], "ios": lambda flavor: [f"{b}-{flavor}" for b in BASES]}
    done = []
    for flavor in configured_flavors(config):
        project = config["firebase"]["flavors"][flavor]["project"]
        entries = [(builds[p] or {}).get(key) for p in platforms for key in keys[p](flavor)]
        same_project = all(isinstance(e, dict) and e.get("projectId") == project for e in entries)
        if same_project and not _flavor_errors(root, config, flavor, packages, bundle_ids, builds.get("ios"), platforms):
            done.append(flavor)
    return done


def configure_firebase(
    root: Path,
    config: dict[str, Any],
    create_apps: bool,
    packages: dict[str, str],
    bundle_ids: dict[str, str],
    platforms: tuple[str, ...] = PLATFORMS,
) -> list[str]:
    """Preflight, app check, flutterfire runs, Gradle plugin, then the iOS project step."""
    flavors = validate_firebase_config(config)
    preflight_firebase(root, config, bundle_ids, platforms)
    if not create_apps:
        check_apps(config, packages, bundle_ids, platforms)
    messages = [f"firebase: skipped {f} (no Firebase project)" for f in config["flavors"] if f not in flavors]
    messages.append("firebase app check passed")
    # flutterfire is slow and calls the network, so flavors that are already done are left alone.
    skipped = up_to_date_flavors(root, config, packages, bundle_ids, platforms)
    pending = [f for f in flavors if f not in skipped]
    for args in flutterfire_runs(config, pending, packages, bundle_ids, platforms):
        run_flutterfire(root, args)
    if pending:
        options_dir = config["firebase"]["optionsDir"]
        format_dart(root, [f"{options_dir}/firebase_options_{flavor}.dart" for flavor in pending])
    if "android" in platforms:
        check_google_services_version(_gradle_declarations(root))  # flutterfire may have declared the plugin
        ensure_google_services_once(root)
        ensure_missing_strategy(root / "android" / "app" / "build.gradle.kts")
    if "ios" in platforms:
        configure_ios_firebase(root, config)
    if skipped:
        messages.append(f"flutterfire skipped (outputs up to date): {', '.join(skipped)}")
    if pending:
        messages.append(f"flutterfire configured ({', '.join(platforms)}): {', '.join(pending)}")
    return messages


def validate_firebase(
    root: Path,
    config: dict[str, Any],
    packages: dict[str, str],
    bundle_ids: dict[str, str],
    platforms: tuple[str, ...] = PLATFORMS,
) -> list[str]:
    errors: list[str] = []
    builds = _build_configurations(root) if "ios" in platforms else None
    for flavor in validate_firebase_config(config):
        errors += _flavor_errors(root, config, flavor, packages, bundle_ids, builds, platforms)
    if "android" in platforms:
        app = root / "android" / "app" / "build.gradle.kts"
        if MISSING_STRATEGY_BLOCK not in (app.read_text() if app.is_file() else ""):
            errors.append("android/app/build.gradle.kts lacks the googleServices missingGoogleServicesStrategy WARN block")
    if "ios" not in platforms:
        return errors
    if builds is None:
        errors.append("firebase.json is missing or lacks flutter.platforms.ios.buildConfigurations")
    return errors + validate_ios_firebase(root, config)
