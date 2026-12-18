"""Unit tests of formats_ref.py and formats_probe.py, on fake packages: no wheel is imported."""

import json
import sys
import types

import pytest

import formats_probe
import formats_ref
from formats_ref import Row
from versions import Module

EXPORTS = {
    "BRep": "opengeode.BRep",
    "PointSet3D": "opengeode.PointSet3D",
    "TriangulatedSurface3D": "opengeode.TriangulatedSurface3D",
}
LINKS = {"opengeode.BRep": "/reference/python/opengeode-core/model#opengeode.BRep"}


def formats(**types_):
    """{type: {"input": set, "output": set}} from type=(inputs, outputs)."""
    return {name: {"input": set(inputs), "output": set(outputs)} for name, (inputs, outputs) in types_.items()}


def probe(loaded, **types_):
    return {
        "formats": {name: {"input": sorted(i), "output": sorted(o)} for name, (i, o) in types_.items()},
        "loaded": loaded,
        "exports": {},
        "version": "1.0.0",
    }


# --- own formats ---------------------------------------------------------------


def test_a_package_owns_the_formats_it_adds_to_its_dependencies():
    probes = {
        "opengeode": probe(["opengeode"], BRep=(["og_brep"], ["og_brep"])),
        "opengeode_io": probe(
            ["opengeode", "opengeode_io"],
            BRep=(["msh", "og_brep"], ["msh", "og_brep", "vtm"]),
            PointSet3D=(["csv"], []),
        ),
        "opengeode_inspector": probe(["opengeode", "opengeode_inspector"], BRep=(["og_brep"], ["og_brep"])),
    }
    owned = formats_ref.own_formats(probes)
    assert owned["opengeode"] == formats(BRep=(["og_brep"], ["og_brep"]))
    assert owned["opengeode_io"] == formats(BRep=(["msh"], ["msh", "vtm"]), PointSet3D=(["csv"], []))
    assert owned["opengeode_inspector"] == {}


def test_formats_of_a_dependency_imported_through_another_one_are_not_owned():
    probes = {
        "opengeode": probe(["opengeode"]),
        "opengeode_io": probe(["opengeode", "opengeode_io"], BRep=(["msh"], [])),
        "geosciencesio": probe(["opengeode", "opengeode_io", "geosciencesio"], BRep=(["msh"], ["ml"])),
    }
    assert formats_ref.own_formats(probes)["geosciencesio"] == formats(BRep=([], ["ml"]))


def test_extensions_of_lists_the_types_and_directions_of_each_extension():
    by_extension = formats_ref.extensions_of(formats(BRep=(["msh"], ["msh", "vtm"]), Section=([], ["vtm"])))
    assert by_extension == {"msh": {"BRep": {"input", "output"}}, "vtm": {"BRep": {"output"}, "Section": {"output"}}}


# --- notes ---------------------------------------------------------------------


def test_a_text_note_applies_to_any_direction_and_spaces_are_collapsed():
    notes = formats_ref.parse_notes({"io": {"csv": {"PointSet3D": "a  settings\n file"}}})
    assert notes == {"io": {"csv": {"PointSet3D": {"*": "a settings file"}}}}


def test_a_note_by_direction_is_kept_by_direction():
    notes = formats_ref.parse_notes({"io": {"vti": {"*": {"input": "ascii", "output": "binary"}}}})
    assert notes == {"io": {"vti": {"*": {"input": "ascii", "output": "binary"}}}}


@pytest.mark.parametrize(
    "data",
    [
        {"io": {".csv": {"PointSet3D": "note"}}},
        {"io": {"csv": {"PointSet3D": {"read": "note"}}}},
        {"io": {"csv": {"PointSet3D": {"input": ""}}}},
        {"io": {"csv": ["PointSet3D"]}},
        {"io": ["csv"]},
    ],
)
def test_malformed_notes_are_refused(data):
    with pytest.raises(ValueError):
        formats_ref.parse_notes(data)


def test_the_committed_notes_file_parses():
    notes = formats_ref.load_notes()
    assert "opengeode-io" in notes
    assert all(not extension.startswith(".") for package in notes.values() for extension in package)


def test_a_type_note_overrides_the_note_of_every_type_and_a_direction_the_note_of_both():
    notes = formats_ref.parse_notes(
        {"io": {"vtu": {"*": {"input": "any input", "output": "any output"}, "BRep": {"output": "brep output"}}}}
    )
    assert formats_ref.note_of(notes, "io", "vtu", "BRep", "output") == "brep output"
    assert formats_ref.note_of(notes, "io", "vtu", "BRep", "input") == "any input"
    assert formats_ref.note_of(notes, "io", "vtu", "Section", "output") == "any output"
    assert formats_ref.note_of(notes, "io", "obj", "Section", "output") == ""
    assert formats_ref.note_of(notes, "other", "vtu", "Section", "output") == ""
    both = formats_ref.parse_notes({"io": {"msh": {"BRep": "gmsh"}}})
    assert formats_ref.note_of(both, "io", "msh", "BRep", "input") == "gmsh"
    assert formats_ref.note_of(both, "io", "msh", "BRep", "output") == "gmsh"


