# Mobile App Config

Mobile App Config is a Codex plugin for configuring mobile app environments from agent workflows. It gives Codex deterministic commands for Android product flavors, package names, Firebase multi-flavor config, flavor-specific app names, Android app assets, optional network-security XML, and design tokens to Flutter design-system Dart export.

The plugin supports two install paths: the Codex Marketplace and the Claude Code marketplace (`claude plugin marketplace add dthuy62/mobile-app-config`). Standalone skill installs remain available as a manual path.

## Features

- Configure Kotlin Gradle Android product flavors idempotently.
- Create and validate `dev`, `stg` and `prod` variants.
- Generate flavor-specific `app_name` resources.
- Add `applicationIdSuffix` and `BuildConfig` fields from config or inferred defaults.
- Sync Android `applicationId`, namespace, and Kotlin/Java source package declarations.
- Configure Firebase `google-services.json` for one shared Firebase project or one project per flavor.
- Create missing Firebase Android apps only when explicitly requested.
- Create `android-app-config.json` only when initializing or persisting explicit options.
- Generate legacy launcher icons, adaptive icons, optional themed icons, and XML-only splash screens.
- Configure Android network-security XML only when explicitly enabled.
- Refuse broad production cleartext traffic unless explicitly allowed.
- Configure Flutter flavors and per-flavor Firebase on Android and iOS (see Flutter below).
- Convert Figma Variables JSON, Figma MCP variables, or plain text design tokens into Flutter design-system Dart files.
- Expose focused command-style skills:
  - `$android`
  - `$android-init`
  - `$android-flavors`
  - `$android-firebase`
  - `$android-assets`
  - `$android-network-security`
  - `$figma-variables-to-flutter-export`
  - `$android-help`
  - `$flutter`
  - `$flutter-flavors`
  - `$flutter-firebase`

## Prerequisites

- Codex for marketplace or plugin usage.
- Python 3.9 or newer.
- An Android project with a Kotlin Gradle app module, usually `app/build.gradle.kts`.
- Optional: Firebase CLI for Firebase setup.
- Flutter skills: Ruby with the `xcodeproj` gem (`gem install xcodeproj`), Firebase CLI logged in (`firebase login`) the `flutterfire` CLI (`dart pub global activate flutterfire_cli`), and `firebase_core` plus `firebase_crashlytics` in the project `pubspec.yaml` dependencies.
- Optional: Pillow 10 or newer for asset generation.

Install optional local CLI dependencies when developing this plugin:

```bash
python3 -m pip install -e ".[dev]"
```

Install asset-generation support:

```bash
python3 -m pip install -e ".[dev,assets]"
```

## Installation

### Codex Plugin Marketplace (Recommended)

This is the primary supported installation path.

Add the marketplace source:

```bash
codex plugin marketplace add dthuy62/mobile-app-config
```

Restart Codex and install `Mobile App Config` from the Codex plugin directory.

This repository includes the plugin metadata Codex expects:

```text
.agents/plugins/marketplace.json
.codex-plugin/plugin.json
skills/
```

For local marketplace testing:

```bash
git clone https://github.com/dthuy62/mobile-app-config.git mobile-app-config
codex plugin marketplace add ./mobile-app-config
```

Restart Codex after changing plugin metadata or skills.

### Claude Code

Add the marketplace and install the plugin:

```bash
claude plugin marketplace add dthuy62/mobile-app-config
claude plugin install mobile-app-config@mobile-app-config
```

Skills are namespaced by the plugin, for example `/mobile-app-config:android` or
`/mobile-app-config:android-flavors`.

A project can ask everyone who opens it to install the plugin by checking in `.claude/settings.json`:

```json
{
  "extraKnownMarketplaces": {
    "mobile-app-config": { "source": { "source": "github", "repo": "dthuy62/mobile-app-config" } }
  },
  "enabledPlugins": { "mobile-app-config@mobile-app-config": true }
}
```

For local plugin development, load the checkout directly:

```bash
claude --plugin-dir ./mobile-app-config
```

### Project-Specific Claude Plugin

Use this path when a single Android repository should carry the plugin with it.

```bash
mkdir -p tools
cp -R /path/to/mobile-app-config tools/mobile-app-config
claude --plugin-dir ./tools/mobile-app-config
```

Project-specific installs are useful for teams that want Android setup automation checked into the app repository.

## Usage

From Codex, invoke one of the skills:

```text
Use $android-flavors to configure dev, stg and prod flavors.
Use $android to change Android package/applicationId.
Use $android-firebase to configure Firebase for Android flavors.
Use $android-assets to generate app icons and splash screens.
Use $android-network-security to enable local HTTP for dev only.
Use $figma-variables-to-flutter-export to convert Figma or text design tokens to Flutter.
Use $android-help to show available commands.
```

From a shell in an Android project root:

