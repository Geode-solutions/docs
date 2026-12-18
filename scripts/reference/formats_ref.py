"""Generate the format tables of reference/formats.md from the released packages.

    uv run --project scripts/reference scripts/reference/formats_ref.py
    npm run reference:formats

Needs the venv of the Python reference (.reference-cache/py, made by python_ref.py) at
the versions of the lock.

1. Run formats_probe.py with the venv interpreter, once per open-source package of
   modules.yml: importing a package registers its readers and writers in the OpenGeode
   factories, and the probe lists the extensions of every type. A package owns the
   formats it adds to those of the documented packages it imports (OpenGeode-IO: the
   formats registered once opengeode_io is imported, minus those of opengeode).
   The commercial packages are not imported: they may need a license to, and register no
   file formats.
2. Merge the notes of scripts/reference/format-notes.yml, the human knowledge (settings
   files, supported versions, requirements). A note whose format is no longer registered
   fails the run.
3. Write .reference-cache/formats.md: native formats (.og_*) by package, then the other
   formats by package. scripts/formats-table.mjs copies it, before each VitePress build,
   into reference/_partials/formats.md, which reference/formats.md includes.
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import yaml

import python_ref
import versions
from versions import CACHE_DIR, SCRIPTS_DIR, Module

PROBE = SCRIPTS_DIR / "formats_probe.py"
NOTES_FILE = SCRIPTS_DIR / "format-notes.yml"
OUTPUT_FILE = CACHE_DIR / "formats.md"
DIRECTIONS = ("input", "output")
ALL_TYPES = "*"
NATIVE_PREFIX = "og_"
TIME_SERIES = "TimeSeries"

log = logging.getLogger("reference.formats")

# {type name: {"input": {extensions}, "output": {extensions}}}
Formats = dict[str, dict[str, set[str]]]
# {package: {extension: {type name or "*": note}}}, a note being {direction or "*": text}
Notes = dict[str, dict[str, dict[str, dict[str, str]]]]


@dataclass(frozen=True)
class Row:
    """A row of a format table: extensions read and/or written for the same types, with
    the same note."""

    extensions: tuple[str, ...]
    types: tuple[str, ...]
    input: bool
    output: bool
    note: str


# --- formats of each package -------------------------------------------------


def run_probe(python: Path, import_name: str, documented: list[str]) -> dict:
    """The probe of a package: its formats, the documented packages it imports, its
    exported types and its version (see formats_probe.py)."""
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory) / "probe.json"
        subprocess.run([str(python), "-I", str(PROBE), str(output), import_name, *documented], check=True)
        return json.loads(output.read_text())


def own_formats(probes: dict[str, dict]) -> dict[str, Formats]:
    """The formats each package adds to those of the documented packages it imports, by
    import name; types keep the order of the probe (registration order)."""
    owned = {}
    for import_name, probe in probes.items():
        dependencies = [probes[name] for name in probe["loaded"] if name != import_name and name in probes]
        formats: Formats = {}
        for type_name, entry in probe["formats"].items():
            for direction in DIRECTIONS:
                inherited = set().union(
                    *(dependency["formats"].get(type_name, {}).get(direction, ()) for dependency in dependencies)
                )
                extensions = set(entry[direction]) - inherited
                if extensions:
                    formats.setdefault(type_name, {"input": set(), "output": set()})[direction] = extensions
        owned[import_name] = formats
    return owned


def extensions_of(formats: Formats) -> dict[str, dict[str, set[str]]]:
    """{extension: {type name: {directions}}} of the formats of a package."""
    by_extension: dict[str, dict[str, set[str]]] = {}
    for type_name, entry in formats.items():
        for direction in DIRECTIONS:
            for extension in entry[direction]:
                by_extension.setdefault(extension, {}).setdefault(type_name, set()).add(direction)
    return by_extension


# --- notes --------------------------------------------------------------------


def parse_notes(data: object, source: str = "notes") -> Notes:
    """Check and normalize the notes: package -> extension -> type name (or "*") ->
    a text for whatever the format does ({"*": text}), or {input: text, output: text}."""

    def mapping(value: object, where: str) -> dict:
        if not isinstance(value, dict):
            raise ValueError(f"{source}: {where}: expected a mapping, got {value!r}")
        return value

    notes: Notes = {}
    for package, extensions in mapping(data or {}, "top level").items():
        for extension, types in mapping(extensions, package).items():
            extension = str(extension)
            if extension.startswith("."):
                raise ValueError(f"{source}: {package}: write {extension!r} without its leading dot")
            for type_name, note in mapping(types, f"{package}.{extension}").items():
                where = f"{package}.{extension}.{type_name}"
                if isinstance(note, str):
                    note = {ALL_TYPES: note} if note.strip() else {}
                for direction, text in mapping(note, where).items():
                    if direction not in (*DIRECTIONS, ALL_TYPES) or not isinstance(text, str) or not text.strip():
                        raise ValueError(f"{source}: {where}: expected input or output and a text, got {direction!r}")
                notes.setdefault(package, {}).setdefault(extension, {})[type_name] = {
                    direction: " ".join(text.split()) for direction, text in note.items()
                }
    return notes


def load_notes(path: Path | None = None) -> Notes:
    """The notes of format-notes.yml, checked."""
    path = path or NOTES_FILE
    return parse_notes(yaml.safe_load(path.read_text()), path.name)


def stale_notes(notes: Notes, formats_by_package: dict[str, Formats]) -> list[str]:
    """The notes of the documented packages whose format is not registered: the package,
    the extension, the type (for "*": any type) or the direction of the note."""
    stale = []
    for package, extensions in notes.items():
        if package not in formats_by_package:
            continue
        registered = extensions_of(formats_by_package[package])
        for extension, types in extensions.items():
            where = f"{package}: .{extension}"
            if extension not in registered:
                stale.append(f"{where}: not registered")
                continue
            for type_name, note in types.items():
                if type_name == ALL_TYPES:
                    directions = set().union(*registered[extension].values())
                elif type_name in registered[extension]:
                    directions = registered[extension][type_name]
                else:
                    stale.append(f"{where} {type_name}: not registered")
                    continue
                for direction in sorted(set(note) - directions - {ALL_TYPES}):
                    stale.append(f"{where} {type_name}: no {direction}")
    return stale


def note_of(notes: Notes, package: str, extension: str, type_name: str, direction: str) -> str:
    """The note of a format: the note of its type, else the note of every type of its
    extension, else none; a note of the direction first, then a note of both."""
    types = notes.get(package, {}).get(extension, {})
    for key in (type_name, ALL_TYPES):
        note = types.get(key, {})
        if direction in note or ALL_TYPES in note:
            return note.get(direction, note.get(ALL_TYPES))
    return ""


# --- rows ---------------------------------------------------------------------


def rows_of(package: str, formats: Formats, notes: Notes) -> list[Row]:
    """The rows of the formats of a package: a format read and written with different
    notes gives two rows; then the types of the same extension, directions and note
    share a row, and so do the extensions of the same types, directions and note
    (.tif, .tiff). Sorted by extension, the read formats first."""
    order = {type_name: index for index, type_name in enumerate(formats)}
    cells: dict[tuple[str, bool, bool, str], list[str]] = {}
    for extension, types in sorted(extensions_of(formats).items()):
        for type_name in sorted(types, key=order.__getitem__):
            directions = types[type_name]
            texts = {direction: note_of(notes, package, extension, type_name, direction) for direction in directions}
            if len(set(texts.values())) > 1:
                parts = [({direction}, texts[direction]) for direction in DIRECTIONS]
            else:
                parts = [(directions, next(iter(texts.values())))]
            for part_directions, note in parts:
                key = (extension, "input" in part_directions, "output" in part_directions, note)
                cells.setdefault(key, []).append(type_name)
    merged: dict[tuple[tuple[str, ...], bool, bool, str], list[str]] = {}
    for (extension, read, write, note), type_names in cells.items():
        merged.setdefault((tuple(type_names), read, write, note), []).append(extension)
    rows = [
        Row(tuple(extensions), type_names, read, write, note)
        for (type_names, read, write, note), extensions in merged.items()
    ]
    return sorted(rows, key=lambda row: (row.extensions[0], not row.input, order[row.types[0]]))


# --- render -------------------------------------------------------------------


def type_cell(type_name: str, exports: dict[str, str], links: dict[str, str]) -> str:
    """A type name, linked to its Python reference when documented; a factory of no
    registered type named <Type>TimeSeries reads "<Type> time series"."""
    suffix = ""
    if type_name not in exports and type_name.endswith(TIME_SERIES) and type_name[: -len(TIME_SERIES)] in exports:
        type_name, suffix = type_name[: -len(TIME_SERIES)], " time series"
    code = f"`{type_name}`"
    link = links.get(exports.get(type_name, ""))
    return (f"[{code}]({link})" if link else code) + suffix


def render_table(rows: list[Row], exports: dict[str, str], links: dict[str, str]) -> str:
    """A Markdown table of rows; the Notes column only when a row has a note."""
    with_notes = any(row.note for row in rows)
    header = ["Extension", "Object type", "Input", "Output"] + (["Notes"] if with_notes else [])
    lines = ["| " + " | ".join(header) + " |", "|" + " --- |" * len(header)]
    for row in rows:
        cells = [
            ", ".join(f".{extension}" for extension in row.extensions),
            " ".join(type_cell(type_name, exports, links) for type_name in row.types),
            "✓" if row.input else "",
            "✓" if row.output else "",
        ]
        if with_notes:
            cells.append(row.note.replace("|", "\\|"))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def render_formats(
    modules: list[Module],
    resolved: dict[str, str],
    formats_by_package: dict[str, Formats],
    notes: Notes,
    exports: dict[str, str],
    links: dict[str, str],
) -> str:
    """The Markdown included by reference/formats.md: the native formats (.og_*) by
    package, then the other formats by package; a package without any is left out."""
    parts = [
        (
            "<!-- Generated by scripts/reference/formats_ref.py from the formats the packages register "
            "and scripts/reference/format-notes.yml -->"
        )
    ]
    for title, native in (("Native file formats", True), ("Supported file formats", False)):
        sections = []
        for module in modules:
            formats = formats_by_package.get(module.name, {})
            selected = {
                type_name: {
                    direction: {ext for ext in entry[direction] if ext.startswith(NATIVE_PREFIX) == native}
                    for direction in DIRECTIONS
                }
                for type_name, entry in formats.items()
            }
            selected = {name: entry for name, entry in selected.items() if entry["input"] or entry["output"]}
            if not selected:
                continue
            rows = rows_of(module.name, selected, notes)
            sections.append(
                f"### {module.title}\n\n"
                f"Registered by `{module.name}` {resolved[module.name]} "
                f"(Python: `import {module.import_name}`).\n\n" + render_table(rows, exports, links)
            )
        if sections:
            parts.append(f"## {title}\n\n" + "\n\n".join(sections))
    return "\n\n".join(parts) + "\n"


# --- main ---------------------------------------------------------------------


def read_links(path: Path | None = None) -> dict[str, str]:
    """{public name: link} of the Python reference, empty when it is not generated."""
    path = path or python_ref.INDEX_FILE
    if not path.exists():
        log.warning("%s missing: the types are not linked to the Python reference", path.name)
        return {}
    return {qualname: entry["link"] for qualname, entry in json.loads(path.read_text()).items()}


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    python = python_ref.VENV_DIR / "bin" / "python"
    if not python.exists():
        log.error("%s missing: run npm run reference:python first", python)
        return 1
    resolved = versions.read_lock()
    modules = [m for m in versions.load_modules() if m.section == "open-source" and m.name in resolved]
    import_names = [module.import_name for module in modules]
    probes = {}
    for module in modules:
        probe = run_probe(python, module.import_name, import_names)
        if probe["version"] != resolved[module.name]:
            log.error(
                "%s %s installed, %s locked: run npm run reference:python first",
                module.name,
                probe["version"],
                resolved[module.name],
            )
            return 1
        probes[module.import_name] = probe
    owned = own_formats(probes)
    formats_by_package = {module.name: owned[module.import_name] for module in modules}
    exports = {name: qualname for probe in probes.values() for name, qualname in probe["exports"].items()}

    notes = load_notes()
    for package in sorted(set(notes) - set(formats_by_package)):
        log.warning("%s: notes of a package that is not documented: not checked", package)
    stale = stale_notes(notes, formats_by_package)
    for message in stale:
        log.error("%s: note of a format that is not registered (%s)", message, NOTES_FILE.name)
    if stale:
        return 1

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(render_formats(modules, resolved, formats_by_package, notes, exports, read_links()))
    for module in modules:
        count = len(extensions_of(formats_by_package[module.name]))
        log.info("%s: %d extensions", module.name, count)
    log.info("wrote %s", OUTPUT_FILE.relative_to(versions.ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
