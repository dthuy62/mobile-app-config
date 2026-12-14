---
name: flutter-firebase
description: Configure Firebase per flavor in a Flutter project with flutter-app-config. Use when the user says "/flutter-firebase", or asks to set up Firebase, flutterfire, Crashlytics or Google Sign-In for Flutter flavors on Android and iOS.
---

# Flutter App Config Firebase

Configure Firebase from the Flutter project root. It needs one Firebase project per flavor and uses Firebase CLI local login only.

Use the bundled CLI at `../flutter/scripts/flutter-app-config`, resolved relative to this `SKILL.md`. Run it with cwd set to the Flutter project root.

Prerequisites: run `flavors` first; `pubspec.yaml` lists `firebase_core` and `firebase_crashlytics` under `dependencies` (run `flutter pub get`; flutterfire only writes `uploadDebugSymbols` when Crashlytics is a dependency, and the command refuses otherwise); Python 3.9+; Ruby with the `xcodeproj` gem; Firebase CLI; `flutterfire` CLI (`dart pub global activate flutterfire_cli`).

If Firebase CLI is not logged in, stop and tell the user:

```bash
firebase login
```

Then rerun the same `flutter-app-config firebase` command.

```bash
flutter-app-config firebase --flavor development=my-dev --flavor staging=my-stg --flavor production=my-prod
```

The command stops and lists missing Firebase apps unless `--create-apps` is passed (that run only; it is not saved). Confirm with the user before passing `--create-apps`:

```bash
flutter-app-config firebase --flavor development=my-dev --flavor staging=my-stg --flavor production=my-prod --create-apps
```

Only flavors with a project are configured; each other flavor is reported as skipped, and at least one is required. Skipped flavors still build without Firebase: Android gets the `missingGoogleServicesStrategy` WARN block (Google Services plugin 4.4.0+; an older declared version stops the command), and the iOS copy phase warns instead of failing when the flavor's plist is missing.

`--platform android|ios` (default `all`) limits `firebase` and `validate-firebase` to one platform. With `android` it creates no iOS Firebase app, runs flutterfire for Android only and does not read or change `ios/`; the Dart options file of that run covers Android only, so run `--platform all` once iOS is ready. The config file is written only after a successful run.

It runs flutterfire per flavor and iOS build configuration, ensures the google-services Gradle plugin once, and adds the iOS plist copy phase and a Crashlytics upload phase that calls the Crashlytics run script directly. It removes flutterfire's build-time phases, so builds do not need flutterfire. Rerun `firebase` after adding an app extension or after `pod install` adds build phases: the Crashlytics phase must stay last, or Release builds can fail with "Cycle inside Runner" (`validate-firebase` reports it).

After flutterfire, `dart format` runs on exactly the options files that run wrote (`fvm dart` when the project has `.fvmrc`, else `dart`; the command stops before flutterfire when that tool is missing), so a CI `dart format --set-exit-if-changed` step passes.

Reruns are idempotent and skip slow flutterfire network calls: a flavor is skipped (the command prints which) when its outputs for the platforms of the run validate and its `firebase.json` entries for those platforms name the configured project: the Android `src/<flavor>` entry, and the three iOS `<Base>-<flavor>` entries. A run for one platform is not skipped by the other platform's entries. Changing a flavor's project, or a missing or invalid output, reruns that flavor. To force regeneration, delete that flavor's files (for example `ios/flavors/<flavor>/GoogleService-Info.plist`) and rerun.

Add `--google-sign-in` to write `GID_CLIENT_ID` and `REVERSED_CLIENT_ID` to the xcconfigs and Info.plist.

Then validate:

```bash
flutter-app-config validate-firebase
```

Do not store Firebase credentials, service account JSON, or tokens in `flutter-app-config.json`.
