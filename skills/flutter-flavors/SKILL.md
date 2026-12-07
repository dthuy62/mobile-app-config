---
name: flutter-flavors
description: Configure or validate Flutter development/staging/production flavors on Android and iOS. Use when the user says "/flutter-flavors", asks to add Flutter flavors, iOS build configurations, xcconfig files, schemes, or flavor-specific app names.
---

# Flutter App Config Flavors

Configure flavors from the Flutter project root. Missing config is inferred, and the first `flavors` run saves the resolved `appName` to `flutter-app-config.json`.

Use the bundled CLI at `../flutter/scripts/flutter-app-config`, resolved relative to this `SKILL.md`. Run it with cwd set to the Flutter project root.

Prerequisites: Python 3.9+, Ruby with the `xcodeproj` gem (`gem install xcodeproj`). The project needs `android/app/build.gradle.kts`, `android/settings.gradle.kts`, `ios/Runner.xcodeproj`. `ios/Podfile` is optional: Swift Package Manager projects (Flutter 3.44+ default) have none. When a Podfile exists, `flavors` adds every flavor config to its `project 'Runner'` map; if Flutter writes a Podfile later, rerun `flavors`. Groovy Gradle projects are refused.

```bash
flutter-app-config flavors
```

This creates `development`, `staging` and `production`:

- Android: productFlavors, per-flavor `app_name`, manifest label `@string/app_name`.
- iOS: 9 build configurations `<Base>-<flavor>`, `ios/Flutter/<Base>-<flavor>.xcconfig`, shared schemes, Podfile map when a Podfile exists. iOS app extensions keep their own bundle id; a project with extensions sets their per-flavor ids itself.
- `<flavor>_configs.json.example` files and a `*_configs.json` entry in `.gitignore`.

Then validate:

```bash
flutter-app-config validate-flavors
cd ios && pod install
flutter run --flavor development --dart-define-from-file=development_configs.json
```

One `appName` per flavor drives both platforms (Android `app_name`, iOS `APP_DISPLAY_NAME`). When the config has no `appName` the base name is inferred once from a literal `CFBundleDisplayName` in `ios/Runner/Info.plist`, then the Android label, then the pubspec name; `flavors` prints the resolved name per flavor, so check it before building, because iOS display names change too.

Plain `Debug`/`Release` builds (no `--flavor`) keep a display name through `APP_DISPLAY_NAME` in `ios/Flutter/Debug.xcconfig` and `Release.xcconfig`, but once Firebase is configured the plist copy phase fails them with "build with --flavor". Always build with a flavor.

Prefer the script over manual edits. Re-run once after changes to confirm idempotency when requested.
