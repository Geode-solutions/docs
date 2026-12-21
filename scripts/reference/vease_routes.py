"""Generate the reference of the Vease controller HTTP routes from the released schemas.

    uv run --project scripts/reference scripts/reference/vease_routes.py
    VEASE_SCHEMAS=path/to/vease_schemas.json npm run reference:vease

1. Read the Vease version from .reference-cache/versions.lock.json (written by
   versions.py, or here when there is no lock yet).
2. Download vease-<version>.tgz from the v<version> release of Geode-solutions/Vease, and
   keep its package/vease_schemas.json in .reference-cache/vease/<version>/. With the
   VEASE_SCHEMAS environment variable, read that file instead, not cached, to check the
   pages of unreleased schemas: the pages still show the pinned version.
3. Write one page per route group of `api.controller`, reference/vease/routes/<group>.md
   (the routes directly under the controller, such as version and colormaps, go to
   general.md), and the sidebar fragment reference/vease/routes/sidebar.json. The routes
   used only by the Vease browser, under `internal` (`commands` and `files` in older
   releases), are left out.

Each route lists its methods, its full path, its description, then its parameters and its
response as tables, with a Description column when the schemas have some. Nested objects
are flattened with dotted names (`camera.zoom`), array items with brackets
(`slices[].axis`), map values with `*` (`style.*.size`, the allowed keys in the Values
column), and `$ref` resolved. A binary response is a file; the upload fields of
UPLOAD_FIELDS are file fields of a multipart/form-data body.
"""

from __future__ import annotations

import html
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from dataclasses import dataclass, field, replace
from pathlib import Path

import render
import versions
from versions import CACHE_DIR, ROOT

REPO = "Geode-solutions/Vease"
SCHEMAS_MEMBER = "package/vease_schemas.json"
VEASE_CACHE = CACHE_DIR / "vease"
ROUTES_DIR = ROOT / "reference" / "vease" / "routes"
ROUTES_LINK = "/reference/vease/routes"
CONTROLLER_ID = "api/controller/"
GENERAL = "general"
# Overrides the release schemas with a local vease_schemas.json
SCHEMAS_ENV = "VEASE_SCHEMAS"
# First segments of the routes used only by the Vease browser: `internal`, and `commands`
# and `files` at the top level in older releases
INTERNAL_GROUPS = ("internal", "commands", "files")
# Route (path after controller) -> its file fields, sent as multipart/form-data: the
# schemas type them as strings
UPLOAD_FIELDS = {("data", "load"): ("file",)}
# The `response` of a route that answers with a file rather than JSON
BINARY = "binary"

log = logging.getLogger("reference.vease_routes")


@dataclass(frozen=True)
class Route:
    """A controller route: its path segments after /api/controller, methods and schema."""

    segments: tuple[str, ...]
    methods: tuple[str, ...]
    schema: dict

    @property
    def path(self) -> str:
        return "/" + CONTROLLER_ID + "/".join(self.segments)


@dataclass
class Row:
    """A row of a parameter or response table; values hold Markdown (code spans)."""

    name: str
    type: str
    required: bool
    values: list[str] = field(default_factory=list)
    description: str = ""


# --- routes, pages and anchors ----------------------------------------------


def collect_routes(controller: dict, prefix: tuple[str, ...] = ()) -> list[Route]:
    """The routes of the controller tree, in schema order, but the routes used only by the
    Vease browser (INTERNAL_GROUPS).

    A route is a node with `route` and `methods`; its path comes from its `$id`, or from
    the keys of the tree when it has none.
    """
    routes = []
    for key, node in controller.items():
        if not isinstance(node, dict):
            continue
        if "route" in node and "methods" in node:
            schema_id = node.get("$id", "")
            if schema_id.startswith(CONTROLLER_ID):
                segments = tuple(schema_id.removeprefix(CONTROLLER_ID).split("/"))
            else:
                segments = (*prefix, key)
            if segments[0] in INTERNAL_GROUPS:
                continue
            methods = tuple(method.upper() for method in node["methods"])
            routes.append(Route(segments, methods, node))
        else:
            routes.extend(collect_routes(node, (*prefix, key)))
    return routes


