"""Generate the C++ API reference from the public headers of the released packages.

    uv run --project scripts/reference scripts/reference/cpp_ref.py [--allow-cpp-failure]

1. Resolve the version and the repository of each modules.yml package from the Versions
   files (the repository names are runtime only: some are private).
2. Download the Ubuntu archive of its release with `gh`, or over HTTPS when `gh` cannot
   (not installed or not logged in: the public releases only), and extract only its
   public headers, include/geode/**, into <package dir>/include/ (see package_dir: the
   commercial packages stay out of .reference-cache). The archive is deleted right
   after. A package that cannot be fetched is skipped with a warning, and the others
   are still documented; the run then fails, unless --allow-cpp-failure is given: without
   access to the commercial releases, only the open-source ones are documented.
3. Run Doxygen (XML only, from Doxyfile.in) on a copy of these headers whose comments
   it can parse (see clean_doc_comments).
4. Render one page per class, reference/cpp/<package>/<Class>.md, the free functions of
   each namespace, one index page per package, the sidebar fragment
   reference/cpp/sidebar.json, and the symbol index .reference-cache/cpp-index.json
   (classes, their dimension aliases and members, free functions), from which
   crosslink.py links the Python and C++ classes and the site build writes symbols.json.

Pages never show file paths, only the include path of a header (geode/mesh/...hpp): the
paths of the archives and of the repositories stay out of the generated files.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import textwrap
import time
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import render
import versions
from versions import CACHE_DIR, ROOT, Module

OPEN_SOURCE = "open-source"
CPP_CACHE = CACHE_DIR / "cpp"
# The headers of the packages of any other section, and the Doxygen output made from them.
# CI saves .reference-cache to the Actions cache, which any pull request, from a fork
# included, can restore: these files never go there, and CI downloads them on every run.
COMMERCIAL_DIR = ROOT / ".reference-commercial"
INDEX_FILE = CACHE_DIR / "cpp-index.json"
# The members each class gets from its bases, {Class::member: ..., inherited_from}
INHERITED_FILE = CACHE_DIR / "cpp-inherited.json"
DOXYFILE_IN = Path(__file__).resolve().parent / "Doxyfile.in"
CPP_DIR = ROOT / "reference" / "cpp"
CPP_LINK = "/reference/cpp"

log = logging.getLogger("reference.cpp")


# --- release assets -----------------------------------------------------------------

ASSET_SUFFIXES = ("-ubuntu.tar.gz", "-ubuntu-private.tar.gz")
RELEASE_API = "https://api.github.com/repos/Geode-solutions/{repo}/releases/tags/v{version}"
DOWNLOAD_URL = "https://github.com/Geode-solutions/{repo}/releases/download/v{version}/{asset}"


def select_asset(names: list[str]) -> str | None:
    """The Ubuntu archive among the assets of a release: the public one, else the
    private one; None when there is neither."""
    for suffix in ASSET_SUFFIXES:
        found = sorted(name for name in names if name.endswith(suffix))
        if found:
            return found[0]
    return None


def header_path(name: str) -> str | None:
    """The path under include/ of a public header of an archive member
    (`<folder>/include/geode/a.hpp` -> `geode/a.hpp`), or None for any other member."""
    path = PurePosixPath(name)
    parts = path.parts
    if path.is_absolute() or ".." in parts or len(parts) < 4:
        return None
    if parts[1:3] != ("include", "geode"):
        return None
    return PurePosixPath(*parts[2:]).as_posix()


def extract_headers(tarball: Path, include_dir: Path) -> int:
    """Extract the public headers of an archive into include_dir; return their number.

    Only regular files under <folder>/include/geode/ are written, never through a link
    or outside include_dir."""
    include_dir = include_dir.resolve()
    count = 0
    with tarfile.open(tarball, "r:*") as tar:
        for member in tar:
            if not member.isfile():
                continue
            relative = header_path(member.name)
            if relative is None:
                continue
            target = (include_dir / relative).resolve()
            if not target.is_relative_to(include_dir):
                continue
            source = tar.extractfile(member)
            if source is None:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with source, target.open("wb") as out:
                shutil.copyfileobj(source, out)
            count += 1
    return count


def _gh(*args: str) -> str:
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def _gh_failure(error: Exception) -> str:
    """The first line of the error of a gh command."""
    lines = str(getattr(error, "stderr", "") or error).strip().splitlines()
    return lines[0] if lines else ""


def release_assets(repo: str, version: str) -> list[str]:
    """The asset names of the release v<version> of Geode-solutions/<repo>: with gh, else
    from the public REST API (a private repository answers 404 there)."""
    try:
        output = _gh("release", "view", f"v{version}", "-R", f"Geode-solutions/{repo}", "--json", "assets")
    except (FileNotFoundError, subprocess.CalledProcessError) as error:
        log.info("%s: gh release view failed (%s): listing the assets over HTTPS", repo, _gh_failure(error))
        with urllib.request.urlopen(RELEASE_API.format(repo=repo, version=version), timeout=60) as response:
            output = response.read()
    return [asset["name"] for asset in json.loads(output)["assets"]]


def download_asset(repo: str, version: str, asset: str, directory: Path) -> Path:
    """Download an asset of the release v<version> into directory: with gh, else over
    HTTPS."""
    target = directory / asset
    try:
        _gh("release", "download", f"v{version}", "-R", f"Geode-solutions/{repo}", "-p", asset, "-D", str(directory))
        return target
    except (FileNotFoundError, subprocess.CalledProcessError) as error:
        log.info("%s: gh release download failed (%s): downloading over HTTPS", repo, _gh_failure(error))
    url = DOWNLOAD_URL.format(repo=repo, version=version, asset=asset)
    with urllib.request.urlopen(url, timeout=300) as response, target.open("wb") as out:
        shutil.copyfileobj(response, out)
    return target


def package_dir(module: Module) -> Path:
    """The working directory of a package (headers, Doxygen output): under
    .reference-cache for an open-source package only, under COMMERCIAL_DIR for any other
    section, so that a new commercial package is kept out of the cache too."""
    return (CPP_CACHE if module.section == OPEN_SOURCE else COMMERCIAL_DIR) / module.name


def fetch_headers(name: str, repo: str, version: str, directory: Path) -> Path | None:
    """The include directory of the public headers of a package, in directory (its
    package_dir), downloaded unless it holds this version; None when the release has no
    Ubuntu archive.

    The repository and archive names are logged, never written to a file."""
    include_dir = directory / "include"
    stamp = directory / "version"
    if stamp.exists() and stamp.read_text().strip() == version and (include_dir / "geode").is_dir():
        log.info("%s %s: headers cached", name, version)
        return include_dir
    asset = select_asset(release_assets(repo, version))
    if asset is None:
        log.warning("%s: no Ubuntu archive in the release v%s of %s, skipped", name, version, repo)
        return None
    if directory.exists():
        shutil.rmtree(directory)
    directory.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory.parent, prefix="download-") as download:
        start = time.monotonic()
        tarball = download_asset(repo, version, asset, Path(download))
        count = extract_headers(tarball, include_dir)
        tarball.unlink()
    if count == 0:
        log.warning("%s: no header under include/geode in %s, skipped", name, asset)
        return None
    stamp.write_text(version + "\n")
    log.info("%s %s: %d headers from %s in %.1fs", name, version, count, asset, time.monotonic() - start)
    return include_dir


# --- Doxygen configuration ------------------------------------------------------------

_EXPORT_RE = re.compile(r"^\s*#\s*define\s+((?:open)?geode_\w+_api)\b", re.M)
_FUNCTION_MACRO_RE = re.compile(r"^\s*#\s*define\s+([A-Za-z_]\w*)\(", re.M)

# Expansions of the helper macros of OpenGeode (geode/basic/common.hpp, pimpl.hpp,
# passkey.hpp, library.hpp), which the headers of every module use. They are defined
# in the OpenGeode headers only, so they are listed here for all modules:
# - the copy/move disablers open a public section, as they do: the members after
#   them keep their access;
# - the dimension aliases become the `using SurfaceMesh3D = SurfaceMesh< 3 >` they
#   declare, which the class pages list;
# - a forward declaration declares nothing to document: Doxygen would make an empty
#   class of `template < index_t > class Class` in every module declaring it;
# - the PIMPL member is private, and a PASSKEY reserves members to a friend class (the
#   builder): both are left out, like the members taking a key (see parse_member);
# - a library declares its <Project><Library>Library class, whose initialize() is
#   the API of a module.
HELPER_MACROS = {
    "OPENGEODE_DISABLE_COPY": "OPENGEODE_DISABLE_COPY(Class)=public:",
    "OPENGEODE_DISABLE_MOVE": "OPENGEODE_DISABLE_MOVE(Class)=public:",
    "OPENGEODE_DISABLE_COPY_AND_MOVE": "OPENGEODE_DISABLE_COPY_AND_MOVE(Class)=public:",
    "OPENGEODE_TEMPLATE_ASSERT_2D_OR_3D": "OPENGEODE_TEMPLATE_ASSERT_2D_OR_3D(type)=",
    "OPENGEODE_TEMPLATE_ASSERT_1D_OR_2D_OR_3D": "OPENGEODE_TEMPLATE_ASSERT_1D_OR_2D_OR_3D(type)=",
    "OPENGEODE_TEMPLATE_ASSERT_2D": "OPENGEODE_TEMPLATE_ASSERT_2D(type)=",
    "OPENGEODE_TEMPLATE_ASSERT_3D": "OPENGEODE_TEMPLATE_ASSERT_3D(type)=",
    "ALIAS_1D": "ALIAS_1D(Class)=using Class##1D = Class< 1 >",
    "ALIAS_2D": "ALIAS_2D(Class)=using Class##2D = Class< 2 >",
    "ALIAS_3D": "ALIAS_3D(Class)=using Class##3D = Class< 3 >",
    "ALIAS_2D_AND_3D": "ALIAS_2D_AND_3D(Class)=using Class##2D = Class< 2 >; using Class##3D = Class< 3 >",
    "ALIAS_1D_AND_2D_AND_3D": (
        "ALIAS_1D_AND_2D_AND_3D(Class)=using Class##1D = Class< 1 >; "
        "using Class##2D = Class< 2 >; using Class##3D = Class< 3 >"
    ),
    "FORWARD_DECLARATION_DIMENSION_CLASS": "FORWARD_DECLARATION_DIMENSION_CLASS(Class)=",
    "FORWARD_DECLARATION_DIMENSION_STRUCT": "FORWARD_DECLARATION_DIMENSION_STRUCT(Struct)=",
    "IMPLEMENTATION_MEMBER": "IMPLEMENTATION_MEMBER(impl)=",
    "PASSKEY": "PASSKEY(Friend,Key)=",
    "OPENGEODE_LIBRARY": (
        "OPENGEODE_LIBRARY(export_api,project_name,library_name)="
        "class project_name##library_name##Library : public geode::Library "
        "{ public: static void initialize(); }; "
        "class project_name##library_name##Exception : public project_name##Exception {}"
    ),
}


def _headers(include_dir: Path) -> list[Path]:
    return sorted(path for pattern in ("*.hpp", "*.h") for path in include_dir.rglob(pattern))


def export_macros(include_dir: Path) -> list[str]:
    """The export macros (opengeode_mesh_api, geode_common_core_api...) the headers define."""
    found = set()
    for path in _headers(include_dir):
        found.update(_EXPORT_RE.findall(path.read_text(errors="replace")))
    return sorted(found)


def function_macros(include_dir: Path) -> list[str]:
    """The function-like macros the headers define."""
    found = set()
    for path in _headers(include_dir):
        found.update(_FUNCTION_MACRO_RE.findall(path.read_text(errors="replace")))
    return sorted(found)


def predefined(exports: list[str], macros: list[str]) -> list[str]:
    """PREDEFINED of Doxygen: the export macros emptied, the helper macros expanded, and
    any other function-like macro of the ecosystem emptied (a macro call left in a
    header reads as a declaration: BITSERY_INPUT_MESH_DIMENSION( PointSet );)."""
    entries = [f"{name}=" for name in sorted(set(exports))]
    entries += HELPER_MACROS.values()
    entries += [f"{name}(...)=" for name in sorted(set(macros)) if name not in HELPER_MACROS]
    return entries


def doxyfile(
    template: str, *, project: str, input_dir: str, output_dir: str, strip: str, predefined: list[str]
) -> str:
    """The Doxyfile of a module, from Doxyfile.in."""
    values = {
        "@PROJECT_NAME@": project,
        "@INPUT@": input_dir,
        "@OUTPUT_DIRECTORY@": output_dir,
        "@STRIP_FROM_PATH@": strip,
        "@PREDEFINED@": " \\\n                         ".join(f'"{entry}"' for entry in predefined),
    }
    for key, value in values.items():
        template = template.replace(key, value)
    return template


# --- header comments --------------------------------------------------------------------

_DOC_START_RE = re.compile(r"/\*[*!](?![*/])")
_STRING_RE = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'')
_COMMENT_LINE_RE = re.compile(r"^(\s*)(\*?)( *)(.*?)\s*$")
_EXTENDS_RE = re.compile(r"^[@\\]extends\b")
_EXAMPLE_RE = re.compile(r"^(?:for\s+)?example\b[^.]*$", re.I)
_COMMAND_RE = re.compile(r"^[@\\][a-z]+\b")
_CODE_RE = re.compile(r"[;{}=()<>]|//|::")
_CODE_WORDS = frozenset(
    """
    auto bool catch class const constexpr double else enum for if int namespace private
    protected public return static struct switch template throw try typename using void while
    """.split()
)


def _comment_body(line: str) -> tuple[str, int, str]:
    """The text of a line of a /*! */ block, the indentation of that text after the
    leading `*`, and the prefix to write another line of the block."""
    match = _COMMENT_LINE_RE.match(line)
    lead, star, space, body = match.groups()
    return body, len(space), f"{lead}{star or '*'} "


def _opens_doc_block(line: str) -> bool:
    """Whether a line of code opens a documentation block that it does not close: a
    `/**` or `/*!` outside string literals and `//` comments."""
    code = _STRING_RE.sub('""', line)
    found = _DOC_START_RE.search(code)
    if found is None:
        return False
    comment = code.find("//")
    if 0 <= comment < found.start():
        return False
    return "*/" not in code[found.end() :]


def _first_word(body: str) -> str:
    return body.split(maxsplit=1)[0].rstrip(":,").lower() if body else ""


def _is_sentence(body: str) -> bool:
    """A line of prose in an example: a capitalized sentence of four words or more,
    without code punctuation (`CustomType is a new type with a std::string ...`)."""
    return (
        re.match(r"[A-Z]", body) is not None
        and len(body.split()) >= 4
        and re.search(r"[;{}=()]|//", body) is None
        and _first_word(body) not in _CODE_WORDS
    )


def _is_code(body: str) -> bool:
    """A line of code in an example: code punctuation, or a C++ keyword first."""
    return _CODE_RE.search(body) is not None or _first_word(body) in _CODE_WORDS


def _example(lines: list[str], prefix: str) -> list[str]:
    """The lines of an example (after its `Example:` line) with its code in
    `\\code{.cpp}` blocks: a block ends before a sentence that follows a blank line, and
    another one starts at the next line of code."""
    out = [f"{prefix}\\code{{.cpp}}"]
    in_code, blanks = True, []
    for line in lines:
        body = _comment_body(line)[0]
        if not body:
            blanks.append(line)
            continue
        if in_code and blanks and _is_sentence(body):
            out.append(f"{prefix}\\endcode")
            in_code = False
        elif not in_code and _is_code(body):
            out += blanks
            blanks = []
            out.append(f"{prefix}\\code{{.cpp}}")
            in_code = True
        out += blanks
        blanks = []
        # Prose is written without its indentation, which Markdown would read as code
        out.append(line if in_code else f"{prefix}{body}")
    if in_code:
        out.append(f"{prefix}\\endcode")
    return out + blanks


def _clean_block(lines: list[str]) -> list[str]:
    """The lines of a documentation block after its opening line, up to its closing one;
    see clean_doc_comments."""
    out: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        closes = "*/" in line
        body, indent, prefix = _comment_body(line.split("*/", 1)[0])
        index += 1
        if _EXTENDS_RE.match(body) and not closes:
            continue
        out.append(line)
        if closes:
            break
        if not _EXAMPLE_RE.match(body):
            continue
        following = _next_text(lines, index - 1)
        if following is None or _COMMAND_RE.match(following[0]):
            continue  # nothing to wrap, or an example in its own \code block
        if not body.endswith(":") and following[1] <= indent:
            continue
        end = index
        while end < len(lines):
            rest = lines[end]
            if "*/" in rest or _COMMAND_RE.match(_comment_body(rest)[0]):
                break
            end += 1
        out += _example(lines[index:end], prefix)
        index = end
    return out


def clean_doc_comments(text: str) -> str:
    """The text of a header, its documentation blocks (/*! */ and /** */) made readable
    by Doxygen:

    - `@extends X` lines are removed: Doxygen adds X as one more base, with the template
      parameters of X (`Corners< dimension >`), next to the real base (`Corners< 3 >`);
    - an example introduced by a line `Example:`, `For example:` or `Example of ...`
      and written as plain lines, which Doxygen joins into one paragraph, gets its code
      in `\\code{.cpp}` blocks, up to the end of the comment or to the next Doxygen
      command; a sentence after a blank line stays prose (see _example).
    """
    lines = text.split("\n")
    out: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        out.append(line)
        index += 1
        if not _opens_doc_block(line):
            continue
        end = index
        while end < len(lines) and "*/" not in lines[end]:
            end += 1
        block = lines[index : end + 1]
        out += _clean_block(block)
        index = end + 1
    return "\n".join(out)


def _next_text(lines: list[str], index: int) -> tuple[str, int] | None:
    """The text and indentation of the next non-blank line of a block after index; None
    when the block ends first."""
    for rest in lines[index + 1 :]:
        before, closes, _ = rest.partition("*/")
        body, indent, _ = _comment_body(before)
        if body:
            return body, indent
        if closes:
            return None
    return None


def prepare_headers(include_dir: Path, target: Path) -> Path:
    """A copy of the geode/ headers of include_dir in target, their documentation blocks
    cleaned by clean_doc_comments; return the include directory of the copy."""
    for path in _headers(include_dir):
        relative = path.relative_to(include_dir)
        if relative.parts[0] != "geode":
            continue
        copy = target / relative
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_text(clean_doc_comments(path.read_text(errors="replace")))
    return target


def find_doxygen() -> str:
    """The doxygen executable on PATH; exit with a one-line error when there is none."""
    found = shutil.which("doxygen")
    if found is None:
        raise SystemExit("error: doxygen not found on PATH: install Doxygen (apt-get install doxygen)")
    return found


def run_doxygen(name: str, include_dir: Path, macros: list[str]) -> Path:
    """Run Doxygen on the headers of a package; return its XML directory."""
    output_dir = include_dir.parent / "doxygen"
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True)
    # Doxygen reads a copy of the headers whose comments it can parse (see
    # clean_doc_comments); its paths end in include/geode/ as the originals do
    input_dir = prepare_headers(include_dir, output_dir / "include")
    config = doxyfile(
        DOXYFILE_IN.read_text(),
        project=name,
        input_dir=str(input_dir / "geode"),
        output_dir=str(output_dir),
        strip=str(input_dir),
        predefined=predefined(export_macros(include_dir), macros),
    )
    path = output_dir / "Doxyfile"
    path.write_text(config)
    subprocess.run([find_doxygen(), str(path)], check=True, capture_output=True, text=True)
    return output_dir / "xml"


# --- Doxygen XML ----------------------------------------------------------------------

HIDDEN_SCOPES = frozenset({"internal", "detail"})
PIMPL_NAMES = frozenset({"Impl", "impl", "impl_"})
CLASS_KINDS = frozenset({"class", "struct", "union"})
# The key parameter of the members a PASSKEY reserves to a friend class (SurfaceMeshKey)
PASSKEY_RE = re.compile(r"(?:\w+::)*\w+Key")
HIDDEN_TYPE_RE = re.compile(r"\b(?:internal|detail)::")
# The tag type of the constructors building an object only to deserialize it into
# (geode/basic/growable.hpp): `SurfaceMesh( BITSERY )` is not for the users
TAG_PARAM_RE = re.compile(r"(?:geode::)?BITSERY")


@dataclass
class Param:
    type: str
    name: str = ""
    default: str = ""

    def text(self) -> str:
        text = f"{self.type} {self.name}".strip()
        return f"{text} = {self.default}" if self.default else text


@dataclass
class EnumValue:
    name: str
    initializer: str = ""
    brief: str = ""


@dataclass
class Member:
    """A public member of a class or namespace: function, typedef, enum or variable."""

    kind: str
    name: str
    qualname: str
    type: str = ""
    args: str = ""
    params: list[Param] = field(default_factory=list)
    template_params: list[str] = field(default_factory=list)
    static: bool = False
    virtual: bool = False
    explicit: bool = False
    constexpr: bool = False
    strong: bool = False
    initializer: str = ""
    definition: str = ""
    values: list[EnumValue] = field(default_factory=list)
    brief: str = ""
    detail: str = ""
    header: str = ""
    alias_of: str = ""  # typedef `X< N >` of a class of the same run: the class refid


@dataclass
class Base:
    name: str
    virtual: bool = False
    refid: str = ""


@dataclass
class CppClass:
    """A class, struct or union, or a namespace (kind "namespace")."""

    qualname: str
    name: str
    kind: str
    refid: str = ""
    template_params: list[str] = field(default_factory=list)
    bases: list[Base] = field(default_factory=list)
    include: str = ""
    brief: str = ""
    detail: str = ""
    members: list[Member] = field(default_factory=list)
    inner_classes: list[str] = field(default_factory=list)
    # The names the class declares, whatever their access: they hide the base members
    declared: set[str] = field(default_factory=set)


def split_qualname(qualname: str) -> list[str]:
    """The scopes of a qualified name, `::` inside template arguments kept."""
    parts, depth, current, index = [], 0, "", 0
    while index < len(qualname):
        char = qualname[index]
        if char == "<":
            depth += 1
        elif char == ">":
            depth -= 1
        elif depth == 0 and qualname.startswith("::", index):
            parts.append(current)
            current, index = "", index + 2
            continue
        current += char
        index += 1
    parts.append(current)
    return parts


def strip_template_args(name: str) -> str:
    """`A< B< 2 > >::C` -> `A::C`."""
    out, depth = "", 0
    for char in name:
        if char == "<":
            depth += 1
        elif char == ">":
            depth -= 1
        elif depth == 0:
            out += char
    return out.strip()


def is_public_name(qualname: str) -> bool:
    """Whether a symbol is public API: not in an internal or detail scope, not a PIMPL."""
    parts = [strip_template_args(part) for part in split_qualname(qualname)]
    return not any(part in HIDDEN_SCOPES or part in PIMPL_NAMES for part in parts)


def include_path(file: str) -> str:
    """The include path of a header (geode/mesh/a.hpp), whatever the location prefix."""
    marker = file.rfind("/include/geode/")
    if marker >= 0:
        return file[marker + len("/include/") :]
    index = file.find("geode/")
    return file[index:] if index >= 0 else PurePosixPath(file).name


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def _text(element: ET.Element | None) -> str:
    """The text of an element, <sp/> as spaces."""
    if element is None:
        return ""
    parts = [element.text or ""]
    for child in element:
        parts.append(" " if child.tag == "sp" else _text(child))
        parts.append(child.tail or "")
    return "".join(parts)


def _type_text(element: ET.Element | None) -> str:
    """A type, `T &` written `T&` as in the sources."""
    text = _normalize(_text(element)).strip()
    return re.sub(r"\s+([&*]+)(?=\s|$|,|\))", r"\1", text)


# --- descriptions ---------------------------------------------------------------------

SIMPLESECT_TITLES = {
    "return": "Returns",
    "see": "See also",
    "note": "Note",
    "warning": "Warning",
    "attention": "Attention",
    "pre": "Precondition",
    "post": "Postcondition",
    "deprecated": "Deprecated",
    "since": "Since",
    "remark": "Remark",
    "invariant": "Invariant",
    "todo": "To do",
}
PARAMETER_TITLES = {
    "param": "Parameters",
    "templateparam": "Template parameters",
    "exception": "Exceptions",
    "retval": "Return values",
}
INLINE_TAGS = frozenset(
    {"ref", "bold", "emphasis", "underline", "strike", "small", "superscript", "subscript", "center", "s", "del", "ins"}
)


def code_span(text: str) -> str:
    """Inline code, escaped for VitePress by render.escape_text."""
    text = _normalize(text).strip()
    return render.code_span(text) if text else ""


def _prose(text: str | None) -> str:
    return render.escape_text(_normalize(text)) if text else ""


def _inline(element: ET.Element) -> tuple[str, list[str]]:
    """The inline Markdown of an element and the blocks (lists, code...) inside it."""
    parts, blocks = [_prose(element.text)], []
    for child in element:
        tag = child.tag
        if tag in ("computeroutput", "formula"):
            parts.append(code_span(_text(child)))
        elif tag in INLINE_TAGS:
            text, inner = _inline(child)
            parts.append(text)
            blocks += inner
        elif tag in ("sp", "linebreak"):
            parts.append(" ")
        elif tag == "ulink":
            label, url = _normalize(_text(child)).strip(), child.get("url", "")
            parts.append(_prose(url if label in ("", url) else f"{label} ({url})"))
        elif tag in ("anchor", "indexentry"):
            pass
        else:
            blocks += _blocks(child)
        parts.append(_prose(child.tail))
    return "".join(parts), blocks


def _paragraph_blocks(para: ET.Element) -> list[str]:
    text, blocks = _inline(para)
    text = text.strip()
    return ([text] if text else []) + blocks


def _flat(element: ET.Element) -> str:
    """The Markdown of an element's paragraphs as one line (list items, parameters)."""
    pieces = []
    for child in element:
        if child.tag == "para":
            text, blocks = _inline(child)
            pieces.append(" ".join(piece for piece in [text.strip(), *blocks] if piece))
    if not pieces:
        pieces.append(_inline(element)[0].strip())
    return " ".join(piece for piece in pieces if piece)


