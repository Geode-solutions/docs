"""Generate the Python API reference from the released wheels.

    uv run --project scripts/reference scripts/reference/python_ref.py

1. Resolve the versions of the modules.yml packages from the Versions files, and write
   .reference-cache/versions.lock.json.
2. Install those exact versions into the venv .reference-cache/py.
3. Load each package statically with griffe, from its .pyi stubs and .py files: the
   compiled modules are never imported (a commercial one may need a license to import).
4. Write the pages, the sidebar fragments, and the symbol index
   .reference-cache/python-index.json, which the C++ reference uses for cross-links:
   - one page per package, reference/python/<package>.md (Vease: reference/vease/
     client.md): its docstring, the index of its classes, its enumerations, functions
     and constants;
   - one page per class, reference/python/<package>/<Class>.md (Vease: reference/vease/
     client/<Class>.md), named as the package exports it: opengeode.SurfaceMesh3D ->
     reference/python/opengeode-core/SurfaceMesh3D.md. Enumerations stay on the page of
     their module, nested classes on the page of their class. A class page ends with the
     members the class inherits, by base, linked to the pages of the bases.

A package re-exports its compiled modules (`opengeode_py_mesh`...) in its __init__: the
pages list the symbols the package exposes, under their public names (opengeode.X), and
there is no page for the compiled modules. A package page larger than SPLIT_BYTES is
split into one page per submodule (mesh, model...), reference/python/<package>/<sub>.md;
the overview keeps the module docstring and the symbols of the package itself. The class
pages do not move: their path does not depend on the split.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import griffe

import render
import versions
from versions import CACHE_DIR, ROOT, Module

PYTHON = "3.14"
VENV_DIR = CACHE_DIR / "py"
INDEX_FILE = CACHE_DIR / "python-index.json"
# The members each class gets from its bases, {Class.member: ..., inherited_from}
INHERITED_FILE = CACHE_DIR / "python-inherited.json"
REFERENCE_DIR = ROOT / "reference"
PYTHON_DIR = REFERENCE_DIR / "python"
VEASE_DIR = REFERENCE_DIR / "vease"
# Signatures are highlighted fences: the built page weighs about 4 times its Markdown, and
# a 250 kB page builds to about 1 MB of HTML (plus as much JavaScript). The classes have
# their own pages: a package page larger than this is split by submodule, to stay readable
# in one fetch by an AI agent.
SPLIT_BYTES = 100_000

log = logging.getLogger("reference.python")


@dataclass
class Symbol:
    """A documented symbol of a package: its public name and its griffe object(s)."""

    qualname: str
    name: str
    obj: object | None
    overloads: list = field(default_factory=list)
    section: str = ""  # page section: "" for the package exports, else the extra module
    group: str = ""  # submodule, the page of the symbol when the package page is split

    @property
    def kind(self) -> str:
        if self.overloads or isinstance(self.obj, griffe.Function):
            return "function"
        if isinstance(self.obj, griffe.Class):
            return "class"
        return "attribute"


@dataclass
class Page:
    """A generated page: where it goes, its link, its Markdown and the symbols it
    documents; its kind (package, module or class), and the class of a class page."""

    path: Path
    link: str
    markdown: str
    entries: list[dict]
    kind: str = "package"
    qualname: str = ""
    obj: object | None = None  # the griffe class of a class page


# --- install ----------------------------------------------------------------


def uv() -> str:
    """The uv executable: the one running this script, else the one on PATH."""
    found = os.environ.get("UV") or shutil.which("uv")
    if not found:
        raise RuntimeError("uv not found: run this script with `uv run`")
    return found


def install(resolved: dict[str, str]) -> Path:
    """Install the pinned packages into the venv; return its site-packages.

    The venv is recreated when its interpreter is gone: bin/python links to an
    interpreter outside the venv, which a venv copied to another machine may not have.
    Only wheels are installed (--no-build): a package without a wheel for this platform
    fails instead of running its build script."""
    python = VENV_DIR / "bin" / "python"
    if not python.exists():  # follows the link: False when its interpreter is gone
        shutil.rmtree(VENV_DIR, ignore_errors=True)
        subprocess.run([uv(), "venv", "--quiet", "--python", PYTHON, str(VENV_DIR)], check=True)
    requirements = [f"{name}=={version}" for name, version in resolved.items()]
    subprocess.run(
        [uv(), "pip", "install", "--quiet", "--no-build", "--python", str(python), *requirements],
        check=True,
    )
    (site_packages,) = VENV_DIR.glob("lib/python*/site-packages")
    return site_packages


def check_import_name(module: Module, version: str, site_packages: Path) -> None:
    """Check modules.yml's import name against the top_level.txt of the wheel."""
    dist = site_packages / f"{module.name.replace('-', '_')}-{version}.dist-info"
    top_level = dist / "top_level.txt"
    if top_level.exists():
        names = top_level.read_text().split()
    else:
        names = sorted({line.split("/")[0] for line in (dist / "RECORD").read_text().splitlines()})
    if module.import_name not in names:
        raise ValueError(f"{module.name}: import name {module.import_name!r} not in {names} (modules.yml)")


