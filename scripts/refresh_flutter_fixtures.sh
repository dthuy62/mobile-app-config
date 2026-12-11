#!/usr/bin/env bash
# Regenerate the Flutter test fixtures with the installed Flutter. Run before each release, then run the tests:
# a diff under tests/fixtures means Flutter changed what it writes.
# Needs flutter, Xcode and network access (flutter pub add). Usage: scripts/refresh_flutter_fixtures.sh
set -euo pipefail

repo="$(cd "$(dirname "$0")/.." && pwd)"
fixture="$repo/tests/fixtures/flutter_basic_app"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

flutter create --org com.example --project-name flutter_basic_app --platforms android,ios "$work/app" >/dev/null

# Same files as before, taken from the fresh project. flutter create adds the machine's DEVELOPMENT_TEAM: drop it.
(cd "$fixture" && git ls-files) | while read -r rel; do
  case "$rel" in FLUTTER_VERSION|ios/Podfile) continue ;; esac
  cp "$work/app/$rel" "$fixture/$rel"
done
sed -i '' '/DEVELOPMENT_TEAM = /d' "$fixture/ios/Runner.xcodeproj/project.pbxproj"
# flutter create writes no Podfile (CocoaPods does, from this template).
flutter_root="$(dirname "$(dirname "$(command -v flutter)")")"
cp "$flutter_root/packages/flutter_tools/templates/cocoapods/Podfile-ios" "$fixture/ios/Podfile"

# The scheme as `flutter build` rewrites it: its Swift Package Manager migration adds the prepare pre-action.
# It runs only with Swift Package Manager on for the project and a plugin that has native iOS code.
sed -i '' 's/^flutter:$/flutter:\
  config:\
    enable-swift-package-manager: true/' "$work/app/pubspec.yaml"
(cd "$work/app" && flutter pub add url_launcher >/dev/null && flutter build ios --config-only --no-codesign >/dev/null)
grep -q "Run Prepare Flutter Framework Script" "$work/app/ios/Runner.xcodeproj/xcshareddata/xcschemes/Runner.xcscheme" ||
  { echo "error: flutter build did not add the prepare pre-action; check the Swift Package Manager migration" >&2; exit 1; }
cp "$work/app/ios/Runner.xcodeproj/xcshareddata/xcschemes/Runner.xcscheme" \
  "$repo/tests/fixtures/flutter_migrated_Runner.xcscheme"

flutter --version --machine | python3 -c 'import json, sys; print(json.load(sys.stdin)["frameworkVersion"])' \
  >"$fixture/FLUTTER_VERSION"
echo "Fixtures regenerated with Flutter $(cat "$fixture/FLUTTER_VERSION"). Review: git diff tests/fixtures"