def _blocks(element: ET.Element) -> list[str]:
    """The Markdown blocks of a block element of a description."""
    tag = element.tag
    if tag == "para":
        return _paragraph_blocks(element)
    if tag == "parameterlist":
        items = []
        for item in element.findall("parameteritem"):
            names = ", ".join(code_span(_text(name)) for name in item.iter("parametername"))
            description = _flat(item.find("parameterdescription"))
            items.append(f"- {names}: {description}" if description else f"- {names}")
        title = PARAMETER_TITLES.get(element.get("kind", ""), "Parameters")
        return [f"**{title}:**\n\n" + "\n".join(items)] if items else []
    if tag == "simplesect":
        kind = element.get("kind", "")
        title = SIMPLESECT_TITLES.get(kind, kind.capitalize())
        if kind == "par":
            title = _normalize(_text(element.find("title"))).strip() or "Note"
        body = _flat(element)
        return [f"**{_prose(title)}:** {body}".strip()] if body else []
    if tag == "xrefsect":
        title = _normalize(_text(element.find("xreftitle"))).strip()
        body = _flat(element.find("xrefdescription"))
        return [f"**{_prose(title)}:** {body}".strip()] if body else []
    if tag in ("itemizedlist", "orderedlist"):
        marker = "-" if tag == "itemizedlist" else "1."
        items = [f"{marker} {_flat(item)}" for item in element.findall("listitem")]
        return ["\n".join(items)] if items else []
    if tag == "programlisting":
        lines = [_text(line).rstrip() for line in element.findall("codeline")]
        while lines and not lines[-1]:
            lines.pop()
        return [render._fence(textwrap.dedent("\n".join(lines)), "cpp")] if lines else []
    if tag in ("verbatim", "preformatted"):
        return [render._fence(_text(element).strip("\n"), "text")]
    if tag == "table":
        rows = [
            " | ".join(_flat(entry) for entry in row.findall("entry")) for row in element.findall("row")
        ]
        return ["\n".join(f"- {row}" for row in rows if row.strip())] if rows else []
    if tag in ("heading", "title"):
        return [f"**{_prose(_normalize(_text(element)).strip())}**"]
    if tag.startswith("sect") or tag == "internal":
        if tag == "internal":
            return []
        out = []
        for child in element:
            out += _blocks(child)
        return out
    text = _prose(_normalize(_text(element))).strip()
    return [text] if text else []


