from __future__ import annotations

from flutter_mobile_config.android import (
    android_config,
    android_packages,
    configure_android_flavors,
    validate_android_flavors,
)
from flutter_mobile_config.config import load_or_infer

from .flutter_helpers import copy_flutter_fixture, git_snapshot


def test_configure_android_flavors(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    config = load_or_infer(project)
    configure_android_flavors(project, config)
    gradle = (project / "android/app/build.gradle.kts").read_text()
    assert 'create("staging")' in gradle and 'applicationIdSuffix = ".staging"' in gradle
    strings = project / "android/app/src/staging/res/values/strings.xml"
    assert "[STG] Flutter Basic App" in strings.read_text()
    assert android_packages(project, config) == {
        "development": "com.example.flutter_basic_app.dev",
        "staging": "com.example.flutter_basic_app.staging",
        "production": "com.example.flutter_basic_app",
    }
    assert validate_android_flavors(project, config) == []


def test_configure_android_flavors_is_idempotent(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    config = load_or_infer(project)
    configure_android_flavors(project, config)
    first = git_snapshot(project)
    configure_android_flavors(project, config)
    assert git_snapshot(project) == first


def test_android_config_shape():
    config = {"flavors": {"staging": {"appName": "S", "androidSuffix": ".staging", "iosSuffix": ".staging"}}}
    assert android_config(config) == {
        "module": "app",
        "dimension": "environment",
        "flavors": {"staging": {"applicationIdSuffix": ".staging", "appName": "S", "buildConfigFields": {}}},
    }


def test_manifest_label_and_app_name_resources(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    config = load_or_infer(project)
    configure_android_flavors(project, config)
    manifest = (project / "android/app/src/main/AndroidManifest.xml").read_text()
    assert 'android:label="@string/app_name"' in manifest
    main = project / "android/app/src/main/res/values/strings.xml"
    assert ">Flutter Basic App<" in main.read_text()
    for flavor, name in [("development", "[DEV] Flutter Basic App"), ("staging", "[STG] Flutter Basic App"),
                         ("production", "Flutter Basic App")]:
        assert f">{name}<" in (project / f"android/app/src/{flavor}/res/values/strings.xml").read_text()


def test_validate_reports_literal_label(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    config = load_or_infer(project)
    configure_android_flavors(project, config)
    manifest = project / "android/app/src/main/AndroidManifest.xml"
    manifest.write_text(manifest.read_text().replace("@string/app_name", "x"))
    assert any("android:label" in e for e in validate_android_flavors(project, config))


def test_custom_label_survives_configure(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    manifest = project / "android/app/src/main/AndroidManifest.xml"
    manifest.write_text(manifest.read_text().replace('android:label="flutter_basic_app"', 'android:label="My App"'))
    plist = project / "ios/Runner/Info.plist"
    plist.write_text(plist.read_text().replace("<string>Flutter Basic App</string>", "<string>$(PRODUCT_NAME)</string>"))
    before = load_or_infer(project)
    assert before["appName"] == "My App"
    configure_android_flavors(project, before)
    assert load_or_infer(project)["appName"] == "My App"
    first = git_snapshot(project)
    configure_android_flavors(project, before)
    assert git_snapshot(project) == first


def test_translatable_false_app_name_is_not_duplicated(tmp_path):
    project = copy_flutter_fixture(tmp_path)
    main = project / "android/app/src/main/res/values/strings.xml"
    main.parent.mkdir(parents=True, exist_ok=True)
    main.write_text(
        '<resources>\n    <string name="app_name" translatable="false">Mine</string>\n</resources>\n'
    )
    configure_android_flavors(project, load_or_infer(project))
    assert main.read_text().count('name="app_name"') == 1
