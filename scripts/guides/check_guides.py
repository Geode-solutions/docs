"""Check the code and the links of the guides (guides/*.md) and of the landing pages of
the reference (REFERENCE_PAGES).

    uv run --project scripts/reference scripts/guides/check_guides.py [PAGE ...]
        [--compile PREFIX ...] [--skip-python] [--skip-reference] [--allow-missing-cpp]

Run after `npm run reference`, which writes the venv, the C++ headers and the symbol
index this script reads in .reference-cache, and the reference pages:

- Python: the fenced `python` blocks of each page run in order, in one namespace, with
  the venv of the documented wheels (.reference-cache/py), in an empty temporary
  directory. A page is a script: a block may use the names of the blocks above it.
- C++: every `#include <geode/...>` of a `cpp` block must be a documented header, and
  every `geode::` name a documented symbol (.reference-cache/cpp-index.json), unless the
  page declares it itself.
- Links: every link to an anchor (`#anchor`, `/guides/...#anchor`,
  `/reference/...#anchor`) must name a heading of that page. VitePress checks the pages
  of the links, not their anchors.
- With --compile, the `cpp` blocks are also compiled and run against the C++ packages
  installed under the given prefixes (CMAKE_PREFIX_PATH), with CMake:
  - the blocks titled with a file path (```cmake [CMakeLists.txt]```,
    ```cpp [src/a.cpp]```) are written to that path and built as a project when one of
    them is a CMakeLists.txt: its executables run, then its tests if it enables them;
  - the other `cpp` blocks of a page make one program: their includes first, then the
    blocks starting with `template` or `namespace`, then `main`, which runs the other
    blocks in order. The program initializes no library by itself: the blocks must, as a
    reader's program does.
  --skip-python --skip-reference --compile checks the C++ code alone, without the
  generated reference.
- The CMake table (cmake-targets.yml, which the C++ project guide includes and the
  compilation links with): each library is a class of the C++ reference and each folder
  holds documented headers; with --compile, each package of the table installed under
  the prefixes has exactly the imported targets the table lists.

The info string of a block may hold `no-run` after the language (```python no-run
[Python]): the block is shown but neither run nor compiled. Use it only for the code that
cannot run here, and say why in the text of the page.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
GUIDES_DIR = ROOT / "guides"
# The pages outside guides/ whose code is checked as a guide's: the landing pages of the
# reference, reference/index.md and reference/<section>/index.md
REFERENCE_PAGES = tuple(
    path.relative_to(ROOT).as_posix()
    for pattern in ("reference/index.md", "reference/*/index.md")
    for path in sorted(ROOT.glob(pattern))
)
CACHE_DIR = ROOT / ".reference-cache"
PYTHON = CACHE_DIR / "py" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
CPP_INCLUDE_DIRS = CACHE_DIR / "cpp"
CPP_INDEX = CACHE_DIR / "cpp-index.json"

PYTHON_LANGS = frozenset({"python", "py"})
CPP_LANGS = frozenset({"cpp", "c++"})
NO_RUN = "no-run"

CMAKE_TARGETS_FILE = Path(__file__).resolve().parent / "cmake-targets.yml"


@dataclass(frozen=True)
class CMakeTarget:
    """The CMake package, imported target and library of the headers geode/<headers>/."""

    headers: str
    package: str
    target: str
    library: str


def load_cmake_targets(path: Path = CMAKE_TARGETS_FILE) -> tuple[CMakeTarget, ...]:
    """The table of cmake-targets.yml, also written into guides/cpp-project.md by
    scripts/cmake-targets-table.mjs: its one source. Longest folder first."""
    entries = yaml.safe_load(path.read_text(encoding="utf-8"))["targets"]
    targets = tuple(CMakeTarget(**entry) for entry in entries)
    return tuple(sorted(targets, key=lambda target: -len(target.headers)))


# The CMake package and imported target of the headers under geode/<prefix>/
CMAKE_TARGETS = tuple((target.headers, target.package, target.target) for target in load_cmake_targets())

# The open-source C++ packages of the guides, as named in .reference-cache/cpp
CPP_PACKAGES = (
    "opengeode-core",
    "opengeode-io",
    "opengeode-geosciences",
    "opengeode-geosciencesio",
    "opengeode-inspector",
)

FENCE_RE = re.compile(r"^(?P<indent> {0,3})(?P<fence>`{3,}|~{3,})(?P<info>.*)$")
TITLE_RE = re.compile(r"\[([^\]]*)\]")
INCLUDE_RE = re.compile(r"^\s*#\s*include\s*<(geode/[^>]+)>", re.MULTILINE)
ANY_INCLUDE_RE = re.compile(r"^\s*#\s*include\s*[<\"][^>\"]+[>\"]\s*$")
GEODE_NAME_RE = re.compile(r"(?<![\w:])geode::((?:[A-Za-z_]\w*)(?:::[A-Za-z_]\w*)*)")
DECLARATION_RE = re.compile(r"^(template\b|namespace\b)")
ANCHOR_LINK_RE = re.compile(r"\]\(((?:/(?:reference|guides)\b[^)#\s]*)?)#([^)\s]+)\)")
ANCHOR_RE = re.compile(r"\{#([^}\s]+)\}")
HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*$", re.MULTILINE)
EXECUTABLE_RE = re.compile(r"add_executable\(\s*([\w.-]+)")
DECLARED_CLASS_RE = re.compile(r"\b(?:class|struct)\s+(?:\w+\s+)?([A-Z]\w*)\s*(?::|\{|$)", re.MULTILINE)
LIBRARY_MACRO_RE = re.compile(r"OPENGEODE_LIBRARY\(\s*\w+\s*,\s*(\w+)\s*,\s*(\w+)\s*\)")
FILE_TITLE_RE = re.compile(r"^[\w.-]+(/[\w.-]+)*\.[\w.]+$|^CMakeLists\.txt$")


@dataclass
class Block:
    """A fenced code block of a page."""

    lang: str
    meta: frozenset[str]
    title: str
    code: str
    line: int

    @property
    def runs(self) -> bool:
        return NO_RUN not in self.meta


@dataclass
class Page:
    path: Path
    blocks: list[Block] = field(default_factory=list)

    @property
    def name(self) -> str:
        if self.path.is_relative_to(ROOT):
            return self.path.relative_to(ROOT).as_posix()
        return self.path.name

    def blocks_of(self, langs: frozenset[str]) -> list[Block]:
        return [block for block in self.blocks if block.lang in langs]


def parse_info(info: str) -> tuple[str, frozenset[str], str]:
    """The language, the meta words and the title of the info string of a fence:
    `python no-run [Python]` -> ("python", {"no-run"}, "Python")."""
    title_match = TITLE_RE.search(info)
    title = title_match.group(1) if title_match else ""
    words = TITLE_RE.sub(" ", info).split()
    if not words:
        return "", frozenset(), title
    return words[0].lower(), frozenset(words[1:]), title


def parse_blocks(text: str) -> list[Block]:
    """The fenced code blocks of a Markdown text, in order."""
    blocks = []
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        match = FENCE_RE.match(lines[index])
        if not match or (match.group("fence")[0] == "`" and "`" in match.group("info")):
            index += 1
            continue
        fence = match.group("fence")
        lang, meta, title = parse_info(match.group("info"))
        start = index
        body = []
        index += 1
        while index < len(lines):
            closing = FENCE_RE.match(lines[index])
            if (
                closing
                and closing.group("fence")[0] == fence[0]
                and len(closing.group("fence")) >= len(fence)
                and not closing.group("info").strip()
            ):
                break
            body.append(lines[index])
            index += 1
        blocks.append(Block(lang, meta, title, "\n".join(body) + "\n", start + 1))
        index += 1
    return blocks


def load_pages(directory: Path = GUIDES_DIR, others: tuple[str, ...] = ()) -> list[Page]:
    """The guides of a directory, then the other pages (paths relative to the root)."""
    paths = [*sorted(directory.glob("*.md")), *(ROOT / other for other in others)]
    return [Page(path, parse_blocks(path.read_text(encoding="utf-8"))) for path in paths]


# --- Python --------------------------------------------------------------------------

DRIVER = """\
import json, sys
blocks = json.load(open(sys.argv[1], encoding="utf-8"))
namespace = {"__name__": "__main__"}
for block in blocks:
    exec(compile(block["code"], block["origin"], "exec"), namespace)
