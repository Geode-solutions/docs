import re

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


# --- pages ------------------------------------------------------------------

from pathlib import Path  # noqa: E402

import griffe  # noqa: E402

PACKAGE_SOURCE = '''
"""A package of meshes."""
import enum

class Mesh:
    """A mesh | with a pipe <and> *stars*.

    More details."""

    def __init__(self) -> None:
        """Build a mesh."""

    def nb_vertices(self) -> int:
        """Number of vertices."""

    @property
    def name(self) -> str:
        """The name."""

    class Kind(enum.Enum):
        """Nested kind."""
        a = 1

class SurfaceMesh(Mesh):
    """A surface."""

class Side(enum.Enum):
    """A side."""
    lower = 0
    upper = 1

def load(path: str) -> Mesh:
    """Load a mesh."""

VERSION: str = "1.0.0"
'''


@pytest.fixture
def package():
    collection = griffe.ModulesCollection()
    module = griffe.visit("pkg", Path("pkg/__init__.pyi"), PACKAGE_SOURCE, modules_collection=collection)
    collection.set_member("pkg", module)
    groups = {"Mesh": "core", "SurfaceMesh": "core", "Side": "core", "load": "io", "VERSION": ""}
    symbols = [
        python_ref.Symbol(qualname=f"pkg.{name}", name=name, obj=module[name], group=group)
        for name, group in groups.items()
    ]
    return module, symbols


PKG = Module("pkg", "pkg", "Pkg", "open-source")


def render(package, tmp_path, module=PKG):
    griffe_module, symbols = package
    path = tmp_path / "reference/python/pkg.md"
    return python_ref.render_package(module, "1.0.0", griffe_module, symbols, path, "/reference/python/pkg")


def by_link(pages):
    return {page.link: page for page in pages}


def test_each_class_has_a_page_named_as_the_package_exports_it(package, tmp_path):
    pages = by_link(render(package, tmp_path))
    assert list(pages) == ["/reference/python/pkg", "/reference/python/pkg/Mesh", "/reference/python/pkg/SurfaceMesh"]
    mesh = pages["/reference/python/pkg/Mesh"]
    assert (mesh.kind, mesh.qualname) == ("class", "pkg.Mesh")
    assert mesh.path == tmp_path / "reference/python/pkg/Mesh.md"
    assert mesh.markdown.startswith(
        "---\n"
        'title: "Mesh — Python API (pkg 1.0.0)"\n'
        'description: "Python class pkg.Mesh of pkg 1.0.0: A mesh | with a pipe <and> *stars*."\n'
        "---\n\n# Mesh {#pkg.Mesh}\n\n```python\nclass Mesh\n```\n\n"
        "Module: [Pkg](/reference/python/pkg)\n\n"
        "Generated from pkg 1.0.0: `pip install pkg==1.0.0`, then `import pkg`.\n\n"
        "A mesh | with a pipe &lt;and&gt; \\*stars\\*."
    )
    # Members by section, a level below the sections
    assert mesh.markdown.index("## Constructor") < mesh.markdown.index('<h3 id="pkg.Mesh.__init__"')
    assert mesh.markdown.index("## Attributes\n\n### name {#pkg.Mesh.name}") < mesh.markdown.index(
        "## Methods\n\n### nb_vertices {#pkg.Mesh.nb_vertices}"
    )
    # A nested class stays on the page of its class
    assert "## Nested classes\n\n### Kind {#pkg.Mesh.Kind}" in mesh.markdown
    assert "Members: `a`" in mesh.markdown
    assert [entry["qualname"] for entry in mesh.entries] == [
        "pkg.Mesh",
        "pkg.Mesh.__init__",
        "pkg.Mesh.name",
        "pkg.Mesh.nb_vertices",
        "pkg.Mesh.Kind",
    ]