def description(element: ET.Element | None) -> str:
    """The Markdown of a brief or detailed description of Doxygen."""
    if element is None:
        return ""
    blocks = []
    for child in element:
        blocks += _blocks(child)
    return "\n\n".join(block for block in blocks if block)


# --- parsing ----------------------------------------------------------------------------


def _template_params(element: ET.Element | None) -> list[str]:
    if element is None:
        return []
    return [_param(param).text() for param in element.findall("param")]


def _param(element: ET.Element) -> Param:
    name = _text(element.find("declname")) or _text(element.find("defname"))
    array = _text(element.find("array"))
    return Param(
        type=_type_text(element.find("type")),
        name=_normalize(name + array).strip(),
        default=_type_text(element.find("defval")),
    )


def _alias_target(member: ET.Element) -> str:
    """The refid of the class a typedef names with dimension arguments: `SurfaceMesh< 3 >`."""
    type_element = member.find("type")
    if type_element is None:
        return ""
    refs = [ref for ref in type_element.findall("ref") if ref.get("kindref") == "compound"]
    if len(refs) != 1 or (type_element.text or "").strip():
        return ""
    if re.fullmatch(r"\s*<\s*[\w:]+\s*>\s*", refs[0].tail or ""):
        return refs[0].get("refid", "")
    return ""