```bash
mobile-app-config init
mobile-app-config flavors
mobile-app-config validate-flavors
mobile-app-config package-name --application-id com.aistudio.taskarena.kymzap
mobile-app-config package-name --application-id com.aistudio.taskarena.kymzap --app-name "Task Arena" --root-project-name "Task Arena"
mobile-app-config validate-package-name
mobile-app-config firebase
mobile-app-config validate-firebase
mobile-app-config assets --type app-icons --image branding/logo.png
mobile-app-config assets --type splash-screens --image branding/splash.png
mobile-app-config validate-assets --type all
mobile-app-config network-security
mobile-app-config validate-network-security
```

Export Figma Variables JSON to Flutter design-system files with the bundled CLI:

```bash
skills/figma-variables-to-flutter-export/scripts/figma-variables-to-flutter-export file.json \
  --type colors \
  --output lib/core/design_system/app_colors.dart

skills/figma-variables-to-flutter-export/scripts/figma-variables-to-flutter-export tokens.json \
  --type spacing \
  --output lib/core/design_system/app_spacing.dart
```

This exporter does not scan the repository. Use a repository-specific skill or explicit prompt context to choose the correct output path and integration style.

After running `mobile-app-config flavors`, run Gradle Sync in Android Studio. The expected variants are `devDebug`, `stgDebug`, `prodDebug`, `devRelease`, `stgRelease`, and `prodRelease`.

### Package name sync

Change the base Android package/application ID and sync source packages:

```bash
mobile-app-config package-name --application-id com.aistudio.taskarena.kymzap
mobile-app-config validate-package-name
```

The command updates app `namespace`, `defaultConfig.applicationId`, Kotlin/Java package folders, package declarations, and imports that reference the old package prefix. Optional `--app-name` updates display-name resources for `main` and for every flavor the project declares (`[DEV] Name`, `[STG] Name`, `Name` for `prod`), without creating resources for undeclared flavors; `android-app-config.json` is updated only if it already exists; optional `--root-project-name` updates `settings.gradle.kts`. Flavor `applicationIdSuffix` values are preserved. Room schema export directories (`<module>/schemas/<old.package>.<Database>/`) are renamed to the new package; the command fails before writing anything if a target directory already exists.

### Android app icons and splash screens

Generate modern Android app icons:

```bash
mobile-app-config assets --type app-icons --image branding/logo.png
```

Generate XML-only splash resources:

```bash
mobile-app-config assets --type splash-screens --image branding/splash.png
```

Generate both from one image:

```bash
mobile-app-config assets --type all --image branding/logo.png
```

Optional flags:

```bash
mobile-app-config assets --type app-icons \
  --image branding/logo.png \
  --background-color '#FFFFFF' \
  --monochrome-image branding/logo-mono.png

mobile-app-config assets --type splash-screens \
  --image branding/splash.png \
  --background-color '#FFFFFF' \
  --dark-image branding/splash-dark.png \
  --dark-background-color '#000000'
```

App icons include legacy `mipmap-*` PNGs, adaptive icon XML/resources for Android 8+, and optional monochrome themed icons for Android 13+ launchers. Generated PNG launcher resources replace stale same-name WebP/XML launcher resources.

Splash screens use Android 12+ platform splash attrs plus legacy `windowBackground` resources for Android 11 and below. Android 12+ splash screens are icon plus background, not full-screen artwork. The plugin does not add AndroidX SplashScreen or call `installSplashScreen()`.

### Firebase multi-flavor setup

Install Firebase CLI and log in locally:

```bash
npm install -g firebase-tools
firebase login
```

Use one Firebase project for every flavor:

```bash
mobile-app-config firebase --mode single --project my-firebase
```

Use one Firebase project per flavor:

```bash
mobile-app-config firebase --mode per-flavor --flavor dev=my-dev --flavor stg=my-stg --flavor prod=my-prod
```

Create missing Firebase Android apps only when explicitly requested:

```bash
mobile-app-config firebase --mode single --project my-firebase --create-apps
```

Validate generated files:

```bash
mobile-app-config validate-firebase
```

If Firebase CLI is not logged in, the command stops. Run `firebase login`, then rerun the same `mobile-app-config firebase` command.

If the Python package is not installed, call the bundled CLI directly:

```bash
python3 /path/to/mobile-app-config/skills/android/scripts/mobile-app-config flavors
```

Default behavior:

- Missing `android-app-config.json` is inferred in memory.
- `init` creates `android-app-config.json`; commands with explicit persisted options update it.
- `firebase` exits as a clear no-op unless `firebase.enabled=true` or Firebase flags are provided.
- Firebase auth uses local Firebase CLI login. If needed, run `firebase login`, then rerun the command.
- `assets` exits as a clear no-op unless `assets.enabled=true` or asset flags are provided.
- `network-security` exits as a clear no-op unless `networkSecurity.enabled=true`.

## Flutter flavors and Firebase