# --- collect ----------------------------------------------------------------


def group_of(path: str, import_name: str) -> str:
    """The submodule of a symbol path, compiled modules named as their package module:
    opengeode.opengeode_py_mesh.X -> mesh, opengeode.basic.load -> basic, opengeode.X -> ''."""
    module = path.rsplit(".", 1)[0]
    if module == import_name or not module.startswith(import_name + "."):
        return ""
    submodule = module[len(import_name) + 1 :].split(".")[0]
    return submodule.removeprefix(f"{import_name}_py_")


def _overloads_of(loader: griffe.GriffeLoader, path: str) -> list:
    """The overloads of a function that has no implementation (only @overload stubs)."""
    if "." not in path:
        return []
    parent_path, name = path.rsplit(".", 1)
    try:
        parent = loader.modules_collection.get_member(parent_path)
    except (KeyError, ValueError):
        return []
    return list(getattr(parent, "overloads", {}).get(name) or [])


def _final(loader: griffe.GriffeLoader, member: object) -> tuple[object | None, list]:
    """The object behind a member, following re-exports, and its overloads."""
    if member.is_alias:
        try:
            member = member.final_target
        except (griffe.AliasResolutionError, griffe.CyclicAliasError):
            path = member.target_path
            while True:  # follow the chain of aliases by hand to the overloads
                overloads = _overloads_of(loader, path)
                if overloads:
                    return None, overloads
                try:
                    target = loader.modules_collection.get_member(path)
                except (KeyError, ValueError):
                    return None, []
                if not target.is_alias:
                    return target, []
                path = target.target_path
    overloads = list(member.overloads or []) if isinstance(member, griffe.Function) else []
    return member, overloads


def collect(loader: griffe.GriffeLoader, package: griffe.Module, module: Module) -> list[Symbol]:
    """The symbols a package exposes: its __all__ (else its public names), re-exports
    resolved to their definition, modules and duplicates left out; then the symbols of
    its extra modules."""
    import_name = module.import_name
    names = list(package.exports) if package.exports is not None else list(package.members)
    names += [name for name, overloads in package.overloads.items() if overloads and name not in names]
    symbols, seen = [], set()
    for name in names:
        if name.startswith("_") and package.exports is None:
            continue
        member = package.members.get(name)
        if member is None:
            obj, overloads = None, list(package.overloads.get(name) or [])
        else:
            obj, overloads = _final(loader, member)
        if obj is None and not overloads:
            log.warning("%s.%s: cannot be resolved statically, skipped", import_name, name)
            continue
        if isinstance(obj, griffe.Module):
            continue
        path = obj.path if obj is not None else overloads[0].path
        if path in seen:
            continue
        seen.add(path)
        symbols.append(
            Symbol(
                qualname=f"{import_name}.{name}",
                name=name,
                obj=obj,
                overloads=overloads,
                group=group_of(path, import_name),
            )
        )
    for extra in module.extra_modules:
        symbols += collect_module_tree(loader.modules_collection.get_member(extra), seen)
    return symbols


def collect_module_tree(module: griffe.Module, seen: set[str]) -> list[Symbol]:
    """The public classes and functions defined in a module and its public submodules."""
    symbols = []
    for name, member in module.members.items():
        if name.startswith("_") or member.is_alias:
            continue
        if isinstance(member, griffe.Module):
            symbols += collect_module_tree(member, seen)
        elif isinstance(member, (griffe.Class, griffe.Function)) and member.path not in seen:
            seen.add(member.path)
            symbols.append(Symbol(qualname=member.path, name=name, obj=member, section=module.path))
    return symbols


