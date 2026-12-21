from pathlib import Path

import griffe
import pytest

import render


def visit(source: str, filename: str = "__init__.pyi") -> griffe.Module:
    """A module of source, in a modules collection as the loader would put it."""
    collection = griffe.ModulesCollection()
    module = griffe.visit("pkg", Path(f"pkg/{filename}"), source, modules_collection=collection)
    collection.set_member("pkg", module)
    return module


# --- anchors and headings ---------------------------------------------------


def test_anchor_id_is_the_qualified_name():
    assert render.anchor_id("opengeode.SurfaceMesh3D") == "opengeode.SurfaceMesh3D"
    assert render.anchor_id("vease.Vease.__init__") == "vease.Vease.__init__"


def test_anchor_id_replaces_characters_invalid_in_ids():
    assert render.anchor_id("a.b c<d>") == "a.b-c-d-"


def test_heading_uses_the_vitepress_anchor_syntax():
    assert render.heading(3, "SurfaceMesh3D", "opengeode.SurfaceMesh3D") == (
        "### SurfaceMesh3D {#opengeode.SurfaceMesh3D}"
    )


def test_heading_of_a_dunder_name_is_raw_html():
    # Markdown would read __init__ as bold, breaking the {#id} syntax.
    html = render.heading(4, "__init__", "pkg.Mesh.__init__")
    assert html.startswith('<h4 id="pkg.Mesh.__init__" tabindex="-1">__init__ ')
    assert 'href="#pkg.Mesh.__init__"' in html
    assert html.endswith("</h4>")


# --- escaping ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a <geode::Mesh> b", "a &lt;geode::Mesh&gt; b"),
        ("returns {{ x }}", "returns &#123;&#123; x &#125;&#125;"),
        ("chained in __cause__", r"chained in \_\_cause\_\_"),
        ("the *_array functions", r"the \*\_array functions"),
        ("> not a quote", "&gt; not a quote"),
        ("# not a heading", r"\# not a heading"),
        ("- a list item", "- a list item"),
        ("* a list item", "* a list item"),
        ("code `a<b>_c` stays", "code `a<b>_c` stays"),
        ("code `{{ x }}` is v-pre", "code <code v-pre>{{ x }}</code> is v-pre"),
        ("code `<a> {{ x }}`", "code <code v-pre>&lt;a&gt; {{ x }}</code>"),
        # Loopback URLs are examples, not links (VitePress would check them as dead links)
        ("its root, e.g. http://localhost:3000.", "its root, e.g. `http://localhost:3000`."),
        ("at http://127.0.0.1:3000/a_b", "at `http://127.0.0.1:3000/a_b`"),
        ("see https://geode-solutions.com", "see https://geode-solutions.com"),
        ("see https://x.org/a_b*c for <x>", "see https://x.org/a_b*c for &lt;x&gt;"),
    ],
)
def test_escape_text(text, expected):
    assert render.escape_text(text) == expected


# --- docstrings -------------------------------------------------------------


def test_docstring_setext_headings_become_atx_headings_at_the_given_level():
    doc = "Intro\n\nWorkflows\n=========\n\n1. Build\n--------\nText"
    md = render.docstring_to_markdown(doc, heading_level=3)
    assert "### Workflows" in md
    assert "#### 1. Build" in md
    assert "=====" not in md and "-----" not in md


def test_docstring_setext_headings_become_bold_without_heading_level():
    md = render.docstring_to_markdown("Errors\n======\nText")
    assert "**Errors**" in md
    assert "=====" not in md


def test_docstring_indented_doctest_becomes_a_python_fence():
    doc = "Example:\n\n    >>> a = 1 < 2\n    >>> a\n    True\n\nAfter <x>"
    md = render.docstring_to_markdown(doc)
    assert "```python\n>>> a = 1 < 2\n>>> a\nTrue\n```" in md
    assert "After &lt;x&gt;" in md


def test_docstring_unindented_doctest_becomes_a_python_fence():
    md = render.docstring_to_markdown("Use it:\n>>> f({{1}})\n2\n\nDone")
    assert "```python\n>>> f({{1}})\n2\n```" in md


def test_docstring_indented_text_becomes_a_text_fence():
    doc = "Errors:\n\n    DataError     the data <is> invalid\n                  really\n\nEnd"
    md = render.docstring_to_markdown(doc)
    assert "```text\nDataError     the data <is> invalid\n              really\n```" in md