def test_notes_of_formats_no_longer_registered_are_stale():
    registered = {"io": formats(BRep=(["msh"], ["msh", "vtm"]), Section=([], ["vtm"]), PointSet3D=(["csv"], []))}
    notes = formats_ref.parse_notes(
        {
            "io": {
                "msh": {"BRep": "fine", "Section": "no Section msh"},
                "vtm": {"*": {"output": "fine", "input": "no vtm input"}},
                "csv": {"PointSet3D": {"output": "no csv output"}},
                "gone": {"*": "no such extension"},
            },
            "undocumented": {"abc": {"*": "not checked"}},
        }
    )
    assert formats_ref.stale_notes(notes, registered) == [
        "io: .msh Section: not registered",
        "io: .vtm *: no input",
        "io: .csv PointSet3D: no output",
        "io: .gone: not registered",
    ]


def test_notes_of_registered_formats_are_not_stale():
    registered = {"io": formats(BRep=(["msh"], ["msh"]), Section=([], ["vtm"]))}
    notes = formats_ref.parse_notes({"io": {"msh": {"BRep": {"input": "a", "output": "b"}}, "vtm": {"*": "c"}}})
    assert formats_ref.stale_notes(notes, registered) == []


# --- rows ----------------------------------------------------------------------


def test_types_of_the_same_format_and_note_share_a_row_and_so_do_extensions():
    package = formats(
        PointSet3D=(["tif", "tiff"], []),
        TriangulatedSurface3D=(["stl", "tif", "tiff"], ["stl"]),
        BRep=([], ["vtm"]),
    )
    rows = formats_ref.rows_of("io", package, {})
    assert rows == [
        Row(("stl",), ("TriangulatedSurface3D",), True, True, ""),
        Row(("tif", "tiff"), ("PointSet3D", "TriangulatedSurface3D"), True, False, ""),
        Row(("vtm",), ("BRep",), False, True, ""),
    ]


def test_a_format_read_and_written_with_different_notes_gives_two_rows_input_first():
    notes = formats_ref.parse_notes({"io": {"msh": {"BRep": {"output": "v4.1"}}, "vtu": {"*": "vtk"}}})
    package = formats(BRep=(["msh"], ["msh"]), TriangulatedSurface3D=(["vtu"], ["vtu"]))
    rows = formats_ref.rows_of("io", package, notes)
    assert rows == [
        Row(("msh",), ("BRep",), True, False, ""),
        Row(("msh",), ("BRep",), False, True, "v4.1"),
        Row(("vtu",), ("TriangulatedSurface3D",), True, True, "vtk"),
    ]


def test_only_extensions_next_to_each_other_share_a_row():
    package = formats(
        PolygonalSurface3D=(["dxf", "obj", "ply"], ["dxf", "obj", "ply"]),
        BRep=(["msh"], []),
    )
    rows = formats_ref.rows_of("io", package, {})
    assert [row.extensions for row in rows] == [("dxf",), ("msh",), ("obj", "ply")]
    assert rows[0] == Row(("dxf",), ("PolygonalSurface3D",), True, True, "")


def test_types_keep_the_order_of_the_registration():
    package = formats(TriangulatedSurface3D=([], ["vtp"]), PointSet3D=([], ["vtp"]))
    (row,) = formats_ref.rows_of("io", package, {})
    assert row.types == ("TriangulatedSurface3D", "PointSet3D")


# --- render --------------------------------------------------------------------


def test_type_cells_link_to_the_python_reference_when_documented():
    assert formats_ref.type_cell("BRep", EXPORTS, LINKS) == f"[`BRep`]({LINKS['opengeode.BRep']})"
    assert formats_ref.type_cell("PointSet3D", EXPORTS, LINKS) == "`PointSet3D`"
    assert formats_ref.type_cell("Unknown", EXPORTS, LINKS) == "`Unknown`"


def test_a_time_series_factory_reads_as_the_time_series_of_its_type():
    assert formats_ref.type_cell("BRepTimeSeries", EXPORTS, LINKS) == f"[`BRep`]({LINKS['opengeode.BRep']}) time series"
    exports = {**EXPORTS, "ExternalTimeSeries": "opengeode.ExternalTimeSeries"}
    assert formats_ref.type_cell("ExternalTimeSeries", exports, {}) == "`ExternalTimeSeries`"