def page_of(segments: tuple[str, ...]) -> str:
    """The page of a route: the first segment after controller, or general."""
    return segments[0] if len(segments) > 1 else GENERAL


def section_of(segments: tuple[str, ...]) -> tuple[str, ...]:
    """The section of a route in its page: the object type and part (mesh, points)."""
    return segments[1:-1][:2]


def group_routes(routes: list[Route]) -> dict[str, dict[tuple[str, ...], list[Route]]]:
    """Page -> section -> routes: general first, then by name; sections and routes sorted."""
    groups: dict[str, dict[tuple[str, ...], list[Route]]] = {}
    for found in routes:
        sections = groups.setdefault(page_of(found.segments), {})
        sections.setdefault(section_of(found.segments), []).append(found)
    return {
        page: {
            section: sorted(groups[page][section], key=lambda r: r.segments)
            for section in sorted(groups[page])
        }
        for page in sorted(groups, key=lambda page: (page != GENERAL, page))
    }


def route_anchor(found: Route) -> str:
    """The id of a route heading: its methods and its path after controller."""
    return render.anchor_id("-".join([m.lower() for m in found.methods] + list(found.segments)))


def route_heading(found: Route, level: int) -> str:
    return render.heading(level, f"{', '.join(found.methods)} {found.path}", route_anchor(found))


def page_link(page: str) -> str:
    return f"{ROUTES_LINK}/{page}"


def page_title(page: str) -> str:
    return page.replace("_", " ").capitalize()


def section_title(section: tuple[str, ...]) -> str:
    words = [part.replace("_", " ") for part in section]
    return ": ".join([words[0].capitalize(), *words[1:]])


def section_anchor(section: tuple[str, ...]) -> str:
    return render.anchor_id("-".join(section))


# --- schemas ----------------------------------------------------------------


def _pointer(root: dict, pointer: str) -> object | None:
    node: object = root
    for part in pointer.split("/")[1:]:
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict) and part in node:
            node = node[part]
        elif isinstance(node, list) and part.isdigit() and int(part) < len(node):
            node = node[int(part)]
        else:
            return None
    return node


# A boolean schema as an object: `true` accepts any value, `false` none
NEVER = {"not": {}}


def _object_schema(schema: dict | bool) -> dict:
    if schema is True:
        return {}
    if schema is False:
        return NEVER
    return schema


def _resolve(
    schema: dict | bool, roots: tuple[dict, ...], seen: frozenset[str]
) -> tuple[dict, str, frozenset[str], bool]:
    """(schema with its $ref resolved, the name of the ref, the refs seen, cycle?).

    A local ref (`#/$defs/X`) is looked up in each root in turn: the schema of the route,
    then the whole document. An unresolved ref stays as is. A boolean schema becomes an
    object (see _object_schema).
    """
    schema = _object_schema(schema)
    ref = schema.get("$ref")
    if not isinstance(ref, str):
        return schema, "", seen, False
    name = ref.rstrip("/").rsplit("/", 1)[-1]
    if ref in seen:
        return schema, name, seen, True
    target = None
    if ref.startswith("#"):
        for root in roots:
            target = _pointer(root, ref[1:])
            if isinstance(target, dict):
                break
    if not isinstance(target, dict):
        return schema, name, seen, True
    merged = {**target, **{k: v for k, v in schema.items() if k != "$ref"}}
    resolved, _, seen, cycle = _resolve(merged, roots, seen | {ref})
    return resolved, name, seen, cycle


def _merge_all_of(schema: dict, roots: tuple[dict, ...], seen: frozenset[str]) -> dict:
    if "allOf" not in schema:
        return schema
    merged = {k: v for k, v in schema.items() if k != "allOf"}
    properties = dict(merged.get("properties", {}))
    required = list(merged.get("required", []))
    for part in schema["allOf"]:
        part, _, _, _ = _resolve(part, roots, seen)
        part = _merge_all_of(part, roots, seen)
        properties.update(part.get("properties", {}))
        required.extend(r for r in part.get("required", []) if r not in required)
        for key, value in part.items():
            if key not in ("properties", "required"):
                merged.setdefault(key, value)
    if properties:
        merged["properties"] = properties
    if required:
        merged["required"] = required
    return merged