def parse_member(element: ET.Element) -> Member | None:
    """A public member of a memberdef, or None when it is not public API."""
    kind = element.get("kind", "")
    if kind not in ("function", "typedef", "enum", "variable") or element.get("prot") != "public":
        return None
    name = _text(element.find("name")).strip()
    qualname = _text(element.find("qualifiedname")).strip() or name
    args = _normalize(_text(element.find("argsstring"))).strip()
    if not name or name.startswith("~") or name in PIMPL_NAMES or not is_public_name(qualname):
        return None
    if re.search(r"=\s*delete\s*$", args):
        return None
    params = [_param(param) for param in element.findall("param")]
    if any(PASSKEY_RE.fullmatch(param.type) for param in params):
        return None  # a PASSKEY parameter: only the class's builder can call it
    if kind == "function" and [TAG_PARAM_RE.fullmatch(param.type) is not None for param in params] == [True]:
        return None  # `SurfaceMesh( BITSERY )`: the constructor of the deserialization
    member_type = _type_text(element.find("type"))
    if any(HIDDEN_TYPE_RE.search(text) for text in [member_type, *(param.type for param in params)]):
        return None  # needs an internal or detail type: not callable from the public API
    location = element.find("location")
    member = Member(
        kind=kind,
        name=name,
        qualname=qualname,
        type=member_type,
        args=args,
        params=params,
        template_params=_template_params(element.find("templateparamlist")),
        static=element.get("static") == "yes",
        virtual=element.get("virt") in ("virtual", "pure-virtual"),
        explicit=element.get("explicit") == "yes",
        constexpr=element.get("constexpr") == "yes",
        strong=element.get("strong") == "yes",
        initializer=_normalize(_text(element.find("initializer"))).strip(),
        definition=_normalize(_text(element.find("definition"))).strip(),
        brief=description(element.find("briefdescription")),
        detail=description(element.find("detaileddescription")),
        header=include_path(location.get("file", "")) if location is not None else "",
    )
    if kind == "typedef":
        member.alias_of = _alias_target(element)
    for value in element.findall("enumvalue"):
        member.values.append(
            EnumValue(
                name=_text(value.find("name")).strip(),
                initializer=_normalize(_text(value.find("initializer"))).strip(),
                brief=_flat_description(value),
            )
        )
    return member


def _flat_description(element: ET.Element) -> str:
    parts = [description(element.find("briefdescription")), description(element.find("detaileddescription"))]
    return " ".join(part.replace("\n\n", " ") for part in parts if part)


def _template_args(name: str) -> str:
    """The template arguments of a type name: `geode::A< B< 2 >, 3 >` -> `B< 2 >, 3`."""
    start = name.find("<")
    return name[start + 1 : name.rfind(">")] if start >= 0 else ""


def _parameter_names(template_params: list[str]) -> set[str]:
    """The names of template parameters: `index_t dimension` -> dimension."""
    names = set()
    for param in template_params:
        found = re.findall(r"[A-Za-z_]\w*", param.split("=", 1)[0])
        if found:
            names.add(found[-1])
    return names


def unique_bases(bases: list[Base], template_params: list[str]) -> list[Base]:
    """The bases of a class, each once. A base class listed with several template
    arguments (`Corners< dimension >` and `Corners< 3 >` in a class without a dimension
    parameter) keeps only those whose arguments are bound: literals, or the template
    parameters of the class."""
    parameters = _parameter_names(template_params)

    def bound(base: Base) -> bool:
        names = set(re.findall(r"\b[A-Za-z_]\w*", _template_args(base.name)))
        return names <= parameters

    by_refid: dict[str, list[Base]] = {}
    for base in bases:
        if base.refid:
            by_refid.setdefault(base.refid, []).append(base)
    unique, seen = [], set()
    for base in bases:
        if base.name in seen:
            continue
        variants = by_refid.get(base.refid, []) if base.refid else []
        if len({variant.name for variant in variants}) > 1 and any(map(bound, variants)) and not bound(base):
            continue
        seen.add(base.name)
        unique.append(base)
    return unique


def parse_compound(compound: ET.Element) -> CppClass | None:
    """A documented class or namespace of a compounddef, or None (files, directories,
    internal and detail scopes, other namespaces than geode)."""
    kind = compound.get("kind", "")
    if kind not in CLASS_KINDS and kind != "namespace":
        return None
    if compound.get("prot", "public") != "public":
        return None
    qualname = _normalize(_text(compound.find("compoundname"))).strip()
    parts = split_qualname(qualname)
    if parts[0] != "geode" or not is_public_name(qualname):
        return None
    bases = unique_bases(
        [
            Base(
                name=_normalize(_text(base)).strip(),
                virtual=base.get("virt") == "virtual",
                refid=base.get("refid", ""),
            )
            for base in compound.findall("basecompoundref")
            if base.get("prot") == "public" and not HIDDEN_TYPE_RE.search(_text(base))
        ],
        _template_params(compound.find("templateparamlist")),
    )
    inner = [
        _text(inner).strip()
        for inner in compound.findall("innerclass")
        if inner.get("prot", "public") == "public" and is_public_name(_text(inner))
    ]
    members, declared = [], set()
    for section in compound.findall("sectiondef"):
        for element in section.findall("memberdef"):
            declared.add(_text(element.find("name")).strip())
            member = parse_member(element)
            if member is not None:
                members.append(member)
    declared |= {split_qualname(_text(inner).strip())[-1] for inner in compound.findall("innerclass")}
    location = compound.find("location")
    include = _text(compound.find("includes")).strip()
    if not include and location is not None:
        include = include_path(location.get("file", ""))
    return CppClass(
        qualname=qualname,
        name=parts[-1],
        kind=kind,
        refid=compound.get("id", ""),
        template_params=_template_params(compound.find("templateparamlist")),
        bases=bases,
        include=include_path(include) if include else "",
        brief=description(compound.find("briefdescription")),
        detail=description(compound.find("detaileddescription")),
        members=members,
        inner_classes=inner,
        declared=declared - {""},
    )


def class_aliases(namespace: CppClass) -> dict[str, list[str]]:
    """The dimension aliases of a namespace by class refid: {SurfaceMesh: [SurfaceMesh3D]}."""
    aliases: dict[str, list[str]] = {}
    for member in namespace.members:
        if member.kind == "typedef" and member.alias_of:
            aliases.setdefault(member.alias_of, []).append(member.name)
    return {refid: sorted(names) for refid, names in aliases.items()}


# --- signatures -------------------------------------------------------------------------

SIGNATURE_WIDTH = 88


def _qualifiers(args: str) -> str:
    """What follows the parameter list of an argsstring: ` const`, ` override`, ` = 0`."""
    depth = 0
    for index, char in enumerate(args):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                rest = args[index + 1 :].strip()
                rest = re.sub(r"=\s*0$", "= 0", rest)
                rest = re.sub(r"=\s*default$", "= default", rest)
                return f" {rest}" if rest else ""
    return ""


def signature(member: Member) -> str:
    """The C++ declaration of a member, for a cpp fence."""
    lines = [f"template < {', '.join(member.template_params)} >"] if member.template_params else []
    if member.kind == "function":
        # A constructor's type holds its constexpr: `constexpr TRange( T end )`
        type_words = member.type.split()
        prefix = [
            word
            for word, present in (
                ("static", member.static),
                ("virtual", member.virtual),
                ("explicit", member.explicit),
                ("constexpr", member.constexpr),
            )
            if present and word not in type_words
        ]
        head = " ".join([*prefix, *([member.type] if member.type else []), member.name])
        params = [param.text() for param in member.params]
        if params and params != ["void"]:
            line = f"{head}( {', '.join(params)} ){_qualifiers(member.args)}"
            if len(line) > SIGNATURE_WIDTH:
                body = ",\n".join(f"    {param}" for param in params)
                line = f"{head}(\n{body} ){_qualifiers(member.args)}"
        else:
            line = f"{head}(){_qualifiers(member.args)}"
        lines.append(line)
    elif member.kind == "typedef":
        if member.args:  # a function type: keep the declaration as written
            lines.append(member.definition.replace(member.qualname, member.name))
        else:
            lines.append(f"using {member.name} = {member.type}")
    elif member.kind == "enum":
        line = f"enum {'class ' if member.strong else ''}{member.name}"
        lines.append(f"{line} : {member.type}" if member.type else line)
    else:
        words = [word for word, present in (("static", member.static), ("constexpr", member.constexpr)) if present]
        line = " ".join([*words, member.type, member.name])
        if member.initializer:
            separator = " " if member.initializer.startswith("=") else ""
            line += separator + member.initializer
        lines.append(line)
    return "\n".join(lines)


def class_declaration(cls: CppClass) -> str:
    """The include and declaration of a class, for a cpp fence."""
    lines = [f"#include <{cls.include}>", ""] if cls.include else []
    if cls.template_params:
        lines.append(f"template < {', '.join(cls.template_params)} >")
    lines.append(f"{cls.kind} {cls.name}")
    for index, base in enumerate(cls.bases):
        lead = "    : " if index == 0 else "      "
        tail = "," if index < len(cls.bases) - 1 else ""
        lines.append(f"{lead}public {'virtual ' if base.virtual else ''}{base.name}{tail}")
    return "\n".join(lines)


# --- pages ----------------------------------------------------------------------------

CLASS_GROUPS = ("Types", "Constructors", "Static functions", "Methods", "Attributes")
NAMESPACE_GROUPS = ("Types", "Functions", "Constants")