def test_the_package_page_indexes_its_classes_and_keeps_the_rest(package, tmp_path):
    page = by_link(render(package, tmp_path))["/reference/python/pkg"]
    assert page.kind == "package"
    markdown = page.markdown
    assert "A package of meshes." in markdown
    assert (
        "## Classes\n\n| Class | Summary |\n| --- | --- |\n"
        "| [`Mesh`](/reference/python/pkg/Mesh) | A mesh \\| with a pipe &lt;and&gt; \\*stars\\*. |\n"
        "| [`SurfaceMesh`](/reference/python/pkg/SurfaceMesh) | A surface. |"
    ) in markdown
    # Enumerations, functions and constants stay on the module page
    assert "## Enumerations\n\n### Side {#pkg.Side}" in markdown
    assert "Members: `lower`, `upper`" in markdown
    assert "## Functions\n\n### load {#pkg.load}" in markdown
    assert "## Constants\n\n### VERSION {#pkg.VERSION}" in markdown
    assert "nb_vertices" not in markdown
    assert [entry["qualname"] for entry in page.entries] == ["pkg.Side", "pkg.load", "pkg.VERSION"]


def test_a_large_package_page_is_split_by_submodule_and_the_class_pages_stay(package, tmp_path, monkeypatch):
    monkeypatch.setattr(python_ref, "SPLIT_BYTES", 100)
    pages = render(package, tmp_path)
    assert [(page.link, page.kind) for page in pages] == [
        ("/reference/python/pkg", "package"),
        ("/reference/python/pkg/core", "module"),
        ("/reference/python/pkg/io", "module"),
        ("/reference/python/pkg/Mesh", "class"),
        ("/reference/python/pkg/SurfaceMesh", "class"),
    ]
    found = by_link(pages)
    assert "## Submodules\n\n- [core](/reference/python/pkg/core): 3 classes\n- [io](/reference/python/pkg/io): 1 function" in found["/reference/python/pkg"].markdown
    assert "### VERSION {#pkg.VERSION}" in found["/reference/python/pkg"].markdown
    mesh_page = found["/reference/python/pkg/core"].markdown
    assert "| [`SurfaceMesh`](/reference/python/pkg/SurfaceMesh) | A surface. |" in mesh_page
    assert "### Side {#pkg.Side}" in mesh_page
    assert "Module: [Pkg: core](/reference/python/pkg/core)" in found["/reference/python/pkg/Mesh"].markdown
    item = python_ref.sidebar_item(PKG, pages)
    assert item["items"] == [
        {"text": "core", "link": "/reference/python/pkg/core"},
        {"text": "io", "link": "/reference/python/pkg/io"},
    ]


def test_a_class_named_as_a_submodule_keeps_its_url_whether_the_page_is_split_or_not(package, tmp_path, monkeypatch):
    griffe_module, symbols = package
    symbols = [python_ref.Symbol(s.qualname, s.name, s.obj, group="mesh" if s.group else "") for s in symbols]
    links = []
    for split_bytes in (python_ref.SPLIT_BYTES, 100):
        monkeypatch.setattr(python_ref, "SPLIT_BYTES", split_bytes)
        pages = python_ref.render_package(PKG, "1.0.0", griffe_module, symbols, tmp_path / "pkg.md", "/reference/python/pkg")
        links.append([page.link for page in pages if page.kind == "class"])
    assert links[0] == links[1] == ["/reference/python/pkg/Mesh-2", "/reference/python/pkg/SurfaceMesh"]


def test_class_slugs_are_unique_without_case_and_keep_the_exported_names():
    def symbol(qualname, section=""):
        return python_ref.Symbol(qualname=qualname, name=qualname.rsplit(".", 1)[1], obj=griffe.Class("X"), section=section)

    symbols = [symbol("pkg.extra.Mesh", "pkg.extra"), symbol("pkg.Mesh"), symbol("pkg.MESH"), symbol("pkg.Io")]
    assert python_ref.class_slugs(symbols, {"io"}) == {
        "pkg.Io": "Io-2",
        "pkg.MESH": "MESH",
        "pkg.Mesh": "Mesh-2",
        "pkg.extra.Mesh": "Mesh-3",
    }


