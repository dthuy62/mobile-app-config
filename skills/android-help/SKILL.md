---
name: android-help
description: Quick reference for mobile-app-config commands and local usage. Use when the user says "/android-help", "/mobile-app-config help", "android mobile config help", "what mobile-app-config commands exist", or asks how to use the Mobile App Config skill.
---

# Mobile App Config Help

Display this quick reference. One-shot only; do not change files unless the user asks.

| Command | Purpose |
|---|---|
| `/mobile-app-config` | General skill entry and routing |
| `/android-init` | Create `android-app-config.json` |
| `/android-flavors` | Configure Android product flavors |
| `/android-firebase` | Configure Firebase multi-flavor `google-services.json` |
| `/android-assets` | Generate Android app assets |
| `/android-network-security` | Configure optional network-security XML |

Flutter (Android and iOS), CLI at `../flutter/scripts/flutter-app-config`, cwd at the Flutter project root:

| Command | Purpose |
|---|---|
| `/flutter` | General Flutter skill entry and routing |
| `/flutter-flavors` | Configure development/staging/production flavors on Android and iOS |
| `/flutter-firebase` | Configure Firebase per flavor (flutterfire, Crashlytics, Google Sign-In) |

```bash
flutter-app-config flavors
flutter-app-config firebase --flavor development=my-dev --flavor staging=my-stg --flavor production=my-prod
```

Use the bundled CLI at `../android/scripts/mobile-app-config`, resolved relative to this `SKILL.md`. Run it with cwd set to the Android project root.

```bash
mobile-app-config flavors
mobile-app-config firebase --mode single --project my-firebase
mobile-app-config firebase --mode per-flavor --flavor dev=my-dev --flavor stg=my-stg --flavor prod=my-prod
mobile-app-config assets
mobile-app-config network-security
```

After flavor generation, run Gradle Sync in Android Studio. Expected variants are `devDebug`, `stgDebug`, `prodDebug`, `devRelease`, `stgRelease`, and `prodRelease`.

Splash generation uses Android 12+ platform attrs and Android 11-and-below `windowBackground`; it does not add AndroidX SplashScreen.
