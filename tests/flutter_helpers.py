from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FLUTTER_CLI = ROOT / "skills" / "flutter" / "scripts" / "flutter-app-config"


def copy_flutter_fixture(tmp_path: Path) -> Path:
    target = tmp_path / "flutter_basic_app"
    shutil.copytree(ROOT / "tests" / "fixtures" / "flutter_basic_app", target)
    return target


def add_crashlytics(project: Path) -> Path:
    """Declare the Firebase packages flutterfire needs; kept out of the committed fixture."""
    pubspec = project / "pubspec.yaml"
    pubspec.write_text(
        pubspec.read_text().replace(
            "dependencies:\n  flutter:\n    sdk: flutter\n",
            "dependencies:\n  flutter:\n    sdk: flutter\n  firebase_core: ^3.0.0\n  firebase_crashlytics: ^4.0.0\n",
            1,
        )
    )
    return project


def run_flutter_cli(project: Path, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(FLUTTER_CLI), "--root", str(project), *args],
        cwd=project,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def git_snapshot(project: Path) -> str:
    """Hash of every file's relative path and contents, for idempotency checks."""
    digest = hashlib.sha256()
    for path in sorted(p for p in project.rglob("*") if p.is_file()):
        digest.update(str(path.relative_to(project)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


FAKE_FIREBASE = '''#!/usr/bin/env python3
import json, os, sys

args = sys.argv[1:]
if os.environ.get("FAKE_FIREBASE_LOG"):
    with open(os.environ["FAKE_FIREBASE_LOG"], "a") as log:
        log.write(json.dumps(args) + "\\n")
if os.environ["FAKE_FIREBASE_LOGGED_IN"] != "1":
    print("Error: not logged in", file=sys.stderr)
    raise SystemExit(1)
if args[:2] == ["projects:list", "--json"]:
    print(json.dumps({"result": []}))
elif args[:1] == ["apps:list"]:
    platform, project = args[1].lower(), args[args.index("--project") + 1]
    missing = {tuple(m) for m in json.loads(os.environ["FAKE_FIREBASE_MISSING"])}
    base = "com.example.flutter_basic_app" if platform == "android" else os.environ.get("FAKE_FIREBASE_IOS_BASE", "com.example.flutterBasicApp")
    key = "packageName" if platform == "android" else "bundleId"
    ids = [base + suffix for suffix in ("", ".dev", ".staging")]
    print(json.dumps({"result": [{key: i} for i in ids if (project, platform, i) not in missing]}))
else:
    print("unexpected firebase args: " + " ".join(args), file=sys.stderr)
    raise SystemExit(64)
'''

FAKE_FLUTTERFIRE = '''#!/usr/bin/env python3
import json, os, sys, time
from pathlib import Path

args = [part for arg in sys.argv[1:] for part in (arg.split("=", 1) if arg.startswith("--") else [arg])]
time.sleep(float(os.environ.get("FAKE_FLUTTERFIRE_SLEEP", "0")))
if os.environ.get("FAKE_FLUTTERFIRE_EXIT", "0") != "0":
    print("fake flutterfire boom", file=sys.stderr)
    raise SystemExit(int(os.environ["FAKE_FLUTTERFIRE_EXIT"]))
with open(os.environ["FAKE_FLUTTERFIRE_LOG"], "a") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
outputs = {}
for flag in ("--out", "--android-out", "--ios-out"):
    if flag in args:
        path = Path(args[args.index(flag) + 1])
        path.parent.mkdir(parents=True, exist_ok=True)
        if flag == "--android-out":
            package = args[args.index("--android-package-name") + 1]
            text = json.dumps({"client": [{"client_info": {"android_client_info": {"package_name": package}}}]}) + "\\n"
        elif flag == "--ios-out":
            import plistlib
            text = plistlib.dumps({"BUNDLE_ID": args[args.index("--ios-bundle-id") + 1]}).decode()
        else:  # valid Dart that `dart format` changes, like flutterfire's own output
            text = "class DefaultFirebaseOptions{static const projectId='" + args[args.index("--project") + 1] + "';}\\n"
        path.write_text(text)
        outputs[flag.lstrip("-")] = str(path)
firebase_json = Path("firebase.json")
data = json.loads(firebase_json.read_text()) if firebase_json.exists() else {}
project = args[args.index("--project") + 1] if "--project" in args else ""
entries = data.setdefault("flutter", {}).setdefault("platforms", {})
entries[outputs.get("out") or outputs.get("android-out", "default")] = {"projectId": project, "outputs": outputs}
if "--android-out" in args:  # keyed by the output folder, as flutterfire does: "src/<flavor>"
    android = data["flutter"]["platforms"].setdefault("android", {}).setdefault("buildConfigurations", {})
    android[str(Path(outputs["android-out"]).parent.relative_to("android/app"))] = {
        "projectId": project,
        "appId": "1:1:android:abc",
        "fileOutput": outputs["android-out"],
    }
if "--ios-build-config" in args:
    ios = data["flutter"]["platforms"].setdefault("ios", {})
    ios.setdefault("buildConfigurations", {})[args[args.index("--ios-build-config") + 1]] = {
        "projectId": project,
        "appId": "1:1:ios:abc",
        "uploadDebugSymbols": True,
        "fileOutput": outputs.get("ios-out", ""),
    }
firebase_json.write_text(json.dumps(data, indent=2, sort_keys=True) + "\\n")
'''


FAKE_DART = '''#!/usr/bin/env python3
import json, os, sys

with open(os.environ["FAKE_DART_LOG"], "a") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
'''


def flutter_firebase_env(
    tmp_path: Path,
    *,
    missing=(),
    logged_in: bool = True,
    flutterfire_sleep: float = 0,
    flutterfire_exit: int = 0,
    real_dart: bool = False,
    ios_base: str = "com.example.flutterBasicApp",
) -> dict[str, str]:
    """Env with fake `firebase`, `flutterfire` and (unless real_dart) `dart` on PATH; missing = (project,
    "android"|"ios", id) tuples; ios_base is the bundle id the fake Firebase projects list, plus .dev/.staging."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fakes = (("firebase", FAKE_FIREBASE), ("flutterfire", FAKE_FLUTTERFIRE)) + (() if real_dart else (("dart", FAKE_DART),))
    for name, body in fakes:
        (bin_dir / name).write_text(body)
        (bin_dir / name).chmod(0o755)
    env = os.environ.copy()
    env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"
    env["FAKE_FIREBASE_LOGGED_IN"] = "1" if logged_in else "0"
    env["FAKE_FIREBASE_MISSING"] = json.dumps([list(m) for m in missing])
    env["FAKE_FLUTTERFIRE_LOG"] = str(tmp_path / "flutterfire.log")
    env["FAKE_FIREBASE_LOG"] = str(tmp_path / "firebase.log")
    env["FAKE_FLUTTERFIRE_SLEEP"] = str(flutterfire_sleep)
    env["FAKE_FLUTTERFIRE_EXIT"] = str(flutterfire_exit)
    env["FAKE_DART_LOG"] = str(tmp_path / "dart.log")
    env["FAKE_FIREBASE_IOS_BASE"] = ios_base
    return env