def test_docstring_list_continuations_stay_prose():
    doc = "Modules:\n\n- brep: makes the meshes\n  conform <x>\n- other"
    md = render.docstring_to_markdown(doc)
    assert "- brep: makes the meshes\n  conform &lt;x&gt;\n- other" in md


def test_docstring_fences_are_kept():
    doc = "Run:\n\n```bash\npython -m vease <cmd>\n```\nEnd"
    md = render.docstring_to_markdown(doc)
    assert "```bash\npython -m vease <cmd>\n```" in md


# --- annotations and signatures -----------------------------------------------


def test_clean_annotation_folds_the_compiled_modules_into_their_package():
    assert render.clean_annotation("opengeode.opengeode_py_geometry.BoundingBox3D") == (
        "opengeode.BoundingBox3D"
    )
    assert render.clean_annotation(
        "list[geode_common.geode_common_py_core.Foo] | None"
    ) == "list[geode_common.Foo] | None"


# --- a synthetic class ------------------------------------------------------

SOURCE = '''
import typing

class Base:
    """Base class."""

class Mesh(Base):
    """A mesh <geode::Mesh> with {{ braces }}."""

    @staticmethod
    def create() -> Mesh:
        """Create a mesh."""

    def __init__(self) -> None:
        """Build an empty mesh."""

    @typing.overload
    def point(self, index: int) -> float:
        """Point by index."""

    @typing.overload
    def point(self, name: str, *, strict: bool = True) -> float:
        """Point by name."""

    @property
    def name(self) -> str:
        """The name."""

    @property
    def size(self) -> int: ...

    @size.setter
    def size(self, value: int) -> None: ...

    def _hidden(self) -> None: ...

    def __repr__(self) -> str: ...
'''


@pytest.fixture
def module(tmp_path):
    return visit(SOURCE)


def test_render_class(module):
    entries = []
    md = render.render_class(module["Mesh"], "pkg.Mesh", entries, level=3)
    md = render.resolve_links(md, {"pkg.Base": "/reference/python/pkg#pkg.Base"})

    assert "### Mesh {#pkg.Mesh}" in md
    assert "```python\nclass Mesh(Base)\n```" in md
    assert "Bases: [`Base`](/reference/python/pkg#pkg.Base)" in md
    assert "A mesh &lt;geode::Mesh&gt; with &#123;&#123; braces &#125;&#125;." in md

    assert "#### create {#pkg.Mesh.create}" in md
    assert "```python\n@staticmethod\ndef create() -> Mesh\n```" in md
    assert 'id="pkg.Mesh.__init__"' in md
    assert "def __init__() -> None" in md

    # Overloads listed together, under one heading, self left out
    assert md.count("{#pkg.Mesh.point}") == 1
    assert "def point(index: int) -> float" in md
    assert "def point(name: str, *, strict: bool = True) -> float" in md
    assert md.index("Point by index.") < md.index("Point by name.")

    assert "#### name {#pkg.Mesh.name}" in md
    assert "```python\nname: str\n```\n\nRead-only property." in md

    assert "_hidden" not in md
    assert "__repr__" not in md

    by_name = {entry["qualname"]: entry for entry in entries}
    assert by_name["pkg.Mesh"] == {
        "qualname": "pkg.Mesh",
        "canonical": "pkg.Mesh",
        "name": "Mesh",
        "kind": "class",
    }
    assert by_name["pkg.Mesh.create"]["kind"] == "method"
    assert by_name["pkg.Mesh.name"]["kind"] == "property"
    assert "```python\nsize: int\n```\n\nWritable property." in md
    assert "pkg.Mesh._hidden" not in by_name


def test_resolve_links_without_target_leaves_code(module):
    md = render.render_class(module["Mesh"], "pkg.Mesh", [], level=3)
    assert "Bases: `Base`" in render.resolve_links(md, {})


def test_render_function_lists_overloads_of_a_module_function():
    source = (
        "import typing\n"
        "@typing.overload\ndef save(a: int) -> None:\n    '''Save an int.'''\n"
        "@typing.overload\ndef save(a: str) -> None:\n    '''Save a str.'''\n"
    )
    module = visit(source)
    entries = []
    md = render.render_function("save", module.overloads["save"], "pkg.save", entries, level=3)
    assert md.count("{#pkg.save}") == 1
    assert "def save(a: int) -> None" in md and "def save(a: str) -> None" in md
    assert entries == [{"qualname": "pkg.save", "canonical": "pkg.save", "name": "save", "kind": "function"}]


