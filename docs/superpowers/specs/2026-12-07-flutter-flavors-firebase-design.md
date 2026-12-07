# Flutter flavors and per-flavor Firebase — design

Date: 2026-12-07. Status: implemented in 1.4.0; revised 2026-12-07 after review (see "Review revisions").

## Intent

The team is building a shared Flutter base project for real company apps (structure from
`tsnAnh/flutter-agentic-starter`, agent layer from `android-agentic-starter`). Every app needs
`development`, `staging` and `production` flavors on Android and iOS, and each flavor talks to its own
Firebase project (or other backend). Today this is set up by hand, as in `sora-note-app`, which works but
took many manual Xcode and Gradle edits and some fragile scripts.

This plugin already does flavors and Firebase deterministically for native Android. This work adds the
same for Flutter projects, both platforms, so an agent (or a developer) can run one command per concern
and get a project that builds every flavor and reports crashes to the right Firebase project.

Reference implementation to learn from: `sora-note-app` (flavor names, folder layout, Crashlytics on iOS).

Flavor names stay `development`/`staging`/`production` to match sora-note-app and the base project, even
though the native Android CLI defaults to `dev`/`stg`/`prod` since 1.3.0. The two CLIs have separate config
files, so they do not clash; a team that wants short names sets them in `flutter-app-config.json`.

## Goals

- `flutter-flavors`: one command adds `development`, `staging`, `production` to a Flutter project being set
  up as a base (standard layout, see Constraints), on Android and iOS, so that `flutter run --flavor <name>`
  works for each. The plugin speeds up building a base project; it is not tied to `flutter create`.
- `flutter-firebase`: one command connects each flavor to its own Firebase project on both platforms,
  including Crashlytics dSYM upload on iOS to the right project per flavor.
- Matching `validate-*` commands that only read and report.
- Every command is idempotent: a second run changes nothing.

## Non-goals (this round)

- Existing or hand-modified projects (Groovy `build.gradle`, customised `project.pbxproj`). The commands
  detect them and stop with a clear message; they do not try to migrate them.