# --- render -----------------------------------------------------------------

# Kind of symbol: what one and several of them are called
SYMBOL_NAMES = {"class": ("class", "classes"), "function": ("function", "functions"), "attribute": ("constant", "constants")}


def has_page(symbol: Symbol) -> bool:
    """Whether a symbol gets a page of its own: every class but the enumerations, which
    are a list of values and stay on the page of their module."""
    return symbol.kind == "class" and not render.is_enum(symbol.obj)


def class_slugs(symbols: list[Symbol], reserved: set[str]) -> dict[str, str]:
    """The page name of each class with a page: its name, unique without case among the
    classes of the package and the reserved names (its submodule pages). The classes
    the package exports come first, so that they keep their name."""
    taken = {name.lower() for name in reserved}
    slugs = {}
    for symbol in sorted((s for s in symbols if has_page(s)), key=lambda s: (bool(s.section), s.qualname)):
        slug = re.sub(r"[^A-Za-z0-9_]+", "-", symbol.name).strip("-") or "class"
        candidate, count = slug, 1
        while candidate.lower() in taken:
            count += 1
            candidate = f"{slug}-{count}"
        taken.add(candidate.lower())
        slugs[symbol.qualname] = candidate
    return slugs


def class_table(symbols: list[Symbol], class_links: dict[str, str]) -> str:
    """The index of classes with a page: name, linked, and summary."""
    rows = ["| Class | Summary |", "| --- | --- |"]
    for symbol in symbols:
        rows.append(
            f"| [`{symbol.name}`]({class_links[symbol.qualname]}) | "
            f"{render.table_cell(render.summary(symbol.obj))} |"
        )
    return "\n".join(rows)


def render_symbols(
    symbols: list[Symbol], entries: list[dict], level: int, class_links: dict[str, str]
) -> list[str]:
    """The Markdown of the symbols of a module page, sorted by name: the index of its
    classes, which have their own page, then its enumerations, functions and
    constants."""
    parts = []
    by_name = sorted(symbols, key=lambda s: s.name.lower())
    classes = [s for s in by_name if s.qualname in class_links]
    if classes:
        parts += [f"{'#' * (level - 1)} Classes", class_table(classes, class_links)]
    enums = [s for s in by_name if s.kind == "class" and s.qualname not in class_links]
    if enums:
        parts.append(f"{'#' * (level - 1)} Enumerations")
        parts += [render.render_class(s.obj, s.qualname, entries, level, types=False) for s in enums]
    functions = [s for s in by_name if s.kind == "function"]
    if functions:
        parts.append(f"{'#' * (level - 1)} Functions")
        for symbol in functions:
            extra = ""
            if symbol.overloads and symbol.obj is not None and symbol.obj.docstring:
                extra = render.docstring_to_markdown(symbol.obj.docstring.value)
            parts.append(
                render.render_function(
                    symbol.name,
                    symbol.overloads or [symbol.obj],
                    symbol.qualname,
                    entries,
                    level,
                    extra_docstring=extra,
                    types=False,
                )
            )
    constants = [s for s in by_name if s.kind == "attribute"]
    if constants:
        parts.append(f"{'#' * (level - 1)} Constants")
        parts += [
            render.render_attribute(s.obj, s.qualname, entries, level, kind="attribute", types=False)
            for s in constants
        ]
    return parts


def counts(symbols: list[Symbol]) -> str:
    """What a list of symbols holds: `12 classes, 1 function`."""
    found = []
    for kind, (one, several) in SYMBOL_NAMES.items():
        count = sum(s.kind == kind for s in symbols)
        if count:
            found.append(f"{count} {one if count == 1 else several}")
    return ", ".join(found)


def page_title(module: Module) -> str:
    """The title of the page of a package: the Vease client is not the Vease app."""
    return f"{module.title} Python client" if module.section == "vease" else module.title


def api_name(module: Module) -> str:
    return "Vease Python client" if module.section == "vease" else "Python API"


def front_matter(module: Module, version: str, subtitle: str = "", summary: str = "") -> str:
    """The title and description of a page: `OpenGeode mesh — Python API (opengeode-core
    20.8.0)`, and what the page documents."""
    name = page_title(module) + (f" {subtitle}" if subtitle else "")
    release = f"{module.name} {version}"
    title = f"{name} ({release})" if module.section == "vease" else f"{name} — Python API ({release})"
    scope = f"the {subtitle} submodule of {release}" if subtitle else release
    description = f"Python API of {scope} (import {module.import_name})"
    return render.front_matter(title, f"{description}: {summary}" if summary else f"{description}.")


