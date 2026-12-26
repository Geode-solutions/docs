import io
import json
import urllib.error

import pytest

import download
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
    assert "vease" in names and len(names) == 18
    assert {"opengeode-stochastic", "geode-hybrid_geosciences"} <= set(names)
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


def test_released_packages_the_docs_do_not_know_are_listed_by_package_name():
    modules = [module("opengeode-core"), module("vease", section="vease", version_repo="Vease")]
    unknown = versions.unknown_packages(modules, VERSIONS, VERSIONS_WEB)
    # Entries without a package name (Tool, Vease) are not packages: never listed
    assert unknown == ["geode-common", "opengeodeweb-back"]
    assert not any("Secret" in name or "Repo" in name for name in unknown)


def test_ignored_packages_are_not_listed():
    modules = [module("opengeode-core")]
    ignored = frozenset({"opengeodeweb-back"})
    assert versions.unknown_packages(modules, VERSIONS, VERSIONS_WEB, ignored) == ["geode-common"]


def test_check_versions_warns_about_both_sides(monkeypatch, caplog):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(versions, "load_ignored", lambda: frozenset({"opengeodeweb-back"}))
    modules = [module("opengeode-core"), module("geode-unknown")]
    with caplog.at_level("WARNING", logger="reference.versions"):
        resolved = versions.check_versions(modules, VERSIONS, VERSIONS_WEB)
    assert resolved == {"opengeode-core": "20.8.0"}
    messages = [record.getMessage() for record in caplog.records]
    assert messages[0] == "geode-unknown: not in the Versions files, skipped"
    assert messages[1].startswith("geode-common: released by the Versions files but not documented")
    assert len(messages) == 2
    assert not any("Secret" in message for message in messages)


def test_warnings_are_annotations_in_github_actions(monkeypatch, capsys):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    versions.warn("geode-common: released by the Versions files but not documented")
    assert capsys.readouterr().out == "::warning::geode-common: released by the Versions files but not documented\n"


def test_modules_yml_ignores_only_package_names_it_does_not_document():
    ignored = versions.load_ignored()
    assert ignored, "modules.yml has an ignored list"
    documented = {m.name for m in versions.load_modules()}
    assert not ignored & documented
    for name in ignored:
        # Package names, lower case as in the `python` field: never a repository name
        assert name == name.lower() and "private" not in name


def test_a_name_both_documented_and_ignored_is_an_error(tmp_path):
    path = tmp_path / "modules.yml"
    path.write_text(
        "sections: {open-source: Open source}\n"
        "modules:\n  - {name: a, import: a, title: A, section: open-source}\n"
        "ignored: [a, b]\n"
    )
    with pytest.raises(ValueError, match="both documented and ignored: a"):
        versions.load_ignored(path)


def test_main_without_warnings_resolves_only(monkeypatch, tmp_path, caplog):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(versions, "fetch_versions", lambda: (VERSIONS, VERSIONS_WEB))
    monkeypatch.setattr(versions, "load_modules", lambda: [module("opengeode-core"), module("geode-unknown")])
    monkeypatch.setattr(versions, "LOCK_FILE", tmp_path / "versions.lock.json")
    monkeypatch.setattr(versions, "ROOT", tmp_path)
    monkeypatch.setattr(versions, "write_lock", lambda resolved: True)
    with caplog.at_level("WARNING", logger="reference.versions"):
        assert versions.main(["--no-warnings"]) == 0
    assert caplog.records == []
    with caplog.at_level("WARNING", logger="reference.versions"):
        assert versions.main([]) == 0
    assert len(caplog.records) >= 2


def test_fetch_versions_survives_a_503(monkeypatch):
    answers = iter(
        [
            urllib.error.HTTPError("https://example.com", 503, "Backend.max_conn reached", None, None),
            io.BytesIO(json.dumps(VERSIONS).encode()),
            io.BytesIO(json.dumps(VERSIONS_WEB).encode()),
        ]
    )

    def urlopen(url, timeout):
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(download.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(download.time, "sleep", lambda delay: None)
    assert versions.fetch_versions() == (VERSIONS, VERSIONS_WEB)