def _value_type(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    return "object"


def _is_object(schema: dict) -> bool:
    kind = schema.get("type")
    return kind == "object" or (
        kind is None and any(key in schema for key in ("properties", "patternProperties", "additionalProperties"))
    )


def type_label(schema: dict | bool, *roots: dict, seen: frozenset[str] = frozenset()) -> str:
    """The type of a schema: `string`, `array<number>`, an object's title, `A | B`...,
    `any` for a schema that accepts any value (`true`), `never` for one that accepts
    none (`false`)."""
    resolved, ref_name, seen, cycle = _resolve(schema, roots, seen)
    if cycle:
        return resolved.get("title") or ref_name or "any"
    if resolved.get("not") in ({}, True):
        return "never"
    resolved = _merge_all_of(resolved, roots, seen)
    alternatives = resolved.get("oneOf") or resolved.get("anyOf")
    if alternatives:
        labels = [type_label(alt, *roots, seen=seen) for alt in alternatives]
        return " | ".join(dict.fromkeys(labels))
    kind = resolved.get("type")
    if isinstance(kind, list):
        return " | ".join(kind)
    if _is_object(resolved):
        return resolved.get("title") or ref_name or "object"
    if kind == "array":
        items = resolved.get("items")
        return f"array<{type_label(items, *roots, seen=seen)}>" if isinstance(items, dict) else "array"
    if kind:
        return kind
    if "const" in resolved:
        return _value_type(resolved["const"])
    if "enum" in resolved:
        return " | ".join(dict.fromkeys(_value_type(value) for value in resolved["enum"]))
    return "any"


def _display(value: object) -> str:
    return value if isinstance(value, str) else json.dumps(value)


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" + ("" if number == 1 else "s")


def _bounds(schema: dict, low: str, high: str, exact: str, at_least: str, at_most: str) -> list[str]:
    minimum, maximum = schema.get(low), schema.get(high)
    if minimum is not None and minimum == maximum:
        return [exact.format(minimum)]
    found = []
    if minimum is not None:
        found.append(at_least.format(minimum))
    if maximum is not None:
        found.append(at_most.format(maximum))
    return found


def constraints(schema: dict, roots: tuple[dict, ...] = (), seen: frozenset[str] = frozenset()) -> list[str]:
    """The Values cell of a schema: enum, const, bounds, pattern, default... as Markdown."""
    found = []
    if "enum" in schema:
        found.append(", ".join(code(_display(value)) for value in schema["enum"]))
    if "const" in schema:
        found.append(code(_display(schema["const"])))
    found += _bounds(schema, "minLength", "maxLength", "length {}", "length ≥ {}", "length ≤ {}")
    if "pattern" in schema:
        found.append(f"pattern {code(schema['pattern'])}")
    if "format" in schema:
        found.append(f"format {code(schema['format'])}")
    for key, symbol, exclusive_key, exclusive_symbol in (
        ("minimum", "≥", "exclusiveMinimum", ">"),
        ("maximum", "≤", "exclusiveMaximum", "<"),
    ):
        exclusive = schema.get(exclusive_key)
        if isinstance(exclusive, bool):  # draft 4: a flag on minimum/maximum
            if key in schema:
                found.append(f"{exclusive_symbol if exclusive else symbol} {_display(schema[key])}")
            continue
        if key in schema:
            found.append(f"{symbol} {_display(schema[key])}")
        if exclusive is not None:
            found.append(f"{exclusive_symbol} {_display(exclusive)}")
    minimum, maximum = schema.get("minItems"), schema.get("maxItems")
    if minimum is not None and minimum == maximum:
        found.append(_count(minimum, "item"))
    else:
        if minimum is not None:
            found.append(f"at least {_count(minimum, 'item')}")
        if maximum is not None:
            found.append(f"at most {_count(maximum, 'item')}")
    if schema.get("uniqueItems"):
        found.append("unique items")
    if schema.get("type") == "array" and isinstance(schema.get("items"), dict):
        items, _, item_seen, _ = _resolve(schema["items"], roots, seen)
        if not _has_children(items, roots, item_seen):
            each = constraints(items, roots, item_seen)
            if each:
                found.append("each: " + ", ".join(each))
    if "default" in schema:
        found.append(f"default {code(_display(schema['default']))}")
    if schema.get("deprecated"):
        found.append("deprecated")
    return found


def _has_children(schema: dict, roots: tuple[dict, ...], seen: frozenset[str]) -> bool:
    return bool(_rows(schema, "x", roots, seen, ()))


def _rows(
    schema: dict, prefix: str, roots: tuple[dict, ...], seen: frozenset[str], variants: tuple[str, ...]
) -> list[Row]:
    """The rows of what schema holds: its properties, map values, variants or items."""
    schema, _, seen, cycle = _resolve(schema, roots, seen)
    if cycle:
        return []
    schema = _merge_all_of(schema, roots, seen)
    rows: list[Row] = []
    alternatives = schema.get("oneOf") or schema.get("anyOf") or []
    for index, alternative in enumerate(alternatives, start=1):
        resolved, _, _, _ = _resolve(alternative, roots, seen)
        title = resolved.get("title")
        variant = f"variant {code(title)}" if title else f"variant {index}"
        rows += _rows(alternative, prefix, roots, seen, (*variants, variant))
    if schema.get("type") == "array" and isinstance(schema.get("items"), dict):
        return rows + _rows(schema["items"], f"{prefix}[]", roots, seen, variants)
    required = set(schema.get("required", []))
    for name, prop in schema.get("properties", {}).items():
        full = f"{prefix}.{name}" if prefix else name
        rows += _property_rows(full, prop, name in required, roots, seen, variants)
    full = f"{prefix}.*" if prefix else "*"
    for pattern, prop in schema.get("patternProperties", {}).items():
        rows += _property_rows(full, prop, False, roots, seen, variants, [_pattern_keys(pattern)])
    extra = schema.get("additionalProperties")
    if isinstance(extra, dict):
        rows += _property_rows(full, extra, False, roots, seen, variants, ["any key"])
    return rows


def _pattern_keys(pattern: str) -> str:
    """The Values cell of the keys a patternProperties pattern allows: the names of a
    plain alternation (`^(a|b)$`), else the pattern."""
    names = re.fullmatch(r"\^\(([\w-]+(?:\|[\w-]+)*)\)\$", pattern)
    if names:
        return "keys " + ", ".join(code(name) for name in names.group(1).split("|"))
    return f"keys matching {code(pattern)}"


def _property_rows(
    name: str,
    prop: dict | bool,
    required: bool,
    roots: tuple[dict, ...],
    seen: frozenset[str],
    variants: tuple[str, ...],
    first_values: list[str] | None = None,
) -> list[Row]:
    """The row of a property, then the rows of what it holds."""
    prop = _object_schema(prop)
    resolved, _, inner_seen, cycle = _resolve(prop, roots, seen)
    resolved = _merge_all_of(resolved, roots, inner_seen)
    children = [] if cycle else _rows(resolved, name, roots, inner_seen, variants)
    values = [*variants, *(first_values or []), *constraints(resolved, roots, inner_seen)]
    keyword = "oneOf" if "oneOf" in resolved else "anyOf" if "anyOf" in resolved else ""
    if keyword:
        # Scalar variants (`string | integer`) are told by the type: no rows below
        if any(_rows(alternative, name, roots, inner_seen, ()) for alternative in resolved[keyword]):
            values.append(f"{'one' if keyword == 'oneOf' else 'any'} of the variants below")
    elif (
        _is_object(resolved)
        and not cycle
        and not resolved.get("properties")
        and not resolved.get("patternProperties")
        and resolved.get("additionalProperties") is False
    ):
        values.append("empty")
    description = prop.get("description") or resolved.get("description") or ""
    row = Row(name, type_label(prop, *roots, seen=seen), required, values, description)
    return [row, *children]


def flatten(schema: dict, *documents: dict) -> list[Row]:
    """The table rows of a schema's properties, nested ones flattened.

    `$ref`s are resolved against the schema itself, then against each document.
    """
    return _rows(schema, "", (schema, *documents), frozenset(), ())


# --- rendering --------------------------------------------------------------


def code(text: str) -> str:
    """Inline code; `<code v-pre>` when it holds a Vue interpolation."""
    if "{{" in text or "}}" in text:
        return f"<code v-pre>{html.escape(text, quote=False)}</code>"
    if text == "":
        return '`""`'
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    if longest:
        marker = "`" * (longest + 1)
        return f"{marker} {text} {marker}"
    return f"`{text}`"


def _cell(text: str) -> str:
    return " ".join(text.split("\n")).replace("|", r"\|")


def render_table(rows: list[Row]) -> str:
    """A Markdown table of rows; the Description column only when a row has one."""
    described = any(row.description for row in rows)
    header = ["Name", "Type", "Required", "Values"] + (["Description"] if described else [])
    lines = ["| " + " | ".join(header) + " |", "|" + " --- |" * len(header)]
    for row in rows:
        cells = [code(row.name), code(row.type), "yes" if row.required else "no", "; ".join(row.values)]
        if described:
            cells.append(render.escape_text(row.description))
        lines.append("| " + " | ".join(_cell(cell) for cell in cells) + " |")
    return "\n".join(lines)


def _table_or_none(rows: list[Row]) -> str:
    return render_table(rows) if rows else "None."


def upload_fields(found: Route) -> tuple[str, ...]:
    """The file fields of a route that its schema has: its request is then
    multipart/form-data."""
    properties = found.schema.get("properties", {})
    return tuple(name for name in UPLOAD_FIELDS.get(found.segments, ()) if name in properties)


def _parameters(found: Route, documents: tuple[dict, ...]) -> list[str]:
    """The parameters table, after a note on the multipart/form-data body of an upload."""
    rows = flatten(found.schema, *documents)
    files = upload_fields(found)
    if not files:
        return [_table_or_none(rows)]
    rows = [replace(row, type="file") if row.name in files else row for row in rows]
    fields = "is a file field" if len(files) == 1 else "are file fields"
    names = ", ".join(code(name) for name in files)
    return [f"The request body is `multipart/form-data`, not JSON: {names} {fields}.", render_table(rows)]


def _response(response: dict, found: Route, documents: tuple[dict, ...]) -> list[str]:
    """The response table, or the description of a file for a binary response."""
    if response.get("format") == BINARY:
        description = response.get("description")
        return ["A file (binary body).", *([render.escape_text(description)] if description else [])]
    return [_table_or_none(flatten(response, found.schema, *documents))]


def render_route(found: Route, level: int, document: dict | None = None) -> str:
    """A route: heading, request line, description, parameters and response tables."""
    documents = (document,) if document else ()
    request = "\n".join(f"{method} {found.path}" for method in found.methods)
    parts = [route_heading(found, level), f"```http\n{request}\n```"]
    if found.schema.get("description"):
        parts.append(render.escape_text(found.schema["description"]))
    parts += ["**Parameters**", *_parameters(found, documents)]
    response = found.schema.get("response")
    if isinstance(response, dict):
        parts += ["**Response**", *_response(response, found, documents)]
    return "\n\n".join(parts)


def render_page(
    page: str, sections: dict[tuple[str, ...], list[Route]], version: str, document: dict | None = None
) -> str:
    """The page of a route group: by section (object type and part) when it has some."""
    count = sum(len(routes) for routes in sections.values())
    where = "directly under /" + CONTROLLER_ID.rstrip("/") if page == GENERAL else f"under /{CONTROLLER_ID}{page}"
    parts = [
        render.front_matter(
            f"{page_title(page)} routes — Vease HTTP API (Vease {version})",
            f"The {count} HTTP route{'s' if count != 1 else ''} of the Vease {version} controller {where}: "
            "methods, parameters and responses.",
        ),
        f"# {page_title(page)} routes",
        (
            f"HTTP routes of the Vease controller, from the `vease_schemas.json` of Vease {version}. "
            "Routes used only by the Vease browser are not listed."
        ),
    ]
    has_sections = any(sections)
    for section, routes in sections.items():
        if has_sections:
            title, anchor = (section_title(section), section_anchor(section)) if section else ("General", GENERAL)
            parts.append(render.heading(2, title, anchor))
        parts += [render_route(found, 3 if has_sections else 2, document) for found in routes]
    return "\n\n".join(parts) + "\n"


def sidebar(groups: dict[str, dict]) -> list[dict]:
    """The sidebar fragment: one group, one item per page."""
    return [
        {
            "text": "HTTP routes",
            "collapsed": False,
            "items": [{"text": page_title(page), "link": page_link(page)} for page in groups],
        }
    ]


# --- main -------------------------------------------------------------------


def _download(version: str, directory: Path) -> Path:
    """Download vease-<version>.tgz with gh, or over HTTPS when gh cannot."""
    name = f"vease-{version}.tgz"
    tarball = directory / name
    try:
        subprocess.run(
            ["gh", "release", "download", f"v{version}", "-R", REPO, "-p", name, "-D", str(directory), "--clobber"],
            check=True,
            capture_output=True,
            text=True,
        )
        return tarball
    except (FileNotFoundError, subprocess.CalledProcessError) as error:
        detail = getattr(error, "stderr", "") or error
        log.info("gh release download failed (%s): downloading over HTTPS", str(detail).strip())
    url = f"https://github.com/{REPO}/releases/download/v{version}/{name}"
    with urllib.request.urlopen(url, timeout=120) as response, tarball.open("wb") as out:
        shutil.copyfileobj(response, out)
    return tarball


def fetch_schemas(version: str) -> Path:
    """The vease_schemas.json of a Vease release, downloaded once per version."""
    target = VEASE_CACHE / version / "vease_schemas.json"
    if target.exists():
        log.info("cached: %s", target.relative_to(ROOT))
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    tarball = _download(version, target.parent)
    with tarfile.open(tarball, "r:gz") as archive:
        member = archive.extractfile(SCHEMAS_MEMBER)
        if member is None:
            raise RuntimeError(f"{tarball.name}: {SCHEMAS_MEMBER} is not a file")
        data = member.read()
    json.loads(data)  # fail here, not on the next run, on a broken file
    partial = target.with_suffix(".json.part")
    partial.write_bytes(data)
    partial.replace(target)
    tarball.unlink()
    log.info("extracted %s", target.relative_to(ROOT))
    return target


def vease_version() -> str:
    version = versions.read_lock().get("vease") or versions.update_lock().get("vease")
    if not version:
        raise RuntimeError("vease: no version in the Versions files")
    return version


def schemas_override() -> Path | None:
    """The local vease_schemas.json that SCHEMAS_ENV names, if any."""
    value = os.environ.get(SCHEMAS_ENV)
    return Path(value).expanduser().resolve() if value else None


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    version = vease_version()
    schemas = schemas_override()
    if schemas:
        log.warning("%s: reading %s, not the schemas of the Vease %s release", SCHEMAS_ENV, schemas, version)
    else:
        schemas = fetch_schemas(version)
    document = json.loads(schemas.read_text())
    groups = group_routes(collect_routes(document["api"]["controller"]))

    shutil.rmtree(ROUTES_DIR, ignore_errors=True)
    ROUTES_DIR.mkdir(parents=True)
    for page, sections in groups.items():
        path = ROUTES_DIR / f"{page}.md"
        path.write_text(render_page(page, sections, version, document))
        count = sum(len(routes) for routes in sections.values())
        log.info("%s: %d routes", path.relative_to(ROOT), count)
    (ROUTES_DIR / "sidebar.json").write_text(json.dumps(sidebar(groups), indent=2) + "\n")
    log.info("wrote %d pages for Vease %s", len(groups), version)
    return 0


if __name__ == "__main__":
    sys.exit(main())
