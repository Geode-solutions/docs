"""Versions of the documented packages, pinned by the Versions repository.

The Versions files (versions.json, versions_web.json) list, for each repository of the
ecosystem, its released version and, for a Python package, its package name. Some of
these repositories are private: their names are read here at runtime only, and never
written to a file. The lock written by this module maps package names to versions.

Run it alone to refresh the lock:

    uv run --project scripts/reference scripts/reference/versions.py
"""

from __future__ import annotations

import json
import logging
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import yaml

VERSIONS_URL = "https://raw.githubusercontent.com/Geode-solutions/Versions/master/"
VERSIONS_FILES = ("versions.json", "versions_web.json")

SCRIPTS_DIR = Path(__file__).resolve().parent
ROOT = SCRIPTS_DIR.parents[1]
MODULES_YML = SCRIPTS_DIR / "modules.yml"
CACHE_DIR = ROOT / ".reference-cache"
LOCK_FILE = CACHE_DIR / "versions.lock.json"

log = logging.getLogger("reference.versions")


@dataclass(frozen=True)
class Module:
    """A documented package of modules.yml."""

    name: str
    import_name: str
    title: str
    section: str
    version_repo: str | None = None
    extra_modules: tuple[str, ...] = ()


def load_sections(path: Path = MODULES_YML) -> dict[str, str]:
    """Section keys of modules.yml to their titles, in order."""
    return dict(yaml.safe_load(path.read_text())["sections"])


def load_modules(path: Path = MODULES_YML) -> list[Module]:
    """The documented packages of modules.yml, in order."""
    data = yaml.safe_load(path.read_text())
    sections = data["sections"]
    modules = []
    for entry in data["modules"]:
        module = Module(
            name=entry["name"],
            import_name=entry["import"],
            title=entry["title"],
            section=entry["section"],
            version_repo=entry.get("version_repo"),
            extra_modules=tuple(entry.get("extra_modules", ())),
        )
        if module.section not in sections:
            raise ValueError(f"{path}: {module.name}: unknown section {module.section!r}")
        modules.append(module)
    return modules


def fetch_versions(base_url: str = VERSIONS_URL) -> tuple[list[dict], list[dict]]:
    """The entries of versions.json and versions_web.json, from Versions master."""
    files = []
    for name in VERSIONS_FILES:
        with urllib.request.urlopen(base_url + name, timeout=60) as response:
            files.append(json.load(response))
    return files[0], files[1]


def resolve_versions(
    modules: list[Module], versions: list[dict], versions_web: list[dict]
) -> tuple[dict[str, str], list[str]]:
    """Map each module to its version: (resolved {name: version}, skipped names).

    A module is found by its package name in the `python` field of either file, or, with
    a version_repo, by that repository entry of versions_web.json.
    """
    by_python = {
        entry["python"]: entry["version"]
        for entry in [*versions, *versions_web]
        if entry.get("python")
    }
    by_web_repo = {entry["repo"]: entry["version"] for entry in versions_web}
    resolved, skipped = {}, []
    for module in modules:
        if module.version_repo:
            version = by_web_repo.get(module.version_repo)
        else:
            version = by_python.get(module.name)
        if version is None:
            skipped.append(module.name)
        else:
            resolved[module.name] = version
    return resolved, skipped


def repo_of(name: str, entries: list[dict]) -> str | None:
    """The repository of the package `name` in Versions entries (runtime use only)."""
    return next((entry["repo"] for entry in entries if entry.get("python") == name), None)


def read_lock(path: Path = LOCK_FILE) -> dict[str, str]:
    """The {package: version} of the lock, empty if there is none."""
    if not path.exists():
        return {}
    return json.loads(path.read_text())["packages"]


def write_lock(resolved: dict[str, str], path: Path = LOCK_FILE) -> bool:
    """Write the lock; return whether its content changed."""
    text = json.dumps({"packages": dict(sorted(resolved.items()))}, indent=2) + "\n"
    if path.exists() and path.read_text() == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return True


def update_lock(modules: list[Module] | None = None) -> dict[str, str]:
    """Fetch the Versions files, resolve the modules, write the lock and return it."""
    modules = load_modules() if modules is None else modules
    resolved, skipped = resolve_versions(modules, *fetch_versions())
    for name in skipped:
        log.warning("%s: not in the Versions files, skipped", name)
    changed = write_lock(resolved)
    log.info(
        "%s %d versions in %s",
        "wrote" if changed else "unchanged:",
        len(resolved),
        LOCK_FILE.relative_to(ROOT),
    )
    return resolved


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    for name, version in update_lock().items():
        print(f"{name}=={version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
