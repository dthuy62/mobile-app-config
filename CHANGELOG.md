# Changelog

## 2.1.0

- `flutter-app-config flavors --ios-bundle-id ID` sets the iOS base bundle id, saved as top-level `iosBundleId` in `flutter-app-config.json` (format checked). `flavors` writes it to the Runner target's plain Debug/Profile/Release configurations and `ID.RunnerTests` to the RunnerTests configurations that set a bundle id; the flavor xcconfigs get `ID` + `iosSuffix` as before. Without `iosBundleId` nothing changes: the base is read from the Runner Release configuration. `validate-flavors` checks the base, RunnerTests and every flavor id.
- Flavors may share one iOS bundle id: an `iosSuffix` of `""` for every flavor is valid. `validate-flavors` no longer reports "iOS bundle ids are not unique"; the ids come from the config. `firebase` works with one bundle id when each flavor has its own Firebase project.
- `flutter-app-config firebase` runs `dart format` on exactly the options files flutterfire wrote in that run (`fvm dart` when the project has `.fvmrc`, else `dart`), so a CI `dart format --set-exit-if-changed` step passes and a rerun leaves them byte-identical. It stops before flutterfire when that tool is not installed.
- `firebase` reruns skip flutterfire for every `--platform`, not only `all`: the skip check reads the `firebase.json` entries of the platforms of the run (Android `src/<flavor>`, iOS `<Base>-<flavor>`). The output names the flavors skipped and the flavors configured; a run where every flavor is skipped no longer prints "flutterfire configured".

## 2.0.0

Breaking:

- `package-name` changes `applicationId` only by default, following Android's model where the application ID and the code's package are independent. It no longer infers a package from every `package` declaration under `src/`, which failed on Flutter's `io/flutter/plugins/GeneratedPluginRegistrant.java` ("Cannot infer source package from declarations"). The new `--move-sources` flag also changes `namespace` and moves only the files under `src/*/{kotlin,java}/<namespace>/`, reading the current package from `namespace`; Room schema directories are renamed with it only. `validate-package-name` checks `applicationId`, and with `--move-sources` also `namespace` and the files under it. The `packageName.syncSourcePackages` config key is gone.
- A failed `firebase` run (Android and Flutter) no longer saves the `--flavor`/`--mode`/`--project` options to the config file.
- Without `app/build.gradle.kts`, Android commands stop and ask for `"module"` in `android-app-config.json` instead of picking the first module alphabetically.

Fixes and changes:

- Firebase per flavor works with only some flavors configured (Android `firebase --mode per-flavor` and `flutter-app-config firebase`). Flavors without a project are skipped and reported one line each; at least one is required. Android gets a `googleServices { missingGoogleServicesStrategy = ...WARN }` block once, so a flavor without `google-services.json` still builds; the iOS plist copy phase and Crashlytics phase warn instead of failing for a flavor without a plist. The command stops before writing when a declared Google Services plugin is older than 4.4.0. `validate-firebase` checks the configured flavors only.
- `flutter-app-config firebase` and `validate-firebase` take `--platform android|ios|all` (default `all`). With `android`, no iOS Firebase app is created, flutterfire runs for Android only and `ios/` is neither read nor changed (projects without `ios/` work).
- `flavors` keeps Flutter's "Run Prepare Flutter Framework Script" scheme pre-action: each flavor scheme carries it byte for byte as `flutter build` writes it, with the Runner target's identifier from the project, and an existing scheme keeps its own pre- and post-actions. The schemes no longer flip in git on every build. `validate-flavors` accepts it.
- New Google Services Gradle plugin declarations use 4.6.0 (was 4.5.0).
- Every command now keeps to a declared set of files: `tests/test_declared_file_sets.py` checks that it changes only those, that a rerun changes nothing, and that its validate command catches a hand edit.
- `scripts/refresh_flutter_fixtures.sh` regenerates the Flutter fixtures (and the scheme Flutter writes) with the installed Flutter; run it before each release.

## 1.4.0

