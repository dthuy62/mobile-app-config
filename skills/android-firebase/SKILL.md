---
name: android-firebase
description: Configure Firebase multi-flavor google-services.json files with mobile-app-config. Use when the user says "/android-firebase", "/mobile-app-config firebase", "android mobile config firebase", or asks to set up Firebase for Android flavors.
---

# Mobile App Config Firebase

Configure Firebase from the Android project root. The command uses Firebase CLI local login only.
Use the bundled CLI at `../android/scripts/mobile-app-config`, resolved relative to this `SKILL.md`. Run it with cwd set to the Android project root.

If Firebase CLI is not logged in, stop and tell the user:

```bash
firebase login
```

Then rerun the same `mobile-app-config firebase` command.

Single Firebase project for all flavors:

```bash
mobile-app-config firebase --mode single --project my-firebase
```

One Firebase project per flavor:

```bash
mobile-app-config firebase --mode per-flavor --flavor dev=my-dev --flavor stg=my-stg --flavor prod=my-prod
```

Flavors without a project yet are skipped and reported one line each (`--flavor dev=my-dev` alone is fine); at least one is required. Per-flavor mode adds a `googleServices { missingGoogleServicesStrategy = ...WARN }` block to `app/build.gradle.kts` once, so skipped flavors build without Firebase. It needs Google Services plugin 4.4.0+; an older declared version stops the command before any write. `validate-firebase` checks configured flavors only.

Create missing Firebase Android apps only when explicitly requested:

```bash
mobile-app-config firebase --mode single --project my-firebase --create-apps
```

Then validate:

```bash
mobile-app-config validate-firebase
```

Do not store Firebase credentials, service account JSON, or tokens in `android-app-config.json`.
