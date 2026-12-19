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


def test_the_cpp_project_guide_includes_the_generated_table():
    """guides/cpp-project.md has no table of its own: it includes the one of
    cmake-targets.yml (scripts/cmake-targets-table.mjs)."""
    text = (check_guides.GUIDES_DIR / "cpp-project.md").read_text(encoding="utf-8")
    assert "<!--@include: ./_partials/cmake-targets.md-->" in text
    assert "| `geode/" not in text


def test_the_targets_table_is_complete_and_longest_folder_first():
    targets = check_guides.load_cmake_targets()
    assert len(targets) == len({target.headers for target in targets}) == 16
    lengths = [len(target.headers) for target in targets]
    assert lengths == sorted(lengths, reverse=True)
    for target in targets:
        assert target.target.startswith(f"{target.package}::")
        assert target.library.startswith("geode::OpenGeode") and target.library.endswith("Library")
    assert check_guides.CMAKE_TARGETS[0] == (targets[0].headers, targets[0].package, targets[0].target)


def test_check_targets_reference():
    targets = check_guides.load_cmake_targets()
    index = {target.library: {"kind": "class"} for target in targets}
    headers = {f"geode/{target.headers}/common.hpp" for target in targets}
    assert check_guides.check_targets_reference(index, headers) == []
    del index["geode::OpenGeodeMeshLibrary"]
    headers.discard("geode/io/time_series/common.hpp")
    assert sorted(check_guides.check_targets_reference(index, headers)) == [
        "cmake-targets.yml: geode::OpenGeodeMeshLibrary is not a class of the C++ reference",
        "cmake-targets.yml: no documented header in geode/io/time_series/",
    ]


def test_check_targets_installed(tmp_path):
    def install(package, *names):
        directory = tmp_path / "lib" / "cmake" / package
        directory.mkdir(parents=True)
        for name in names:
            (directory / f"{package}_{name}_target.cmake").write_text(
                f"add_library({package}::{name} SHARED IMPORTED)\nset_target_properties({package}::{name})\n"
            )

    install("OpenGeode", "basic", "geometry", "mesh", "model", "image")
    install("OpenGeode-IO", "mesh", "model", "image", "time_series")
    assert check_guides.check_targets_installed([tmp_path]) == []
    install("OpenGeode-Inspector", "validity", "inspection", "topology")
    assert check_guides.check_targets_installed([tmp_path]) == [
        "cmake-targets.yml: the installed OpenGeode-Inspector has the target OpenGeode-Inspector::topology, not listed"
    ]
    (tmp_path / "lib/cmake/OpenGeode/OpenGeode_image_target.cmake").unlink()
    assert "cmake-targets.yml: OpenGeode::image is not a target of the installed OpenGeode" in (
        check_guides.check_targets_installed([tmp_path])
    )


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
    assert targets == ["OpenGeode::mesh", "OpenGeode-IO::mesh"]
    assert program.count("#include <geode/mesh/core/point_set.hpp>") == 1
    assert program.index("namespace mine") < program.index("int main()")
    # The blocks initialize the libraries themselves, as a reader's program does
    assert "initialize()" not in program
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


def test_the_landing_pages_of_the_reference_are_checked_too():
    assert check_guides.REFERENCE_PAGES == (
        "reference/index.md",
        "reference/cpp/index.md",
        "reference/python/index.md",
        "reference/vease/index.md",
    )
    pages = check_guides.load_pages(others=check_guides.REFERENCE_PAGES)
    names = [page.name for page in pages]
    assert names[0].startswith("guides/")
    assert names[-len(check_guides.REFERENCE_PAGES) :] == list(check_guides.REFERENCE_PAGES)
    by_name = {page.name: page for page in pages}
    assert [block.lang for block in by_name["reference/cpp/index.md"].blocks_of(check_guides.CPP_LANGS)] == ["cpp"]
    assert any(block.runs for block in by_name["reference/python/index.md"].blocks_of(check_guides.PYTHON_LANGS))
    # The Vease examples need the app: shown, not run, and the page says why
    vease = by_name["reference/vease/index.md"]
    assert all(not block.runs for block in vease.blocks_of(check_guides.PYTHON_LANGS))
    assert "do not run them" in vease.path.read_text(encoding="utf-8")


def test_program_names_are_unique_among_the_pages():
    pages = check_guides.load_pages(others=check_guides.REFERENCE_PAGES)
    names = [check_guides.program_name(page) for page in pages]
    assert len(names) == len(set(names))
    assert check_guides.program_name(Page(check_guides.GUIDES_DIR / "files.md")) == "files"
    assert check_guides.program_name(Page(check_guides.ROOT / "reference/cpp/index.md")) == "reference_cpp_index"