- Per-flavor app icons, splash screens, package/bundle rename (the base project's setup wizard renames).
- Dart code that selects the flavor at runtime (the base project owns that; it should read Flutter's
  `appFlavor`). The plugin only generates files Firebase tooling produces plus config examples.
- `.vscode/launch.json`, CI, signing, distribution.
- Flavor-specific services other than Firebase. The per-flavor `<flavor>_configs.json` (below) is where
  other backend values go; the plugin creates the example files only.

## Anti-goals (a failure even if it technically works)

- A corrupted `project.pbxproj`, or one Xcode/CocoaPods silently rewrites on the next open or `pod install`.
- Any build step that writes to a tracked file (sora-note-app's script edits `Runner/Info.plist` on every
  build; do not repeat that).
- Steps that still need manual clicks in Xcode or Android Studio after the command succeeds.
- Secrets committed by the plugin. Firebase client config files (`google-services.json`,
  `GoogleService-Info.plist`, `firebase_options_<flavor>.dart`, `firebase.json`) are not secrets and stay
  tracked, as in sora-note-app, so a fresh clone builds every flavor. Only `*_configs.json` is ignored.

## Constraints

- Python 3.9+, stdlib only for the CLI (same as the Android CLI). Pillow stays optional and unused here.
- iOS project edits use Ruby with the `xcodeproj` gem (the library CocoaPods uses). Decided with the user.
  The CLI checks `ruby -e 'require "xcodeproj"'` up front and stops with an install hint if missing.
- Firebase uses the Firebase CLI login plus `flutterfire` CLI, as the Android command uses the Firebase CLI.
  `flutterfire` asks interactively to self-update (observed with 1.3.2 when 1.5.0 exists) and hangs a
  non-interactive run; even `flutterfire --version` with stdin closed was seen to hang. Always run it with
  stdin closed, a non-interactive environment and a timeout (`FLUTTER_APP_CONFIG_FLUTTERFIRE_TIMEOUT`,
  default 300 s), and fail with a message that says to run it once by hand to answer the prompt.
- No build of the app may need `flutterfire` (or any Dart global tool) on the machine that builds it.
  `flutterfire` is a setup-time tool; developers and CI build with Xcode and Gradle only.
- Target: a Flutter project with the standard layout that a base project has: `android/app/build.gradle.kts`,
  `android/settings.gradle.kts`, `ios/Runner.xcodeproj` with `Debug`/`Release`/`Profile` and a `Runner`
  scheme. `ios/Podfile` is optional: Flutter 3.44+ defaults to Swift Package Manager and has none. The team
  base project (copied from `tsnAnh/flutter-agentic-starter`, which uses Groovy) converts `android/` to `.kts` before using these commands;
  that conversion is base-project work.
- Must run on the CI image (ubuntu): `xcodeproj` works on Linux, Xcode is not needed for these edits.

## Approaches considered

| Option                                   | Trade-off                                                                                  | Chosen |
|------------------------------------------|--------------------------------------------------------------------------------------------|--------|
| A. Ruby script using `xcodeproj` gem      | Battle-tested API for build configs, phases, schemes; adds Ruby next to Python             | yes    |
| B. Python only, edit `pbxproj` directly   | One language, but the format is fragile; duplicating configs with IDs is easy to get wrong | no     |
| C. Wrap `flutter_flavorizr`               | Least code, but adds a dev dependency to every app and its own layout; hard to match sora  | no     |

Firebase has one sensible way: drive `flutterfire configure` (it already writes `firebase_options*.dart`,
`firebase.json` build-configuration entries and the "FlutterFire: upload-crashlytics-symbols" phase that
sora-note-app has) and add only what it does not do.

## Design

### Where it lives

- New skills `skills/flutter/` (entry and routing, like `skills/android/`), `skills/flutter-flavors/`,
  `skills/flutter-firebase/`. Help: add a Flutter section to the existing help skill.
- New package `skills/flutter/scripts/flutter_mobile_config/` with its own CLI entry
  `skills/flutter/scripts/flutter-app-config`, plus `skills/flutter/scripts/ios/*.rb`.
- Android edits reuse `android_mobile_config.gradle_kts` by building an Android-shaped config in memory and
  calling it with root `android/`. No copy of Gradle logic.
- Register skills in both plugin manifests, `scripts/validate_skill.py` and `tests/test_skill_structure.py`.

### Config file: `flutter-app-config.json` at the Flutter project root

Inferred in memory when missing; written only by `init` or when explicit options are passed (same rule as
the Android CLI).

```json
{
  "appName": "My App",
  "flavors": {
    "development": { "appName": "[DEV] My App", "androidSuffix": ".dev",     "iosSuffix": ".dev" },
    "staging":     { "appName": "[STG] My App", "androidSuffix": ".staging", "iosSuffix": ".staging" },
    "production":  { "appName": "My App",       "androidSuffix": "",         "iosSuffix": "" }
  },
  "firebase": {
    "enabled": false,
    "optionsDir": "lib",
    "googleSignIn": false,
    "flavors": {
      "development": { "project": "" },
      "staging":     { "project": "" },
      "production":  { "project": "" }
    }
  }
}
```

Base `applicationId` and iOS bundle id are read from the project, not stored.

### `flutter-app-config flavors`

Preflight: refuse when `android/app/build.gradle` (Groovy) exists, when `build.gradle.kts` is missing, or
when the Xcode project has build configurations other than `Debug`/`Release`/`Profile` and the ones this
command creates.

Android (via existing Gradle code): `productFlavors` with `applicationIdSuffix` and a per-flavor app name
resource, as the Android command does today, with `buildConfigFields` forced to `{}` (Flutter's template
does not enable `buildConfig`). The Flutter template hardcodes `android:label="<name>"` in
`AndroidManifest.xml`, so the command points it at `@string/app_name` and adds `app_name` to
`src/main/res/values/strings.xml`; otherwise the per-flavor names never show.

iOS (Ruby):
- For each flavor and each of `Debug`/`Profile`/`Release`, create `<Base>-<flavor>` on the project and on
  every native target (`Runner` and `RunnerTests` in the template) by duplicating the base configuration's
  settings, so the scheme's Test action builds `RunnerTests` with the matching config.
- Each target config's base file is `ios/Flutter/<Base>-<flavor>.xcconfig`, generated with:
  `#include? "Pods/Target Support Files/Pods-Runner/Pods-Runner.<base>-<flavor>.xcconfig"`,
  `#include "Generated.xcconfig"`, `PRODUCT_BUNDLE_IDENTIFIER`, `APP_DISPLAY_NAME`.
  The target-level `PRODUCT_BUNDLE_IDENTIFIER` is removed from flavor configs so the xcconfig wins.
- `Info.plist`: `CFBundleDisplayName` = `$(APP_DISPLAY_NAME)`. `Flutter/Debug.xcconfig` and
  `Flutter/Release.xcconfig` also get `APP_DISPLAY_NAME = <appName>`, so the plain `Runner` scheme (no
  `--flavor`) does not build an app with an empty name.
- Shared scheme `ios/Runner.xcodeproj/xcshareddata/xcschemes/<flavor>.xcscheme`: Run/Test use
  `Debug-<flavor>`, Profile uses `Profile-<flavor>`, Archive uses `Release-<flavor>`.
- `ios/Podfile`, when it exists: the `project 'Runner', {...}` map lists every new config as `:debug`
  (`Debug-*`) or `:release` (`Profile-*`, `Release-*`). A Podfile without that map is refused before any
  write. No Podfile (Swift Package Manager): nothing to map; the plugin never writes one. If Flutter writes a
  Podfile later, its template map only has the three base configs: `validate-flavors` reports it and a
  `flavors` rerun fills it.
- iOS app extensions are not covered: they keep their own bundle id, and a project with extensions sets
  their per-flavor ids itself.
- iOS bundle ids differ per flavor so all three install side by side (unlike sora-note-app).

Dart side: `<flavor>_configs.json.example` at the root (empty values, e.g. `BASE_URL`) and `.gitignore`
entries for `*_configs.json`. Run as `flutter run --flavor <f> --dart-define-from-file=<f>_configs.json`.

### `flutter-app-config firebase`

Requires `firebase.enabled` and a project per flavor (two flavors may name the same project).
Preflight: Firebase CLI logged in (same message as Android), `flutterfire` on PATH, flavors already applied,
and `firebase_crashlytics` under `dependencies` in `pubspec.yaml` (`flutterfire` only sets up Crashlytics
when it is there; adding packages is base-project work).

Creating apps in Firebase projects is opt-in (`--create-apps`, for that run only; unlike Android it is
never stored in the config file). Without it, preflight lists each project's apps (`firebase apps:list`) and stops, naming
every missing Android package or iOS bundle id, before `flutterfire` runs (it would otherwise register
missing apps on its own). The skill tells the agent to confirm with the user before passing `--create-apps`.

Per flavor:
1. Run `flutterfire configure` for that flavor's project, Android package and iOS bundle id, writing
   `<optionsDir>/firebase_options_<flavor>.dart`, `android/app/src/<flavor>/google-services.json`,
   `ios/flavors/<flavor>/GoogleService-Info.plist`, and the `firebase.json` entry with
   `uploadDebugSymbols: true` for each of the three iOS build configs of the flavor. Repeat for the configs
   if `flutterfire` takes one build config per run.
2. Ensure `com.google.gms.google-services` is applied once. `flutterfire` may already add it to
   `settings.gradle.kts`; only call the existing Android helper when it is absent, since declaring it in
   both places breaks the Gradle build. Verify against a real `flutterfire` run.

Then, once (Ruby):
- A "Copy GoogleService-Info.plist" run-script phase that picks the plist from the `CONFIGURATION` suffix
  and copies it into the built app bundle (`${BUILT_PRODUCTS_DIR}/${PRODUCT_NAME}.app/`), never into a
  source file. Fails the build if the plist is missing.
- No dSYM setting: the Flutter template sets `DEBUG_INFORMATION_FORMAT = dwarf-with-dsym` on the
  project-level Profile/Release configs (the `Runner` target does not override it), and `flavors` copies
  each base config's settings into `Profile-*`/`Release-*`. `validate-firebase` does not check it.
- Remove every build phase `flutterfire` added that calls `flutterfire` at build time: the
  "FlutterFire: "flutterfire bundle-service-file"" phase (the copy phase above replaces it) and the
  "FlutterFire: "flutterfire upload-crashlytics-symbols"" phase.
- Add one "Upload Crashlytics symbols" run-script phase, last in the target, that calls the Crashlytics
  `run` script directly, found under `$PODS_ROOT/FirebaseCrashlytics/run` (CocoaPods) or
  `<DerivedData>/SourcePackages/checkouts/firebase-ios-sdk/Crashlytics/run` derived from `$BUILD_ROOT`
  (Swift Package Manager), and
  skips with a warning when neither exists. It passes `-gsp` the plist in the built app bundle, which the
  copy phase already filled for the right flavor, so no per-config mapping is needed. Runs only for
  `Profile-*`/`Release-*` (skips when `CONFIGURATION` starts with `Debug`), with the dSYM input paths
  Crashlytics documents.
- With `googleSignIn: true`: write `GID_CLIENT_ID` and `REVERSED_CLIENT_ID` from each flavor's plist into
  that flavor's xcconfigs; `Info.plist` gets `GIDClientID = $(GID_CLIENT_ID)` and a URL scheme
  `$(REVERSED_CLIENT_ID)`.

### Validation

- `validate-flavors`: Android via existing check; iOS read-only Ruby check of configs, xcconfigs, schemes,
  Podfile map, unique bundle ids.
- `validate-firebase`: files exist per flavor, package and bundle ids inside them match, `firebase.json`
  has all nine iOS configs, copy phase and Crashlytics phase present, the Crashlytics phase last, no build
  phase that calls `flutterfire upload-crashlytics-symbols` or `flutterfire bundle-service-file`.

### Tests

- Fixture: a trimmed Flutter project in the target layout committed under `tests/fixtures/flutter_basic_app/`
  (Android kts files, `ios/Runner.xcodeproj`, `ios/Podfile`, `Info.plist`). Record the Flutter version used.
- No-Podfile test: `flavors` and `validate-flavors` pass with `ios/Podfile` deleted, and no Podfile is created.
- Run each command twice; the second run produces no diff (idempotency).
- iOS tests need Ruby + `xcodeproj`: CI installs them; locally they skip with a reason if missing.
- Firebase tests use a fake `flutterfire` and `firebase` on `PATH` that write known files; no network.
- Refusal tests: Groovy Android project, extra Xcode configs.
- Round trip: opening and saving the untouched fixture with `xcodeproj` leaves `project.pbxproj` byte for
  byte unchanged (checked with `xcodeproj` 1.27.0 on a Flutter 3.41.2 template), so the first `flavors`
  diff holds only real changes.
- Fake `flutterfire` adds both build-time phases, so tests prove `firebase` removes them.

## Calls left to the builder

- Exact `flutterfire configure` flags for the installed versions (verify 1.3.2 and 1.5.0) and whether one
  run can cover several iOS build configs.
- Exact Ruby API calls; whether to keep one Ruby script with subcommands or several.
- Wording of skill files, following the existing Android skills' shape.
- Version bump and CHANGELOG entry.

## Review revisions (2026-12-07)

Checked against a fresh Flutter 3.41.2 template and the first 1.4.0 draft:

| Finding                                                       | Spec change                       | Code          |
|---------------------------------------------------------------|-----------------------------------|---------------|
| Template hardcodes `android:label`; flavor names never show    | Android paragraph of `flavors`    | done          |
| `RunnerTests` target had no flavor configs                     | iOS configs bullet                | done          |
| Plain `Runner` scheme built an app with an empty display name  | `Info.plist` bullet               | done          |
| `flutterfire` hangs even on `--version`                        | Constraints                       | done          |
| Crashlytics needs `firebase_crashlytics` in `pubspec.yaml`      | `firebase` preflight              | done          |
| Android helper would add `buildConfigFields` defaults          | Android paragraph of `flavors`    | done          |
| Build phases need `flutterfire` on every build machine         | Constraints, `firebase` iOS steps | done          |
| Flavor names differ from the Android CLI default               | Intent                            | no change     |

The Crashlytics phase must stay last; adding an app extension or a CocoaPods phase later needs a `firebase`
rerun (`validate-firebase` reports it).

## Later additions (2026-12-07)

- Swift Package Manager: `ios/Podfile` is optional (see `flavors`).
- `icons --flavor NAME=PATH` / `validate-icons`: square PNG of at least 1024 px per flavor (Pillow). Android
  `src/<flavor>/res/mipmap-{mdpi..xxxhdpi}/ic_launcher.png` (48-192 px); when `src/main` has an adaptive
  `mipmap-anydpi-v26/ic_launcher.xml`, the flavor gets one too (full-bleed background layer) so it wins on
  API 26+. iOS `Assets.xcassets/AppIcon-<flavor>.appiconset` (one 1024 image, alpha removed) and
  `ASSETCATALOG_COMPILER_APPICON_NAME = AppIcon-<flavor>` in the flavor xcconfigs, with the target-level
  setting removed from those configs. Flavors without an image keep the current icon. Paths saved in
  `icons`. Not covered: generated DEV/STG ribbons, dark or tinted iOS icons.
- `splash --image --background [--dark-image] [--dark-background]` / `validate-splash`: one native splash
  for all flavors, no library (Pillow). The logo is a 4x image. Android: `drawable` and `drawable-v21`
  `launch_background.xml` (color + centred `splash_logo`), per-density logos, `values-v31` and always
  `values-night-v31` (`values-night` outranks `values-v31`) with `windowSplashScreenBackground` and
  `windowSplashScreenAnimatedIcon`, `-night` drawables when dark options are given. iOS: `LaunchImage`
  @1x-@3x (dark appearance when given), `LaunchBackground` color set, storyboard view background set to that
  named color; a storyboard not in the template layout is refused before any write. Not covered: animated
  or per-flavor splash.
