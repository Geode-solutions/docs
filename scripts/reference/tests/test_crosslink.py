import crosslink

PYTHON_INDEX = {
    "opengeode.SurfaceMesh3D": {
        "name": "SurfaceMesh3D",
        "kind": "class",
        "package": "opengeode-core",
        "link": "/reference/python/opengeode-core/SurfaceMesh3D",
    },
    "opengeode.SurfaceMesh2D": {
        "name": "SurfaceMesh2D",
        "kind": "class",
        "package": "opengeode-core",
        "link": "/reference/python/opengeode-core/SurfaceMesh2D",
    },
    "opengeode.SurfaceMesh3D.create": {
        "name": "create",
        "kind": "method",
        "package": "opengeode-core",
        "link": "/reference/python/opengeode-core/SurfaceMesh3D#opengeode.SurfaceMesh3D.create",
    },
    "opengeode.BRep": {
        "name": "BRep",
        "kind": "class",
        "package": "opengeode-core",
        "link": "/reference/python/opengeode-core/BRep",
    },
    "geode_common.Metric3D": {
        "name": "Metric3D",
        "kind": "class",
        "package": "geode-common",
        "link": "/reference/python/geode-common/Metric3D",
    },
    "opengeode.Unmatched": {
        "name": "Unmatched",
        "kind": "class",
        "package": "opengeode-core",
        "link": "/reference/python/opengeode-core/Unmatched",
    },
    "opengeode.MeshFunction": {
        "name": "mesh_function",
        "kind": "function",
        "package": "opengeode-core",
        "link": "/reference/python/opengeode-core#opengeode.mesh_function",
    },
}

CPP_INDEX = {
    "geode::SurfaceMesh": {
        "name": "SurfaceMesh",
        "package": "opengeode-core",
        "link": "/reference/cpp/opengeode-core/SurfaceMesh",
    },
    "geode::BRep": {"name": "BRep", "package": "opengeode-core", "link": "/reference/cpp/opengeode-core/BRep"},
    # The same name in two packages: the one of the same package wins
    "geode::Metric": {"name": "Metric", "package": "geode-common", "link": "/reference/cpp/geode-common/Metric"},
    "geode::other::Metric": {
        "name": "Metric",
        "package": "geode-simplex",
        "link": "/reference/cpp/geode-simplex/other-Metric",
    },
    "geode::OnlyCpp": {"name": "OnlyCpp", "package": "opengeode-core", "link": "/reference/cpp/opengeode-core/OnlyCpp"},
}


def test_python_classes_match_cpp_classes_by_name_without_the_dimension():
    python_to_cpp, cpp_to_python = crosslink.match(PYTHON_INDEX, CPP_INDEX)
    assert python_to_cpp == {
        "opengeode.BRep": ["geode::BRep"],
        "opengeode.SurfaceMesh2D": ["geode::SurfaceMesh"],
        "opengeode.SurfaceMesh3D": ["geode::SurfaceMesh"],
        "geode_common.Metric3D": ["geode::Metric"],
    }
    assert cpp_to_python == {
        "geode::BRep": ["opengeode.BRep"],
        "geode::Metric": ["geode_common.Metric3D"],
        "geode::SurfaceMesh": ["opengeode.SurfaceMesh2D", "opengeode.SurfaceMesh3D"],
    }


def test_match_only_strips_a_trailing_dimension():
    python = {
        "p.Grid3DHelper": {"name": "Grid3DHelper", "kind": "class", "package": "p", "link": "/reference/python/p#p.Grid3DHelper"},
        "p.Point1D": {"name": "Point1D", "kind": "class", "package": "p", "link": "/reference/python/p#p.Point1D"},
    }
    cpp = {
        "geode::Grid": {"name": "Grid", "package": "p", "link": "/c/Grid"},
        "geode::GridHelper": {"name": "GridHelper", "package": "p", "link": "/c/GridHelper"},
        "geode::Point": {"name": "Point", "package": "p", "link": "/c/Point"},
    }
    python_to_cpp, _ = crosslink.match(python, cpp)
    assert python_to_cpp == {"p.Point1D": ["geode::Point"]}


