# Config Schema

The config file is `flutter-app-config.json` in the Flutter project root. It is optional; missing files are inferred in memory; `init` writes it, and `flavors` records the resolved `appName` (creating the file, or adding only `appName` to an existing one) so later runs never re-infer it.

```json
{
  "appName": "My App",
  "iosBundleId": "com.acme.myapp",
  "flavors": {
    "development": {"appName": "[DEV] My App", "androidSuffix": ".dev", "iosSuffix": ".dev"},
    "staging": {"appName": "[STG] My App", "androidSuffix": ".staging", "iosSuffix": ".staging"},
    "production": {"appName": "My App", "androidSuffix": "", "iosSuffix": ""}
  },
  "firebase": {
    "enabled": false,
    "optionsDir": "lib",
    "googleSignIn": false,
    "flavors": {
      "development": {"project": ""},
      "staging": {"project": ""},
      "production": {"project": ""}
    }
  },
  "icons": {"development": "icons/dev.png"},
  "splash": {"image": "branding/logo.png", "background": "#FFFFFF", "darkBackground": "#121212"}
}
```

- `appName` is inferred from `android:label` in `AndroidManifest.xml`, else `name` in `pubspec.yaml`.
- The file decides which flavors exist; defaults only fill missing fields. Flavor names must match `^[a-z][a-z0-9]*$`.
- `iosBundleId` (optional) is the iOS base bundle id; `flavors --ios-bundle-id ID` sets it. `flavors` writes it to the Runner target's plain Debug/Profile/Release configurations and `<iosBundleId>.RunnerTests` to the RunnerTests configurations that set a bundle id. Without it, the base is read from the Runner Release configuration and those settings are left alone.
- `androidSuffix` and `iosSuffix` are appended to the application id and bundle id. An `iosSuffix` of `""` for every flavor gives all flavors one bundle id (use one Firebase project per flavor then).
- `firebase.flavors.<name>.project` is the Firebase project id for that flavor. `firebase` fills it from `--flavor NAME=PROJECT` and sets `enabled`. An empty value means the flavor has no project yet: `firebase` skips it.
- `firebase.googleSignIn` mirrors `--google-sign-in`. `--create-apps` applies to that run only and is never stored.
- `firebase.optionsDir` is where flutterfire writes the per-flavor options files.
- `icons.<flavor>` is the source PNG (relative to the project root) for that flavor's launcher icon; `icons --flavor NAME=PATH` sets it.
- `splash` holds `image`, `background` and optional `darkImage`, `darkBackground` (colors `#RRGGBB`); `splash` options update only the keys they pass.
- Never store credentials or tokens in this file.