def test_symbol_index_links_a_class_to_its_page_and_its_members_to_their_anchor(package, tmp_path):
    index, links = python_ref.symbol_index({"pkg": render(package, tmp_path)})
    assert index["pkg.Mesh"] == {"name": "Mesh", "kind": "class", "package": "pkg", "link": "/reference/python/pkg/Mesh"}
    assert index["pkg.Mesh.nb_vertices"]["link"] == "/reference/python/pkg/Mesh#pkg.Mesh.nb_vertices"
    assert index["pkg.Mesh.Kind"]["link"] == "/reference/python/pkg/Mesh#pkg.Mesh.Kind"
    assert index["pkg.Side"]["link"] == "/reference/python/pkg#pkg.Side"
    assert index["pkg.load"]["link"] == "/reference/python/pkg#pkg.load"
    assert links["pkg.SurfaceMesh"] == "/reference/python/pkg/SurfaceMesh"


def test_symbol_index_keeps_the_class_that_an_attribute_holds():
    link = "/reference/vease/client/Vease"
    entries = [
        {"qualname": "vease.Vease", "canonical": "vease.Vease", "name": "Vease", "kind": "class"},
        {
            "qualname": "vease.Vease.data",
            "canonical": "vease.Vease.data",
            "name": "data",
            "kind": "attribute",
            "type": "vease.resources.data.DataResource",
        },
    ]
    page = python_ref.Page(Path("Vease.md"), link, "", entries, kind="class", qualname="vease.Vease")
    index, _ = python_ref.symbol_index({"vease": [page]})
    assert index["vease.Vease.data"] == {
        "name": "data",
        "kind": "attribute",
        "package": "vease",
        "link": f"{link}#vease.Vease.data",
        "type": "vease.resources.data.DataResource",
    }
    assert "type" not in index["vease.Vease"]


def test_the_classes_of_an_extra_module_link_to_its_section(package, tmp_path):
    griffe_module, symbols = package
    symbols = [*symbols[:1], python_ref.Symbol("pkg.res.SurfaceMesh", "SurfaceMesh", griffe_module["SurfaceMesh"], section="pkg.res")]
    vease = Module("vease", "vease", "Vease", "vease")
    path = tmp_path / "reference/vease/client.md"
    pages = by_link(python_ref.render_package(vease, "4.4.0", griffe_module, symbols, path, "/reference/vease/client"))
    client = pages["/reference/vease/client"].markdown
    assert "## `pkg.res` {#pkg.res}\n\n### Classes\n\n| Class | Summary |" in client
    page = pages["/reference/vease/client/SurfaceMesh"]
    assert page.path == tmp_path / "reference/vease/client/SurfaceMesh.md"
    assert 'title: "SurfaceMesh — Vease Python client (vease 4.4.0)"' in page.markdown
    assert "Module: [`pkg.res`](/reference/vease/client#pkg.res)" in page.markdown


VEASE_SOURCES = {
    "__init__.py": 'from .client import Vease, VeaseError\n__all__ = ["Vease", "VeaseError"]\n',
    "client.py": "class Vease:\n    pass\n\nclass VeaseError(RuntimeError):\n    pass\n",
    "resources/__init__.py": "class Resource:\n    pass\n",
    "resources/data.py": "from . import Resource\n\nclass DataResource(Resource):\n    pass\n",
    "resources/style.py": (
        "from . import Resource\n\n"
        "class _Node(Resource):\n    pass\n\n"
        "class MeshStyle(_Node):\n    pass\n\n"
        "class ImageStyle(_Node):\n    pass\n\n"
        "class StyleResource(Resource):\n    pass\n"
    ),
}