Run from the Flutter project root. Expected layout: `android/app/build.gradle.kts`, `android/settings.gradle.kts`, `ios/Runner.xcodeproj`. `ios/Podfile` is optional: Swift Package Manager projects (Flutter 3.44+ default) have none. When a Podfile exists, `flavors` adds every flavor config to its `project 'Runner'` map; if Flutter writes a Podfile later, rerun `flavors`. Groovy Gradle projects are refused.

```bash
python3 /path/to/mobile-app-config/skills/flutter/scripts/flutter-app-config flavors
cd ios && pod install
flutter run --flavor development --dart-define-from-file=development_configs.json
```

`flavors` creates `development`, `staging` and `production` on Android (productFlavors, per-flavor `app_name`, manifest label `@string/app_name`) and iOS (9 build configurations `<Base>-<flavor>`, `ios/Flutter/<Base>-<flavor>.xcconfig`, shared schemes, Podfile map), plus `<flavor>_configs.json.example` files and a `*_configs.json` `.gitignore` entry.

```bash
flutter-app-config firebase --flavor development=my-dev --flavor staging=my-stg --flavor production=my-prod
flutter-app-config validate-firebase
```

`firebase` needs one Firebase project per flavor. It stops and lists missing apps unless `--create-apps` is passed (that run only; it is not saved). It runs flutterfire per flavor and iOS build configuration, ensures the google-services Gradle plugin once, and adds the iOS plist copy phase and a Crashlytics upload phase that calls the Crashlytics run script directly. It removes flutterfire's build-time phases, so builds do not need flutterfire. Rerun `firebase` after adding an app extension or after `pod install` adds build phases: the Crashlytics phase must stay last, or Release builds can fail with "Cycle inside Runner" (`validate-firebase` reports it). `--google-sign-in` writes `GID_CLIENT_ID` and `REVERSED_CLIENT_ID` to the xcconfigs and Info.plist.

```bash
flutter-app-config icons --flavor development=icons/dev.png --flavor staging=icons/stg.png
flutter-app-config validate-icons
```

`icons --flavor NAME=PATH` gives a flavor its own launcher icon from a square PNG of at least 1024x1024 (needs Pillow: `python3 -m pip install "Pillow>=10"`). Android gets `src/<flavor>/res/mipmap-*/ic_launcher.png`, plus an adaptive icon when `src/main` has one (keep important content in the centre two thirds, the mask crops the edges). iOS gets `Assets.xcassets/AppIcon-<flavor>.appiconset` (alpha removed) and `ASSETCATALOG_COMPILER_APPICON_NAME` in the flavor xcconfigs. Flavors without an image keep the current icon. Paths are saved under `icons` in `flutter-app-config.json`, so a bare `icons` rerun regenerates them; `validate-icons` checks the files and settings.

```bash
flutter-app-config splash --image branding/logo.png --background "#FFFFFF" --dark-background "#121212"
flutter-app-config validate-splash
```

`splash` sets one native launch screen for all flavors, without a library (needs Pillow). The logo is drawn at 4x: a 400x300 PNG shows as 100x75 dp/pt. Android gets `launch_background.xml`, per-density `splash_logo.png` and Android 12+ `windowSplashScreenBackground`/`windowSplashScreenAnimatedIcon` in `values-v31` and `values-night-v31`; iOS gets the `LaunchImage` image set, a `LaunchBackground` color set and `LaunchScreen.storyboard` pointing at it. `--dark-image`/`--dark-background` add dark-mode variants. Settings are saved under `splash`, so a bare `splash` rerun regenerates them; `validate-splash` checks the files.

Known limitation: after `flavors`, building the plain `Debug`/`Release` configurations (no `--flavor`) is not supported. Always build with a flavor.

## Structure

```text
mobile-app-config/
  .agents/plugins/marketplace.json      Codex marketplace catalog
  .codex-plugin/plugin.json             Codex plugin manifest
  .claude-plugin/marketplace.json       Claude Code marketplace catalog
  .claude-plugin/plugin.json            Claude Code plugin manifest
  skills/
    android/              Canonical Android skill with CLI and references
    android-init/         Command-style skill
    android-flavors/      Command-style skill
    android-firebase/     Command-style skill
    android-assets/       Command-style skill
    android-network-security/
    android-help/
    flutter/              Flutter skill with flutter-app-config CLI and references
    flutter-flavors/      Command-style skill
    flutter-firebase/     Command-style skill
  scripts/
    validate_skill.py                   Skill and metadata validator
  tests/                                Pytest suite and Android fixtures
```

## Development

```bash
python3 -m pip install -e ".[dev]"
python3 scripts/validate_skill.py
python3 -m pytest
```

The test suite uses small Kotlin Gradle Android fixtures and does not require building a real Android app.

## References

- Codex plugin build guide: [https://developers.openai.com/codex/plugins/build](https://developers.openai.com/codex/plugins/build)
- Claude Code plugin guide: [https://code.claude.com/docs/en/plugins](https://code.claude.com/docs/en/plugins)

## License

MIT