- Added Flutter skills `flutter`, `flutter-flavors` and `flutter-firebase` with the `flutter-app-config` CLI: `development`/`staging`/`production` flavors on Android and iOS (build configurations, xcconfig files, schemes, Podfile map) and per-flavor Firebase through flutterfire, including the iOS plist copy phase and Crashlytics dSYM upload.
- iOS builds do not need `flutterfire` on the build machine: `firebase` adds an "Upload Crashlytics symbols" phase that calls the Crashlytics `run` script directly (CocoaPods or Swift Package Manager, skipped for Debug) and removes flutterfire's `upload-crashlytics-symbols` and `bundle-service-file` phases.
- `ios/Podfile` is optional, so Swift Package Manager projects (Flutter 3.44+ default) work; a Podfile's project map is kept in step when present.
- `icons --flavor NAME=PATH`: per-flavor launcher icons (Android mipmaps and adaptive icon, iOS `AppIcon-<flavor>` selected through the flavor xcconfigs). `validate-icons` checks them.
- `splash`: one native launch screen for all flavors without a library (Android launch background and Android 12+ splash attributes, iOS launch image, color set and storyboard), with optional dark-mode variants. `validate-splash` checks it.
- Needs Ruby with the `xcodeproj` gem, Firebase CLI and `flutterfire`; `icons` and `splash` also need Pillow. CI now installs Ruby and `xcodeproj`.
- Known limitation: after `flavors`, building the plain `Debug`/`Release` configurations (no `--flavor`) is not supported.

## 1.3.1

- Fixed `firebase` writing a broken `google-services.json` and reporting success: Firebase CLI returns the config as `{fileName, fileContents}`, which is now unpacked. An unusable SDK config now stops the command before anything is written.
- `__version__` now matches the plugin version.

## 1.3.0

- Default flavor set is now `dev`, `stg`, `prod` (suffixes `.dev`, `.stg`, none). Projects without a config file get three flavors from `flavors`; `firebase --mode per-flavor` needs a `--flavor stg=...` mapping. Existing `android-app-config.json` files keep their own flavors.
- Replaced project-specific defaults (`Career Ops`, `CAREER_OPS_*`) with neutral ones (`My App`, `APP_ENVIRONMENT`, `APP_BASE_URL`).
- One flavor naming rule everywhere: `prod` keeps the app name; other flavors get `[DEV]`, `[STG]`, `[<FLAVOR>]` prefixes.
- `package-name` no longer creates `android-app-config.json`; it updates the file only when it already exists. Run `init` first to keep a config file.
- `package-name --app-name` renames every declared flavor and no longer creates resources for undeclared flavors.
- Added `.claude-plugin/marketplace.json` so Claude Code can install the plugin with `claude plugin marketplace add dthuy62/mobile-app-config`.
- Explicit `buildConfigFields` in a config file are no longer merged with the default `APP_ENVIRONMENT`/`APP_BASE_URL` fields; `init` on a project that already declares flavors keeps only its own fields.
- `package-name` now also renames Room schema export directories (`<module>/schemas/<old.package>.*`) to the new package, and fails before any write if a target directory already exists.

## 1.2.1

- Fixed Figma Variables CLI exports for split typography, decimal spacing names, and root-level radius number tokens.
- Kept spacing and radius number exports strictly filtered by token name or Figma scope.

## 1.2.0

- Added JSON CLI exports for spacing, radius, shadow, and typography design tokens.
- Kept existing color export behavior unchanged.
- Updated Flutter ThemeExtension output coverage for non-color token groups.

## 1.0.0

- Made Codex Marketplace the primary supported install path.
- Removed unsupported Codex skill symlink and dist archive flows.
- Updated skill instructions to resolve the bundled CLI relative to each `SKILL.md`.
- Added packaging contract tests to prevent local absolute paths and stale install docs.
- Added optional `package-name --app-name` and `--root-project-name` support.

## 0.5.0

- Fixed `package-name` to sync divergent Android identities by resolving source packages from Gradle namespace and Kotlin/Java declarations.
- Added fail-fast handling for ambiguous source package roots before source rewrites.
- Added regression coverage for divergent package sync, validation errors, idempotency, and partial-write preflight.

## 0.3.0

- Added `package-name` and `validate-package-name` commands for syncing `applicationId`, namespace, and source packages.
- Added typed asset generation with `assets --type app-icons`, `assets --type splash-screens`, and `assets --type all`.
- Added modern Android app icon output: legacy launcher PNGs, adaptive icons, and optional monochrome themed icons.
- Added XML-only splash screen resources for Android 12+ and older Android, including optional night resources.

## 0.2.0

- Added Firebase CLI setup for single-project and per-flavor Android configs.
- Added `$android-mobile-config-firebase`, `firebase`, and `validate-firebase`.
- Added Google Services Gradle plugin wiring and Firebase validation.

## 0.1.0

- Initial standalone skill project.
- Added command-style skill entries for init, flavors, assets, network security, and help.
- Added deterministic Python CLI, validation scripts, Android fixtures, and packaging.