"""


def run_python(page: Page, python: Path, timeout: int) -> list[str]:
    """Run the Python blocks of a page in order; return the errors."""
    blocks = [block for block in page.blocks_of(PYTHON_LANGS) if block.runs]
    if not blocks:
        return []
    with tempfile.TemporaryDirectory(prefix="guide-") as directory:
        work = Path(directory)
        payload = [
            {"code": block.code, "origin": f"{page.name}:{block.line}"} for block in blocks
        ]
        (work / "_blocks.json").write_text(json.dumps(payload), encoding="utf-8")
        (work / "_driver.py").write_text(DRIVER, encoding="utf-8")
        try:
            result = subprocess.run(
                [str(python), "_driver.py", "_blocks.json"],
                cwd=work,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return [f"{page.name}: the Python blocks ran for more than {timeout} s"]
    if result.returncode != 0:
        return [f"{page.name}: a Python block failed\n{result.stderr.strip()}"]
    return []


# --- C++: headers and symbols ---------------------------------------------------------


def documented_headers(include_root: Path = CPP_INCLUDE_DIRS) -> set[str]:
    """The headers of the open-source C++ packages, as `geode/...` paths."""
    headers = set()
    for include_dir in include_root.glob("*/include"):
        for header in include_dir.rglob("*.hpp"):
            headers.add(header.relative_to(include_dir).as_posix())
    return headers


def geode_names(code: str) -> list[str]:
    """The `geode::` qualified names of C++ code, comments and strings left out."""
    code = re.sub(r"//[^\n]*", "", code)
    code = re.sub(r"/\*.*?\*/", "", code, flags=re.DOTALL)
    code = re.sub(r'"(?:\\.|[^"\\])*"', '""', code)
    return [f"geode::{name}" for name in GEODE_NAME_RE.findall(code)]


def known_name(name: str, index: dict[str, dict]) -> bool:
    """Whether a qualified name is documented: itself, a member of an enum
    (`geode::Logger::Level::info`), or the same name through the class an alias names
    (`geode::PolygonalSurface2D::create` is `geode::PolygonalSurface::create`)."""
    if name in index:
        return True
    parent = name.rpartition("::")[0]
    if index.get(parent, {}).get("kind") == "enum":
        return True
    parts = name.split("::")
    for end in range(2, len(parts)):
        entry = index.get("::".join(parts[:end]), {})
        if entry.get("kind") == "typedef":
            page = entry.get("link", "").split("#")[0].rpartition("/")[2]
            resolved = "::".join(["geode", page, *parts[end:]])
            return resolved != name and known_name(resolved, index)
    return False


def page_declarations(page: Page) -> tuple[set[str], set[str]]:
    """The headers and the `geode::` names a page writes itself: the headers of its blocks
    titled `include/<header>` (and the export headers CMake generates next to them), and
    the classes and library classes they declare."""
    headers = set()
    names = set()
    for block in page.blocks:
        if block.title.startswith("include/"):
            headers.add(block.title.removeprefix("include/"))
        names.update(f"geode::{name}" for name in DECLARED_CLASS_RE.findall(block.code))
        for project, library in LIBRARY_MACRO_RE.findall(block.code):
            names.update(f"geode::{project}{library}{suffix}" for suffix in ("Library", "Exception"))
    return headers, names


def check_cpp_symbols(page: Page, headers: set[str], index: dict[str, dict]) -> list[str]:
    errors = []
    own_headers, own_names = page_declarations(page)
    for block in page.blocks_of(CPP_LANGS):
        where = f"{page.name}:{block.line}"
        for header in INCLUDE_RE.findall(block.code):
            generated_export = header.endswith("_export.hpp") and any(
                own.rpartition("/")[0] == header.rpartition("/")[0] for own in own_headers
            )
            if header not in headers and header not in own_headers and not generated_export:
                errors.append(f"{where}: #include <{header}> is not a documented header")
        for name in dict.fromkeys(geode_names(block.code)):
            if not known_name(name, index) and "::".join(name.split("::")[:2]) not in own_names:
                errors.append(f"{where}: {name} is not in the C++ reference")
    return errors


# --- C++: compilation ----------------------------------------------------------------


def cmake_target(header: str) -> tuple[str, str] | None:
    """The CMake package and target of a `geode/...` header."""
    relative = header.removeprefix("geode/")
    for prefix, package, target in CMAKE_TARGETS:
        if relative == prefix or relative.startswith(prefix + "/"):
            return package, target
    return None


def is_declaration(code: str) -> bool:
    """Whether a block holds declarations for the namespace scope: its first line of
    code, after the includes and comments, starts a template or a namespace."""
    for line in code.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("//") or ANY_INCLUDE_RE.match(line):
            continue
        return bool(DECLARATION_RE.match(stripped))
    return False


def program_of(blocks: list[Block]) -> tuple[str, list[str]]:
    """The C++ program of the blocks of a page, and the CMake targets it links."""
    includes: dict[str, None] = {}
    declarations = []
    statements = []
    for block in blocks:
        body = []
        for line in block.code.splitlines():
            if ANY_INCLUDE_RE.match(line):
                includes[line.strip()] = None
            else:
                body.append(line)
        text = "\n".join(body).strip("\n")
        (declarations if is_declaration(block.code) else statements).append(text)
    targets = targets_of(includes)
    indented = "\n\n".join(
        "\n".join(f"    {line}" if line else "" for line in statement.splitlines())
        for statement in statements
    )
    program = (
        "\n".join(includes)
        + "\n\n"
        + "\n\n".join(declarations)
        + "\n\nint main()\n{\n"
        + indented
        + "\n    return 0;\n}\n"
    )
    return program, targets


def targets_of(includes) -> list[str]:
    targets: dict[str, None] = {}
    for include in includes:
        match = INCLUDE_RE.match(include)
        if match and (found := cmake_target(match.group(1))):
            targets[found[1]] = None
    return list(targets)


def cmake_lists(name: str, targets: list[str]) -> str:
    packages = dict.fromkeys(package for _, package, target in CMAKE_TARGETS if target in targets)
    finds = "\n".join(f"find_package({package} REQUIRED CONFIG)" for package in packages)
    return (
        "cmake_minimum_required(VERSION 3.19)\n"
        f"project({name} CXX)\n"
        "set(CMAKE_CXX_STANDARD 17)\n"
        f"{finds}\n"
        f"add_executable({name} main.cpp)\n"
        f"target_link_libraries({name} PRIVATE {' '.join(targets)})\n"
    )


def run_env(prefixes: list[Path]) -> dict[str, str]:
    """The environment of the built programs: the libraries of the prefixes found."""
    library_dirs = [
        str(path) for prefix in prefixes for path in (prefix / "lib", prefix / "lib64", prefix / "bin") if path.is_dir()
    ]
    env = dict(os.environ)
    for variable in ("LD_LIBRARY_PATH", "PATH"):
        env[variable] = os.pathsep.join([*library_dirs, env.get(variable, "")])
    return env


def find_executable(build: Path, name: str) -> Path | None:
    """An executable target of a build tree, wherever the project puts it (the OpenGeode
    CMake configuration sets the output directory to build/bin)."""
    names = {name, f"{name}.exe"}
    return next(
        (
            path
            for path in sorted(build.rglob("*"))
            if path.name in names and path.is_file() and "CMakeFiles" not in path.parts
        ),
        None,
    )


def build_and_run(
    source: Path, prefixes: list[Path], executables: list[str], timeout: int, tests: bool = False
) -> str | None:
    """Configure and build a CMake project, run its executables, then its tests; return
    the error, if any."""
    build = source / "build"
    prefix_path = ";".join(str(prefix) for prefix in prefixes)
    commands = [
        ["cmake", "-S", str(source), "-B", str(build), "-DCMAKE_BUILD_TYPE=Release", f"-DCMAKE_PREFIX_PATH={prefix_path}"]
        + (["-G", "Ninja"] if shutil.which("ninja") else []),
        ["cmake", "--build", str(build), "--config", "Release"],
    ]
    for command in commands:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
        if result.returncode != 0:
            return f"`{' '.join(command[:2])}` failed\n{(result.stdout + result.stderr).strip()[-6000:]}"
    env = run_env(prefixes)
    for executable in executables:
        binary = find_executable(build, executable)
        if binary is None:
            return f"no executable {executable} in {build}"
        result = subprocess.run([str(binary)], cwd=source, capture_output=True, text=True, timeout=timeout, env=env)
        if result.returncode != 0:
            return f"{executable} exited with {result.returncode}\n{(result.stdout + result.stderr).strip()[-6000:]}"
    if tests:
        command = ["ctest", "--test-dir", str(build), "-C", "Release", "--output-on-failure", "--no-tests=error"]
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, env=env)
        if result.returncode != 0:
            return f"ctest failed\n{(result.stdout + result.stderr).strip()[-6000:]}"
    return None


def is_file_title(title: str) -> bool:
    """Whether the title of a block is a file path (CMakeLists.txt, src/a/b.cpp)."""
    return bool(FILE_TITLE_RE.match(title))


def compile_project(page: Page, prefixes: list[Path], source: Path, timeout: int) -> list[str]:
    """Build the files of a page (the blocks titled with a path, a CMakeLists.txt among
    them) as a project, run its executables and its tests."""
    files = [block for block in page.blocks if block.runs and is_file_title(block.title)]
    for block in files:
        path = source / block.title
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(block.code, encoding="utf-8")
    cmake = "\n".join(block.code for block in files if block.title.endswith("CMakeLists.txt"))
    executables = EXECUTABLE_RE.findall(cmake)
    error = build_and_run(source, prefixes, executables, timeout, tests="enable_testing" in cmake)
    return [f"{page.name}: the project (in {source}): {error}"] if error else []


def program_name(page: Page) -> str:
    """The name of the program of a page, unique among the pages: guides/files.md ->
    files, reference/cpp/index.md -> reference_cpp_index."""
    name = page.name.removesuffix(".md").removeprefix("guides/")
    return re.sub(r"\W", "_", name)


def compile_page(page: Page, prefixes: list[Path], work: Path, timeout: int) -> list[str]:
    name = program_name(page)
    errors = []
    if any(block.runs and block.title == "CMakeLists.txt" for block in page.blocks):
        errors += compile_project(page, prefixes, work / f"{name}_project", timeout)
    blocks = [block for block in page.blocks_of(CPP_LANGS) if block.runs and not is_file_title(block.title)]
    if not blocks:
        return errors
    source = work / name
    source.mkdir(parents=True, exist_ok=True)
    program, targets = program_of(blocks)
    (source / "main.cpp").write_text(program, encoding="utf-8")
    (source / "CMakeLists.txt").write_text(cmake_lists(name, targets), encoding="utf-8")
    error = build_and_run(source, prefixes, [name], timeout)
    if error:
        errors.append(f"{page.name}: the C++ blocks (in {source / 'main.cpp'}): {error}")
    return errors


def check_targets_reference(index: dict[str, dict], headers: set[str]) -> list[str]:
    """The errors of cmake-targets.yml against the C++ reference: each library is a
    documented class, and each folder holds documented headers."""
    errors = []
    for target in load_cmake_targets():
        if index.get(target.library, {}).get("kind") != "class":
            errors.append(f"{CMAKE_TARGETS_FILE.name}: {target.library} is not a class of the C++ reference")
        if not any(header.startswith(f"geode/{target.headers}/") for header in headers):
            errors.append(f"{CMAKE_TARGETS_FILE.name}: no documented header in geode/{target.headers}/")
    return errors


IMPORTED_TARGET_RE = re.compile(r"add_library\(\s*([\w-]+::[\w-]+)\s+\w+\s+IMPORTED")


def installed_targets(prefixes: list[Path]) -> dict[str, set[str]]:
    """The imported targets of the CMake packages installed under the prefixes, by
    package: the add_library(... IMPORTED) of their <package>_<target>_target.cmake."""
    found: dict[str, set[str]] = {}
    for prefix in prefixes:
        for path in sorted(prefix.glob("lib*/cmake/*/*_target.cmake")):
            package = path.parent.name
            text = path.read_text(encoding="utf-8", errors="replace")
            found.setdefault(package, set()).update(IMPORTED_TARGET_RE.findall(text))
    return found


def check_targets_installed(prefixes: list[Path]) -> list[str]:
    """The errors of cmake-targets.yml against the CMake packages installed under the
    prefixes: the table lists exactly the imported targets of each package it names
    that is installed there."""
    installed = installed_targets(prefixes)
    listed: dict[str, set[str]] = {}
    for target in load_cmake_targets():
        listed.setdefault(target.package, set()).add(target.target)
    errors = []
    for package, targets in listed.items():
        if package not in installed:
            continue
        for missing in sorted(targets - installed[package]):
            errors.append(f"{CMAKE_TARGETS_FILE.name}: {missing} is not a target of the installed {package}")
        for extra in sorted(installed[package] - targets):
            errors.append(f"{CMAKE_TARGETS_FILE.name}: the installed {package} has the target {extra}, not listed")
    return errors


# --- Links ---------------------------------------------------------------------------


def slugify(heading: str) -> str:
    """The anchor VitePress gives to a heading without an explicit one."""
    text = re.sub(r"[`*_]", "", heading).strip().lower()
    text = re.sub(r"[^\w\s-]", "", text)
    return re.sub(r"\s+", "-", text)


def page_anchors(text: str) -> set[str]:
    """The anchors of the headings of a Markdown page: explicit `{#anchor}` or the slug
    of the heading."""
    anchors = set(ANCHOR_RE.findall(text))
    for heading in HEADING_RE.findall(text):
        if not ANCHOR_RE.search(heading):
            anchors.add(slugify(heading))
    return anchors


def check_links(page: Page, root: Path = ROOT, skip_cpp: bool = False) -> list[str]:
    """The links to a missing anchor: of the page itself (`#anchor`), of another guide or
    of the reference (`/reference/...#anchor`). VitePress checks the pages, not the
    anchors."""
    errors = []
    anchors: dict[Path, set[str]] = {}
    text = page.path.read_text(encoding="utf-8")
    for match in ANCHOR_LINK_RE.finditer(text):
        target, anchor = match.groups()
        if skip_cpp and target.startswith("/reference/cpp/"):
            continue
        line = text.count("\n", 0, match.start()) + 1
        if target:
            relative = target.lstrip("/").removesuffix(".html").rstrip("/")
            candidates = [root / f"{relative}.md", root / relative / "index.md"]
            path = next((candidate for candidate in candidates if candidate.exists()), None)
        else:
            path = page.path
        if path is None:
            errors.append(f"{page.name}:{line}: {target} is not a page")
            continue
        if path not in anchors:
            anchors[path] = page_anchors(path.read_text(encoding="utf-8"))
        if anchor not in anchors[path]:
            errors.append(f"{page.name}:{line}: {target or page.name} has no anchor #{anchor}")
    return errors


# --- Main ----------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "pages", nargs="*", help="pages to check: guides by name, other pages by path (default: all)"
    )
    parser.add_argument("--python", type=Path, default=PYTHON, help="the interpreter of the Python blocks")
    parser.add_argument(
        "--compile",
        nargs="+",
        type=Path,
        metavar="PREFIX",
        help="compile and run the C++ blocks against the packages installed under these prefixes",
    )
    parser.add_argument("--work-dir", type=Path, help="where to build the C++ programs (default: a temporary directory)")
    parser.add_argument("--timeout", type=int, default=900, help="seconds allowed to each command")
    parser.add_argument("--skip-python", action="store_true", help="do not run the Python blocks")
    parser.add_argument(
        "--skip-reference",
        action="store_true",
        help="do not check the C++ names and the links against the generated reference",
    )
    parser.add_argument(
        "--allow-missing-cpp",
        action="store_true",
        help="when the reference lacks an open-source C++ package, skip the C++ checks against it",
    )
    args = parser.parse_args(argv)

    pages = load_pages(others=REFERENCE_PAGES)
    if args.pages:
        # A guide by its name (files, guides/files.md), another page by its path
        wanted = {page.removesuffix(".md") for page in args.pages}
        pages = [
            page
            for page in pages
            if page.name.removesuffix(".md") in wanted
            or (page.path.parent == GUIDES_DIR and page.path.stem in wanted)
        ]
    if not args.skip_python and not args.python.exists():
        print(f"{args.python} is missing: run `npm run reference` first", file=sys.stderr)
        return 2
    check_cpp = not args.skip_reference
    if check_cpp:
        missing = [package for package in CPP_PACKAGES if not (CPP_INCLUDE_DIRS / package / "include").is_dir()]
        if not CPP_INDEX.exists():
            missing = list(CPP_PACKAGES)
        if missing and args.allow_missing_cpp:
            print(f"::warning::C++ reference without {', '.join(missing)}: the C++ names are not checked")
            check_cpp = False
        elif missing:
            print(f"{', '.join(missing)} missing from the C++ reference: run `npm run reference` first", file=sys.stderr)
            return 2
    index = json.loads(CPP_INDEX.read_text(encoding="utf-8")) if check_cpp else {}
    headers = documented_headers() if check_cpp else set()

    errors = []
    if check_cpp:
        errors += check_targets_reference(index, headers)
    if args.compile:
        errors += check_targets_installed([prefix.resolve() for prefix in args.compile])
    counts = {"python": 0, "python no-run": 0, "cpp": 0, "cpp no-run": 0}
    work = args.work_dir or Path(tempfile.mkdtemp(prefix="guides-cpp-"))
    for page in pages:
        for block in page.blocks:
            kind = "python" if block.lang in PYTHON_LANGS else "cpp" if block.lang in CPP_LANGS else None
            if kind:
                counts[kind if block.runs else f"{kind} no-run"] += 1
        page_errors = []
        if not args.skip_reference:
            page_errors += check_links(page, skip_cpp=not check_cpp)
        if check_cpp:
            page_errors += check_cpp_symbols(page, headers, index)
        if not args.skip_python:
            page_errors += run_python(page, args.python, args.timeout)
        if args.compile:
            page_errors += compile_page(page, [prefix.resolve() for prefix in args.compile], work, args.timeout)
        status = "FAIL" if page_errors else "ok"
        print(f"{status:4} {page.name}", flush=True)
        errors += page_errors
    summary = ", ".join(f"{count} {kind}" for kind, count in counts.items())
    print(f"{len(pages)} pages, blocks: {summary}")
    for error in errors:
        print(f"\n{error}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