def test_match_leaves_the_vease_client_out():
    python = {"vease.BRep": {"name": "BRep", "kind": "class", "package": "vease", "link": "/reference/vease/client#vease.BRep"}}
    assert crosslink.match(python, CPP_INDEX) == ({}, {})


def test_match_falls_back_to_another_package():
    python = {"p.Thing": {"name": "Thing", "kind": "class", "package": "p", "link": "/reference/python/p#p.Thing"}}
    cpp = {"geode::Thing": {"name": "Thing", "package": "q", "link": "/c/Thing"}}
    assert crosslink.match(python, cpp)[0] == {"p.Thing": ["geode::Thing"]}


# A page with classes within it: the nested classes of a class page
PYTHON_PAGE = """\
# OpenGeode: mesh

## Classes

### SurfaceMesh2D {#opengeode.SurfaceMesh2D}

```python
class SurfaceMesh2D
```

### SurfaceMesh3D {#opengeode.SurfaceMesh3D}

```python
class SurfaceMesh3D
```

#### create {#opengeode.SurfaceMesh3D.create}
"""

CPP_PAGE = """\
# SurfaceMesh {#geode.SurfaceMesh}

```cpp
class SurfaceMesh
```

## Methods
"""


def test_insert_line_after_a_heading_by_anchor():
    text = crosslink.insert_lines(PYTHON_PAGE, {"opengeode.SurfaceMesh3D": "C++: [`geode::SurfaceMesh`](/c)"})
    assert (
        "### SurfaceMesh3D {#opengeode.SurfaceMesh3D}\n\n"
        "C++: [`geode::SurfaceMesh`](/c) <!-- crosslink -->\n\n"
        "```python\nclass SurfaceMesh3D"
    ) in text
    assert text.count("<!-- crosslink -->") == 1


def test_insert_line_after_the_title_without_anchor():
    text = crosslink.insert_lines(CPP_PAGE, {None: "Python: [`SurfaceMesh3D`](/p)"})
    assert text.startswith(
        "# SurfaceMesh {#geode.SurfaceMesh}\n\nPython: [`SurfaceMesh3D`](/p) <!-- crosslink -->\n\n```cpp"
    )


def test_insert_line_after_a_title_written_in_html():
    page = '<h1 id="p.__Odd" tabindex="-1">__Odd</h1>\n\n```python\nclass __Odd\n```\n'
    text = crosslink.insert_lines(page, {None: "C++: x"})
    assert text.startswith('<h1 id="p.__Odd" tabindex="-1">__Odd</h1>\n\nC++: x <!-- crosslink -->\n\n```python')


def test_insert_lines_is_idempotent_and_replaces_older_lines():
    once = crosslink.insert_lines(PYTHON_PAGE, {"opengeode.SurfaceMesh3D": "C++: old"})
    twice = crosslink.insert_lines(once, {"opengeode.SurfaceMesh3D": "C++: new"})
    assert twice == crosslink.insert_lines(PYTHON_PAGE, {"opengeode.SurfaceMesh3D": "C++: new"})
    assert "old" not in twice
    assert crosslink.insert_lines(twice, {"opengeode.SurfaceMesh3D": "C++: new"}) == twice
    # No match any more: the line goes away
    assert crosslink.insert_lines(twice, {}) == PYTHON_PAGE


def test_insert_lines_skips_missing_anchors():
    assert crosslink.insert_lines(PYTHON_PAGE, {"opengeode.Missing": "C++: x"}) == PYTHON_PAGE


def test_link_lines():
    python_to_cpp, cpp_to_python = crosslink.match(PYTHON_INDEX, CPP_INDEX)
    assert crosslink.cpp_line(python_to_cpp["opengeode.SurfaceMesh3D"], CPP_INDEX) == (
        "C++: [`geode::SurfaceMesh`](/reference/cpp/opengeode-core/SurfaceMesh)"
    )
    assert crosslink.python_line(cpp_to_python["geode::SurfaceMesh"], PYTHON_INDEX) == (
        "Python: [`SurfaceMesh2D`](/reference/python/opengeode-core/SurfaceMesh2D), "
        "[`SurfaceMesh3D`](/reference/python/opengeode-core/SurfaceMesh3D)"
    )


