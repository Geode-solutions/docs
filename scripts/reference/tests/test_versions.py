import json

import pytest

import versions
from versions import Module

VERSIONS = [
    {"repo": "OpenGeode", "python": "opengeode-core", "version": "20.8.0"},
    {"repo": "Secret-Repo", "python": "geode-common", "version": "33.37.0"},
    {"repo": "Tool", "version": "7.20.0"},
]
VERSIONS_WEB = [
    {"repo": "OpenGeodeWeb-Back", "python": "opengeodeweb-back", "version": "7.5.0"},
    {"repo": "Vease", "version": "4.4.0"},
]


def module(name, **kwargs):
    defaults = {"import_name": name.replace("-", "_"), "title": name, "section": "open-source"}
    return Module(name=name, **(defaults | kwargs))


def test_python_names_map_to_their_version():
    modules = [module("opengeode-core"), module("geode-common", section="commercial")]
    resolved, skipped = versions.resolve_versions(modules, VERSIONS, VERSIONS_WEB)
    assert resolved == {"opengeode-core": "20.8.0", "geode-common": "33.37.0"}
    assert skipped == []


def test_python_names_of_the_web_file_are_found_too():
    resolved, _ = versions.resolve_versions([module("opengeodeweb-back")], VERSIONS, VERSIONS_WEB)
    assert resolved == {"opengeodeweb-back": "7.5.0"}


def test_a_module_with_a_version_repo_takes_the_version_of_that_web_entry():
    vease = module("vease", section="vease", version_repo="Vease")
    resolved, _ = versions.resolve_versions([vease], VERSIONS, VERSIONS_WEB)
    assert resolved == {"vease": "4.4.0"}


def test_names_absent_from_the_versions_files_are_skipped():
    modules = [module("opengeode-core"), module("geode-unknown")]
    resolved, skipped = versions.resolve_versions(modules, VERSIONS, VERSIONS_WEB)
    assert resolved == {"opengeode-core": "20.8.0"}
    assert skipped == ["geode-unknown"]


def test_the_lock_holds_no_repo_name(tmp_path):
    modules = [module("opengeode-core"), module("geode-common")]
    resolved, _ = versions.resolve_versions(modules, VERSIONS, VERSIONS_WEB)
    lock = tmp_path / "versions.lock.json"
    assert versions.write_lock(resolved, lock) is True
    text = lock.read_text()
    assert "repo" not in text and "private" not in text and "Secret" not in text
    assert json.loads(text) == {"packages": {"geode-common": "33.37.0", "opengeode-core": "20.8.0"}}
    assert versions.read_lock(lock) == resolved


def test_writing_the_same_lock_again_reports_no_change(tmp_path):
    lock = tmp_path / "versions.lock.json"
    assert versions.write_lock({"a": "1.0.0"}, lock) is True
    assert versions.write_lock({"a": "1.0.0"}, lock) is False
    assert versions.write_lock({"a": "1.0.1"}, lock) is True


def test_read_lock_of_a_missing_file_is_empty(tmp_path):
    assert versions.read_lock(tmp_path / "missing.json") == {}


def test_repo_of_finds_the_repo_at_runtime():
    assert versions.repo_of("geode-common", VERSIONS) == "Secret-Repo"
    assert versions.repo_of("geode-unknown", VERSIONS) is None


def test_modules_yml_lists_the_documented_packages():
    modules = versions.load_modules()
    names = [m.name for m in modules]
    assert names[0] == "opengeode-core"
    assert "vease" in names and len(names) == 16
    by_name = {m.name: m for m in modules}
    assert by_name["opengeode-core"].import_name == "opengeode"
    assert by_name["geode-explicit"].section == "commercial"
    assert by_name["vease"].version_repo == "Vease"
    assert by_name["vease"].extra_modules == ("vease.resources",)
    assert by_name["opengeode-core"].extra_modules == ()
    assert {m.section for m in modules} == {"open-source", "commercial", "vease"}


@pytest.mark.parametrize("field", ["name", "import_name", "title", "section"])
def test_modules_yml_entries_are_complete(field):
    for entry in versions.load_modules():
        assert getattr(entry, field)
