"""Link the Python and C++ reference pages of the same classes, both ways.

    uv run --project scripts/reference scripts/reference/crosslink.py

Run after python_ref.py and cpp_ref.py, from their symbol indexes
(.reference-cache/python-index.json and cpp-index.json). A Python class matches a C++
class of the same name, or of its name without the dimension suffix (SurfaceMesh3D ->
SurfaceMesh); a match in the same package is preferred. The other symbols of the C++
index (members, aliases, free functions) are not matched. Under the heading of each
matched class comes one line:

    C++: [`geode::SurfaceMesh`](/reference/cpp/opengeode-core/SurfaceMesh)
    Python: [`SurfaceMesh2D`](/reference/python/opengeode-core/SurfaceMesh2D), [`SurfaceMesh3D`](...)

A class with its own page (C++, and Python but the enumerations) is linked to that page,
and its line goes under the page title; a class within a page (a nested class) is linked
to its anchor, and its line goes under its heading.

Each line ends with the CROSSLINK marker: a run first removes the lines of the previous
one, so running it again changes nothing.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from pathlib import Path

from versions import CACHE_DIR, ROOT

PYTHON_INDEX = CACHE_DIR / "python-index.json"
CPP_INDEX = CACHE_DIR / "cpp-index.json"
PAGE_DIRS = ("reference/python", "reference/cpp")
MARKER = "<!-- crosslink -->"
_MARKER_LINE_RE = re.compile(r"\n\n[^\n]* " + re.escape(MARKER) + r"(?=\n|$)")
_DIMENSION_RE = re.compile(r"^(.+?)[123]D$")
# The C++ index also holds the members, aliases and free functions: only classes match
CPP_CLASS_KINDS = frozenset({"class", "struct", "union"})

log = logging.getLogger("reference.crosslink")


def match(python_index: dict[str, dict], cpp_index: dict[str, dict]) -> tuple[dict, dict]:
    """The matching classes: ({python qualname: [cpp qualnames]}, {cpp: [python]}).

    Only the classes of the Python API pages are matched (not the Vease client)."""
    by_name: dict[str, list[str]] = {}
    for qualname, entry in cpp_index.items():
        if entry.get("kind", "class") in CPP_CLASS_KINDS:
            by_name.setdefault(entry["name"], []).append(qualname)
    python_to_cpp: dict[str, list[str]] = {}
    cpp_to_python: dict[str, list[str]] = {}
    for qualname, entry in sorted(python_index.items()):
        if entry.get("kind") != "class" or not entry["link"].startswith("/reference/python/"):
            continue
        name = entry["name"]
        candidates = list(by_name.get(name, []))
        stripped = _DIMENSION_RE.match(name)
        if stripped:
            candidates += by_name.get(stripped.group(1), [])
        if not candidates:
            continue
        same_package = [cpp for cpp in candidates if cpp_index[cpp]["package"] == entry["package"]]
        chosen = sorted(set(same_package or candidates))
        python_to_cpp[qualname] = chosen
        for cpp in chosen:
            cpp_to_python.setdefault(cpp, []).append(qualname)
    return python_to_cpp, cpp_to_python


def cpp_line(qualnames: list[str], cpp_index: dict[str, dict]) -> str:
    return "C++: " + ", ".join(f"[`{name}`]({cpp_index[name]['link']})" for name in qualnames)


def python_line(qualnames: list[str], python_index: dict[str, dict]) -> str:
    return "Python: " + ", ".join(
        f"[`{python_index[name]['name']}`]({python_index[name]['link']})" for name in sorted(qualnames)
    )


def _heading_end(text: str, anchor: str | None) -> int | None:
    """The end of the heading line of an anchor (of the page title without anchor)."""
    if anchor is None:
        found = re.search(r"^(# [^\n]*|<h1[ >][^\n]*)$", text, re.M)
    else:
        escaped = re.escape(anchor)
        found = re.search(rf"^(#{{1,6}} [^\n]* \{{#{escaped}\}}|<h[1-6] id=\"{escaped}\"[^\n]*)$", text, re.M)
    return found.end() if found else None


def insert_lines(text: str, lines: dict[str | None, str]) -> str:
    """The page with the crosslink lines of a previous run removed, and each line put
    under the heading of its anchor (None: the page title). Missing anchors are skipped."""
    text = _MARKER_LINE_RE.sub("", text)
    for anchor, line in lines.items():
        end = _heading_end(text, anchor)
        if end is not None:
            text = f"{text[:end]}\n\n{line} {MARKER}{text[end:]}"
    return text


def page_of(link: str, root: Path = ROOT) -> tuple[Path, str | None]:
    """The Markdown file and the anchor of a site link."""
    path, _, anchor = link.partition("#")
    path = path.strip("/")
    return root / f"{path}.md", anchor or None


def heading_exists(link: str, root: Path, cache: dict[Path, str]) -> bool:
    """Whether the page of a site link has the heading of its anchor; cache keeps the
    pages read."""
    path, anchor = page_of(link, root)
    if path not in cache:
        cache[path] = path.read_text() if path.exists() else ""
    if not cache[path]:
        return False
    return _heading_end(cache[path], anchor) is not None


def run(python_index: dict[str, dict], cpp_index: dict[str, dict], root: Path = ROOT) -> tuple[int, int]:
    """Write the crosslink lines into the pages; return the numbers of (Python, C++)
    headings linked. Only targets whose page and heading exist are linked."""
    pages: dict[Path, str] = {}
    python_to_cpp, cpp_to_python = match(python_index, cpp_index)
    wanted: dict[Path, dict[str | None, str]] = {}
    linked = [0, 0]
    for qualname, cpps in python_to_cpp.items():
        cpps = [cpp for cpp in cpps if heading_exists(cpp_index[cpp]["link"], root, pages)]
        if cpps and heading_exists(python_index[qualname]["link"], root, pages):
            path, anchor = page_of(python_index[qualname]["link"], root)
            wanted.setdefault(path, {})[anchor] = cpp_line(cpps, cpp_index)
            linked[0] += 1
    for qualname, pythons in cpp_to_python.items():
        pythons = [name for name in pythons if heading_exists(python_index[name]["link"], root, pages)]
        if pythons and heading_exists(cpp_index[qualname]["link"], root, pages):
            path, anchor = page_of(cpp_index[qualname]["link"], root)
            wanted.setdefault(path, {})[anchor] = python_line(pythons, python_index)
            linked[1] += 1
    write_lines(wanted, [root / folder for folder in PAGE_DIRS])
    return linked[0], linked[1]


def write_lines(wanted: dict[Path, dict[str | None, str]], folders: list[Path]) -> None:
    """Put the lines of wanted, {page: {anchor: line}}, under their headings, and remove
    the lines of a previous run from the other pages of folders."""
    files = {path for folder in folders for path in folder.rglob("*.md")} | set(wanted)
    for path in sorted(files):
        if not path.exists():
            continue
        text = path.read_text()
        if MARKER not in text and path not in wanted:
            continue
        updated = insert_lines(text, wanted.get(path, {}))
        if updated != text:
            path.write_text(updated)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    missing = [path for path in (PYTHON_INDEX, CPP_INDEX) if not path.exists()]
    if missing:
        for path in missing:
            log.warning("%s missing: run the Python and C++ reference generators first", path.relative_to(ROOT))
        return 0
    python_index = json.loads(PYTHON_INDEX.read_text())
    cpp_index = json.loads(CPP_INDEX.read_text())
    python_count, cpp_count = run(python_index, cpp_index)
    log.info("linked %d Python classes to C++ and %d C++ classes to Python", python_count, cpp_count)
    return 0


if __name__ == "__main__":
    sys.exit(main())