def class_page(name: str) -> str:
    """A Python class page, as python_ref writes it."""
    return (
        f'---\ntitle: "{name} — Python API (opengeode-core 1.0.0)"\n---\n\n'
        f"# {name} {{#opengeode.{name}}}\n\n```python\nclass {name}\n```\n\n"
        f"## Methods\n\n### create {{#opengeode.{name}.create}}\n"
    )


def test_run_links_both_ways_and_is_idempotent(tmp_path):
    root = tmp_path
    (root / "reference/python/opengeode-core").mkdir(parents=True)
    (root / "reference/cpp/opengeode-core").mkdir(parents=True)
    for name in ("SurfaceMesh2D", "SurfaceMesh3D"):
        (root / f"reference/python/opengeode-core/{name}.md").write_text(class_page(name))
    (root / "reference/cpp/opengeode-core/SurfaceMesh.md").write_text(CPP_PAGE)
    python_index = {k: v for k, v in PYTHON_INDEX.items() if "SurfaceMesh" in k}
    cpp_index = {"geode::SurfaceMesh": CPP_INDEX["geode::SurfaceMesh"]}

    assert crosslink.run(python_index, cpp_index, root) == (2, 1)
    python_page = (root / "reference/python/opengeode-core/SurfaceMesh3D.md").read_text()
    cpp_page = (root / "reference/cpp/opengeode-core/SurfaceMesh.md").read_text()
    # Under the title of the class page
    assert (
        "# SurfaceMesh3D {#opengeode.SurfaceMesh3D}\n\n"
        "C++: [`geode::SurfaceMesh`](/reference/cpp/opengeode-core/SurfaceMesh) <!-- crosslink -->\n\n"
        "```python\nclass SurfaceMesh3D"
    ) in python_page
    assert python_page.count("<!-- crosslink -->") == 1
    assert cpp_page.startswith(
        "# SurfaceMesh {#geode.SurfaceMesh}\n\n"
        "Python: [`SurfaceMesh2D`](/reference/python/opengeode-core/SurfaceMesh2D), "
        "[`SurfaceMesh3D`](/reference/python/opengeode-core/SurfaceMesh3D) <!-- crosslink -->\n\n"
    )

    crosslink.run(python_index, cpp_index, root)
    assert (root / "reference/python/opengeode-core/SurfaceMesh3D.md").read_text() == python_page
    assert (root / "reference/cpp/opengeode-core/SurfaceMesh.md").read_text() == cpp_page


def test_run_skips_a_python_class_whose_page_is_gone(tmp_path):
    (tmp_path / "reference/python/opengeode-core").mkdir(parents=True)
    (tmp_path / "reference/cpp/opengeode-core").mkdir(parents=True)
    (tmp_path / "reference/python/opengeode-core/SurfaceMesh3D.md").write_text(class_page("SurfaceMesh3D"))
    (tmp_path / "reference/cpp/opengeode-core/SurfaceMesh.md").write_text(CPP_PAGE)
    python_index = {k: v for k, v in PYTHON_INDEX.items() if "SurfaceMesh" in k}
    cpp_index = {"geode::SurfaceMesh": CPP_INDEX["geode::SurfaceMesh"]}
    assert crosslink.run(python_index, cpp_index, tmp_path) == (1, 1)
    cpp_page = (tmp_path / "reference/cpp/opengeode-core/SurfaceMesh.md").read_text()
    assert "SurfaceMesh2D" not in cpp_page


def test_page_of_a_link(tmp_path):
    assert crosslink.page_of("/reference/cpp/a/B", tmp_path) == (tmp_path / "reference/cpp/a/B.md", None)
    assert crosslink.page_of("/reference/python/a/mesh#opengeode.X", tmp_path) == (
        tmp_path / "reference/python/a/mesh.md",
        "opengeode.X",
    )
