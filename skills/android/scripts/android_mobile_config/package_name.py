from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from .config import ConfigError, config_path, flavor_app_name, infer_flavors, write_config
from .gradle_kts import find_block_range, infer_application_id

KEYWORDS = {
    "abstract",
    "assert",
    "boolean",
    "break",
    "byte",
    "case",
    "catch",
    "char",
    "class",
    "const",
    "continue",
    "default",
    "do",
    "double",
    "else",
    "enum",
    "extends",
    "final",
    "finally",
    "float",
    "for",
    "goto",
    "if",
    "implements",
    "import",
    "instanceof",
    "int",
    "interface",
    "long",
    "native",
    "new",
    "package",
    "private",
    "protected",
    "public",
    "return",
    "short",
    "static",
    "strictfp",
    "super",
    "switch",
    "synchronized",
    "this",
    "throw",
    "throws",
    "transient",
    "try",
    "void",
    "volatile",
    "while",
    "as",
    "fun",
    "in",
    "is",
    "object",
    "typealias",
    "val",
    "var",
    "when",
}


def is_valid_application_id(value: str) -> bool:
    parts = value.split(".")
    return bool(value) and all(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", part) and part not in KEYWORDS for part in parts)


def configure_package_name(
    root: Path,
    config: dict[str, Any],
    application_id: str | None,
    app_name: str | None = None,
    root_project_name: str | None = None,
    move_sources: bool = False,
) -> str:
    """Change applicationId; with move_sources also namespace and the code under the namespace directory.

    The application ID and the code's package are independent (Android docs), so by default nothing else is read.
    """
    target = application_id or config.get("packageName", {}).get("applicationId", "")
    if not is_valid_application_id(target):
        raise ConfigError(f"Invalid applicationId: {target}")
    gradle_path = root / config["module"] / "build.gradle.kts"
    if not gradle_path.exists():
        raise ConfigError(f"Missing Kotlin Gradle file: {gradle_path}")
    gradle_text = gradle_path.read_text()
    old_application_id = infer_application_id(root, config)
    updated_gradle_text = update_application_id(gradle_text, target)
    source_moves: list[tuple[Path, Path]] = []
    schema_moves: list[tuple[Path, Path]] = []
    namespace = extract_namespace(gradle_text)
    if move_sources:
        if namespace is None:
            raise ConfigError(f"--move-sources reads the current package from namespace, but {gradle_path} has none")
        updated_gradle_text = update_namespace(updated_gradle_text, target)
        source_moves = plan_source_moves(root / config["module"] / "src", namespace, target)
        schema_moves = plan_schema_moves(root / config["module"] / "schemas", namespace, target)
    updated_settings_text = update_root_project_name(root, root_project_name) if root_project_name else None
    # Every check above runs before the first write, so a failed run leaves the project unchanged.
    for old_dir, new_dir in source_moves:
        move_package_dir(old_dir, new_dir, namespace or "", target)
    for old_dir, new_dir in schema_moves:
        old_dir.rename(new_dir)
    gradle_path.write_text(updated_gradle_text)
    if updated_settings_text is not None:
        (root / "settings.gradle.kts").write_text(updated_settings_text)
    if app_name:
        update_app_names(root, config, app_name)
    config.setdefault("packageName", {})["applicationId"] = target
    path = config_path(root)
    if path.exists():
        write_config(path, config)
    lines = [f"package name configured: {old_application_id} -> {target}"]
    if move_sources:
        lines.append(f"namespace and sources moved: {namespace} -> {target} ({len(source_moves)} source roots)")
    return "\n".join(lines)


def namespace_dirs(src: Path, namespace: str) -> list[Path]:
    """The declared source set: src/<set>/{kotlin,java}/<namespace as path>/ that exist."""
    parts = namespace.split(".")
    roots = sorted(path for path in src.glob("*/*") if path.name in {"kotlin", "java"} and path.is_dir())
    return [root.joinpath(*parts) for root in roots if root.joinpath(*parts).is_dir()]


def plan_source_moves(src: Path, old: str, new: str) -> list[tuple[Path, Path]]:
    if old == new:
        return []
    if new.startswith(old + "."):
        raise ConfigError(f"--move-sources cannot move {old} into its own subpackage {new}")
    old_parts, new_parts = old.split("."), new.split(".")
    moves = []
    for old_dir in namespace_dirs(src, old):
        source_root = old_dir.parents[len(old_parts) - 1]
        new_dir = source_root.joinpath(*new_parts)
        for path in old_dir.rglob("*"):
            target = new_dir / path.relative_to(old_dir)
            if path.is_file() and target.exists():
                raise ConfigError(f"Cannot move {path}: {target} already exists")
        moves.append((old_dir, new_dir))
    return moves


def move_package_dir(old_dir: Path, new_dir: Path, old: str, new: str) -> None:
    source_root = old_dir.parents[len(old.split(".")) - 1]
    moved = [path.relative_to(old_dir) for path in old_dir.rglob("*") if path.suffix in {".kt", ".java"}]
    merge_move(old_dir, new_dir)
    prune_empty(old_dir.parent, source_root)
    for rel in moved:  # only the moved files, never ones that were already in new_dir
        rewrite_package_refs(new_dir / rel, old, new)


def plan_schema_moves(schemas: Path, old: str, new: str) -> list[tuple[Path, Path]]:
    """Room exports schemas to <module>/schemas/<fully.qualified.Database>/N.json; follow the package rename."""
    if not schemas.is_dir() or old == new:
        return []
    moves: list[tuple[Path, Path]] = []
    for old_dir in sorted(schemas.iterdir()):
        if not old_dir.is_dir() or not old_dir.name.startswith(old + "."):
            continue
        new_dir = schemas / (new + old_dir.name[len(old) :])
        if new_dir.exists():
            raise ConfigError(f"Cannot rename Room schema directory {old_dir}: {new_dir} already exists")
        moves.append((old_dir, new_dir))
    return moves


def update_app_names(root: Path, config: dict[str, Any], app_name: str) -> None:
    module = config["module"]
    update_or_create_app_name_resource(root / module / "src" / "main" / "res" / "values" / "strings.xml", app_name)
    flavors = config.get("flavors", {})
    for flavor in sorted(declared_flavor_names(root, config)):
        name = flavor_app_name(flavor, app_name)
        if flavor in flavors:
            flavors[flavor]["appName"] = name
        update_or_create_app_name_resource(root / module / "src" / flavor / "res" / "values" / "strings.xml", name)


def declared_flavor_names(root: Path, config: dict[str, Any]) -> set[str]:
    """Flavors the project actually has: listed in an existing config file or in Gradle productFlavors."""
    gradle_text = (root / config["module"] / "build.gradle.kts").read_text()
    names = set(infer_flavors(gradle_text, ""))
    if config_path(root).exists():
        names |= set(config.get("flavors", {}))
    return names


def update_or_create_app_name_resource(path: Path, app_name: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    app_name_line = f'    <string name="app_name">{escape(app_name)}</string>'
    if not path.exists():
        path.write_text('<?xml version="1.0" encoding="utf-8"?>\n<resources>\n' + app_name_line + "\n</resources>\n")
        return
    text = path.read_text()
    if re.search(r'<string\s+name="app_name">.*?</string>', text, flags=re.DOTALL):
        path.write_text(re.sub(r'<string\s+name="app_name">.*?</string>', app_name_line.strip(), text, count=1, flags=re.DOTALL))
        return
    if "</resources>" not in text:
        raise ConfigError(f"Cannot find </resources> in {path}")
    path.write_text(text.replace("</resources>", app_name_line + "\n</resources>", 1))


def update_root_project_name(root: Path, root_project_name: str) -> str:
    path = root / "settings.gradle.kts"
    if not path.exists():
        raise ConfigError("Missing settings.gradle.kts")
    text = path.read_text()
    updated, count = re.subn(r'rootProject\.name\s*=\s*"[^"]*"', f'rootProject.name = "{root_project_name}"', text, count=1)
    if count == 0:
        raise ConfigError("Cannot find rootProject.name in settings.gradle.kts")
    return updated


def validate_package_name(root: Path, config: dict[str, Any], move_sources: bool = False) -> list[str]:
    target = config.get("packageName", {}).get("applicationId", "") or infer_application_id(root, config)
    errors: list[str] = []
    if not is_valid_application_id(target):
        return [f"Invalid applicationId: {target}"]
    gradle_path = root / config["module"] / "build.gradle.kts"
    if not gradle_path.exists():
        return [f"Missing Kotlin Gradle file: {gradle_path}"]
    try:
        application_id = infer_application_id(root, config)
    except ConfigError as exc:
        errors.append(str(exc))
        application_id = ""
    if application_id != target:
        errors.append(f"applicationId does not match {target}")
    if not move_sources:
        return errors
    if extract_namespace(gradle_path.read_text()) != target:
        errors.append(f"namespace does not match {target}")
    for package_dir in namespace_dirs(root / config["module"] / "src", target):
        for path in sorted(package_dir.rglob("*")):
            if path.suffix not in {".kt", ".java"}:
                continue
            match = re.search(r"^\s*package\s+([A-Za-z_][\w.]*)", path.read_text(), re.MULTILINE)
            if match and not package_is_under(match.group(1), target):
                errors.append(f"Stale package declaration in {path}")
    return errors


def extract_namespace(text: str) -> str | None:
    match = re.search(r'namespace\s*=\s*"([^"]+)"', text)
    return match.group(1) if match else None


def package_is_under(package: str, root: str) -> bool:
    return package == root or package.startswith(root + ".")


def update_namespace(text: str, application_id: str) -> str:
    return re.sub(r'namespace\s*=\s*"[^"]+"', f'namespace = "{application_id}"', text, count=1)


def update_application_id(text: str, application_id: str) -> str:
    block = find_block_range(text, "defaultConfig")
    if block is None:
        raise ConfigError("Cannot find android.defaultConfig block")
    _start, open_index, close_index = block
    body = text[open_index + 1 : close_index]
    if re.search(r'applicationId\s*=', body):
        body = re.sub(r'applicationId\s*=\s*"[^"]+"', f'applicationId = "{application_id}"', body, count=1)
    else:
        body = body.rstrip() + f'\n    applicationId = "{application_id}"\n  '
    return text[: open_index + 1] + body + text[close_index:]


def merge_move(old_dir: Path, new_dir: Path) -> None:
    new_dir.mkdir(parents=True, exist_ok=True)
    for child in old_dir.iterdir():
        target = new_dir / child.name
        if child.is_dir() and target.exists():
            merge_move(child, target)
        else:
            shutil.move(str(child), str(target))
    old_dir.rmdir()


def prune_empty(path: Path, stop: Path) -> None:
    while path != stop and path.exists():
        try:
            path.rmdir()
        except OSError:
            return
        path = path.parent


def rewrite_package_refs(path: Path, old: str, new: str) -> None:
    """package/import lines and fully qualified references to the old namespace, in one moved file."""
    old_re = re.escape(old)
    text = path.read_text()
    text = re.sub(rf"(^\s*package\s+){old_re}(\b|\.)", rf"\g<1>{new}\2", text, flags=re.MULTILINE)
    text = re.sub(rf"(^\s*import\s+){old_re}(\b|\.)", rf"\g<1>{new}\2", text, flags=re.MULTILINE)
    text = re.sub(rf"(?<![\w.]){old_re}\.", f"{new}.", text)
    path.write_text(text)