def member_group(member: Member, class_name: str | None) -> str:
    """The section of a member on its page."""
    if member.kind in ("typedef", "enum"):
        return "Types"
    if class_name is None:
        return "Functions" if member.kind == "function" else "Constants"
    if member.kind == "variable":
        return "Attributes"
    if member.name == strip_template_args(class_name):
        return "Constructors"
    return "Static functions" if member.static else "Methods"


def heading_text(name: str) -> str:
    """A symbol name as heading text. render.heading writes a name holding `*` in raw
    HTML, escaping it there; the others are Markdown, escaped here."""
    if "*" in name:
        return name
    return name.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def cpp_anchor(qualname: str) -> str:
    """The HTML id of a C++ symbol: geode::SurfaceMesh::create -> geode.SurfaceMesh.create."""
    return render.anchor_id(".".join(split_qualname(qualname)))


def page_slug(qualname: str) -> str:
    """The page name of a class, the geode namespace left out."""
    parts = split_qualname(qualname)
    if parts[0] == "geode":
        parts = parts[1:]
    slug = re.sub(r"[^A-Za-z0-9_]+", "-", "-".join(parts))
    return slug.strip("-")


class Anchors:
    """Unique anchors of a page."""

    def __init__(self) -> None:
        self.used: set[str] = set()

    def __call__(self, anchor: str) -> str:
        candidate, count = anchor, 1
        while candidate in self.used:
            count += 1
            candidate = f"{anchor}-{count}"
        self.used.add(candidate)
        return candidate


TYPE_NAME_RE = re.compile(r"(?<![\w:])((?:[A-Za-z_]\w*::)*[A-Za-z_]\w*)")
# Never linked as types: the names of other libraries and the keywords of a type
FOREIGN_NAMESPACES = frozenset({"std", "absl", "bitsery", "nlohmann"})


def member_types(member: Member, template_names: set[str] | frozenset[str] = frozenset()) -> list[tuple[str, str]]:
    """The types a member declaration uses, as (target, text) for types_paragraph: the
    names of its type and of the types of its parameters, written in its scope
    (type_resolver looks them up from there). Left out: the names of other libraries
    (std::...), the template parameters of the member and of its class, and the class
    itself, as its members name it (on the page of a specialization, `RegularGrid` is
    that specialization). The other names (keywords, numbers) resolve to no class and
    drop out."""
    scope = split_qualname(member.qualname)[:-1]
    skipped = set(template_names) | _parameter_names(member.template_params)
    if scope:
        skipped.add(strip_template_args(scope[-1]))
    found: list[tuple[str, str]] = []
    for text in [member.type, *(param.type for param in member.params)]:
        text = _normalize(text or "")
        for match in TYPE_NAME_RE.finditer(text):
            name = match.group(1)
            parts = name.split("::")
            if parts[0] in FOREIGN_NAMESPACES or name in skipped:
                continue
            # With its template arguments, for the page of an explicit specialization
            # (OpenGeodeRegularGridBuilder< 3 >); resolve_links falls back to the template
            args = _following_template_args(text, match.end())
            literal = bool(args) and re.fullmatch(r"[\d\s,]+", args) is not None
            label = f"{parts[-1]}< {args} >" if literal else parts[-1]
            name += f"<{re.sub(r'\s+', '', args)}>" if args else ""
            target = name if parts[0] == "geode" or not scope else "::".join([*scope, name])
            found.append((target, label))
    return found


def _following_template_args(text: str, start: int) -> str:
    """The template arguments right after a name in text (`< 3 >` -> `3`), if any."""
    index = start
    while index < len(text) and text[index] == " ":
        index += 1
    if index >= len(text) or text[index] != "<":
        return ""
    depth = 0
    for end in range(index, len(text)):
        depth += {"<": 1, ">": -1}.get(text[end], 0)
        if depth == 0:
            return text[index + 1 : end].strip()
    return ""


def _member_sections(
    members: list[Member],
    level: int,
    anchors: Anchors,
    found: dict[str, tuple[str, str]] | None = None,
    template_names: set[str] | frozenset[str] = frozenset(),
    *,
    types: bool = True,
) -> list[str]:
    """Members by name, the overloads of a name under one heading, then the documented
    classes their declarations use (render.types_paragraph). found, when given, gets the
    kind and the anchor of each qualified name (its first heading). template_names: the
    template parameters of the class, never linked. types: false leaves the Types
    paragraphs out (the namespace pages, to keep them small)."""
    by_name: dict[str, list[Member]] = {}
    for member in members:
        by_name.setdefault(member.name, []).append(member)
    parts = []
    for name, overloads in by_name.items():
        anchor = anchors(cpp_anchor(overloads[0].qualname))
        if found is not None:
            found.setdefault(overloads[0].qualname, (overloads[0].kind, anchor))
        parts.append(render.heading(level, heading_text(name), anchor))
        texts = [_member_text(member) for member in overloads]
        types_text = types and render.types_paragraph(
            found for member in overloads for found in member_types(member, template_names)
        )
        if len(set(texts)) == 1:
            parts.append(render._fence("\n\n".join(signature(member) for member in overloads), "cpp"))
            if types_text:
                parts.append(types_text)
            if texts[0]:
                parts.append(texts[0])
        else:
            for index, (member, text) in enumerate(zip(overloads, texts, strict=True)):
                parts.append(render._fence(signature(member), "cpp"))
                if types_text and index == 0:
                    parts.append(types_text)
                if text:
                    parts.append(text)
    return parts


def _member_text(member: Member) -> str:
    parts = [part for part in (member.brief, member.detail) if part]
    if member.values:
        values = []
        for value in member.values:
            label = code_span(f"{value.name} {value.initializer}".strip())
            values.append(f"- {label}: {value.brief}" if value.brief else f"- {label}")
        parts.append("\n".join(values))
    return "\n\n".join(parts)


def _base_target(base: str, scope: list[str]) -> str:
    """The qualified name a base names, looked up from the enclosing scopes."""
    name = strip_template_args(base)
    if name.startswith("geode::") or not scope:
        return name
    return "::".join([*scope, name])


def page_title(name: str, package: str = "", version: str = "") -> str:
    """The title of a C++ page, for the browser tab and the search results:
    `SurfaceMesh — C++ API (opengeode-core 20.8.0)`."""
    release = " ".join(part for part in (package, version) if part)
    return f"{name} — C++ API ({release})" if release else f"{name} — C++ API"


def display_name(qualname: str) -> str:
    """A qualified name without the geode namespace: geode::BRep::Range -> BRep::Range."""
    parts = split_qualname(qualname)
    return "::".join(parts[1:] if parts[0] == "geode" and len(parts) > 1 else parts)


def class_description(cls: CppClass, package: str = "", version: str = "") -> str:
    """The description of a class page: what it is, where from, and its summary."""
    release = " ".join(part for part in (package, version) if part)
    text = f"C++ {cls.kind} {cls.qualname}" + (f" of {release}" if release else "")
    summary = render.plain_text(cls.brief or cls.detail)
    return f"{text}: {summary}" if summary else f"{text}."


def render_class_page(
    cls: CppClass,
    *,
    package_title: str,
    package_link: str,
    aliases: list[str],
    nested: dict[str, tuple[str, CppClass]],
    package: str = "",
    version: str = "",
    found: dict[str, tuple[str, str]] | None = None,
) -> str:
    """The page of a class: declaration, bases, description, then its public members by
    group. Links to other classes are placeholders, resolved by resolve_links. found,
    when given, gets the kind and the anchor of each member (see _member_sections)."""
    anchors = Anchors()
    parts = [
        render.front_matter(
            page_title(display_name(cls.qualname), package, version), class_description(cls, package, version)
        ),
        render.heading(1, heading_text(cls.name), anchors(cpp_anchor(cls.qualname))),
    ]
    parts.append(render._fence(class_declaration(cls), "cpp"))
    facts = [f"Module: [{package_title}]({package_link})"]
    if package and version:
        facts.append(f"Generated from the C++ headers of {package} {version}.")
    scope = split_qualname(cls.qualname)[:-1]
    if cls.bases:
        facts.append(
            "Bases: "
            + ", ".join(render.link_placeholder(_base_target(base.name, scope), base.name) for base in cls.bases)
        )
    if aliases:
        facts.append("Aliases: " + ", ".join(code_span(alias) for alias in aliases))
    parts.append("\n\n".join(facts))
    for text in (cls.brief, cls.detail):
        if text:
            parts.append(text)
    for group in CLASS_GROUPS:
        members = [member for member in cls.members if member_group(member, cls.name) == group]
        if members:
            parts.append(f"## {group}")
            parts += _member_sections(members, 3, anchors, found, _parameter_names(cls.template_params))
    inner = [nested[name] for name in cls.inner_classes if name in nested]
    if inner:
        parts.append("## Nested classes")
        items = []
        for link, inner_class in inner:
            brief = f": {_first_paragraph(inner_class.brief)}" if inner_class.brief else ""
            items.append(f"- [{code_span(inner_class.name)}]({link}){brief}")
        parts.append("\n".join(items))
    return "\n\n".join(parts) + "\n"


def _first_paragraph(text: str) -> str:
    return text.split("\n\n", 1)[0].replace("\n", " ")


# --- inherited members ------------------------------------------------------------------

# A class page lists the members of its own declaration; this section adds those it gets
# from its public bases, so that a page shows everything callable on its class. One
# Doxygen run documents one package, and its <listofallmembers> stops at the bases of
# that package: the bases are walked here instead, through the classes of all packages.

INHERITED_ANCHOR = render.INHERITED_ANCHOR
LICENSE_CLASS_RE = re.compile(r"LicenseChecker|LicenseScope")
_KEYWORDS = frozenset({"class", "typename", "struct"})


@dataclass
class ClassPage:
    """A documented class, its package and its page: the link and the member anchors."""

    cls: CppClass
    package: str
    link: str
    anchors: dict[str, tuple[str, str]] = field(default_factory=dict)


