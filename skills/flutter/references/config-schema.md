# Config Schema

The config file is `flutter-app-config.json` in the Flutter project root. It is optional; missing files are inferred in memory; `init` writes it, and `flavors` records the resolved `appName` (creating the file, or adding only `appName` to an existing one) so later runs never re-infer it.

```json
{
  "appName": "My App",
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
- `androidSuffix` and `iosSuffix` are appended to the application id and bundle id.
- `firebase.flavors.<name>.project` is the Firebase project id for that flavor. `firebase` fills it from `--flavor NAME=PROJECT` and sets `enabled`. An empty value means the flavor has no project yet: `firebase` skips it.
- `firebase.googleSignIn` mirrors `--google-sign-in`. `--create-apps` applies to that run only and is never stored.
- `firebase.optionsDir` is where flutterfire writes the per-flavor options files.
- `icons.<flavor>` is the source PNG (relative to the project root) for that flavor's launcher icon; `icons --flavor NAME=PATH` sets it.
- `splash` holds `image`, `background` and optional `darkImage`, `darkBackground` (colors `#RRGGBB`); `splash` options update only the keys they pass.
- Never store credentials or tokens in this file.