def test_a_table_has_a_notes_column_only_when_a_row_has_a_note():
    rows = [Row(("tif", "tiff"), ("PointSet3D", "BRep"), True, False, "")]
    assert formats_ref.render_table(rows, EXPORTS, {}) == (
        "| Extension | Object type | Access |\n| --- | --- | --- |\n| .tif, .tiff | `PointSet3D` `BRep` | read |"
    )
    rows.append(Row(("csv",), ("PointSet3D",), False, True, "x | y"))
    table = formats_ref.render_table(rows, EXPORTS, {})
    assert table.splitlines()[0] == "| Extension | Object type | Access | Notes |"
    assert table.splitlines()[-1] == "| .csv | `PointSet3D` | write | x \\| y |"


def test_the_access_column_says_read_write_or_both():
    assert formats_ref.access(Row(("msh",), ("BRep",), True, True, "")) == "read, write"
    assert formats_ref.access(Row(("msh",), ("BRep",), True, False, "")) == "read"
    assert formats_ref.access(Row(("msh",), ("BRep",), False, True, "")) == "write"


def test_the_page_lists_native_formats_then_the_others_by_package():
    modules = [
        Module("opengeode-core", "opengeode", "OpenGeode", "open-source"),
        Module("opengeode-io", "opengeode_io", "OpenGeode-IO", "open-source"),
        Module("opengeode-inspector", "opengeode_inspector", "OpenGeode-Inspector", "open-source"),
    ]
    resolved = {"opengeode-core": "1.0.0", "opengeode-io": "2.0.0", "opengeode-inspector": "3.0.0"}
    by_package = {
        "opengeode-core": formats(BRep=(["og_brep"], ["og_brep"])),
        "opengeode-io": formats(BRep=(["msh"], [])),
        "opengeode-inspector": {},
    }
    notes = formats_ref.parse_notes({"opengeode-io": {"msh": {"BRep": "gmsh"}}})
    page = formats_ref.render_formats(modules, resolved, by_package, notes, EXPORTS, {})
    headings = [line for line in page.splitlines() if line.startswith("#")]
    assert headings == ["## Native file formats", "### OpenGeode", "## Supported file formats", "### OpenGeode-IO"]
    assert "Registered by `opengeode-io` 2.0.0 (Python: `import opengeode_io`)." in page
    assert "| .og_brep | `BRep` | read, write |" in page
    assert "| .msh | `BRep` | read | gmsh |" in page
    assert page.startswith("<!-- Generated by scripts/reference/formats_ref.py")


# --- main ----------------------------------------------------------------------


@pytest.fixture
def generation(monkeypatch, tmp_path):
    """formats_ref.main on fake probes, lock, notes and output."""
    python = tmp_path / "py" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.touch()
    probes = {
        "opengeode": probe(["opengeode"], BRep=(["og_brep"], ["og_brep"])),
        "opengeode_io": probe(["opengeode", "opengeode_io"], BRep=(["msh", "og_brep"], ["og_brep"])),
    }
    probes["opengeode"]["exports"] = {"BRep": "opengeode.BRep"}
    lock = {"opengeode-core": "1.0.0", "opengeode-io": "1.0.0", "geode-common": "1.0.0"}
    modules = [
        Module("opengeode-core", "opengeode", "OpenGeode", "open-source"),
        Module("opengeode-io", "opengeode_io", "OpenGeode-IO", "open-source"),
        Module("geode-common", "geode_common", "Geode-Common", "commercial"),
    ]
    notes = tmp_path / "format-notes.yml"
    notes.write_text("opengeode-io:\n  msh:\n    BRep: gmsh\n")
    index = tmp_path / "python-index.json"
    index.write_text(json.dumps({"opengeode.BRep": {"link": "/brep"}}))
    calls = []

    def run_probe(python_, import_name, documented):
        calls.append((import_name, documented))
        return probes[import_name]

    monkeypatch.setattr(formats_ref.python_ref, "VENV_DIR", tmp_path / "py")
    monkeypatch.setattr(formats_ref.python_ref, "INDEX_FILE", index)
    monkeypatch.setattr(formats_ref, "run_probe", run_probe)
    monkeypatch.setattr(formats_ref.versions, "read_lock", lambda: dict(lock))
    monkeypatch.setattr(formats_ref.versions, "load_modules", lambda: modules)
    monkeypatch.setattr(formats_ref, "NOTES_FILE", notes)
    monkeypatch.setattr(formats_ref, "OUTPUT_FILE", tmp_path / "cache" / "formats.md")
    monkeypatch.setattr(formats_ref.versions, "ROOT", tmp_path)
    return types.SimpleNamespace(probes=probes, calls=calls, notes=notes, output=tmp_path / "cache" / "formats.md")


