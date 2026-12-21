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
   releases, which have no `internal`), are left out.
4. Link each route and the method of the `vease` Python client that calls it, both ways,
   when the Python reference is there (run python_ref.py first): the resources of the
   client mirror the route tree (client_methods).

Each page starts with a curl example of one of its routes (example_route), with the
required parameters of its schema. Each route lists its methods, its full path, the client
method that calls it, its description, then its parameters, with where they go (query
string, JSON body or multipart/form-data body), and its response as tables, with a
Description column when the schemas have some. Nested objects are flattened with dotted
names (`camera.zoom`), array items with brackets (`slices[].axis`), map values with `*`
(`style.*.size`, the allowed keys in the Values column), and `$ref` resolved. A binary
response is a file; a request property with a `contentMediaType` is a file field of a
multipart/form-data body (upload_fields).
"""

from __future__ import annotations

import html
import json
import logging
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from dataclasses import dataclass, field, replace
from pathlib import Path

import crosslink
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
# The group of the routes used only by the Vease browser, and their groups at the top level
# in older releases, which have no `internal`
INTERNAL = "internal"
LEGACY_INTERNAL_GROUPS = ("commands", "files")
# The `response` of a route that answers with a file rather than JSON
BINARY = "binary"
# The file that the curl example of an upload sends
UPLOAD_EXAMPLE = "model.og_brep"
# The hand-written page that shows the whole flow over HTTP, from a file to a screenshot
FLOW_LINK = "/reference/vease/#drive-vease-over-http"
# The symbol index of the Python reference and the members each class inherits
# (python_ref.py), and the pages of the Python client
PYTHON_INDEX = CACHE_DIR / "python-index.json"
PYTHON_INHERITED = CACHE_DIR / "python-inherited.json"
CLIENT_FOLDER = "reference/vease/client"
# The class of the client object, whose resources mirror the route tree, and its name in
# the examples
CLIENT_CLASS = "vease.Vease"
CLIENT_NAME = "vease"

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


def collect_routes(controller: dict) -> list[Route]:
    """The routes of the controller tree, in schema order, but the routes used only by the
    Vease browser: those of INTERNAL, or of LEGACY_INTERNAL_GROUPS when the controller has
    no INTERNAL.

    A route is a node with `route` and `methods`; its path comes from its `$id`, or from
    the keys of the tree when it has none.
    """
    skipped = (INTERNAL,) if INTERNAL in controller else LEGACY_INTERNAL_GROUPS
    return _collect(controller, (), skipped)


def _collect(controller: dict, prefix: tuple[str, ...], skipped: tuple[str, ...]) -> list[Route]:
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
            if segments[0] in skipped:
                continue
            methods = tuple(method.upper() for method in node["methods"])
            routes.append(Route(segments, methods, node))
        else:
            routes.extend(_collect(node, (*prefix, key), skipped))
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


def route_link(found: Route) -> str:
    return f"{page_link(page_of(found.segments))}#{route_anchor(found)}"


def route_name(found: Route) -> str:
    """The methods and the full path of a route: `POST /api/controller/data/load`."""
    return f"{', '.join(found.methods)} {found.path}"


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
    if "contentMediaType" in schema:
        found.append(f"media type {code(schema['contentMediaType'])}")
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


# Where the parameters of a route that is neither a GET nor an upload go
JSON_BODY = "As a JSON body (`Content-Type: application/json`)."


def upload_fields(found: Route, *documents: dict) -> tuple[str, ...]:
    """The file fields of a route: the properties of its request whose schema, `$ref`
    resolved, has a `contentMediaType`. Its request is then multipart/form-data."""
    roots = (found.schema, *documents)
    return tuple(
        name
        for name, prop in found.schema.get("properties", {}).items()
        if "contentMediaType" in _resolve(prop, roots, frozenset())[0]
    )


def _parameters(found: Route, documents: tuple[dict, ...]) -> list[str]:
    """The parameters table, after where they go: the query string of a GET, a
    multipart/form-data body for an upload, else a JSON body."""
    rows = flatten(found.schema, *documents)
    if not rows:
        return ["None."]
    files = upload_fields(found, *documents)
    if not files:
        where = "In the query string." if found.methods[0] == "GET" else JSON_BODY
        return [where, render_table(rows)]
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


def render_route(found: Route, level: int, document: dict | None = None, client: ClientMethod | None = None) -> str:
    """A route: heading, request line, client method, description, parameters and
    response tables."""
    documents = (document,) if document else ()
    request = "\n".join(f"{method} {found.path}" for method in found.methods)
    parts = [route_heading(found, level), f"```http\n{request}\n```"]
    if client:
        parts.append(f"Python: [{code(client.name)}]({client.link})")
    if found.schema.get("description"):
        parts.append(render.escape_text(found.schema["description"]))
    parts += ["**Parameters**", *_parameters(found, documents)]
    response = found.schema.get("response")
    if isinstance(response, dict):
        parts += ["**Response**", *_response(response, found, documents)]
    return "\n\n".join(parts)


def render_page(
    page: str,
    sections: dict[tuple[str, ...], list[Route]],
    version: str,
    document: dict | None = None,
    client: dict[tuple[str, ...], ClientMethod] | None = None,
) -> str:
    """The page of a route group: a curl example, then the routes by section (object type
    and part) when it has some; client maps routes to their client methods."""
    client = client or {}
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
        render_example(sections, document),
    ]
    has_sections = any(sections)
    for section, routes in sections.items():
        if has_sections:
            title, anchor = (section_title(section), section_anchor(section)) if section else ("General", GENERAL)
            parts.append(render.heading(2, title, anchor))
        level = 3 if has_sections else 2
        parts += [render_route(found, level, document, client.get(found.segments)) for found in routes]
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


# --- examples ---------------------------------------------------------------


def required_parameters(found: Route) -> list[str]:
    """The required parameters of a route that its schema describes."""
    properties = found.schema.get("properties", {})
    return [name for name in found.schema.get("required", []) if name in properties]


def _example_number(schema: dict) -> int | float:
    """The smallest number schema allows, one above an exclusive bound, else 0 (or its
    maximum when that is negative)."""
    minimum, exclusive = schema.get("minimum"), schema.get("exclusiveMinimum")
    if isinstance(exclusive, bool):  # draft 4: a flag on minimum
        minimum, exclusive = (None, minimum) if exclusive else (minimum, None)
    if minimum is not None:
        return minimum
    if exclusive is not None:
        return exclusive + 1
    maximum = schema.get("maximum")
    return maximum if maximum is not None and maximum < 0 else 0


def example_value(schema: dict | bool, name: str, roots: tuple[dict, ...] = (), seen: frozenset[str] = frozenset()):
    """A value that schema accepts, for an example: its default, const or first enum
    value, the first variant, the smallest number, `true`, the required properties of an
    object, minItems items (at least one) of an array; else the placeholder `<title>`, or
    `<name>` for a schema without a title."""
    schema, _, seen, cycle = _resolve(schema, roots, seen)
    if cycle:
        return f"<{name}>"
    schema = _merge_all_of(schema, roots, seen)
    for key in ("default", "const"):
        if key in schema:
            return schema[key]
    if schema.get("enum"):
        return schema["enum"][0]
    alternatives = schema.get("oneOf") or schema.get("anyOf")
    if alternatives:
        return example_value(alternatives[0], name, roots, seen)
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((one for one in kind if one != "null"), "null")
    if kind in ("integer", "number"):
        return _example_number(schema)
    if kind == "boolean":
        return True
    if kind == "null":
        return None
    if kind == "array":
        items = schema.get("items", True)
        count = max(schema.get("minItems", 1), 1)
        return [example_value(items if isinstance(items, (dict, bool)) else True, name, roots, seen)] * count
    if _is_object(schema):
        required = schema.get("required", [])
        properties = schema.get("properties", {})
        return {key: example_value(prop, key, roots, seen) for key, prop in properties.items() if key in required}
    return f"<{schema.get('title') or name}>"


def _form_text(value: object) -> str:
    """A value in a query or a form field: strings as they are, the others as JSON."""
    return value if isinstance(value, str) else json.dumps(value)


def curl_example(found: Route, document: dict | None = None) -> str:
    """A curl command that calls a route at $VEASE_URL with the example values of its
    required parameters (example_value): in the query of a GET, as a multipart/form-data
    body for an upload (upload_fields: its file fields get UPLOAD_EXAMPLE), else as a JSON
    body."""
    documents = (document,) if document else ()
    roots = (found.schema, *documents)
    properties = found.schema.get("properties", {})
    files = upload_fields(found, *documents)
    values = {
        name: example_value(properties[name], name, roots) for name in required_parameters(found) if name not in files
    }
    url = f'"$VEASE_URL{found.path}"'
    method = found.methods[0]
    if files:
        fields = [f"{name}=@{UPLOAD_EXAMPLE}" for name in files]
        fields += [f"{name}={_form_text(value)}" for name, value in values.items()]
        return " ".join(["curl", *(f"-F {shlex.quote(field)}" for field in fields), url])
    if method == "GET":
        query = [f"--data-urlencode {shlex.quote(f'{name}={_form_text(value)}')}" for name, value in values.items()]
        return " ".join(["curl", "-G", url, *query]) if query else f"curl {url}"
    body = shlex.quote(json.dumps(values))
    return f'curl -X {method} {url} \\\n  -H "Content-Type: application/json" \\\n  -d {body}'


def example_route(sections: dict[tuple[str, ...], list[Route]], document: dict | None = None) -> Route:
    """The route that the example of a page calls: an upload first (upload_fields), then a
    route with required parameters, a GET first (they go in its query), else the first
    route."""
    documents = (document,) if document else ()
    routes = [found for routes in sections.values() for found in routes]
    return min(
        routes,
        key=lambda found: (
            not upload_fields(found, *documents),
            not required_parameters(found),
            found.methods[0] != "GET",
        ),
    )


def render_example(sections: dict[tuple[str, ...], list[Route]], document: dict | None = None) -> str:
    """The Example section of a page: the curl command of its example_route."""
    found = example_route(sections, document)
    command = curl_example(found, document)
    text = (
        "With `VEASE_URL` set to the `url` that `python -m vease status` prints, "
        f"this calls [{code(route_name(found))}](#{route_anchor(found)})"
    )
    if required_parameters(found):
        text += " with its required parameters"
    if "<" in command:
        text += "; the values in `<…>` are placeholders"
    text += f". [Drive Vease over HTTP]({FLOW_LINK}) shows the whole flow, from loading a file to a screenshot."
    return "\n\n".join([render.heading(2, "Example", "example"), text, f"```bash\n{command}\n```"])


# --- Python client ----------------------------------------------------------


@dataclass(frozen=True)
class ClientMethod:
    """A method of the Python client: its name from the client object (vease.data.list)
    and the link of its documentation."""

    name: str
    link: str


def client_methods(index: dict[str, dict], inherited: dict[str, dict]) -> dict[tuple[str, ...], ClientMethod]:
    """The public methods of the Python client, by the route path they call: the resources
    of the client mirror the route tree (vease.style.model.surfaces.coloring calls
    style/model/surfaces/coloring).

    From the symbol index of the Python reference and the members each class inherits
    (python_ref.py), follows from CLIENT_CLASS the attributes set to an object of a known
    class (their `type`: vease.data is a DataResource), down to their methods; a class
    is followed once on a path."""
    members: dict[str, dict[str, dict]] = {}
    for qualname, entry in [*index.items(), *inherited.items()]:
        owner, _, name = qualname.rpartition(".")
        if not name.startswith("_"):
            members.setdefault(owner, {}).setdefault(name, entry)
    found: dict[tuple[str, ...], ClientMethod] = {}

    def walk(cls: str, path: tuple[str, ...], seen: frozenset[str]) -> None:
        for name, entry in members.get(cls, {}).items():
            if entry["kind"] == "method":
                found[(*path, name)] = ClientMethod(".".join([CLIENT_NAME, *path, name]), entry["link"])
            elif entry["kind"] == "attribute":
                held = entry.get("type") or index.get(f"{entry.get('inherited_from')}.{name}", {}).get("type")
                if held and held not in seen:
                    walk(held, (*path, name), seen | {held})

    walk(CLIENT_CLASS, (), frozenset({CLIENT_CLASS}))
    return found


def load_client_methods(root: Path) -> dict[tuple[str, ...], ClientMethod]:
    """client_methods from the files of the Python reference, but those whose heading is
    not on a page of root; none without the reference."""
    if not PYTHON_INDEX.exists():
        log.info("%s missing: the routes are not linked to the Python client", PYTHON_INDEX.name)
        return {}
    index = json.loads(PYTHON_INDEX.read_text())
    inherited = json.loads(PYTHON_INHERITED.read_text()) if PYTHON_INHERITED.exists() else {}
    pages: dict[Path, str] = {}
    return {
        segments: method
        for segments, method in client_methods(index, inherited).items()
        if crosslink.heading_exists(method.link, root, pages)
    }


def link_client_pages(routes: list[Route], methods: dict[tuple[str, ...], ClientMethod], root: Path) -> int:
    """Under each client method of the pages of root, the line of the routes it calls
    (`HTTP: ...`, as crosslink.py writes its lines), the lines of a previous run removed;
    return the number of methods linked."""
    by_link: dict[str, list[Route]] = {}
    for found in sorted(routes, key=lambda found: found.segments):
        method = methods.get(found.segments)
        if method:
            by_link.setdefault(method.link, []).append(found)
    wanted: dict[Path, dict[str | None, str]] = {}
    for link, linked in by_link.items():
        path, anchor = crosslink.page_of(link, root)
        names = ", ".join(f"[{code(route_name(found))}]({route_link(found)})" for found in linked)
        wanted.setdefault(path, {})[anchor] = f"HTTP: {names}"
    crosslink.write_lines(wanted, [root / CLIENT_FOLDER])
    return len(by_link)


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
    routes = collect_routes(document["api"]["controller"])
    groups = group_routes(routes)
    methods = load_client_methods(ROOT)

    shutil.rmtree(ROUTES_DIR, ignore_errors=True)
    ROUTES_DIR.mkdir(parents=True)
    for page, sections in groups.items():
        path = ROUTES_DIR / f"{page}.md"
        path.write_text(render_page(page, sections, version, document, methods))
        count = sum(len(routes) for routes in sections.values())
        log.info("%s: %d routes", path.relative_to(ROOT), count)
    (ROUTES_DIR / "sidebar.json").write_text(json.dumps(sidebar(groups), indent=2) + "\n")
    linked = sum(found.segments in methods for found in routes)
    log.info("wrote %d pages for Vease %s", len(groups), version)
    log.info("linked %d routes and %d Python client methods", linked, link_client_pages(routes, methods, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
