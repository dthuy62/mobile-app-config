from __future__ import annotations

import json

from .helpers import changed_files, copy_fixture, read_config, run_cli, snapshot


def test_package_name_updates_gradle_and_sources(tmp_path) -> None:
    project = copy_fixture(tmp_path, "kotlin_no_flavors_app")
    kotlin = project / "app" / "src" / "main" / "kotlin" / "com" / "example" / "noflavors" / "MainActivity.kt"
    java = project / "app" / "src" / "debug" / "java" / "com" / "example" / "noflavors" / "DebugOnly.java"
    kotlin.parent.mkdir(parents=True)
    java.parent.mkdir(parents=True)
    kotlin.write_text(
        "package com.example.noflavors\n\n"
        "import com.example.noflavors.DebugOnly\n"
        "import android.app.Activity\n"
    )
    java.write_text("package com.example.noflavors;\n\nimport com.example.noflavors.MainActivity;\n")

    result = run_cli(project, "package-name", "--application-id", "com.aistudio.taskarena.kymzap", "--move-sources")

    assert result.returncode == 0, result.stderr
    gradle = (project / "app" / "build.gradle.kts").read_text()
    assert 'namespace = "com.aistudio.taskarena.kymzap"' in gradle
    assert 'applicationId = "com.aistudio.taskarena.kymzap"' in gradle
    moved_kotlin = (
        project
        / "app"
        / "src"
        / "main"
        / "kotlin"
        / "com"
        / "aistudio"
        / "taskarena"
        / "kymzap"
        / "MainActivity.kt"
    )
    moved_java = (
        project
        / "app"
        / "src"
        / "debug"
        / "java"
        / "com"
        / "aistudio"
        / "taskarena"
        / "kymzap"
        / "DebugOnly.java"
    )
    assert moved_kotlin.exists()
    assert moved_java.exists()
    assert "package com.aistudio.taskarena.kymzap" in moved_kotlin.read_text()
    assert "import com.aistudio.taskarena.kymzap.DebugOnly" in moved_kotlin.read_text()
    assert "package com.aistudio.taskarena.kymzap;" in moved_java.read_text()
    assert not (project / "android-app-config.json").exists()


def test_package_name_app_name_updates_main_and_flavor_resources(tmp_path) -> None:
    project = copy_fixture(tmp_path, "kotlin_existing_flavors_app")
    main_strings = project / "app" / "src" / "main" / "res" / "values" / "strings.xml"
    main_strings.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<resources>\n"
        '    <string name="app_name">Career Ops</string>\n'
        '    <string name="keep_me">Keep me</string>\n'
        "</resources>\n"
    )
    assert run_cli(project, "init").returncode == 0

    result = run_cli(project, "package-name", "--application-id", "me.dthuy.careerops", "--app-name", "My App")

    assert result.returncode == 0, result.stderr
    assert "<string name=\"app_name\">My App</string>" in main_strings.read_text()
    assert "<string name=\"keep_me\">Keep me</string>" in main_strings.read_text()
    assert "<string name=\"app_name\">[DEV] My App</string>" in (
        project / "app" / "src" / "dev" / "res" / "values" / "strings.xml"
    ).read_text()
    assert "<string name=\"app_name\">My App</string>" in (
        project / "app" / "src" / "prod" / "res" / "values" / "strings.xml"
    ).read_text()
    config = read_config(project)
    assert config["flavors"]["dev"]["appName"] == "[DEV] My App"
    assert config["flavors"]["prod"]["appName"] == "My App"
    assert config["flavors"]["staging"]["appName"] == "[STAGING] My App"
    assert "<string name=\"app_name\">[STAGING] My App</string>" in (
        project / "app" / "src" / "staging" / "res" / "values" / "strings.xml"
    ).read_text()


def test_package_name_root_project_name_updates_settings(tmp_path) -> None:
    project = copy_fixture(tmp_path, "kotlin_no_flavors_app")

    result = run_cli(
        project,
        "package-name",
        "--application-id",
        "me.dthuy.careerops",
        "--root-project-name",
        "My App",
    )

    assert result.returncode == 0, result.stderr
    assert 'rootProject.name = "My App"' in (project / "settings.gradle.kts").read_text()


