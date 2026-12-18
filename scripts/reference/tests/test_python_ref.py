import pytest

import python_ref
from versions import Module


@pytest.fixture
def venv(monkeypatch, tmp_path):
    """python_ref.install on a temporary venv, with a fake uv that records its calls and
    creates the venv as `uv venv` does."""
    venv_dir = tmp_path / "py"
    calls = []

    def run(command, check):
        calls.append(command[1:])
        if command[1] == "venv":
            (venv_dir / "bin").mkdir(parents=True)
            (venv_dir / "bin" / "python").write_text("")
            (venv_dir / "lib" / "python3.14" / "site-packages").mkdir(parents=True)
            (venv_dir / "pyvenv.cfg").write_text("")

    monkeypatch.setattr(python_ref, "VENV_DIR", venv_dir)
    monkeypatch.setattr(python_ref, "uv", lambda: "uv")
    monkeypatch.setattr(python_ref.subprocess, "run", run)
    return venv_dir, calls


def test_install_creates_the_venv_then_installs_wheels_only(venv):
    venv_dir, calls = venv
    site_packages = python_ref.install({"opengeode-core": "1.0.0"})
    assert site_packages == venv_dir / "lib" / "python3.14" / "site-packages"
    assert [call[0] for call in calls] == ["venv", "pip"]
    assert "--no-build" in calls[1]
    assert calls[1][-1] == "opengeode-core==1.0.0"


def test_install_reuses_a_working_venv(venv):
    venv_dir, calls = venv
    python_ref.install({"opengeode-core": "1.0.0"})
    calls.clear()
    python_ref.install({"opengeode-core": "1.1.0"})
    assert [call[0] for call in calls] == ["pip"]


def test_install_recreates_a_venv_whose_interpreter_is_gone(venv, tmp_path):
    # A venv restored from a cache made on another runner image: pyvenv.cfg is there,
    # but bin/python links to an interpreter that this machine does not have
    venv_dir, calls = venv
    (venv_dir / "bin").mkdir(parents=True)
    (venv_dir / "bin" / "python").symlink_to(tmp_path / "gone" / "python3.14")
    (venv_dir / "lib" / "python3.13" / "site-packages").mkdir(parents=True)
    (venv_dir / "pyvenv.cfg").write_text("")
    site_packages = python_ref.install({"opengeode-core": "1.0.0"})
    assert [call[0] for call in calls] == ["venv", "pip"]
    assert site_packages == venv_dir / "lib" / "python3.14" / "site-packages"
    assert not (venv_dir / "lib" / "python3.13").exists()


def test_page_titles_name_the_language_package_and_version():
    opengeode = Module("opengeode-core", "opengeode", "OpenGeode", "open-source")
    header = python_ref.page_header(opengeode, "20.8.0", "mesh", "12 classes")
    assert header.startswith(
        "---\n"
        'title: "OpenGeode mesh — Python API (opengeode-core 20.8.0)"\n'
        'description: "Python API of the mesh submodule of opengeode-core 20.8.0 (import opengeode): 12 classes"\n'
        "---\n\n# OpenGeode: mesh\n\nGenerated from opengeode-core 20.8.0: "
    )
    vease = Module("vease", "vease", "Vease", "vease")
    header = python_ref.page_header(vease, "4.4.0", summary="Drive the Vease app from Python.")
    assert 'title: "Vease Python client (vease 4.4.0)"' in header
    assert 'description: "Python API of vease 4.4.0 (import vease): Drive the Vease app from Python."' in header
    assert "\n# Vease Python client\n" in header