@dataclass
class InheritedMember:
    name: str
    kind: str  # method, static method, typedef, enum, attribute, static attribute
    brief: str = ""
    link: str = ""  # the member on the page of its class
    # Declared by several bases: a call on the class must name the base (`Base::name`)
    ambiguous: bool = False
    symbol_kind: str = ""  # its kind in the index: function, variable, typedef, enum


@dataclass
class InheritedGroup:
    base: str  # the base as the class names it, without geode::: `Corners< 3 >`
    link: str  # the page of the base class
    members: list[InheritedMember] = field(default_factory=list)
    qualname: str = ""  # the class of that page: geode::Corners
    package: str = ""  # its package


class ClassRegistry:
    """The class pages of all packages, by Doxygen refid within a package and by
    qualified name (template arguments left out) across packages."""

    def __init__(self, pages: list[ClassPage]) -> None:
        self.by_refid: dict[tuple[str, str], ClassPage] = {}
        self.by_name: dict[str, list[ClassPage]] = {}
        for page in pages:
            if page.cls.refid:
                self.by_refid.setdefault((page.package, page.cls.refid), page)
            self.by_name.setdefault(strip_template_args(page.cls.qualname), []).append(page)

    def _named(self, name: str, package: str) -> ClassPage | None:
        """The page of a class name written with its arguments (`geode::Corners< 3 >`):
        an explicit specialization of these arguments, else the template itself; one of
        package first."""
        candidates = self.by_name.get(strip_template_args(name))
        if not candidates:
            return None
        written = _normalize(name).replace(" ", "")

        def rank(page: ClassPage) -> tuple[bool, bool, bool]:
            exact = page.cls.qualname.replace(" ", "") == written
            generic = "<" not in split_qualname(page.cls.qualname)[-1]
            return (not exact, not generic, page.package != package)

        return min(candidates, key=rank)

    def lookup(self, name: str, scope: list[str], package: str, refid: str = "") -> ClassPage | None:
        """The page of the class a base names, looked up from the enclosing scopes of the
        class deriving from it; None for a class of no documented package (std, absl)."""
        if refid and (package, refid) in self.by_refid:
            return self.by_refid[(package, refid)]
        written = name if name.startswith("geode::") or not scope else "::".join([*scope, name])
        parts = split_qualname(written)
        candidates = ["::".join(parts)]
        candidates += ["::".join([*parts[:start], *parts[-1:]]) for start in range(len(parts) - 2, -1, -1)]
        for candidate in candidates:
            found = self._named(candidate, package)
            if found is not None:
                return found
        return None


def split_template_args(args: str) -> list[str]:
    """The arguments of a template argument list: `A< 1, 2 >, 3` -> [`A< 1, 2 >`, `3`]."""
    parts, depth, current = [], 0, ""
    for char in args:
        if char in "<([":
            depth += 1
        elif char in ">)]":
            depth -= 1
        elif char == "," and depth == 0:
            parts.append(current.strip())
            current = ""
            continue
        current += char
    if current.strip():
        parts.append(current.strip())
    return parts


def template_bindings(template_params: list[str], name: str) -> dict[str, str | list[str]]:
    """The values of the template parameters of a class in a name of it:
    (`index_t dimension`, `Corners< 3 >`) -> {dimension: 3}; a parameter pack gets the
    list of the remaining arguments."""
    args = split_template_args(_template_args(name)) if "<" in name else []
    bindings: dict[str, str | list[str]] = {}
    for index, param in enumerate(template_params):
        words = re.findall(r"[A-Za-z_]\w*", param.split("=", 1)[0])
        if not words or words[-1] in _KEYWORDS:
            continue
        if "..." in param:
            bindings[words[-1]] = args[index:]
        elif index < len(args):
            bindings[words[-1]] = args[index]
    return bindings


def bind_base(name: str, bindings: dict[str, str | list[str]]) -> list[str]:
    """The names of a base of a class whose template parameters have these values:
    `Corners< dimension >` -> [`Corners< 3 >`]; a pack expansion `Inspectors...` gives
    one base per value of the pack."""
    stripped = name.strip()
    if stripped.endswith("...") and isinstance(bindings.get(stripped[:-3].strip()), list):
        return list(bindings[stripped[:-3].strip()])

    def replace(match: re.Match) -> str:
        value = bindings.get(match.group(1))
        if value is None:
            return match.group(0)
        if isinstance(value, list):
            return ", ".join(value)
        return value

    return [re.sub(r"\b([A-Za-z_]\w*)\b(?:\s*\.\.\.)?", replace, name)]


def member_kind(member: Member) -> str:
    """The kind of a member as the inherited members name it."""
    if member.kind == "function":
        return "static method" if member.static else "method"
    if member.kind == "variable":
        return "static attribute" if member.static else "attribute"
    return member.kind


def is_inherited(member: Member, cls: CppClass) -> bool:
    """Whether a member of a base class is inherited: not its constructors or assignment
    operators (parse_member already leaves out the destructors and the non-public API)."""
    if member.kind == "function" and member.name in (strip_template_args(cls.name), "operator="):
        return False
    return is_public_name(member.qualname)


def inherited_groups(page: ClassPage, registry: ClassRegistry) -> list[InheritedGroup]:
    """The members a class gets from its public bases, by base, nearest first (a
    breadth-first walk, in the order of the declarations). A member is left out when a
    class between it and the class, the class included, declares the same name (an
    override or a hiding); a base reached twice with the same template arguments (a
    diamond) is listed once. A name that
    several bases declare is ambiguous on the class: such members are marked."""
    groups: list[InheritedGroup] = []

    def instance(cls: CppClass, name: str) -> tuple[str, str]:
        """A class with the template arguments it is named with: Corners< 2 > and
        Corners< 3 > are two bases, though they have one page."""
        return cls.qualname, re.sub(r"\s+", "", _template_args(_normalize(name)))

    visited = {instance(page.cls, page.cls.qualname)}
    queue = [(page, {}, frozenset(page.cls.declared))]
    while queue:
        current, bindings, hidden = queue.pop(0)
        scope = split_qualname(current.cls.qualname)[:-1]
        for base in current.cls.bases:
            names = bind_base(base.name, bindings)
            for name in names:
                if LICENSE_CLASS_RE.search(name):
                    continue
                same_template = strip_template_args(name) == strip_template_args(base.name)
                refid = base.refid if same_template else ""
                target = registry.lookup(name, scope, current.package, refid)
                if target is None or instance(target.cls, name) in visited:
                    continue
                visited.add(instance(target.cls, name))
                members: dict[str, InheritedMember] = {}
                for member in target.cls.members:
                    if member.name in hidden or member.name in members or not is_inherited(member, target.cls):
                        continue
                    anchor = target.anchors.get(member.qualname)
                    members[member.name] = InheritedMember(
                        name=member.name,
                        kind=member_kind(member),
                        brief=_first_paragraph(member.brief),
                        link=f"{target.link}#{anchor[1]}" if anchor else "",
                        symbol_kind=member.kind,
                    )
                if members:
                    base_name = display_name(_normalize(name).strip())
                    groups.append(
                        InheritedGroup(
                            base_name, target.link, list(members.values()), target.cls.qualname, target.package
                        )
                    )
                queue.append(
                    (target, template_bindings(target.cls.template_params, name), hidden | target.cls.declared)
                )
    counts: dict[str, int] = {}
    for group in groups:
        for member in group.members:
            counts[member.name] = counts.get(member.name, 0) + 1
    for group in groups:
        for member in group.members:
            member.ambiguous = counts[member.name] > 1
    return groups


def render_inherited(cls: CppClass, groups: list[InheritedGroup]) -> str:
    """The Inherited members section of a class page (render.inherited_section): one
    `From <Base>` group per base, the base linked to its page, then a table of its
    members (Member | Kind | Description), each linked to its declaration on the page of
    the base. Empty when the class inherits no member."""
    intro = (
        f"The public members {code_span(cls.name)} gets from its bases, nearest base first, "
        "without those it redeclares. Their declarations are on the pages of the bases."
    )
    if any(member.ambiguous for group in groups for member in group.members):
        intro += (
            " A member marked ambiguous is declared by several bases: name it through its base "
            f"({code_span('Base::name')})."
        )
    return render.inherited_section(
        intro,
        [
            (
                group.base,
                group.link,
                [
                    (
                        _normalize(member.name).strip(),
                        member.link,
                        f"{member.kind}, ambiguous" if member.ambiguous else member.kind,
                        member.brief,
                    )
                    for member in group.members
                ],
            )
            for group in groups
        ],
    )


def inherited_index(cls: CppClass, groups: list[InheritedGroup]) -> dict[str, dict]:
    """The index entries of the members a class inherits, by the name of the member on
    the class (geode::BRep::nb_corners): its name, kind, the package and the link of its
    declaration on the page of its base, and that base (inherited_from: geode::Corners).
    An ambiguous member is left out: the class cannot name it without its base."""
    entries: dict[str, dict] = {}
    for group in groups:
        for member in group.members:
            if member.ambiguous:
                continue
            name = _normalize(member.name).strip()
            entries.setdefault(
                f"{cls.qualname}::{name}",
                {
                    "name": name,
                    "kind": member.symbol_kind,
                    "package": group.package,
                    "link": member.link or group.link,
                    "inherited_from": group.qualname,
                },
            )
    return entries


def add_inherited_members(packages: list[Package], pages_of: dict[str, list[Page]]) -> dict[str, dict]:
    """Append the Inherited members section to the class pages of all packages, whose
    bases may be classes of other packages; return the index of these inherited members
    (inherited_index)."""
    class_pages: list[tuple[Page, ClassPage]] = []
    for package in packages:
        by_qualname = {cls.qualname: cls for cls in package.classes}
        for page in pages_of[package.module.name]:
            if page.qualname in by_qualname:
                found = ClassPage(by_qualname[page.qualname], package.module.name, page.link, page.members)
                class_pages.append((page, found))
    registry = ClassRegistry([found for _, found in class_pages])
    inherited: dict[str, dict] = {}
    for page, found in class_pages:
        groups = inherited_groups(found, registry)
        section = render_inherited(found.cls, groups)
        if section:
            page.markdown = page.markdown.rstrip("\n") + "\n\n" + section + "\n"
            for qualname, entry in inherited_index(found.cls, groups).items():
                inherited.setdefault(qualname, entry)
    return inherited