def generated_from(module: Module, version: str) -> str:
    """Where a page comes from and how to get it; agents.mjs reads the install command."""
    return (
        f"Generated from {module.name} {version}: "
        f"`pip install {module.name}=={version}`, then `import {module.import_name}`."
    )


def page_header(module: Module, version: str, subtitle: str = "", summary: str = "") -> str:
    heading = f"# {page_title(module)}" + (f": {subtitle}" if subtitle else "")
    return f"{front_matter(module, version, subtitle, summary)}\n\n{heading}\n\n{generated_from(module, version)}"


def render_class_page(
    module: Module, version: str, symbol: Symbol, module_link: tuple[str, str], entries: list[dict]
) -> str:
    """The page of a class: `SurfaceMesh3D — Python API (opengeode-core 20.8.0)`, the
    module page it is listed on, then the class (render.render_class_page)."""
    release = f"{module.name} {version}"
    summary = render.summary(symbol.obj, render.DESCRIPTION_LENGTH)
    description = f"Python class {symbol.qualname} of {release}" + (f": {summary}" if summary else ".")
    module_title, link = module_link
    facts = [f"Module: [{module_title}]({link})", generated_from(module, version)]
    body = render.render_class_page(symbol.obj, symbol.qualname, entries, facts)
    title = f"{symbol.name} — {api_name(module)} ({release})"
    return f"{render.front_matter(title, description)}\n\n{body}\n"


def section_heading(section: str) -> str:
    """The heading of the symbols of an extra module, with the module as anchor."""
    return render.heading(2, f"`{section}`", render.anchor_id(section))


