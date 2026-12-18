"""Tests of scripts/guides/check_guides.py, the checker of the code of the guides."""

import re
import sys
from pathlib import Path

GUIDES_SCRIPTS = Path(__file__).resolve().parents[2] / "guides"
sys.path.insert(0, str(GUIDES_SCRIPTS))

import check_guides  # noqa: E402
from check_guides import Block, Page  # noqa: E402


def block(code: str, lang: str = "cpp", title: str = "", meta: frozenset[str] = frozenset()) -> Block:
    return Block(lang, meta, title, code, 1)


def test_parse_info():
    assert check_guides.parse_info("python no-run [Python]") == ("python", frozenset({"no-run"}), "Python")
    assert check_guides.parse_info("cpp [C++]") == ("cpp", frozenset(), "C++")
    assert check_guides.parse_info("cmake [CMakeLists.txt]") == ("cmake", frozenset(), "CMakeLists.txt")
    assert check_guides.parse_info("") == ("", frozenset(), "")


def test_parse_blocks():
    text = "\n".join(
        [
            "# Title",
            "```python [Python]",
            "a = 1",
            "```",
            "",
            "````md",
            "```cpp",
            "inner",
            "```",
            "````",
            "Some `inline` code ```not a fence``` here",
            "```cpp no-run [C++]",
            "int b;",
            "```",
        ]
    )
    blocks = check_guides.parse_blocks(text)
    assert [(b.lang, b.title, b.line, b.runs) for b in blocks] == [
        ("python", "Python", 2, True),
        ("md", "", 6, True),
        ("cpp", "C++", 12, False),
    ]
    assert blocks[0].code == "a = 1\n"
    assert blocks[1].code == "```cpp\ninner\n```\n"


def test_geode_names_skip_comments_and_strings():
    code = '// geode::Commented\nauto a = geode::Point3D{};\nconst char* s = "geode::InString";\n/* geode::Block */'
    assert check_guides.geode_names(code) == ["geode::Point3D"]


def test_known_name():
    index = {
        "geode::PolygonalSurface": {"kind": "class", "link": "/reference/cpp/opengeode-core/PolygonalSurface"},
        "geode::PolygonalSurface::create": {"kind": "function"},
        "geode::PolygonalSurface2D": {
            "kind": "typedef",
            "link": "/reference/cpp/opengeode-core/PolygonalSurface#geode.PolygonalSurface2D",
        },
        "geode::Logger::Level": {"kind": "enum"},
    }
    assert check_guides.known_name("geode::PolygonalSurface::create", index)
    assert check_guides.known_name("geode::PolygonalSurface2D::create", index)
    assert check_guides.known_name("geode::Logger::Level::info", index)
    assert not check_guides.known_name("geode::PolygonalSurface2D::missing", index)
    assert not check_guides.known_name("geode::Missing", index)


def test_check_cpp_symbols_accepts_what_the_page_declares(tmp_path):
    page = Page(
        check_guides.ROOT / "guides" / "example.md",
        [
            block(
                "#include <geode/mymodule/mylib/mylib_export.hpp>\n"
                "namespace geode { class MyModuleException {}; "
                "OPENGEODE_LIBRARY( mylib_api, MyModule, MyLib ); }",
                title="include/geode/mymodule/mylib/common.hpp",
            ),
            block(
                "#include <geode/mymodule/mylib/common.hpp>\n#include <geode/basic/missing.hpp>\n"
                "geode::MyModuleMyLibLibrary::initialize();\ngeode::Unknown u;"
            ),
        ],
    )
    errors = check_guides.check_cpp_symbols(page, set(), {})
    assert errors == [
        "guides/example.md:1: #include <geode/basic/missing.hpp> is not a documented header",
        "guides/example.md:1: geode::Unknown is not in the C++ reference",
    ]


def test_cmake_target():
    assert check_guides.cmake_target("geode/mesh/core/surface_mesh.hpp") == ("OpenGeode", "OpenGeode::mesh")
    assert check_guides.cmake_target("geode/inspector/validity/brep_validity.hpp") == (
        "OpenGeode-Inspector",
        "OpenGeode-Inspector::validity",
    )
    assert check_guides.cmake_target("geode/inspector/inspection/brep_inspector.hpp") == (
        "OpenGeode-Inspector",
        "OpenGeode-Inspector::inspection",
    )
    assert check_guides.cmake_target("geode/geosciences_io/model/common.hpp") == (
        "OpenGeode-GeosciencesIO",
        "OpenGeode-GeosciencesIO::model",
    )
    assert check_guides.cmake_target("other/header.hpp") is None