def test_render_attribute_links_the_class_of_a_new_object():
    source = (
        "class Data:\n    pass\n\n"
        "class Vease:\n"
        "    def __init__(self, client):\n"
        "        self.data = Data(client)\n"
    )
    module = visit(source, "__init__.py")
    md = render.render_class(module["Vease"], "pkg.Vease", [], level=3)
    md = render.resolve_links(md, {"pkg.Data": "/reference/vease/client#pkg.Data"})
    assert "#### data {#pkg.Vease.data}" in md
    assert "Type: [`Data`](/reference/vease/client#pkg.Data)" in md


def test_render_attribute_types_the_object_that_a_function_returns_and_indexes_it():
    source = (
        "class Data:\n    pass\n\n"
        "def _make(node) -> Data:\n    return Data()\n\n"
        "class Points:\n"
        "    def __init__(self, client):\n"
        "        self.vertex = _make(self)\n"
        "        self.data = Data(client)\n"
        "        self.client = client\n"
    )
    module = visit(source, "__init__.py")
    entries = []
    md = render.render_class(module["Points"], "pkg.Points", entries, level=3)
    md = render.resolve_links(md, {"pkg.Data": "/reference/vease/client#pkg.Data"})
    vertex = md[md.index("#### vertex") :]
    assert vertex.startswith(
        "#### vertex {#pkg.Points.vertex}\n\n```python\nvertex = _make(self)\n```\n\n"
        "Type: [`Data`](/reference/vease/client#pkg.Data)"
    )
    types = {entry["name"]: entry.get("type") for entry in entries if entry["kind"] == "attribute"}
    assert types == {"client": None, "data": "pkg.Data", "vertex": "pkg.Data"}


def test_underscore_mixin_bases_show_their_members_not_their_names():
    source = (
        "class _Color:\n"
        "    def color(self, value: str) -> None:\n        '''Set the color.'''\n\n"
        "def _make(node):\n    return node\n\n"
        "class Points(_Color):\n"
        "    '''Points.'''\n"
        "    def __init__(self):\n"
        "        self.vertex = _make(self)\n"
    )
    module = visit(source, "__init__.py")
    md = render.resolve_links(render.render_class(module["Points"], "pkg.Points", [], 3), {})
    assert "#### color {#pkg.Points.color}" in md
    assert "Set the color." in md
    assert "Bases:" not in md
    # vertex is set by a function call: its type is unknown
    assert "#### vertex {#pkg.Points.vertex}" in md
    assert "Type:" not in md


def test_render_class_page_puts_the_class_in_the_title_and_its_members_by_section(module):
    entries = []
    md = render.render_class_page(module["Mesh"], "pkg.Mesh", entries, ["Module: [Pkg](/p)"])
    md = render.resolve_links(md, {"pkg.Base": "/reference/python/pkg/Base"})
    assert md.startswith("# Mesh {#pkg.Mesh}\n\n```python\nclass Mesh(Base)\n```\n\nModule: [Pkg](/p)\n\n")
    assert "Bases: [`Base`](/reference/python/pkg/Base)\n\nA mesh &lt;geode::Mesh&gt;" in md
    sections = [line for line in md.splitlines() if line.startswith("## ")]
    assert sections == ["## Constructor", "## Attributes", "## Methods"]
    assert "### create {#pkg.Mesh.create}" in md
    assert '<h3 id="pkg.Mesh.__init__"' in md
    assert entries[0] == {"qualname": "pkg.Mesh", "canonical": "pkg.Mesh", "name": "Mesh", "kind": "class"}


def test_is_enum():
    module = visit("import enum\nclass Side(enum.Enum):\n    a = 1\nclass Flags(enum.IntFlag): ...\nclass Mesh: ...\n")
    assert render.is_enum(module["Side"]) and render.is_enum(module["Flags"])
    assert not render.is_enum(module["Mesh"])


def test_summary_and_table_cell():
    module = visit('class Mesh:\n    """A mesh <of> *points* | cells.\n\n    Details."""\n')
    assert render.summary(module["Mesh"]) == "A mesh <of> *points* | cells."
    assert render.table_cell(render.summary(module["Mesh"])) == r"A mesh &lt;of&gt; \*points\* \| cells."
    assert render.summary(visit("class Bare: ...\n")["Bare"]) == ""