def render_package(
    module: Module, version: str, package: griffe.Module, symbols: list[Symbol], path: Path, link: str
) -> list[Page]:
    """The pages of a package: its page, one page per submodule when that page is
    larger than SPLIT_BYTES, then one page per class (has_page) under
    <path without .md>/<class name>.md."""
    docstring = package.docstring.value if package.docstring else ""
    body_doc = render.docstring_to_markdown(docstring, heading_level=2) if docstring.strip() else ""
    overview = [page_header(module, version, summary=render.plain_text(body_doc))]
    if body_doc:
        overview.append(body_doc)

    groups = sorted({s.group for s in symbols if s.group and not s.section})
    # The submodule names are reserved whether the page is split or not, so that a class
    # page keeps its URL when the package page crosses SPLIT_BYTES
    slugs = class_slugs(symbols, set(groups))
    class_links = {qualname: f"{link}/{slug}" for qualname, slug in slugs.items()}
    # The page each class is listed on, with its title
    module_of: dict[str, tuple[str, str]] = {}

    entries: list[dict] = []
    own = [s for s in symbols if not s.section]
    body = render_symbols(own, entries, 3, class_links)
    for section in sorted({s.section for s in symbols if s.section}):
        in_section = [s for s in symbols if s.section == section]
        body.append(section_heading(section))
        body += render_symbols(in_section, entries, 4, class_links)
        for symbol in in_section:
            module_of[symbol.qualname] = (f"`{section}`", f"{link}#{render.anchor_id(section)}")
    markdown = "\n\n".join(overview + body) + "\n"
    if len(markdown.encode()) <= SPLIT_BYTES:
        pages = [Page(path, link, markdown, entries)]
        for symbol in own:
            module_of[symbol.qualname] = (page_title(module), link)
    else:
        if any(s.section for s in symbols):
            raise NotImplementedError(f"{module.name}: splitting a page with extra modules")
        log.info("%s: %d kB, split into one page per submodule", module.name, len(markdown) // 1000)
        pages, contents = [], []
        for group in groups:
            in_group = [s for s in own if s.group == group]
            sub_link, sub_entries = f"{link}/{group}", []
            sub_markdown = "\n\n".join(
                [
                    page_header(module, version, group, counts(in_group)),
                    *render_symbols(in_group, sub_entries, 3, class_links),
                ]
            )
            pages.append(
                Page(path.with_suffix("") / f"{group}.md", sub_link, sub_markdown + "\n", sub_entries, "module")
            )
            contents.append(f"- [{group}]({sub_link}): {counts(in_group)}")
            for symbol in in_group:
                module_of[symbol.qualname] = (f"{page_title(module)}: {group}", sub_link)
        # The symbols of the package itself stay on the overview
        overview_entries: list[dict] = []
        top = [s for s in own if not s.group]
        top_level = render_symbols(top, overview_entries, 3, class_links)
        overview_markdown = "\n\n".join([*overview, "## Submodules", "\n".join(contents), *top_level]) + "\n"
        pages.insert(0, Page(path, link, overview_markdown, overview_entries))
        for symbol in top:
            module_of[symbol.qualname] = (page_title(module), link)

    for symbol in sorted((s for s in symbols if s.qualname in slugs), key=lambda s: s.qualname):
        class_entries: list[dict] = []
        markdown = render_class_page(module, version, symbol, module_of[symbol.qualname], class_entries)
        page_path = path.with_suffix("") / f"{slugs[symbol.qualname]}.md"
        pages.append(
            Page(
                page_path,
                class_links[symbol.qualname],
                markdown,
                class_entries,
                "class",
                symbol.qualname,
                symbol.obj,
            )
        )
    return pages


# --- inherited members ------------------------------------------------------

INHERITED_ANCHOR = render.INHERITED_ANCHOR
# The special methods listed with the inherited members: the protocols a class gets from
# a base (len(x), x[i], iteration...). The others (__eq__, __init__...) are left out.
INHERITED_DUNDERS = frozenset({"__call__", "__contains__", "__getitem__", "__iter__", "__len__"})


@dataclass
class ClassPage:
    """Where a class with a page is documented."""

    qualname: str
    link: str
    package: str


def class_pages(pages_of: dict[str, list[Page]]) -> dict[str, ClassPage]:
    """The classes with a page in every package, by the path of their definition (as
    griffe resolves bases: opengeode.opengeode_py_mesh.VertexSet)."""
    found = {}
    for package, pages in pages_of.items():
        for page in pages:
            if page.kind == "class":
                canonical = next(e["canonical"] for e in page.entries if e["qualname"] == page.qualname)
                found[canonical] = ClassPage(page.qualname, page.link, package)
    return found


def _is_inherited(name: str) -> bool:
    return not name.startswith("_") or name in INHERITED_DUNDERS


def inherited_section(cls: griffe.Class, package: str, pages: dict[str, ClassPage]) -> str:
    """The Inherited members section of the page of a class (inherited_members)."""
    return inherited_members(cls, package, pages)[0]


def inherited_members(cls: griffe.Class, package: str, pages: dict[str, ClassPage]) -> tuple[str, dict[str, dict]]:
    """The Inherited members section of the page of a class: one table per base with a
    page, nearest first in the method resolution order, of the members the class gets
    from it and does not redefine: name, linked to its anchor on the page of the base,
    kind and summary. Empty when the class inherits nothing documented.

    A base with a private name (a mixin) has its members shown as the class's own; a base
    without a page (enum.Enum, a class of no documented package) gets no table, but its
    members still hide the same names of farther bases, as Python resolves them.

    Also the index entries of these members, by member name: name, kind (as in the
    index: a static or class method is a method), the package and the link of the page
    of the base, and that base (inherited_from: opengeode.Corners3D)."""
    try:
        mro = cls.mro()
    except Exception as error:  # noqa: BLE001 - unresolvable bases: nothing to list
        log.warning("%s: no inherited members, its method resolution order fails: %s", cls.path, error)
        return "", {}
    hidden = set(render.class_members(cls))
    groups = []
    entries: dict[str, dict] = {}
    for base in mro:
        members = render.class_members(base)
        found = pages.get(base.path)
        if found is not None and not base.name.startswith("_"):
            rows = []
            for name in sorted(members, key=str.lower):
                member, overloads = members[name]
                kind = render.member_kind(member, overloads)
                if name in hidden or not _is_inherited(name) or kind is None:
                    continue
                link = f"{found.link}#{render.anchor_id(f'{found.qualname}.{name}')}"
                summary = render.escape_text(render.member_summary(member, overloads))
                rows.append((name, link, kind, summary))
                entries[name] = {
                    "name": name,
                    "kind": "method" if kind.endswith("method") else kind,
                    "package": found.package,
                    "link": link,
                    "inherited_from": found.qualname,
                }
            if rows:
                groups.append((base.name if found.package == package else found.qualname, found.link, rows))
        hidden |= set(members)
    intro = (
        f"The public members `{cls.name}` gets from its bases, nearest base first in the method "
        "resolution order, without those it redefines. Their documentation is on the pages of "
        "the bases."
    )
    return render.inherited_section(intro, groups), entries


def add_inherited_members(pages_of: dict[str, list[Page]]) -> dict[str, dict]:
    """Append the Inherited members section to every class page; the bases may be
    documented in another package. Return the index of these inherited members, by their
    name on the class: opengeode.BRep.nb_corners (inherited_members)."""
    pages = class_pages(pages_of)
    inherited: dict[str, dict] = {}
    for package, package_pages in pages_of.items():
        for page in package_pages:
            if page.kind != "class" or page.obj is None:
                continue
            section, entries = inherited_members(page.obj, package, pages)
            if section:
                page.markdown = f"{page.markdown.rstrip()}\n\n{section}\n"
                for name, entry in entries.items():
                    inherited.setdefault(f"{page.qualname}.{name}", entry)
    return inherited


# --- main -------------------------------------------------------------------


def clean_outputs() -> None:
    """Remove the pages of a previous run; keep the committed landing pages and the
    Vease routes (another generator writes them)."""
    for child in PYTHON_DIR.glob("*"):
        if child.name == "index.md":
            continue
        shutil.rmtree(child) if child.is_dir() else child.unlink()
    for name in ("client.md", "sidebar.json"):
        (VEASE_DIR / name).unlink(missing_ok=True)
    shutil.rmtree(VEASE_DIR / "client", ignore_errors=True)


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n")


def sidebar_item(module: Module, pages: list[Page]) -> dict:
    """A package and its submodule pages. The class pages are not in the sidebar, which
    VitePress writes into every page of the site (see cpp_ref.sidebar): the package and
    submodule pages list them."""
    item: dict = {"text": module.title, "link": pages[0].link}
    submodules = [page for page in pages if page.kind == "module"]
    if submodules:
        item["collapsed"] = True
        item["items"] = [{"text": page.path.stem, "link": page.link} for page in submodules]
    return item


# The base class of the vease.<resource> objects (vease.data, vease.style...)
VEASE_RESOURCE_BASE = "vease.resources.Resource"


def vease_sidebar(module: Module, pages: list[Page]) -> list[dict]:
    """The Vease Python client in the sidebar: the client page, the classes the package
    exports, then one item per resource, a class deriving from VEASE_RESOURCE_BASE, with
    the other classes of its module (Plane, MeshStyle...) under it. Built from the class
    pages, a new resource gets its item without any change here. The few Vease classes
    keep the sidebar small, unlike the classes of the other packages (see sidebar_item)."""
    classes = [page for page in pages if page.kind == "class"]

    def item(page: Page) -> dict:
        return {"text": item_text(page), "link": page.link}

    def module_of(page: Page) -> str:
        return page.obj.parent.path

    def is_resource(page: Page) -> bool:
        return any(getattr(base, "canonical_path", str(base)) == VEASE_RESOURCE_BASE for base in page.obj.bases)

    exported = [page for page in classes if page.qualname.rsplit(".", 1)[0] == module.import_name]
    others = [page for page in classes if page not in exported]
    resources = [page for page in others if is_resource(page)]
    resource_items = []
    for resource in sorted(resources, key=item_text):
        entry = item(resource)
        siblings = [page for page in others if page not in resources and module_of(page) == module_of(resource)]
        if siblings:
            entry["collapsed"] = True
            entry["items"] = [item(page) for page in sorted(siblings, key=item_text)]
        resource_items.append(entry)
    items = [item(page) for page in sorted(exported, key=item_text)]
    if resource_items:
        items.append({"text": "Resources", "collapsed": False, "items": resource_items})
    return [{"text": "Python client", "link": pages[0].link, "collapsed": False, "items": items}]


def item_text(page: Page) -> str:
    return page.qualname.rsplit(".", 1)[1]


def symbol_index(pages_of: dict[str, list[Page]]) -> tuple[dict[str, dict], dict[str, str]]:
    """The index of the symbols of the pages of each package, {qualname: name, kind,
    package, link}, plus the type of an attribute set to an object of a known class (the
    path of the class: vease_routes follows them from vease.Vease), and the links of their
    definitions, {canonical path: link}. A class with a page links to its page, as in the
    C++ index; the other symbols to their anchor."""
    index, links = {}, {}
    for package, pages in pages_of.items():
        for page in pages:
            for entry in page.entries:
                if entry["qualname"] == page.qualname:
                    link = page.link
                else:
                    link = f"{page.link}#{render.anchor_id(entry['qualname'])}"
                index[entry["qualname"]] = {
                    "name": entry["name"],
                    "kind": entry["kind"],
                    "package": package,
                    "link": link,
                }
                if "type" in entry:
                    index[entry["qualname"]]["type"] = entry["type"]
                links.setdefault(entry["canonical"], link)
    return index, links


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    start = time.monotonic()
    modules = versions.load_modules()
    resolved = versions.update_lock(modules)
    modules = [module for module in modules if module.name in resolved]
    site_packages = install(resolved)
    log.info("installed %d packages in %.1fs", len(resolved), time.monotonic() - start)

    loader = griffe.GriffeLoader(search_paths=[site_packages], allow_inspection=False)
    packages = {}
    for module in modules:
        check_import_name(module, resolved[module.name], site_packages)
        packages[module.name] = loader.load(module.import_name)
        for extra in module.extra_modules:
            loader.load(extra)
    loader.resolve_aliases(implicit=True, external=None)

    clean_outputs()
    pages_of: dict[str, list[Page]] = {}
    for module in modules:
        symbols = collect(loader, packages[module.name], module)
        if module.section == "vease":
            path, link = VEASE_DIR / "client.md", "/reference/vease/client"
        else:
            path, link = PYTHON_DIR / f"{module.name}.md", f"/reference/python/{module.name}"
        pages_of[module.name] = render_package(
            module, resolved[module.name], packages[module.name], symbols, path, link
        )

    # Index of every documented symbol, then the links between pages through it
    index, links = symbol_index(pages_of)
    inherited = add_inherited_members(pages_of)

    def canonicalize(path: str) -> str:
        try:
            member = loader.modules_collection.get_member(path)
            return member.final_target.path if member.is_alias else member.path
        except Exception:  # noqa: BLE001 - not a documented symbol: no link
            return path

    # The types of the signatures link to the class pages only
    class_page_links = {entry["link"] for entry in index.values() if entry["kind"] == "class"}
    type_links = {path: link for path, link in links.items() if link in class_page_links}

    def type_link(path: str) -> str | None:
        return type_links.get(path) or type_links.get(canonicalize(path))
    count, total, largest = 0, 0, (0, "")
    for module in modules:
        for page in pages_of[module.name]:
            markdown = render.resolve_links(
                page.markdown, links, canonicalize, type_link=type_link, page_link=page.link
            )
            page.path.parent.mkdir(parents=True, exist_ok=True)
            page.path.write_text(markdown)
            count += 1
            size = len(markdown.encode())
            total += size
            if page.kind == "class":
                largest = max(largest, (size, str(page.path.relative_to(ROOT))))
            else:
                log.info("%s: %d kB", page.path.relative_to(ROOT), size // 1000)
        classes = sum(page.kind == "class" for page in pages_of[module.name])
        log.info("%s: %d class pages", module.name, classes)
    if largest[1]:
        log.info("largest class page: %s, %d kB", largest[1], largest[0] // 1000)

    sections = versions.load_sections()
    write_json(
        PYTHON_DIR / "sidebar.json",
        [
            {
                "text": title,
                "collapsed": False,
                "items": [
                    sidebar_item(module, pages_of[module.name])
                    for module in modules
                    if module.section == key
                ],
            }
            for key, title in sections.items()
            if key != "vease" and any(module.section == key for module in modules)
        ],
    )
    if any(module.section == "vease" for module in modules):
        vease = next(module for module in modules if module.section == "vease")
        write_json(VEASE_DIR / "sidebar.json", vease_sidebar(vease, pages_of[vease.name]))
    write_json(INDEX_FILE, dict(sorted(index.items())))
    write_json(INHERITED_FILE, {name: entry for name, entry in sorted(inherited.items()) if name not in index})
    log.info(
        "wrote %d pages (%d kB) and %d symbols in %.1fs",
        count,
        total // 1000,
        len(index),
        time.monotonic() - start,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
