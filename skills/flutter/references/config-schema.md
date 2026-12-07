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
    "createApps": false,
    "optionsDir": "lib",
    "googleSignIn": false,
    "flavors": {
      "development": {"project": ""},
      "staging": {"project": ""},
      "production": {"project": ""}
    }
  }
}
```

- `appName` is inferred from `android:label` in `AndroidManifest.xml`, else `name` in `pubspec.yaml`.
- The file decides which flavors exist; defaults only fill missing fields. Flavor names must match `^[a-z][a-z0-9]*$`.
- `androidSuffix` and `iosSuffix` are appended to the application id and bundle id.
- `firebase.flavors.<name>.project` is the Firebase project id for that flavor. `firebase` fills it from `--flavor NAME=PROJECT` and sets `enabled`.
- `firebase.createApps` and `firebase.googleSignIn` mirror `--create-apps` and `--google-sign-in`.
- `firebase.optionsDir` is where flutterfire writes the per-flavor options files.
- Never store credentials or tokens in this file.