def test_the_targets_table_of_the_cpp_project_guide():
    """guides/cpp-project.md lists the same targets as the checker."""
    text = (check_guides.GUIDES_DIR / "cpp-project.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| `geode/([\w/]+)/\.\.\.` +\| `([\w-]+)` +\| `([\w:-]+)` +\|", text, re.MULTILINE)
    assert sorted(rows) == sorted(check_guides.CMAKE_TARGETS)


def test_is_declaration():
    assert check_guides.is_declaration("#include <x>\n// comment\ntemplate <>\nstruct A {};")
    assert check_guides.is_declaration("namespace mine\n{\n}")
    assert not check_guides.is_declaration("struct Local\n{\n};\nLocal l;")
    assert not check_guides.is_declaration("auto a = 1;")


def test_program_of():
    blocks = [
        block("#include <geode/mesh/core/point_set.hpp>\n\nauto set = geode::PointSet3D::create();"),
        block("#include <geode/io/mesh/common.hpp>\nnamespace mine\n{\n}"),
        block("#include <geode/mesh/core/point_set.hpp>\nset->nb_vertices();"),
    ]
    program, targets = check_guides.program_of(blocks)
    assert targets == ["OpenGeode::mesh", "OpenGeode-IO::mesh", "OpenGeode::model"]
    assert program.count("#include <geode/mesh/core/point_set.hpp>") == 1
    assert program.index("namespace mine") < program.index("int main()")
    assert "    geode::OpenGeodeIOMeshLibrary::initialize();" in program
    assert "    geode::OpenGeodeModelLibrary::initialize();" in program
    assert program.index("auto set") < program.index("set->nb_vertices();") < program.index("return 0;")


def test_cmake_lists():
    text = check_guides.cmake_lists("meshes", ["OpenGeode::mesh", "OpenGeode-IO::mesh", "OpenGeode::model"])
    assert text.count("find_package(OpenGeode REQUIRED CONFIG)") == 1
    assert "find_package(OpenGeode-IO REQUIRED CONFIG)" in text
    assert "target_link_libraries(meshes PRIVATE OpenGeode::mesh OpenGeode-IO::mesh OpenGeode::model)" in text


def test_is_file_title():
    assert check_guides.is_file_title("CMakeLists.txt")
    assert check_guides.is_file_title("main.cpp")
    assert check_guides.is_file_title("include/geode/mymodule/common.hpp")
    assert not check_guides.is_file_title("C++")
    assert not check_guides.is_file_title("Python")


def test_page_anchors():
    text = "# Title {#top}\n\n## Save and load in the `native` format\n\n### C++ API\n"
    assert check_guides.page_anchors(text) == {"top", "save-and-load-in-the-native-format", "c-api"}


def test_check_links(tmp_path):
    (tmp_path / "reference" / "cpp").mkdir(parents=True)
    (tmp_path / "reference" / "cpp" / "Point.md").write_text("## value {#geode.Point.value}\n")
    (tmp_path / "guides").mkdir()
    (tmp_path / "guides" / "other.md").write_text("## Compile from the sources\n")
    page_path = tmp_path / "guides" / "page.md"
    page_path.write_text(
        "## Local\n"
        "[a](/reference/cpp/Point#geode.Point.value) [b](/reference/cpp/Point#geode.Point.missing)\n"
        "[c](/guides/other#compile-from-the-sources) [d](#local) [e](#nowhere)\n"
        "[f](/reference/cpp/Missing#x) [g](https://example.com#x)\n"
    )
    page = Page(page_path)
    errors = check_guides.check_links(page, root=tmp_path)
    assert len(errors) == 3
    assert "has no anchor #geode.Point.missing" in errors[0]
    assert "has no anchor #nowhere" in errors[1]
    assert "/reference/cpp/Missing is not a page" in errors[2]