def test_the_vease_sidebar_lists_the_exported_classes_then_each_resource_with_its_module(tmp_path):
    for name, source in VEASE_SOURCES.items():
        (tmp_path / "vease" / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "vease" / name).write_text(source)
    loader = griffe.GriffeLoader(search_paths=[tmp_path], allow_inspection=False)
    package = loader.load("vease")
    loader.resolve_aliases(implicit=True, external=None)
    vease = Module("vease", "vease", "Vease", "vease", extra_modules=("vease.resources",))
    symbols = python_ref.collect(loader, package, vease)
    pages = python_ref.render_package(vease, "4.4.0", package, symbols, tmp_path / "client.md", "/reference/vease/client")
    link = "/reference/vease/client"
    assert python_ref.vease_sidebar(vease, pages) == [
        {
            "text": "Python client",
            "link": link,
            "collapsed": False,
            "items": [
                {"text": "Vease", "link": f"{link}/Vease"},
                {"text": "VeaseError", "link": f"{link}/VeaseError"},
                {
                    "text": "Resources",
                    "collapsed": False,
                    "items": [
                        {"text": "DataResource", "link": f"{link}/DataResource"},
                        {
                            "text": "StyleResource",
                            "link": f"{link}/StyleResource",
                            "collapsed": True,
                            "items": [
                                {"text": "ImageStyle", "link": f"{link}/ImageStyle"},
                                {"text": "MeshStyle", "link": f"{link}/MeshStyle"},
                            ],
                        },
                    ],
                },
            ],
        }
    ]


# --- inherited members ------------------------------------------------------

OTHER_SOURCE = '''
class Root:
    """A root of another package."""

    def root_method(self) -> None:
        """Do the root thing.

        More about it."""

    @staticmethod
    def create() -> Root:
        """Create a root."""

    @classmethod
    def build(cls) -> Root: ...

    def make(self) -> int:
        """Make, from the root."""

    def __len__(self) -> int: ...

    def __eq__(self, other: object) -> bool: ...

    def _private(self) -> None: ...
'''

INHERITING_SOURCE = '''
import enum
from other import Root

class Base(Root):
    """A base."""

    @property
    def name(self) -> str:
        """The name | of it."""

    def shared(self) -> int:
        """Base shared."""

    def make(self) -> int:
        """Make, from the base."""

class _Mixin:
    def mixed(self) -> None: ...

class Mesh(Base, _Mixin):
    """A mesh."""

    def shared(self) -> int:
        """Own shared."""

class Lonely:
    """Nothing to inherit."""

    def alone(self) -> None: ...

class Kind(enum.Enum):
    a = 1
'''


@pytest.fixture
def inheriting(tmp_path):
    """The pages of two packages, pkg deriving from a class of other, with their
    Inherited members sections."""
    collection = griffe.ModulesCollection()
    modules = {}
    for name, source in (("other", OTHER_SOURCE), ("pkg", INHERITING_SOURCE)):
        modules[name] = griffe.visit(name, Path(f"{name}/__init__.pyi"), source, modules_collection=collection)
        collection.set_member(name, modules[name])
    pages_of = {}
    for name, exported in (("other", ["Root"]), ("pkg", ["Base", "Mesh", "Lonely", "Kind"])):
        symbols = [python_ref.Symbol(f"{name}.{e}", e, modules[name][e]) for e in exported]
        module = Module(name, name, name.title(), "open-source")
        path = tmp_path / f"reference/python/{name}.md"
        pages_of[name] = python_ref.render_package(module, "1.0.0", modules[name], symbols, path, f"/reference/python/{name}")
    inherited = python_ref.add_inherited_members(pages_of)
    markdown = {page.link: page.markdown for pages in pages_of.values() for page in pages}
    markdown["inherited"] = inherited
    return markdown


def inherited(markdown: str) -> str:
    return markdown[markdown.index("## Inherited members") :]


