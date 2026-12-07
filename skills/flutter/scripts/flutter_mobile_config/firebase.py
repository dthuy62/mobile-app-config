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

from .android import android_packages
from .config import ConfigError
from .flavors import validate_flavors
from .flutterfire import ensure_google_services_once, flutterfire_runs, run_flutterfire
from .ios import ios_bundle_ids, run_ios


def apply_firebase_args(config: dict[str, Any], args: Any) -> bool:
    """Apply explicit CLI options to config; True when config should be written."""
    if not any([args.flavor, args.create_apps, args.google_sign_in]):
        return False
    firebase = config.setdefault("firebase", {})
    firebase["enabled"] = True
    if args.create_apps:
        firebase["createApps"] = True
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


def validate_firebase_config(config: dict[str, Any]) -> None:
    projects = config.get("firebase", {}).get("flavors", {})
    for flavor in config["flavors"]:
        if not projects.get(flavor, {}).get("project"):
            raise ConfigError(f"firebase.flavors.{flavor}.project is required; pass --flavor {flavor}=<project-id>")


def preflight_firebase(root: Path, config: dict[str, Any]) -> None:
    preflight_firebase_cli("flutter-app-config firebase")
    if shutil.which("flutterfire") is None:
        raise ConfigError("flutterfire CLI not found. Run: dart pub global activate flutterfire_cli")
    errors = validate_flavors(root, config)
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


def missing_apps(root: Path, config: dict[str, Any]) -> list[tuple[str, str, str]]:
    """(project, platform, id) for every flavor app the Firebase project lacks."""
    projects = {name: config["firebase"]["flavors"][name]["project"] for name in config["flavors"]}
    wanted = {
        ("android", "ANDROID", "packageName"): android_packages(root, config),
        ("ios", "IOS", "bundleId"): ios_bundle_ids(root, config),
    }
    cache: dict[tuple[str, str], set[str]] = {}
    missing: list[tuple[str, str, str]] = []
    for (platform, cli_platform, key), ids in wanted.items():
        for flavor, app_id in ids.items():
            project = projects[flavor]
            if (project, platform) not in cache:
                cache[(project, platform)] = _existing_ids(project, cli_platform, key)
            entry = (project, platform, app_id)
            if app_id not in cache[(project, platform)] and entry not in missing:
                missing.append(entry)
    return missing


def check_apps(root: Path, config: dict[str, Any]) -> None:
    if config["firebase"].get("createApps"):
        return
    missing = missing_apps(root, config)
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
    for flavor in config["flavors"] if google_sign_in else []:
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
        "flavors": list(config["flavors"]),
        "googleSignIn": google_sign_in,
        "clientIds": client_ids,
    }
    return payload, errors


def configure_ios_firebase(root: Path, config: dict[str, Any]) -> bool:
    """Copy phase, dSYM, Crashlytics phase and Google Sign-In settings; True when files changed."""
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


def _build_configurations(root: Path) -> dict[str, Any] | None:
    """flutter.platforms.ios.buildConfigurations from firebase.json; None when missing or malformed."""
    try:
        found = json.loads((root / "firebase.json").read_text())["flutter"]["platforms"]["ios"]["buildConfigurations"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return found if isinstance(found, dict) else None


def _flavor_errors(
    root: Path, config: dict[str, Any], flavor: str, package: str, bundle_id: str, builds: dict[str, Any] | None
) -> list[str]:
    """Problems with one flavor's flutterfire outputs; builds=None skips the firebase.json entries."""
    errors: list[str] = []
    options = f"{config['firebase']['optionsDir']}/firebase_options_{flavor}.dart"
    if not (root / options).is_file():
        errors.append(f"{flavor}: missing {options}")
    rel = f"android/app/src/{flavor}/google-services.json"
    try:
        clients = json.loads((root / rel).read_text())["client"]
        names = {c["client_info"]["android_client_info"]["package_name"] for c in clients}
        if package not in names:
            errors.append(f"{flavor}: {rel} has no client for package {package}")
    except (OSError, ValueError, KeyError, TypeError):
        errors.append(f"{flavor}: {rel} is missing or unreadable")
    rel = f"ios/flavors/{flavor}/GoogleService-Info.plist"
    try:
        data = plistlib.loads((root / rel).read_bytes())
        found = data.get("BUNDLE_ID") if isinstance(data, dict) else None
        if found != bundle_id:
            errors.append(f"{flavor}: {rel} BUNDLE_ID is {found!r}, expected {bundle_id}")
    except (OSError, plistlib.InvalidFileException, ExpatError, ValueError):
        errors.append(f"{flavor}: {rel} is missing or unreadable")
    for build in ("Debug", "Profile", "Release") if builds is not None else ():
        entry = builds.get(f"{build}-{flavor}")
        if not isinstance(entry, dict) or entry.get("uploadDebugSymbols") is not True:
            errors.append(
                f"{flavor}: firebase.json lacks ios build configuration {build}-{flavor} with uploadDebugSymbols true"
            )
    return errors


def up_to_date_flavors(root: Path, config: dict[str, Any]) -> list[str]:
    """Flavors whose outputs validate and were generated for the configured Firebase project."""
    builds = _build_configurations(root)
    if builds is None:
        return []
    packages, bundle_ids = android_packages(root, config), ios_bundle_ids(root, config)
    done = []
    for flavor in config["flavors"]:
        project = config["firebase"]["flavors"][flavor]["project"]
        entries = [builds.get(f"{build}-{flavor}") for build in ("Debug", "Profile", "Release")]
        same_project = all(isinstance(e, dict) and e.get("projectId") == project for e in entries)
        if same_project and not _flavor_errors(root, config, flavor, packages[flavor], bundle_ids[flavor], builds):
            done.append(flavor)
    return done


def configure_firebase(root: Path, config: dict[str, Any]) -> list[str]:
    """Preflight, app check, flutterfire runs, Gradle plugin, then the iOS project step."""
    preflight_firebase(root, config)
    check_apps(root, config)
    messages = ["firebase app check passed"]
    # flutterfire rewrites its Xcode phase on every run, so flavors that are already done are left alone.
    skipped = up_to_date_flavors(root, config)
    for args in flutterfire_runs(root, config, [f for f in config["flavors"] if f not in skipped]):
        run_flutterfire(root, args)
    ensure_google_services_once(root)
    configure_ios_firebase(root, config)
    if skipped:
        messages.append(f"flutterfire skipped (outputs up to date): {', '.join(skipped)}")
    return messages + ["flutterfire configured"]


def validate_firebase(root: Path, config: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    packages, bundle_ids = android_packages(root, config), ios_bundle_ids(root, config)
    builds = _build_configurations(root)
    for flavor in config["flavors"]:
        errors += _flavor_errors(root, config, flavor, packages[flavor], bundle_ids[flavor], builds)
    if builds is None:
        errors.append("firebase.json is missing or lacks flutter.platforms.ios.buildConfigurations")
    return errors + validate_ios_firebase(root, config)