def test_package_name_without_metadata_flags_leaves_app_name_and_root_project_name(tmp_path) -> None:
    project = copy_fixture(tmp_path, "kotlin_no_flavors_app")
    strings = project / "app" / "src" / "main" / "res" / "values" / "strings.xml"
    settings = project / "settings.gradle.kts"
    before = (strings.read_text(), settings.read_text())

    result = run_cli(project, "package-name", "--application-id", "me.dthuy.careerops")

    assert result.returncode == 0, result.stderr
    assert (strings.read_text(), settings.read_text()) == before


def test_package_name_root_project_name_preflights_before_writes(tmp_path) -> None:
    project = copy_fixture(tmp_path, "kotlin_no_flavors_app")
    settings = project / "settings.gradle.kts"
    settings.write_text(settings.read_text().replace('rootProject.name = "No Flavors Fixture"\n', ""))
    gradle = project / "app" / "build.gradle.kts"
    before = (settings.read_text(), gradle.read_text())

    result = run_cli(
        project,
        "package-name",
        "--application-id",
        "me.dthuy.careerops",
        "--root-project-name",
        "My App",
    )

    assert result.returncode == 2
    assert "Cannot find rootProject.name in settings.gradle.kts" in result.stderr
    assert (settings.read_text(), gradle.read_text()) == before


def test_package_name_rejects_invalid_package(tmp_path) -> None:
    project = copy_fixture(tmp_path, "kotlin_no_flavors_app")

    result = run_cli(project, "package-name", "--application-id", "com.1bad.name")

    assert result.returncode == 2
    assert "Invalid applicationId" in result.stderr


def test_package_name_is_idempotent_and_updates_firebase_packages(tmp_path) -> None:
    project = copy_fixture(tmp_path, "kotlin_no_flavors_app")

    first = run_cli(project, "package-name", "--application-id", "com.aistudio.taskarena.kymzap")
    assert first.returncode == 0, first.stderr
    gradle = project / "app" / "build.gradle.kts"
    before = gradle.read_text()
    second = run_cli(project, "package-name", "--application-id", "com.aistudio.taskarena.kymzap")
    assert second.returncode == 0, second.stderr
    assert gradle.read_text() == before
    assert not (project / "android-app-config.json").exists()

    firebase = run_cli(project, "firebase")

    assert firebase.returncode == 0
    assert "firebase disabled" in firebase.stdout
    assert run_cli(project, "validate-package-name").returncode == 0


def test_package_name_updates_divergent_identities(tmp_path) -> None:
    project = copy_fixture(tmp_path, "kotlin_no_flavors_app")
    gradle = project / "app" / "build.gradle.kts"
    gradle.write_text(
        gradle.read_text()
        .replace('namespace = "com.example.noflavors"', 'namespace = "com.example"')
        .replace('applicationId = "com.example.noflavors"', 'applicationId = "com.aistudio.taskarena.kymzap"')
    )
    activity = project / "app" / "src" / "main" / "kotlin" / "com" / "example" / "ui" / "MainActivity.kt"
    user = project / "app" / "src" / "main" / "kotlin" / "com" / "example" / "data" / "User.kt"
    activity.parent.mkdir(parents=True)
    user.parent.mkdir(parents=True)
    activity.write_text("package com.example.ui\n\nimport com.example.data.User\n")
    user.write_text("package com.example.data\n")

    result = run_cli(project, "package-name", "--application-id", "me.dthuy.careerops", "--move-sources")

    assert result.returncode == 0, result.stderr
    assert 'namespace = "me.dthuy.careerops"' in gradle.read_text()
    assert 'applicationId = "me.dthuy.careerops"' in gradle.read_text()
    moved_activity = project / "app" / "src" / "main" / "kotlin" / "me" / "dthuy" / "careerops" / "ui" / "MainActivity.kt"
    moved_user = project / "app" / "src" / "main" / "kotlin" / "me" / "dthuy" / "careerops" / "data" / "User.kt"
    assert moved_activity.exists()
    assert moved_user.exists()
    assert "package me.dthuy.careerops.ui" in moved_activity.read_text()
    assert "import me.dthuy.careerops.data.User" in moved_activity.read_text()
    assert "package me.dthuy.careerops.data" in moved_user.read_text()
    assert not (project / "android-app-config.json").exists()
    assert run_cli(project, "validate-package-name", "--move-sources").returncode == 0

    before = (gradle.read_text(), moved_activity.read_text(), moved_user.read_text())
    second = run_cli(project, "package-name", "--application-id", "me.dthuy.careerops", "--move-sources")

    assert second.returncode == 0, second.stderr
    assert (gradle.read_text(), moved_activity.read_text(), moved_user.read_text()) == before