def _squeeze(name: str) -> str:
    return re.sub(r"\s+", "", name)


def type_resolver(index: dict[str, dict]) -> Callable[[str], str | None]:
    """The link of a type of a signature (member_types), as C++ looks the name up: from
    the scope of the member outwards, the first scope that declares the name, in any
    kind, decides. Linked: a class, an explicit specialization written with its
    arguments (RegularGrid< 3 >) to its own page, and an alias whose index link is the
    page of a class (geode::Point3D -> the Point page). Not linked: any other kind (an
    alias such as geode::index_t, a member typedef that hides a class of an outer
    scope), and a template known only by its explicit specializations when the
    arguments are not literals (RegularGrid< dimension >)."""
    by_name = {_squeeze(qualname): entry for qualname, entry in index.items()}
    # The templates documented only by explicit specializations: geode::RegularGrid
    specialized = {
        strip_template_args(name)
        for name, entry in by_name.items()
        if entry["kind"] in CLASS_KINDS and name.endswith(">")
    }

    def resolve(target: str) -> str | None:
        parts = split_qualname(_squeeze(target))
        name, scope = parts[-1], parts[:-1]
        bare = strip_template_args(name)
        args = name[len(bare) :]
        for start in range(len(scope), -1, -1):
            qualified = "::".join([*scope[:start], bare])
            exact = by_name.get(qualified + args) if args else None
            if exact is not None and exact["kind"] in CLASS_KINDS:
                return exact["link"]
            entry = by_name.get(qualified)
            if entry is not None:
                if entry["kind"] in CLASS_KINDS:
                    return entry["link"]
                if entry["kind"] == "typedef" and "#" not in entry["link"]:
                    return entry["link"]
                return None
            if qualified in specialized:
                return None
        return None

    return resolve


def resolve_links(
    markdown: str,
    links: dict[str, str],
    type_link: Callable[[str], str | None] | None = None,
    page_link: str = "",
) -> str:
    """Resolve the class links of a page, looking a name up in the enclosing scopes:
    geode::foo::Base, then geode::Base. The types paragraphs link the types type_link
    resolves (type_resolver), page_link, the page itself, left out."""

    def canonicalize(target: str) -> str:
        parts = split_qualname(target)
        for start in range(len(parts) - 2, -1, -1):
            candidate = "::".join([*parts[:start], parts[-1]])
            if candidate in links:
                return candidate
        return target

    return render.resolve_links(markdown, links, canonicalize, type_link=type_link, page_link=page_link)


# --- packages ---------------------------------------------------------------------------

# A built page weighs about 4 times its Markdown: a namespace page larger than this is
# split into one page per header directory.
SPLIT_BYTES = 150_000


@dataclass
class Page:
    path: Path
    link: str
    markdown: str
    title: str = ""
    # Qualified name -> (kind, anchor) of the members documented on the page
    members: dict[str, tuple[str, str]] = field(default_factory=dict)
    qualname: str = ""  # the class of a class page


@dataclass
class Package:
    """The parsed headers of a package."""

    module: Module
    version: str
    classes: list[CppClass]
    namespaces: list[CppClass]

    @property
    def link(self) -> str:
        return f"{CPP_LINK}/{self.module.name}"


def load_xml(xml_dir: Path) -> tuple[list[CppClass], list[CppClass]]:
    """The documented classes and namespaces of a Doxygen XML output."""
    index = ET.parse(xml_dir / "index.xml").getroot()
    classes, namespaces = [], []
    for compound in index.findall("compound"):
        if compound.get("kind") not in CLASS_KINDS and compound.get("kind") != "namespace":
            continue
        root = ET.parse(xml_dir / f"{compound.get('refid')}.xml").getroot()
        for element in root.findall("compounddef"):
            parsed = parse_compound(element)
            if parsed is None:
                continue
            (namespaces if parsed.kind == "namespace" else classes).append(parsed)
    classes.sort(key=lambda cls: (strip_template_args(cls.qualname).lower(), "<" in cls.qualname, cls.qualname))
    namespaces.sort(key=lambda namespace: namespace.qualname)
    return classes, namespaces


def header_group(header: str) -> str:
    """The directory of a header: geode/mesh/core/surface_mesh.hpp -> geode/mesh/core."""
    return str(PurePosixPath(header).parent)


def _slugs(package: Package) -> dict[str, str]:
    """The page name of each class and namespace of a package, unique without case."""
    taken: set[str] = set()
    slugs = {}
    names = [
        (namespace.qualname, "namespace-" + re.sub(r"[^A-Za-z0-9_]+", "-", "-".join(split_qualname(namespace.qualname))))
        for namespace in package.namespaces
    ]
    names += [(cls.qualname, page_slug(cls.qualname)) for cls in package.classes]
    for qualname, slug in names:
        candidate, count = slug or "index-page", 1
        while candidate.lower() in taken:
            count += 1
            candidate = f"{slug}-{count}"
        taken.add(candidate.lower())
        slugs[qualname] = candidate
    return slugs


def _summary(cls: CppClass) -> str:
    text = cls.brief or cls.detail
    return f": {_first_paragraph(text)}" if text else ""


def render_namespace(
    namespace: CppClass,
    members: list[Member],
    package: Package,
    title: str,
    anchors: Anchors,
    found: dict[str, tuple[str, str]] | None = None,
    group: str = "",
) -> str:
    """The members of a namespace by header, then by group; group is the header directory
    of a page split by header directory. found, when given, gets the kind and the anchor
    of each member (see _member_sections)."""
    release = f"{package.module.name} {package.version}"
    where = f" declared in the headers of {group}/" if group else ""
    parts = [
        render.front_matter(
            page_title(title, package.module.name, package.version),
            f"The C++ free functions, types and constants of the namespace {namespace.qualname}{where} "
            f"in {release}.",
        ),
        render.heading(1, heading_text(title), anchors(cpp_anchor(namespace.qualname))),
    ]
    parts.append(
        f"Module: [{package.module.title}]({package.link})\n\n"
        f"Generated from the C++ headers of {release}.\n\n"
        f"The free functions, types and constants of the namespace {code_span(namespace.qualname)}, "
        "by header."
    )
    by_header: dict[str, list[Member]] = {}
    for member in members:
        by_header.setdefault(member.header, []).append(member)
    for header in sorted(by_header):
        parts.append(render.heading(2, header, anchors(render.anchor_id(header))))
        parts.append(render._fence(f"#include <{header}>", "cpp"))
        for group in NAMESPACE_GROUPS:
            in_group = [member for member in by_header[header] if member_group(member, None) == group]
            parts += _member_sections(in_group, 3, anchors, found, types=False)
    return "\n\n".join(parts) + "\n"


def namespace_pages(package: Package, namespace: CppClass, slug: str, alias_refids: set[str]) -> list[Page]:
    """The page of the free members of a namespace, split by header directory when large."""
    members = [member for member in namespace.members if member.alias_of not in alias_refids]
    if not members:
        return []
    base = CPP_DIR / package.module.name
    link = f"{package.link}/{slug}"
    title = f"Namespace {namespace.qualname}"
    found: dict[str, tuple[str, str]] = {}
    markdown = render_namespace(namespace, members, package, title, Anchors(), found)
    if len(markdown.encode()) <= SPLIT_BYTES:
        return [Page(base / f"{slug}.md", link, markdown, namespace.qualname, found)]
    pages = []
    for group in sorted({header_group(member.header) for member in members}):
        in_group = [member for member in members if header_group(member.header) == group]
        group_slug = f"{slug}-{re.sub(r'[^A-Za-z0-9_]+', '-', group.removeprefix('geode/'))}"
        group_title = f"{title}: {group}"
        group_found: dict[str, tuple[str, str]] = {}
        pages.append(
            Page(
                base / f"{group_slug}.md",
                f"{package.link}/{group_slug}",
                render_namespace(namespace, in_group, package, group_title, Anchors(), group_found, group),
                f"{namespace.qualname} ({group})",
                group_found,
            )
        )
    return pages


def render_package(package: Package) -> tuple[list[Page], dict[str, dict]]:
    """The pages of a package and the entries of its classes in the cpp index."""
    module = package.module
    slugs = _slugs(package)
    base = CPP_DIR / module.name
    by_qualname = {cls.qualname: cls for cls in package.classes}
    links = {cls.qualname: f"{package.link}/{slugs[cls.qualname]}" for cls in package.classes}
    aliases: dict[str, list[str]] = {}
    for namespace in package.namespaces:
        for refid, names in class_aliases(namespace).items():
            aliases.setdefault(refid, []).extend(names)
    refids = {cls.refid for cls in package.classes}
    alias_refids = {refid for refid in aliases if refid in refids}

    pages, entries = [], {}
    for cls in package.classes:
        nested = {name: (links[name], by_qualname[name]) for name in cls.inner_classes if name in by_qualname}
        found: dict[str, tuple[str, str]] = {}
        markdown = render_class_page(
            cls,
            package_title=module.title,
            package_link=package.link,
            aliases=aliases.get(cls.refid, []),
            nested=nested,
            package=module.name,
            version=package.version,
            found=found,
        )
        pages.append(
            Page(base / f"{slugs[cls.qualname]}.md", links[cls.qualname], markdown, cls.name, found, cls.qualname)
        )
        entries[cls.qualname] = {
            "name": cls.name,
            "kind": cls.kind,
            "package": module.name,
            "link": links[cls.qualname],
        }
        for alias in aliases.get(cls.refid, []):
            # The dimension aliases (SurfaceMesh3D) name the class page
            entries.setdefault(
                "::".join([*split_qualname(cls.qualname)[:-1], alias]),
                {"name": alias, "kind": "typedef", "package": module.name, "link": links[cls.qualname]},
            )

    namespace_links = []
    for namespace in package.namespaces:
        found_pages = namespace_pages(package, namespace, slugs[namespace.qualname], alias_refids)
        pages += found_pages
        namespace_links += [(page.title, page.link) for page in found_pages]

    # The members of the classes and namespaces, after the classes and their aliases
    for page in pages:
        for qualname, (kind, anchor) in page.members.items():
            name = split_qualname(qualname)[-1]
            link = f"{page.link}#{anchor}"
            entries.setdefault(qualname, {"name": name, "kind": kind, "package": module.name, "link": link})

    top_level = [cls for cls in package.classes if "::".join(split_qualname(cls.qualname)[:-1]) not in by_qualname]
    pages.insert(0, render_index(package, top_level, links, namespace_links))
    return pages, entries


