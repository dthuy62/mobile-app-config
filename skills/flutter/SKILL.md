---
name: flutter
description: Configure Flutter app flavors, Firebase, per-flavor launcher icons and a native splash screen for Android and iOS with deterministic scripts. Use when the user asks to add development/staging/production flavors to a Flutter project, create iOS build configurations, xcconfig files and schemes, set up Firebase per flavor with flutterfire, Crashlytics or Google Sign-In on iOS, or create flutter-app-config.json.
---

# Flutter App Config

Use this skill for Flutter flavor and Firebase setup that is fragile to edit by hand. Prefer the bundled CLI over manual Gradle, Xcode project, xcconfig or Podfile edits.

## Quick Start

Use the bundled CLI at `scripts/flutter-app-config`, resolved relative to this `SKILL.md`. Run it with cwd set to the Flutter project root.

```bash
flutter-app-config flavors
flutter-app-config firebase --flavor development=my-dev --flavor staging=my-stg --flavor production=my-prod
```

Commands infer defaults in memory when `flutter-app-config.json` is missing. `init` creates the file, `firebase` with explicit options updates it, and `flavors` saves the resolved `appName` into it on its first run (so reruns never re-infer the name).

## Prerequisites

- Python 3.9+.
- Ruby with the `xcodeproj` gem: `gem install xcodeproj`.
- Firebase CLI, logged in: `firebase login`.
- `flutterfire` CLI: `dart pub global activate flutterfire_cli`.
- Pillow, for `icons` and `splash` only: `python3 -m pip install "Pillow>=10"`.

## Expected project layout

`android/app/build.gradle.kts`, `android/settings.gradle.kts`, `ios/Runner.xcodeproj`. `ios/Podfile` is optional: Swift Package Manager projects (Flutter 3.44+ default) have none. When a Podfile exists, `flavors` adds every flavor config to its `project 'Runner'` map; if Flutter writes a Podfile later, rerun `flavors`. Groovy Gradle projects are refused.

## Workflow

1. Confirm the Flutter project root and layout.
2. Run the relevant command instead of hand-editing generated sections.
3. Run the matching validation command.
4. Re-run to check idempotency; the second run must not duplicate blocks, build configurations or phases.
5. Run `cd ios && pod install`, then build with a flavor: `flutter run --flavor development --dart-define-from-file=development_configs.json`.

## Commands

- `flutter-app-config init`: create `flutter-app-config.json`; pass `--force` only when intentionally replacing it.
- `flutter-app-config flavors`: create `development`, `staging` and `production` on Android and iOS.
- `flutter-app-config flavors --ios-bundle-id ID`: also set the iOS base bundle id, saved as `iosBundleId` (flavors add `iosSuffix`; all-empty suffixes give every flavor that one id).
- `flutter-app-config validate-flavors`: validate the flavor setup on both platforms, including the iOS base, RunnerTests and flavor bundle ids when `iosBundleId` is set.
- `flutter-app-config firebase [--platform android|ios|all]`: run flutterfire for each flavor that has a Firebase project (others are skipped and reported), format the options files it wrote with `dart format` (`fvm dart` when the project has `.fvmrc`), and wire Gradle and Xcode for Firebase. Reruns skip flutterfire for flavors already done for the platforms of the run.
- `flutter-app-config validate-firebase [--platform android|ios|all]`: validate Firebase options files, Gradle plugin and Xcode phases of the configured flavors.
- `flutter-app-config icons --flavor NAME=PATH`: per-flavor launcher icons on Android and iOS (Pillow).
- `flutter-app-config validate-icons`: validate the icon files and iOS icon settings.
- `flutter-app-config splash --image PATH --background #RRGGBB [--dark-image PATH] [--dark-background #RRGGBB]`: one native launch screen for all flavors (Pillow). The logo is drawn at 4x: a 400x300 PNG shows as 100x75 dp/pt. Android gets `launch_background.xml`, per-density `splash_logo.png` and Android 12+ `windowSplashScreenBackground`/`windowSplashScreenAnimatedIcon` in `values-v31` and `values-night-v31`; iOS gets the `LaunchImage` image set, a `LaunchBackground` color set and `LaunchScreen.storyboard` pointing at it. `--dark-image`/`--dark-background` add dark-mode variants. Settings are saved under `splash`, so a bare `splash` rerun regenerates them; `validate-splash` checks the files.
- `flutter-app-config validate-splash`: validate the splash files.

## Known limitation

After `flavors`, building the plain `Debug`/`Release` configurations (no `--flavor`) is not supported. Always build with a flavor.

## References

- Read `references/config-schema.md` before changing config shape.