def test_package_name_rewrites_inline_fully_qualified_source_refs(tmp_path) -> None:
    project = copy_fixture(tmp_path, "kotlin_no_flavors_app")
    source = project / "app" / "src" / "main" / "kotlin" / "com" / "example" / "noflavors" / "UsesInlineRefs.kt"
    source.parent.mkdir(parents=True)
    source.write_text(
        "package com.example.noflavors\n\n"
        "val dare: List<com.example.noflavors.domain.model.TaskDare> = emptyList()\n"
        "val color = com.example.noflavors.ui.theme.NeoGreen\n"
        "val untouched: mycom.example.noflavors.domain.Task? = null\n"
    )

    result = run_cli(project, "package-name", "--application-id", "me.dthuy.careerops", "--move-sources")

    assert result.returncode == 0, result.stderr
    moved = project / "app" / "src" / "main" / "kotlin" / "me" / "dthuy" / "careerops" / "UsesInlineRefs.kt"
    text = moved.read_text()
    assert "List<me.dthuy.careerops.domain.model.TaskDare>" in text
    assert "me.dthuy.careerops.ui.theme.NeoGreen" in text
    assert "mycom.example.noflavors.domain.Task" in text
    assert run_cli(project, "validate-package-name", "--move-sources").returncode == 0


def flutter_like_android_project(tmp_path):
    """An Android module as Flutter leaves it after one build: the plugin registrant sits outside the namespace."""
    project = copy_fixture(tmp_path, "kotlin_no_flavors_app")
    main = project / "app" / "src" / "main"
    activity = main / "kotlin" / "com" / "example" / "noflavors" / "MainActivity.kt"
    registrant = main / "java" / "io" / "flutter" / "plugins" / "GeneratedPluginRegistrant.java"
    unrelated = main / "kotlin" / "org" / "vendor" / "Helper.kt"
    for path, text in (
        (activity, "package com.example.noflavors\n\nclass MainActivity\n"),
        (registrant, "package io.flutter.plugins;\n\n// Generated file. Do not edit.\npublic final class GeneratedPluginRegistrant {}\n"),
        (unrelated, "package org.vendor\n\nval ref = com.example.noflavors.MainActivity::class\n"),
    ):
        path.parent.mkdir(parents=True)
        path.write_text(text)
    return project, registrant, unrelated


def test_package_name_changes_only_application_id_by_default(tmp_path) -> None:
    project, registrant, unrelated = flutter_like_android_project(tmp_path)
    before = snapshot(project)

    result = run_cli(project, "package-name", "--application-id", "me.dthuy.careerops")

    assert result.returncode == 0, result.stderr
    assert changed_files(before, snapshot(project)) == {"app/build.gradle.kts"}
    gradle = (project / "app" / "build.gradle.kts").read_text()
    assert 'applicationId = "me.dthuy.careerops"' in gradle
    assert 'namespace = "com.example.noflavors"' in gradle
    assert run_cli(project, "validate-package-name").returncode == 0


def test_package_name_move_sources_leaves_files_outside_the_namespace_alone(tmp_path) -> None:
    project, registrant, unrelated = flutter_like_android_project(tmp_path)
    outside_before = (registrant.read_bytes(), unrelated.read_bytes())

    result = run_cli(project, "package-name", "--application-id", "me.dthuy.careerops", "--move-sources")

    assert result.returncode == 0, result.stderr
    assert (registrant.read_bytes(), unrelated.read_bytes()) == outside_before
    moved = project / "app" / "src" / "main" / "kotlin" / "me" / "dthuy" / "careerops" / "MainActivity.kt"
    assert moved.read_text() == "package me.dthuy.careerops\n\nclass MainActivity\n"
    assert not (project / "app" / "src" / "main" / "kotlin" / "com").exists()
    assert run_cli(project, "validate-package-name", "--move-sources").returncode == 0
    once = snapshot(project)
    again = run_cli(project, "package-name", "--application-id", "me.dthuy.careerops", "--move-sources")
    assert again.returncode == 0, again.stderr
    assert snapshot(project) == once