def test_main_writes_the_tables_of_the_open_source_packages(generation):
    assert formats_ref.main() == 0
    assert [import_name for import_name, _ in generation.calls] == ["opengeode", "opengeode_io"]
    assert all(documented == ["opengeode", "opengeode_io"] for _, documented in generation.calls)
    page = generation.output.read_text()
    assert "| .og_brep | [`BRep`](/brep) | read, write |" in page
    assert "| .msh | [`BRep`](/brep) | read | gmsh |" in page
    assert "Geode-Common" not in page


def test_main_fails_on_a_stale_note(generation):
    generation.notes.write_text("opengeode-io:\n  msh:\n    BRep:\n      output: gone\n")
    assert formats_ref.main() == 1
    assert not generation.output.exists()


def test_main_fails_on_notes_of_a_package_not_in_modules_yml(generation):
    generation.notes.write_text("opengeode-oi:\n  msh:\n    BRep: gmsh\n")
    assert formats_ref.main() == 1
    assert not generation.output.exists()


def test_notes_of_a_package_whose_formats_are_not_listed_are_only_warned_about(generation, caplog):
    generation.notes.write_text("geode-common:\n  abc:\n    BRep: not checked\n")
    assert formats_ref.main() == 0
    assert "geode-common: notes of a package whose formats are not listed" in caplog.text


def test_a_failed_run_removes_the_tables_of_the_previous_one(generation):
    assert formats_ref.main() == 0
    generation.probes["opengeode_io"]["version"] = "0.9.0"
    assert formats_ref.main() == 1
    assert not generation.output.exists()


def test_a_key_given_twice_in_the_notes_is_refused(tmp_path):
    notes = tmp_path / "format-notes.yml"
    notes.write_text("opengeode-io:\n  msh:\n    BRep: first\n    BRep: second\n")
    with pytest.raises(ValueError, match="format-notes.yml: line 4: duplicate key 'BRep'"):
        formats_ref.load_notes(notes)


def test_main_fails_when_the_venv_is_not_at_the_locked_versions(generation):
    generation.probes["opengeode_io"]["version"] = "0.9.0"
    assert formats_ref.main() == 1
    assert not generation.output.exists()


def test_main_fails_without_the_venv(generation, monkeypatch, tmp_path):
    monkeypatch.setattr(formats_ref.python_ref, "VENV_DIR", tmp_path / "missing")
    assert formats_ref.main() == 1


# --- probe ---------------------------------------------------------------------


@pytest.fixture
def fake_packages(monkeypatch):
    """A fake opengeode, with its generic registry, and a fake IO package exposing a
    factory of a type that is not registered."""
    BRep = type("BRep", (), {})
    Mesh = type("Mesh", (), {})
    extensions = {BRep: (["og_brep"], ["og_brep", "vtm"])}

    def input_extensions(cls):
        if cls not in extensions:
            raise TypeError(cls)
        return extensions[cls][0]

    def output_extensions(cls):
        if cls not in extensions:
            raise TypeError(cls)
        return extensions[cls][1]

    opengeode = types.ModuleType("opengeode")
    opengeode.BRep, opengeode.Mesh = BRep, Mesh
    opengeode.registered_types = lambda: [BRep, Mesh]
    opengeode.input_extensions, opengeode.output_extensions = input_extensions, output_extensions
    io = types.ModuleType("fake_io")
    io.BRepTimeSeriesInputFactory = type("F", (), {"list_creators": staticmethod(lambda: ["pvd"])})
    io.BRepInputFactory = type("F", (), {"list_creators": staticmethod(lambda: ["msh"])})
    io.NotAFactoryInputFactory = object()
    monkeypatch.setitem(sys.modules, "opengeode", opengeode)
    monkeypatch.setitem(sys.modules, "fake_io", io)
    monkeypatch.setattr(formats_probe.importlib.metadata, "packages_distributions", lambda: {"fake_io": ["fake-io"]})
    monkeypatch.setattr(formats_probe.importlib.metadata, "version", lambda name: {"fake-io": "1.2.3"}[name])


def test_the_probe_lists_the_registry_and_the_factories(fake_packages):
    result = formats_probe.probe("fake_io", ["opengeode", "fake_io", "not_imported"])
    assert result["formats"] == {
        "BRep": {"input": ["msh", "og_brep"], "output": ["og_brep", "vtm"]},
        "BRepTimeSeries": {"input": ["pvd"], "output": []},
    }
    assert result["loaded"] == ["opengeode", "fake_io"]
    assert result["exports"] == {"BRep": "opengeode.BRep"}
    assert result["version"] == "1.2.3"


def test_the_probe_writes_its_result_to_a_file(fake_packages, tmp_path):
    output = tmp_path / "probe.json"
    assert formats_probe.main([str(output), "fake_io", "opengeode", "fake_io"]) == 0
    assert json.loads(output.read_text())["loaded"] == ["opengeode", "fake_io"]