FREE_FUNCTIONS_ANCHOR = "free-functions"


def group_anchor(group: str) -> str:
    """The anchor of the classes of a header directory on the package page."""
    return "classes-" + render.anchor_id(group)


def render_index(
    package: Package, classes: list[CppClass], links: dict[str, str], namespace_links: list[tuple[str, str]]
) -> Page:
    """The index page of a package: its namespaces, then its classes by header directory."""
    module = package.module
    anchors = Anchors()
    # The right-hand outline lists the header directories too
    parts = [
        render.front_matter(
            page_title(module.title, module.name, package.version),
            f"Index of the C++ classes and free functions of {module.title} ({module.name} {package.version}).",
            outline="[2, 3]",
        ),
        f"# {module.title}",
        f"Generated from the C++ headers of {module.name} {package.version}.",
    ]
    if namespace_links:
        parts.append(render.heading(2, "Free functions", anchors(FREE_FUNCTIONS_ANCHOR)))
        parts.append("\n".join(f"- [{code_span(title)}]({link})" for title, link in namespace_links))
    if classes:
        parts.append(render.heading(2, "Classes", anchors("classes")))
        groups: dict[str, list[CppClass]] = {}
        for cls in classes:
            groups.setdefault(header_group(cls.include), []).append(cls)
        for group in sorted(groups):
            parts.append(render.heading(3, group, anchors(group_anchor(group))))
            parts.append(
                "\n".join(
                    f"- [{code_span(cls.name)}]({links[cls.qualname]}){_summary(cls)}" for cls in groups[group]
                )
            )
    return Page(CPP_DIR / f"{module.name}.md", package.link, "\n\n".join(parts) + "\n", module.title)


# --- main -------------------------------------------------------------------------------


def clean_outputs() -> None:
    """Remove the pages of a previous run; keep the committed landing page."""
    for child in CPP_DIR.glob("*"):
        if child.name == "index.md":
            continue
        shutil.rmtree(child) if child.is_dir() else child.unlink()


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n")


def sidebar(packages: list[Package]) -> list[dict]:
    """The sidebar fragment: one group per section, one item per package, linked to its
    index page, which lists its classes.

    The classes are not in the sidebar: VitePress writes the whole sidebar into every
    page of the site. Listing the 1,100 classes made each page about 600 kB heavier
    (883 MB built); even their 140 header directories added 82 MB (297 MB built, against
    215 MB without them)."""
    sections = versions.load_sections()
    groups = []
    for key, title in sections.items():
        items = [
            {"text": package.module.title, "link": package.link}
            for package in packages
            if package.module.section == key
        ]
        if items:
            groups.append({"text": title, "collapsed": False, "items": items})
    return groups


# Errors that skip one package with a warning instead of stopping the run: gh or HTTPS
# failures (no access to a commercial release), a broken archive, an unexpected answer.
FETCH_ERRORS = (subprocess.CalledProcessError, OSError, tarfile.TarError, json.JSONDecodeError, KeyError)


def mask_private_repos(modules: list[Module], entries: list[dict]) -> None:
    """On GitHub Actions, hide the repository names of the commercial packages from the
    logs, which are public: they appear in the gh errors and the archive names."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    for module in modules:
        repo = versions.repo_of(module.name, entries)
        if repo and module.section != "open-source":
            print(f"::add-mask::{repo}", flush=True)


def fetch_all(modules: list[Module], resolved: dict[str, str], entries: list[dict]) -> dict[str, Path]:
    """The include directories of the packages whose headers could be fetched."""
    mask_private_repos(modules, entries)
    # A commercial package fetched into the cache by an older layout, or listed as open
    # source before: remove it from the cache
    for module in modules:
        if package_dir(module).parent != CPP_CACHE:
            shutil.rmtree(CPP_CACHE / module.name, ignore_errors=True)
    includes: dict[str, Path] = {}
    for module in modules:
        if module.name not in resolved:
            continue
        repo = versions.repo_of(module.name, entries)
        if repo is None:
            log.warning("%s: no repository in versions.json, skipped", module.name)
            continue
        try:
            include_dir = fetch_headers(module.name, repo, resolved[module.name], package_dir(module))
        except FETCH_ERRORS as error:
            detail = getattr(error, "stderr", "") or error
            log.warning("%s: cannot fetch the headers (%s), skipped", module.name, str(detail).strip())
            continue
        if include_dir is not None:
            includes[module.name] = include_dir
    return includes


def document_all(modules: list[Module], resolved: dict[str, str], includes: dict[str, Path]) -> list[Package]:
    """Run Doxygen on the fetched packages and parse its XML; a package whose Doxygen run
    or XML fails is skipped with a warning."""
    # The helper macros of OpenGeode are defined in its headers, and used by all modules.
    # The Doxyfile of an open-source package is cached with its headers: it gets the
    # macros of the open-source packages only, so that no name of a commercial header
    # reaches the cache; a commercial package gets the macros of all packages.
    macros_of = {name: function_macros(include_dir) for name, include_dir in includes.items()}
    open_source = {module.name for module in modules if module.section == OPEN_SOURCE}
    open_macros = sorted({macro for name, found in macros_of.items() if name in open_source for macro in found})
    all_macros = sorted({macro for found in macros_of.values() for macro in found})
    packages = []
    for module in modules:
        if module.name not in includes:
            continue
        macros = open_macros if module.name in open_source else all_macros
        doxygen_start = time.monotonic()
        try:
            xml_dir = run_doxygen(module.name, includes[module.name], macros)
            classes, namespaces = load_xml(xml_dir)
        except subprocess.CalledProcessError as error:
            log.warning("%s: Doxygen failed (%s), skipped", module.name, error.stderr.strip())
            continue
        except (ET.ParseError, OSError) as error:
            log.warning("%s: cannot read the Doxygen XML (%s), skipped", module.name, error)
            continue
        packages.append(Package(module, resolved[module.name], classes, namespaces))
        log.info(
            "%s: %d classes, %d namespaces (Doxygen %.1fs)",
            module.name,
            len(classes),
            len(namespaces),
            time.monotonic() - doxygen_start,
        )
    return packages


def annotate_skipped(names: list[str]) -> None:
    """On GitHub Actions, a warning annotation for each package left out of the reference,
    named by its PyPI name: its repository name may be private."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    for name in names:
        print(f"::warning title=C++ reference::{name}: not documented, see the log of the run", flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--allow-cpp-failure",
        action="store_true",
        help="exit with 0 when some packages cannot be fetched or documented (the others are)",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    start = time.monotonic()
    find_doxygen()
    modules = [module for module in versions.load_modules() if module.section != "vease"]
    entries, entries_web = versions.fetch_versions()
    resolved, skipped = versions.resolve_versions(modules, entries, entries_web)
    for name in skipped:
        log.warning("%s: not in the Versions files, skipped", name)

    # Every package is attempted; the exit status is decided at the end
    includes = fetch_all(modules, resolved, entries)
    log.info("fetched %d packages in %.1fs", len(includes), time.monotonic() - start)
    packages = document_all(modules, resolved, includes) if includes else []
    documented = {package.module.name for package in packages}
    missing = [module.name for module in modules if module.name in resolved and module.name not in documented]
    annotate_skipped(missing)
    if not packages:
        log.error("no package could be %s", "documented" if includes else "fetched")
        return 1

    clean_outputs()
    pages_of, index = {}, {}
    for package in packages:
        pages_of[package.module.name], entries_of = render_package(package)
        for qualname, entry in entries_of.items():
            if qualname in index:
                if entry["kind"] in CLASS_KINDS:
                    log.warning("%s: also in %s, indexed there", qualname, index[qualname]["package"])
                continue
            index[qualname] = entry

    inherited = add_inherited_members(packages, pages_of)

    # Links between classes of all packages (bases), by qualified name
    links: dict[str, str] = {}
    for qualname, entry in index.items():
        if entry["kind"] in CLASS_KINDS:
            links.setdefault(strip_template_args(qualname), entry["link"])
    count, total = 0, 0
    type_link = type_resolver(index)
    for package in packages:
        for page in pages_of[package.module.name]:
            markdown = resolve_links(page.markdown, links, type_link, page.link)
            page.path.parent.mkdir(parents=True, exist_ok=True)
            page.path.write_text(markdown)
            count += 1
            total += len(markdown.encode())

    write_json(CPP_DIR / "sidebar.json", sidebar(packages))
    write_json(INDEX_FILE, dict(sorted(index.items())))
    write_json(INHERITED_FILE, {name: entry for name, entry in sorted(inherited.items()) if name not in index})
    log.info(
        "wrote %d pages (%d kB), %d symbols and %d inherited members of %d packages in %.1fs",
        count,
        total // 1000,
        len(index),
        len(inherited),
        len(packages),
        time.monotonic() - start,
    )
    if missing:
        log.log(
            logging.WARNING if args.allow_cpp_failure else logging.ERROR,
            "%d of %d C++ packages not documented: %s%s",
            len(missing),
            len(missing) + len(packages),
            ", ".join(missing),
            " (--allow-cpp-failure)" if args.allow_cpp_failure else "",
        )
        if not args.allow_cpp_failure:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
