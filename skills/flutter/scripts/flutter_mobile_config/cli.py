from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .android import android_packages
from .config import (
    ConfigError,
    check_ios_bundle_id,
    config_path,
    load_or_infer,
    load_or_init,
    persist_app_name,
    preflight_layout,
    write_config,
)
from .firebase import apply_firebase_args, configure_firebase, platforms_for, validate_firebase
from .flavors import configure_flavors, validate_flavors
from .icons import apply_icon_args, configure_icons, validate_icons
from .splash import apply_splash_args, configure_splash, validate_splash
from .ios import ios_bundle_ids


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        # --platform limits every file a Firebase command reads or writes to that platform.
        platforms = platforms_for(getattr(args, "platform", "all"))
        new_bundle_id = getattr(args, "ios_bundle_id", None)
        if new_bundle_id is not None:
            check_ios_bundle_id(new_bundle_id, "--ios-bundle-id")
        # Preflight runs on the inferred or on-disk config before anything is written.
        preflight_layout(root, load_or_infer(root), platforms)
        if args.command == "init":
            config, created = load_or_init(root, force=args.force)
            print(f"{'Wrote' if created else 'Using existing'} {config_path(root)}")
            print(f"flavors={','.join(config['flavors'])}")
            return 0
        config = load_or_infer(root)
        bundle_id_changed = new_bundle_id is not None and config.get("iosBundleId") != new_bundle_id
        if new_bundle_id is not None:
            config["iosBundleId"] = new_bundle_id
        packages = android_packages(root, config) if "android" in platforms else {}
        bundle_ids = ios_bundle_ids(root, config) if "ios" in platforms else {}
        if args.command == "flavors":
            lines = configure_flavors(root, config, packages, bundle_ids)
            if persist_app_name(root, config):  # only after success, so a failed run writes nothing
                print(f"Saved appName {config['appName']!r} to {config_path(root)}")
            if bundle_id_changed:
                save_ios_bundle_id(root, new_bundle_id)
                print(f"Saved iosBundleId {new_bundle_id!r} to {config_path(root)}")
            print("\n".join(lines))
            return 0
        if args.command == "validate-flavors":
            return report_errors(validate_flavors(root, config, bundle_ids), "flavors valid")
        if args.command == "firebase":
            return run_firebase_command(root, config, args, packages, bundle_ids, platforms)
        if args.command == "icons":
            changed = apply_icon_args(config, args.flavor)
            print("\n".join(configure_icons(root, config, bundle_ids)))
            if changed:  # only after success, so a failed run writes nothing
                write_config(config_path(root), config)
            return 0
        if args.command == "splash":
            changed = apply_splash_args(config, args)
            print("\n".join(configure_splash(root, config)))
            if changed:  # only after success, so a failed run writes nothing
                write_config(config_path(root), config)
            return 0
        if args.command == "validate-splash":
            return report_errors(validate_splash(root, config), "splash valid")
        if args.command == "validate-icons":
            return report_errors(validate_icons(root, config), "icons valid")
        if args.command == "validate-firebase":
            if not config["firebase"].get("enabled"):
                raise ConfigError("Firebase is not enabled; run firebase first")
            return report_errors(validate_firebase(root, config, packages, bundle_ids, platforms), "firebase valid")
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    parser.print_help()
    return 1


def run_firebase_command(
    root: Path,
    config: dict,
    args: argparse.Namespace,
    packages: dict[str, str],
    bundle_ids: dict[str, str],
    platforms: tuple[str, ...],
) -> int:
    changed = apply_firebase_args(config, args)
    if not changed and not config["firebase"].get("enabled"):
        raise ConfigError("Firebase is not enabled; pass --flavor NAME=PROJECT or --google-sign-in")
    print("\n".join(configure_firebase(root, config, args.create_apps, packages, bundle_ids, platforms)))
    if changed:  # only after success, so a failed run writes nothing
        write_config(config_path(root), config)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=Path(sys.argv[0]).name)
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="Flutter project root")
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("--force", action="store_true")
    sub.add_parser("flavors").add_argument(
        "--ios-bundle-id", metavar="ID", help="iOS base bundle id, saved as iosBundleId; flavors add iosSuffix"
    )
    sub.add_parser("validate-flavors")
    platform_help = "configure or check only this platform (default: all)"
    sub.add_parser("validate-firebase").add_argument(
        "--platform", choices=["android", "ios", "all"], default="all", help=platform_help
    )
    firebase = sub.add_parser("firebase")
    firebase.add_argument("--platform", choices=["android", "ios", "all"], default="all", help=platform_help)
    firebase.add_argument("--flavor", action="append", metavar="NAME=PROJECT")
    firebase.add_argument("--create-apps", action="store_true")
    firebase.add_argument("--google-sign-in", action="store_true")
    icons = sub.add_parser("icons")
    icons.add_argument("--flavor", action="append", metavar="NAME=PATH", help="square PNG, at least 1024x1024")
    sub.add_parser("validate-icons")
    splash = sub.add_parser("splash")
    splash.add_argument("--image", metavar="PATH", help="logo PNG drawn at 4x")
    splash.add_argument("--background", metavar="#RRGGBB")
    splash.add_argument("--dark-image", metavar="PATH")
    splash.add_argument("--dark-background", metavar="#RRGGBB")
    sub.add_parser("validate-splash")
    return parser


def save_ios_bundle_id(root: Path, bundle_id: str) -> None:
    """Write only iosBundleId into the file, so defaults the user never wrote stay out of it."""
    path = config_path(root)
    raw = json.loads(path.read_text())
    raw["iosBundleId"] = bundle_id
    write_config(path, raw)


def report_errors(errors: list[str], ok_message: str) -> int:
    if not errors:
        print(ok_message)
        return 0
    for error in errors:
        print(f"error: {error}", file=sys.stderr)
    return 1
