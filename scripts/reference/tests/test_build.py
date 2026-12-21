from types import SimpleNamespace

import pytest

import build
from versions import Module

ORDER = ["python", "formats", "vease", "cpp", "crosslink"]


@pytest.fixture
def site(monkeypatch, tmp_path):
    """build.py on a temporary lock, stamp and outputs, with fake Versions files and
    generators that record their calls."""
    calls = []
    codes = {}
    argvs = []
    generators_dir = tmp_path / "generators"
    generators_dir.mkdir()
    for name in ("cpp_ref.py", "Doxyfile.in", "modules.yml", "format-notes.yml"):
        (generators_dir / name).write_text(name)
    lock = tmp_path / "versions.lock.json"
    outputs = tuple(tmp_path / f"output-{index}" for index in range(3))

    class Generator:
        def __init__(self, name):
            self.name = name

        def main(self, argv=None):
            calls.append(self.name)
            if argv is not None:
                argvs.append(argv)
            for path in outputs:
                path.touch()
            if self.name == "cpp" and "cpp" not in codes:
                (tmp_path / "cpp" / "opengeode-core").mkdir(parents=True, exist_ok=True)
            return codes.get(self.name, 0)

    resolved = {"opengeode-core": "1.0.0"}
    modules = [Module("opengeode-core", "opengeode", "OpenGeode", "open-source")]
    # A VEASE_SCHEMAS of the shell running the tests would regenerate on every run
    monkeypatch.delenv("VEASE_SCHEMAS", raising=False)
    monkeypatch.setattr(build, "LOCK_FILE", lock)
    monkeypatch.setattr(build, "STAMP_FILE", tmp_path / "reference.stamp.json")
    monkeypatch.setattr(build, "OUTPUTS", outputs)
    monkeypatch.setattr(build, "GENERATORS_DIR", generators_dir)
    monkeypatch.setattr(
        build, "GENERATORS", tuple((name, Generator(name)) for name in ORDER)
    )
    monkeypatch.setattr(build.cpp_ref, "find_doxygen", lambda: "doxygen")
    monkeypatch.setattr(build.versions, "fetch_versions", lambda: ([], []))
    monkeypatch.setattr(build.versions, "load_modules", lambda: modules)
    monkeypatch.setattr(build.cpp_ref, "CPP_DIR", tmp_path / "cpp")
    monkeypatch.setattr(build.versions, "resolve_versions", lambda modules, a, b: (dict(resolved), []))
    return SimpleNamespace(
        calls=calls,
        codes=codes,
        argvs=argvs,
        resolved=resolved,
        outputs=outputs,
        cpp=tmp_path / "cpp",
        generators=generators_dir,
    )


def test_runs_every_generator_in_order_then_skips_when_unchanged(site):
    assert build.main([]) == 0
    assert site.calls == ORDER
    site.calls.clear()
    assert build.main([]) == 0
    assert site.calls == []


def test_force_regenerates(site):
    build.main([])
    site.calls.clear()
    assert build.main(["--force"]) == 0
    assert site.calls == ORDER


def test_a_new_version_regenerates(site):
    build.main([])
    site.calls.clear()
    site.resolved["opengeode-core"] = "1.1.0"
    build.main([])
    assert site.calls == ORDER


def test_a_missing_output_regenerates(site):
    build.main([])
    site.calls.clear()
    site.outputs[1].unlink()
    build.main([])
    assert site.calls == ORDER


def test_a_failed_generator_stops_and_the_next_run_regenerates(site):
    site.codes["vease"] = 1
    assert build.main([]) == 1
    assert site.calls == ["python", "formats", "vease"]
    site.calls.clear()
    site.codes.clear()
    build.main([])
    assert site.calls == ORDER


def test_allow_cpp_failure_goes_on_but_does_not_mark_the_run_complete(site):
    site.codes["cpp"] = 1
    assert build.main([]) == 1
    site.calls.clear()
    assert build.main(["--allow-cpp-failure"]) == 0
    assert site.calls == ORDER
    site.calls.clear()
    build.main(["--allow-cpp-failure"])
    assert site.calls == ORDER


def test_a_missing_cpp_package_regenerates(site):
    build.main([])
    site.calls.clear()
    (site.cpp / "opengeode-core").rmdir()
    build.main([])
    assert site.calls == ORDER


@pytest.mark.parametrize("name", ["cpp_ref.py", "Doxyfile.in", "modules.yml", "format-notes.yml", "new_generator.py"])
def test_a_changed_generator_regenerates(site, name):
    build.main([])
    site.calls.clear()
    (site.generators / name).write_text("changed")
    build.main([])
    assert site.calls == ORDER
    site.calls.clear()
    build.main([])
    assert site.calls == []


def test_other_files_do_not_regenerate(site):
    build.main([])
    site.calls.clear()
    (site.generators / "notes.txt").write_text("unrelated")
    build.main([])
    assert site.calls == []


@pytest.mark.parametrize("argv, cpp_argv", [([], []), (["--allow-cpp-failure"], ["--allow-cpp-failure"])])
def test_only_cpp_ref_gets_allow_cpp_failure(site, argv, cpp_argv):
    build.main(argv)
    assert site.argvs == [cpp_argv]


def test_vease_schemas_regenerates_and_does_not_mark_the_run_complete(site, monkeypatch):
    build.main([])
    site.calls.clear()
    monkeypatch.setenv("VEASE_SCHEMAS", "/local/vease_schemas.json")
    build.main([])
    assert site.calls == ORDER
    site.calls.clear()
    monkeypatch.delenv("VEASE_SCHEMAS")
    build.main([])
    assert site.calls == ORDER