def test_package_name_preflights_gradle_update_before_source_writes(tmp_path) -> None:
    project = copy_fixture(tmp_path, "kotlin_no_flavors_app")
    gradle = project / "app" / "build.gradle.kts"
    gradle.write_text(
        """
plugins {
  id("com.android.application")
}

defaultConfig {
  applicationId = "com.example.noflavors"
}
""".lstrip()
    )
    source = project / "app" / "src" / "main" / "kotlin" / "com" / "example" / "noflavors" / "MainActivity.kt"
    source.parent.mkdir(parents=True)
    source.write_text("package com.example.noflavors\n")
    before = (gradle.read_text(), source.read_text())

    result = run_cli(project, "package-name", "--application-id", "me.dthuy.careerops", "--move-sources")

    assert result.returncode == 2
    assert "has none" in result.stderr and "namespace" in result.stderr
    assert source.exists()
    assert (gradle.read_text(), source.read_text()) == before


def test_package_name_move_sources_does_not_guess_when_the_namespace_dir_is_missing(tmp_path) -> None:
    project = copy_fixture(tmp_path, "kotlin_no_flavors_app")
    gradle = project / "app" / "build.gradle.kts"
    gradle.write_text(gradle.read_text().replace('namespace = "com.example.noflavors"', 'namespace = "org.placeholder"'))
    activity = project / "app" / "src" / "main" / "kotlin" / "com" / "example" / "ui" / "MainActivity.kt"
    activity.parent.mkdir(parents=True)
    activity.write_text("package com.example.ui\n")

    result = run_cli(project, "package-name", "--application-id", "me.dthuy.careerops", "--move-sources")

    assert result.returncode == 0, result.stderr
    assert 'namespace = "me.dthuy.careerops"' in gradle.read_text()
    assert activity.read_text() == "package com.example.ui\n"


def test_validate_package_name_reports_stale_identity_errors(tmp_path) -> None:
    project = copy_fixture(tmp_path, "kotlin_no_flavors_app")
    result = run_cli(project, "package-name", "--application-id", "me.dthuy.careerops", "--move-sources")
    assert result.returncode == 0, result.stderr
    assert run_cli(project, "init").returncode == 0
    config_file = project / "android-app-config.json"
    config = json.loads(config_file.read_text())
    config["packageName"]["applicationId"] = "me.dthuy.careerops"
    config_file.write_text(json.dumps(config))
    gradle = project / "app" / "build.gradle.kts"
    gradle.write_text(
        gradle.read_text()
        .replace('namespace = "me.dthuy.careerops"', 'namespace = "com.example.stale"')
        .replace('applicationId = "me.dthuy.careerops"', 'applicationId = "com.example.stale"')
    )
    stale = project / "app" / "src" / "main" / "kotlin" / "me" / "dthuy" / "careerops" / "Stale.kt"
    stale.parent.mkdir(parents=True)
    stale.write_text("package com.example.stale\n")

    validate = run_cli(project, "validate-package-name", "--move-sources")

    assert validate.returncode == 1
    assert "applicationId does not match me.dthuy.careerops" in validate.stderr
    assert "namespace does not match me.dthuy.careerops" in validate.stderr
    assert f"Stale package declaration in {stale}" in validate.stderr


def test_package_name_without_config_creates_no_config_or_flavor_dirs(tmp_path) -> None:
    project = copy_fixture(tmp_path, "kotlin_no_flavors_app")

    result = run_cli(project, "package-name", "--application-id", "com.acme.demo", "--app-name", "Demo")

    assert result.returncode == 0, result.stderr
    assert not (project / "android-app-config.json").exists()
    for flavor in ("dev", "stg", "prod"):
        assert not (project / "app" / "src" / flavor).exists()
    strings = project / "app" / "src" / "main" / "res" / "values" / "strings.xml"
    assert '<string name="app_name">Demo</string>' in strings.read_text()