def test_inherited_members_by_base_nearest_first_without_overrides(inheriting):
    section = inherited(inheriting["/reference/python/pkg/Mesh"])
    assert section.startswith(
        "## Inherited members {#inherited-members}\n\n"
        "The public members `Mesh` gets from its bases, nearest base first in the method resolution order"
    )
    assert (
        "### From [`Base`](/reference/python/pkg/Base) {#inherited-Base}\n\n"
        "| Member | Kind | Description |\n| --- | --- | --- |\n"
        "| [`make`](/reference/python/pkg/Base#pkg.Base.make) | method | Make, from the base. |\n"
        "| [`name`](/reference/python/pkg/Base#pkg.Base.name) | property | The name \\| of it. |\n\n"
    ) in section
    # Mesh redefines shared; Base redefines make, which hides the make of Root
    assert "pkg.Base.shared" not in section
    assert "other.Root.make" not in section
    assert section.index("### From [`Base`]") < section.index("### From [`other.Root`]")


def test_inherited_members_of_a_base_of_another_package(inheriting):
    section = inherited(inheriting["/reference/python/pkg/Mesh"])
    root = section[section.index("### From [`other.Root`]") :]
    assert root.startswith("### From [`other.Root`](/reference/python/other/Root) {#inherited-other-Root}\n\n| Member")
    assert "| [`root_method`](/reference/python/other/Root#other.Root.root_method) | method | Do the root thing. |" in root
    assert "| [`create`](/reference/python/other/Root#other.Root.create) | static method | Create a root. |" in root
    assert "| [`build`](/reference/python/other/Root#other.Root.build) | class method |  |" in root
    # A protocol special method is inherited; the others and the private names are not
    assert "| [`__len__`](/reference/python/other/Root#other.Root.__len__) | method |  |" in root
    assert "__eq__" not in root and "_private" not in root
    # Every link names an anchor of the page of the base
    for link in re.findall(r"\]\((/reference/python/other/Root)#([^)]+)\)", root):
        page, anchor = link
        assert f'id="{anchor}"' in inheriting[page] or f"{{#{anchor}}}" in inheriting[page], anchor


def test_no_inherited_members_section_without_documented_bases(inheriting):
    # Lonely has no base; the mixin of Mesh is shown as its own members, with no group
    assert "Inherited members" not in inheriting["/reference/python/pkg/Lonely"]
    assert "Inherited members" not in inheriting["/reference/python/other/Root"]
    assert "_Mixin" not in inherited(inheriting["/reference/python/pkg/Mesh"])
    assert "### mixed {#pkg.Mesh.mixed}" in inheriting["/reference/python/pkg/Mesh"]


def test_a_failing_method_resolution_order_is_logged(caplog):
    class Broken:
        path = "pkg.Broken"

        def mro(self):
            raise ValueError("inconsistent bases")

    assert python_ref.inherited_section(Broken(), "pkg", {}) == ""
    assert "pkg.Broken: no inherited members, its method resolution order fails: inconsistent bases" in caplog.text


def test_the_inherited_members_are_indexed_by_their_name_on_the_class(inheriting):
    inherited = inheriting["inherited"]
    assert inherited["pkg.Mesh.make"] == {
        "name": "make",
        "kind": "method",
        "package": "pkg",
        "link": "/reference/python/pkg/Base#pkg.Base.make",
        "inherited_from": "pkg.Base",
    }
    # From a base of another package; static and class methods are methods, as in the index
    assert inherited["pkg.Mesh.root_method"]["inherited_from"] == "other.Root"
    assert inherited["pkg.Mesh.root_method"]["package"] == "other"
    assert inherited["pkg.Mesh.create"]["kind"] == "method"
    assert inherited["pkg.Mesh.name"]["kind"] == "property"
    # Neither the members the class redefines nor those of its mixin
    assert "pkg.Mesh.shared" not in inherited
    assert "pkg.Mesh.mixed" not in inherited
    assert not any(name.startswith(("pkg.Lonely.", "other.Root.")) for name in inherited)