def test_member_kind_and_summary():
    source = (
        "class A:\n"
        "    @staticmethod\n    def s() -> None:\n        '''Static.\n\n        More.'''\n"
        "    @classmethod\n    def c(cls) -> None: ...\n"
        "    @property\n    def p(self) -> int: ...\n"
        "    def m(self) -> None: ...\n"
        "    class Inner: ...\n"
    )
    members = render.class_members(visit(source)["A"])
    kinds = {name: render.member_kind(*members[name]) for name in members}
    assert kinds == {"s": "static method", "c": "class method", "p": "property", "m": "method", "Inner": None}
    assert render.member_summary(*members["s"]) == "Static."
    assert render.member_summary(*members["m"]) == ""


def test_inherited_section_is_the_same_in_cpp_and_python():
    assert render.inherited_section("Intro.", []) == ""
    section = render.inherited_section(
        "Intro.",
        [
            ("Corners< 3 >", "/c/Corners", [("nb", "/c/Corners#geode.Corners.nb", "method", "A `a | b`\nB.")]),
            ("Corners< 3 >", "/c/Corners", [("operator|", "", "method", "")]),
        ],
    )
    assert section == (
        "## Inherited members {#inherited-members}\n\nIntro.\n\n"
        "### From [`Corners< 3 >`](/c/Corners) {#inherited-Corners-3}\n\n"
        "| Member | Kind | Description |\n| --- | --- | --- |\n"
        "| [`nb`](/c/Corners#geode.Corners.nb) | method | A `a \\| b` B. |\n\n"
        "### From [`Corners< 3 >`](/c/Corners) {#inherited-Corners-3-2}\n\n"
        "| Member | Kind | Description |\n| --- | --- | --- |\n"
        "| `operator\\|` | method |  |"
    )


def test_table_cell_of_plain_text_and_of_markdown():
    assert render.table_cell("a <b> | c\nd") == "a &lt;b&gt; \\| c d"
    assert render.table_cell("[`x | y`](/l)", markdown=True) == "[`x \\| y`](/l)"


# --- types of the signatures -------------------------------------------------


def test_the_types_paragraph_links_only_the_classes_with_a_page_once():
    types = render.types_paragraph(
        [("pkg.Mesh", "Mesh"), ("builtins.int", "int"), ("pkg.Point", "Point"), ("pkg.Mesh", "Mesh"), ("pkg.f", "f")]
    )
    markdown = f"### f\n\n```python\ndef f(m: Mesh) -> Point\n```\n\n{types}\n\nDoc."
    links = {"pkg.Mesh": "/m", "pkg.Point": "/p", "pkg.f": "/x#pkg.f"}
    type_links = {"pkg.Mesh": "/m", "pkg.Point": "/p"}
    resolved = render.resolve_links(markdown, links, type_link=type_links.get)
    assert resolved.endswith("```\n\nTypes: [`Mesh`](/m), [`Point`](/p)\n\nDoc.")
    # The page itself is not linked; without any type left, no paragraph
    assert "Types: [`Point`](/p)\n" in render.resolve_links(
        markdown, links, type_link=type_links.get, page_link="/m"
    )
    assert render.resolve_links(markdown, links, type_link={}.get) == (
        "### f\n\n```python\ndef f(m: Mesh) -> Point\n```\n\nDoc."
    )
    assert render.types_paragraph([]) == ""


def test_the_types_of_a_function_are_those_of_its_annotations():
    module = visit(
        "import other\n"
        "class Mesh: ...\n"
        "class Point: ...\n"
        "def f(mesh: list[Mesh], origin: other.Base | None = None, n: int = 1) -> dict[str, Point]: ...\n"
        "class A:\n"
        "    def g(self, point: Point) -> A: ...\n"
    )
    entries = []
    markdown = render.render_function("f", [module["f"]], "pkg.f", entries, 3)
    links = {"pkg.Mesh": "/Mesh", "pkg.Point": "/Point", "other.Base": "/Base", "pkg.A": "/A"}
    resolved = render.resolve_links(markdown, links, type_link=links.get)
    # Builtins (list, int, dict, str) resolve to no class
    assert "Types: [`Mesh`](/Mesh), [`Base`](/Base), [`Point`](/Point)" in resolved
    method = render.render_function("g", [module["A"]["g"]], "pkg.A.g", entries, 4, kind="method")
    # self is left out; the class of the page is not linked to itself
    assert "Types: [`Point`](/Point)\n" in render.resolve_links(method, links, type_link=links.get, page_link="/A") + "\n"
    # No Types line when asked for none (the functions of a module page)
    assert "Types" not in render.render_function("f", [module["f"]], "pkg.f", entries, 3, types=False)