def test_package_name_app_name_only_touches_declared_flavors(tmp_path) -> None:
    project = copy_fixture(tmp_path, "kotlin_no_flavors_app")
    gradle = project / "app" / "build.gradle.kts"
    gradle.write_text(
        gradle.read_text().replace(
            "  signingConfigs {",
            '  flavorDimensions += "environment"\n\n'
            "  productFlavors {\n"
            '    create("dev") {\n'
            '      dimension = "environment"\n'
            "    }\n"
            "  }\n\n"
            "  signingConfigs {",
        )
    )

    result = run_cli(project, "package-name", "--application-id", "com.acme.demo", "--app-name", "Demo")

    assert result.returncode == 0, result.stderr
    dev_strings = project / "app" / "src" / "dev" / "res" / "values" / "strings.xml"
    assert '<string name="app_name">[DEV] Demo</string>' in dev_strings.read_text()
    assert not (project / "app" / "src" / "stg").exists()
    assert not (project / "app" / "src" / "prod").exists()
    assert not (project / "android-app-config.json").exists()


def test_package_name_updates_flavors_declared_only_in_existing_config(tmp_path) -> None:
    project = copy_fixture(tmp_path, "kotlin_no_flavors_app")
    assert run_cli(project, "init").returncode == 0

    result = run_cli(project, "package-name", "--application-id", "com.acme.demo", "--app-name", "Demo")

    assert result.returncode == 0, result.stderr
    config = read_config(project)
    assert config["packageName"]["applicationId"] == "com.acme.demo"
    assert [config["flavors"][name]["appName"] for name in ("dev", "stg", "prod")] == ["[DEV] Demo", "[STG] Demo", "Demo"]
    stg_strings = project / "app" / "src" / "stg" / "res" / "values" / "strings.xml"
    assert '<string name="app_name">[STG] Demo</string>' in stg_strings.read_text()


def test_package_name_renames_room_schema_directories(tmp_path) -> None:
    project = copy_fixture(tmp_path, "kotlin_no_flavors_app")
    kotlin = project / "app" / "src" / "main" / "kotlin" / "com" / "example" / "noflavors" / "MainActivity.kt"
    kotlin.parent.mkdir(parents=True)
    kotlin.write_text("package com.example.noflavors\n")
    old_schema = project / "app" / "schemas" / "com.example.noflavors.data.AppDb" / "1.json"
    old_schema.parent.mkdir(parents=True)
    old_schema.write_text('{"version": 1}')
    other = project / "app" / "schemas" / "org.other.Db" / "1.json"
    other.parent.mkdir(parents=True)
    other.write_text("{}")

    unmoved = run_cli(project, "package-name", "--application-id", "com.acme.demo")
    assert unmoved.returncode == 0, unmoved.stderr
    assert old_schema.exists()  # without --move-sources the Database class keeps its package
    result = run_cli(project, "package-name", "--application-id", "com.acme.demo", "--move-sources")

    assert result.returncode == 0, result.stderr
    assert (project / "app" / "schemas" / "com.acme.demo.data.AppDb" / "1.json").read_text() == '{"version": 1}'
    assert not (project / "app" / "schemas" / "com.example.noflavors.data.AppDb").exists()
    assert other.exists()


def test_package_name_schema_conflict_fails_before_writes(tmp_path) -> None:
    project = copy_fixture(tmp_path, "kotlin_no_flavors_app")
    kotlin = project / "app" / "src" / "main" / "kotlin" / "com" / "example" / "noflavors" / "MainActivity.kt"
    kotlin.parent.mkdir(parents=True)
    kotlin.write_text("package com.example.noflavors\n")
    old_schema = project / "app" / "schemas" / "com.example.noflavors.data.AppDb" / "1.json"
    old_schema.parent.mkdir(parents=True)
    old_schema.write_text("{}")
    clash = project / "app" / "schemas" / "com.acme.demo.data.AppDb" / "1.json"
    clash.parent.mkdir(parents=True)
    clash.write_text("{}")
    gradle_before = (project / "app" / "build.gradle.kts").read_text()

    result = run_cli(project, "package-name", "--application-id", "com.acme.demo", "--move-sources")

    assert result.returncode != 0
    assert "schemas" in result.stderr
    assert (project / "app" / "build.gradle.kts").read_text() == gradle_before
    assert kotlin.read_text() == "package com.example.noflavors\n"
    assert old_schema.exists()
