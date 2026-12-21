import json

import pytest

import vease_routes
from vease_routes import Route, Row


def route(id_, methods=("POST",), properties=None, required=(), response=None, **extra):
    schema = {
        "$id": id_,
        "route": "/" + id_.rsplit("/", 1)[-1],
        "methods": list(methods),
        "type": "object",
        "properties": properties or {},
        "required": list(required),
        "additionalProperties": False,
        "response": response
        or {
            "type": "object",
            "properties": {"statusCode": {"type": "integer"}, "response": {}},
            "required": ["statusCode", "response"],
            "additionalProperties": False,
        },
    }
    schema.update(extra)
    return schema


CONTROLLER = {
    "version": route("api/controller/version", methods=["GET"]),
    "data": {
        "list": route("api/controller/data/list", methods=["GET"]),
        "delete": route("api/controller/data/delete"),
    },
    "style": {
        "mesh": {
            "color": route("api/controller/style/mesh/color"),
            "points": {
                "color": route("api/controller/style/mesh/points/color"),
                "vertex": {"attribute": route("api/controller/style/mesh/points/vertex/attribute")},
            },
        },
        "image": {"opacity": route("api/controller/style/image/opacity")},
    },
    "colormaps": route("api/controller/colormaps", methods=["GET"]),
}


# --- routes, pages and anchors ----------------------------------------------


def test_collect_routes_finds_every_leaf_with_its_full_path():
    routes = vease_routes.collect_routes(CONTROLLER)
    assert [r.path for r in routes] == [
        "/api/controller/version",
        "/api/controller/data/list",
        "/api/controller/data/delete",
        "/api/controller/style/mesh/color",
        "/api/controller/style/mesh/points/color",
        "/api/controller/style/mesh/points/vertex/attribute",
        "/api/controller/style/image/opacity",
        "/api/controller/colormaps",
    ]
    assert routes[1].methods == ("GET",)
    assert routes[4].segments == ("style", "mesh", "points", "color")


def test_collect_routes_skips_the_routes_of_the_vease_browser():
    controller = {
        **CONTROLLER,
        "internal": {
            "commands": {"stream": route("api/controller/internal/commands/stream", methods=["GET"])},
            "files": {"download": route("api/controller/internal/files/download", methods=["GET"])},
        },
    }
    paths = [r.path for r in vease_routes.collect_routes(controller)]
    assert paths == [r.path for r in vease_routes.collect_routes(CONTROLLER)]


def test_collect_routes_skips_the_top_level_commands_and_files_of_older_releases_only():
    legacy = {
        "commands": {"reply": route("api/controller/commands/reply")},
        "files": {"upload": {"route": "/upload", "methods": ["POST"], "properties": {}}},
    }
    # Older releases: the routes of the Vease browser at the top level, without `internal`
    paths = [r.path for r in vease_routes.collect_routes({**CONTROLLER, **legacy})]
    assert paths == [r.path for r in vease_routes.collect_routes(CONTROLLER)]
    # With `internal`, they are routes like the others
    controller = {**CONTROLLER, **legacy, "internal": {}}
    paths = [r.path for r in vease_routes.collect_routes(controller)]
    assert "/api/controller/commands/reply" in paths and "/api/controller/files/upload" in paths


def test_collect_routes_uses_the_tree_keys_without_an_id():
    controller = {"data": {"list": {"route": "/list", "methods": ["GET"], "properties": {}}}}
    (found,) = vease_routes.collect_routes(controller)
    assert found.path == "/api/controller/data/list"


def test_page_is_the_first_segment_after_controller_or_general():
    assert vease_routes.page_of(("style", "mesh", "points", "color")) == "style"
    assert vease_routes.page_of(("data", "list")) == "data"
    assert vease_routes.page_of(("version",)) == "general"
    assert vease_routes.page_of(("colormaps",)) == "general"


def test_section_is_the_object_type_and_part():
    assert vease_routes.section_of(("style", "mesh", "points", "color")) == ("mesh", "points")
    assert vease_routes.section_of(("style", "mesh", "points", "vertex", "attribute")) == (
        "mesh",
        "points",
    )
    assert vease_routes.section_of(("style", "mesh", "color")) == ("mesh",)
    assert vease_routes.section_of(("data", "list")) == ()
    assert vease_routes.section_of(("version",)) == ()


def test_group_routes_sorts_pages_sections_and_routes():
    groups = vease_routes.group_routes(vease_routes.collect_routes(CONTROLLER))
    assert list(groups) == ["general", "data", "style"]
    assert [r.path for r in groups["general"][()]] == [
        "/api/controller/colormaps",
        "/api/controller/version",
    ]
    assert list(groups["style"]) == [("image",), ("mesh",), ("mesh", "points")]
    assert [r.path for r in groups["style"][("mesh", "points")]] == [
        "/api/controller/style/mesh/points/color",
        "/api/controller/style/mesh/points/vertex/attribute",
    ]


@pytest.mark.parametrize(
    ("methods", "segments", "expected"),
    [
        (("POST",), ("style", "mesh", "points", "color"), "post-style-mesh-points-color"),
        (("GET",), ("data", "list"), "get-data-list"),
        (("POST",), ("horizon_stack", "create"), "post-horizon_stack-create"),
        (("GET", "POST"), ("version",), "get-post-version"),
    ],
)
def test_route_anchor_is_the_methods_and_the_path_after_controller(methods, segments, expected):
    assert vease_routes.route_anchor(Route(segments, methods, {})) == expected


def test_route_heading_uses_the_explicit_anchor():
    found = Route(("style", "mesh", "points", "color"), ("POST",), {})
    assert vease_routes.route_heading(found, 3) == (
        "### POST /api/controller/style/mesh/points/color {#post-style-mesh-points-color}"
    )


@pytest.mark.parametrize(
    ("value", "expected"),
    [("style", "style"), ("general", "general"), ("horizon_stack", "horizon_stack")],
)
def test_page_slug_is_the_group_name(value, expected):
    assert vease_routes.page_link(value) == f"/reference/vease/routes/{expected}"


def test_titles():
    assert vease_routes.page_title("horizon_stack") == "Horizon stack"
    assert vease_routes.page_title("general") == "General"
    assert vease_routes.section_title(("mesh", "points")) == "Mesh: points"
    assert vease_routes.section_title(("mesh",)) == "Mesh"
    assert vease_routes.section_anchor(("mesh", "points")) == "mesh-points"


# --- flattening -------------------------------------------------------------


def test_flatten_scalars_with_required_and_constraints():
    schema = {
        "type": "object",
        "properties": {
            "id": {"type": "string", "minLength": 32, "maxLength": 32},
            "color": {"type": "string", "pattern": "^#[0-9a-fA-F]{6}$"},
            "size": {"type": "number", "exclusiveMinimum": 0, "maximum": 10},
            "name": {"type": "string", "minLength": 1, "description": "Its <new> name"},
        },
        "required": ["id", "color"],
    }
    assert vease_routes.flatten(schema) == [
        Row("id", "string", True, ["length 32"]),
        Row("color", "string", True, ["pattern `^#[0-9a-fA-F]{6}$`"]),
        Row("size", "number", False, ["> 0", "≤ 10"]),
        Row("name", "string", False, ["length ≥ 1"], "Its <new> name"),
    ]


def test_flatten_enum_and_const():
    schema = {
        "type": "object",
        "properties": {
            "kind": {"type": "string", "enum": ["point", "curve"]},
            "axis": {"type": "integer", "enum": [0, 1, 2]},
            "mode": {"const": "fast"},
        },
    }
    assert vease_routes.flatten(schema) == [
        Row("kind", "string", False, ["`point`, `curve`"]),
        Row("axis", "integer", False, ["`0`, `1`, `2`"]),
        Row("mode", "string", False, ["`fast`"]),
    ]


def test_flatten_nested_objects_with_dotted_names():
    schema = {
        "type": "object",
        "properties": {
            "camera": {
                "type": "object",
                "properties": {"zoom": {"type": "number"}, "up": {"type": "boolean"}},
                "required": ["zoom"],
            }
        },
        "required": ["camera"],
    }
    assert vease_routes.flatten(schema) == [
        Row("camera", "object", True, []),
        Row("camera.zoom", "number", True, []),
        Row("camera.up", "boolean", False, []),
    ]


def test_flatten_arrays_of_scalars_keep_the_item_constraints_on_the_row():
    schema = {
        "type": "object",
        "properties": {
            "ids": {
                "type": "array",
                "items": {"type": "string", "minLength": 32, "maxLength": 32},
                "minItems": 1,
            },
            "points": {
                "type": "array",
                "items": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
                "uniqueItems": True,
            },
        },
    }
    assert vease_routes.flatten(schema) == [
        Row("ids", "array<string>", False, ["at least 1 item", "each: length 32"]),
        Row("points", "array<array<number>>", False, ["unique items", "each: 3 items"]),
    ]


def test_flatten_arrays_of_objects_with_bracket_names():
    schema = {
        "type": "object",
        "properties": {
            "slices": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"axis": {"type": "integer"}, "index": {"type": "integer", "minimum": 0}},
                    "required": ["axis"],
                },
            }
        },
    }
    assert vease_routes.flatten(schema) == [
        Row("slices", "array<object>", False, []),
        Row("slices[].axis", "integer", True, []),
        Row("slices[].index", "integer", False, ["≥ 0"]),
    ]


def test_flatten_resolves_refs_to_defs():
    schema = {
        "$defs": {
            "Id": {"type": "string", "minLength": 32, "maxLength": 32},
            "Plane": {"type": "object", "properties": {"origin": {"$ref": "#/$defs/Id"}}, "required": ["origin"]},
        },
        "type": "object",
        "properties": {"id": {"$ref": "#/$defs/Id"}, "plane": {"$ref": "#/$defs/Plane"}},
        "required": ["id"],
    }
    assert vease_routes.flatten(schema) == [
        Row("id", "string", True, ["length 32"]),
        Row("plane", "Plane", False, []),
        Row("plane.origin", "string", True, ["length 32"]),
    ]


def test_flatten_resolves_refs_against_the_document_and_stops_on_cycles():
    document = {"definitions": {"Node": {"type": "object", "properties": {"next": {"$ref": "#/definitions/Node"}}}}}
    schema = {"type": "object", "properties": {"head": {"$ref": "#/definitions/Node"}}}
    assert vease_routes.flatten(schema, document) == [
        Row("head", "Node", False, []),
        Row("head.next", "Node", False, []),
    ]


def test_flatten_one_of_lists_the_variants_by_title():
    schema = {
        "type": "object",
        "properties": {
            "response": {
                "oneOf": [
                    {
                        "title": "Loaded",
                        "type": "object",
                        "properties": {
                            "data": {
                                "type": "array",
                                "items": {"title": "Item", "type": "object", "properties": {"id": {"type": "string"}}},
                            }
                        },
                        "required": ["data"],
                    },
                    {"type": "object", "properties": {"project": {"type": "string"}}, "required": ["project"]},
                ]
            }
        },
        "required": ["response"],
    }
    assert vease_routes.flatten(schema) == [
        Row("response", "Loaded | object", True, ["one of the variants below"]),
        Row("response.data", "array<Item>", True, ["variant `Loaded`"]),
        Row("response.data[].id", "string", False, ["variant `Loaded`"]),
        Row("response.project", "string", True, ["variant 2"]),
    ]


def test_flatten_any_value_map_and_type_lists():
    schema = {
        "type": "object",
        "properties": {
            "result": {},
            "categories": {"type": "object", "additionalProperties": {"type": "array", "items": {"type": "string"}}},
            "label": {"type": ["string", "null"], "default": "none"},
            "empty": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    }
    assert vease_routes.flatten(schema) == [
        Row("result", "any", False, []),
        Row("categories", "object", False, []),
        Row("categories.*", "array<string>", False, ["any key"]),
        Row("label", "string | null", False, ["default `none`"]),
        Row("empty", "object", False, ["empty"]),
    ]


def test_flatten_pattern_properties_lists_the_keys_of_a_plain_alternation():
    schema = {
        "type": "object",
        "properties": {
            "style": {
                "type": "object",
                "properties": {"visibility": {"type": "boolean", "description": "Shown."}},
                "patternProperties": {
                    "^(points|edges)$": {
                        "title": "ElementStyle",
                        "type": "object",
                        "description": "Style of the elements its key names.",
                        "properties": {"size": {"type": "integer", "description": "Size.", "minimum": 0}},
                    },
                    "^x_[a-z]+$": {"type": "string", "description": "An extension."},
                },
                "additionalProperties": True,
            },
            "flags": {"patternProperties": {"^(a|b)$": {"type": "boolean"}}, "additionalProperties": False},
        },
    }
    assert vease_routes.flatten(schema) == [
        Row("style", "object", False, []),
        Row("style.visibility", "boolean", False, [], "Shown."),
        Row("style.*", "ElementStyle", False, ["keys `points`, `edges`"], "Style of the elements its key names."),
        Row("style.*.size", "integer", False, ["≥ 0"], "Size."),
        Row("style.*", "string", False, ["keys matching `^x_[a-z]+$`"], "An extension."),
        Row("flags", "object", False, []),
        Row("flags.*", "boolean", False, ["keys `a`, `b`"]),
    ]


def test_flatten_keeps_the_descriptions_of_nested_variant_and_item_properties():
    schema = {
        "type": "object",
        "properties": {
            "response": {
                "description": "The result.",
                "oneOf": [
                    {
                        "title": "Loaded",
                        "type": "object",
                        "properties": {
                            "data": {
                                "type": "array",
                                "description": "The loaded data.",
                                "items": {
                                    "type": "object",
                                    "properties": {"id": {"$ref": "#/$defs/Id", "description": "Id of the data."}},
                                },
                            }
                        },
                    },
                    {"type": "object", "properties": {"project": {"type": "string", "description": "A file name."}}},
                ],
            },
            "ids": {"type": "array", "description": "Ids.", "items": {"$ref": "#/$defs/Id"}},
        },
        "$defs": {"Id": {"type": "string", "description": "An id."}},
    }
    assert [(row.name, row.description) for row in vease_routes.flatten(schema)] == [
        ("response", "The result."),
        ("response.data", "The loaded data."),
        ("response.data[].id", "Id of the data."),
        ("response.project", "A file name."),
        ("ids", "Ids."),
    ]


def test_flatten_all_of_merges_the_properties():
    schema = {
        "allOf": [
            {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"]},
            {"properties": {"b": {"type": "integer"}}},
        ]
    }
    assert vease_routes.flatten(schema) == [Row("a", "string", True, []), Row("b", "integer", False, [])]


# --- rendering --------------------------------------------------------------


def test_table_escapes_cells_and_hides_an_empty_description_column():
    rows = [
        Row("ids", "array<string>", True, ["at least 1 item"]),
        Row("mode", "string | null", False, ["`a|b`"]),
    ]
    assert vease_routes.render_table(rows) == "\n".join(
        [
            "| Name | Type | Required | Values |",
            "| --- | --- | --- | --- |",
            "| `ids` | `array<string>` | yes | at least 1 item |",
            r"| `mode` | `string \| null` | no | `a\|b` |",
        ]
    )


def test_table_shows_escaped_descriptions_when_there_are_some():
    rows = [Row("name", "string", True, [], "The <new> name, {{ x }}\nsecond | line")]
    table = vease_routes.render_table(rows)
    assert table.splitlines()[0] == "| Name | Type | Required | Values | Description |"
    assert table.splitlines()[2] == (
        r"| `name` | `string` | yes |  | The &lt;new&gt; name, &#123;&#123; x &#125;&#125; second \| line |"
    )


def test_code_uses_v_pre_for_vue_interpolations():
    assert vease_routes.code("{{ x }}") == "<code v-pre>{{ x }}</code>"
    assert vease_routes.code("a`b") == "`` a`b ``"
    assert vease_routes.code("") == '`""`'


def test_render_route_has_the_heading_the_parameters_and_the_response():
    found = Route(
        ("style", "mesh", "points", "color"),
        ("POST",),
        route(
            "api/controller/style/mesh/points/color",
            properties={"color": {"type": "string"}},
            required=["color"],
        ),
    )
    markdown = vease_routes.render_route(found, 3)
    assert markdown.startswith(
        "### POST /api/controller/style/mesh/points/color {#post-style-mesh-points-color}\n\n"
        "```http\nPOST /api/controller/style/mesh/points/color\n```"
    )
    assert "**Parameters**\n\nAs a JSON body (`Content-Type: application/json`).\n\n| Name |" in markdown
    assert "| `color` | `string` | yes |  |" in markdown
    assert "**Response**\n\n| Name | Type | Required | Values |" in markdown
    assert "| `statusCode` | `integer` | yes |  |" in markdown


def test_render_route_parameters_of_a_get_route_go_in_the_query_string():
    schema = route("api/controller/data/details", methods=["GET"], properties={"id": {"type": "string"}})
    markdown = vease_routes.render_route(Route(("data", "details"), ("GET",), schema), 2)
    assert "**Parameters**\n\nIn the query string.\n\n| Name | Type | Required | Values |" in markdown


def test_render_route_shows_its_description_under_the_request_line():
    schema = route("api/controller/data/list", methods=["GET"], description="Lists the <loaded> data.")
    markdown = vease_routes.render_route(Route(("data", "list"), ("GET",), schema), 2)
    assert "GET /api/controller/data/list\n```\n\nLists the &lt;loaded&gt; data.\n\n**Parameters**" in markdown


def test_render_route_binary_response_is_a_file():
    schema = route(
        "api/controller/export/file",
        methods=["GET"],
        response={"format": "binary", "description": "The bytes of the file."},
    )
    markdown = vease_routes.render_route(Route(("export", "file"), ("GET",), schema), 2)
    assert markdown.endswith("**Response**\n\nA file (binary body).\n\nThe bytes of the file.")


def test_render_route_upload_field_is_a_multipart_file():
    upload = {"type": "string", "contentMediaType": "application/octet-stream", "description": "The file to load."}
    schema = route("api/controller/data/load", properties={"file": upload}, required=["file"])
    markdown = vease_routes.render_route(Route(("data", "load"), ("POST",), schema), 2)
    assert (
        "**Parameters**\n\n"
        "The request body is `multipart/form-data`, not JSON: `file` is a file field.\n\n"
        "| Name | Type | Required | Values | Description |"
    ) in markdown
    assert "| `file` | `file` | yes | media type `application/octet-stream` | The file to load. |" in markdown


def test_render_route_without_an_upload_field_has_no_multipart_note():
    # Vease 4.5.0: data/load has no properties
    schema = route("api/controller/data/load")
    markdown = vease_routes.render_route(Route(("data", "load"), ("POST",), schema), 2)
    assert "multipart" not in markdown and "**Parameters**\n\nNone." in markdown
    # A string without a media type is not a file
    schema = route("api/controller/data/load", properties={"file": {"type": "string"}})
    markdown = vease_routes.render_route(Route(("data", "load"), ("POST",), schema), 2)
    assert "multipart" not in markdown and "As a JSON body" in markdown


def test_upload_fields_are_the_properties_with_a_media_type():
    schema = route(
        "api/controller/data/import",
        properties={
            "model": {"$ref": "#/$defs/File"},
            "name": {"type": "string"},
            "texture": {"type": "string", "contentMediaType": "image/png"},
            "settings": {"type": "object", "properties": {"file": {"$ref": "#/$defs/File"}}},
        },
        **{"$defs": {"File": {"type": "string", "contentMediaType": "application/octet-stream"}}},
    )
    found = Route(("data", "import"), ("POST",), schema)
    assert vease_routes.upload_fields(found) == ("model", "texture")


def test_render_route_links_its_python_client_method_under_the_request_line():
    found = Route(("data", "list"), ("GET",), route("api/controller/data/list", methods=["GET"]))
    method = vease_routes.ClientMethod("vease.data.list", "/reference/vease/client/DataResource#list")
    markdown = vease_routes.render_route(found, 2, client=method)
    assert (
        "GET /api/controller/data/list\n```\n\n"
        "Python: [`vease.data.list`](/reference/vease/client/DataResource#list)\n\n**Parameters**"
    ) in markdown


def test_render_route_without_parameters_says_so():
    found = Route(("data", "list"), ("GET",), route("api/controller/data/list", methods=["GET"]))
    assert "**Parameters**\n\nNone." in vease_routes.render_route(found, 2)


def test_render_page_with_sections_puts_routes_one_level_below():
    groups = vease_routes.group_routes(vease_routes.collect_routes(CONTROLLER))
    markdown = vease_routes.render_page("style", groups["style"], "4.4.0")
    assert markdown.startswith('---\ntitle: "Style routes — Vease HTTP API (Vease 4.4.0)"\n')
    assert "description: \"The " in markdown and "under /api/controller/style" in markdown
    assert "\n---\n\n# Style routes\n" in markdown
    assert "4.4.0" in markdown.split("\n\n")[2]
    assert "## Mesh: points {#mesh-points}" in markdown
    assert "### POST /api/controller/style/mesh/points/color {#post-style-mesh-points-color}" in markdown
    assert "Routes used only by the Vease browser are not listed." in markdown.split("\n\n")[2]
    flat = vease_routes.render_page("data", groups["data"], "4.4.0")
    assert "## GET /api/controller/data/list {#get-data-list}" in flat


def test_render_page_starts_with_a_curl_example_and_links_the_client_methods():
    delete = route("api/controller/data/delete", properties={"ids": {"type": "array"}}, required=["ids"])
    controller = {"data": {**CONTROLLER["data"], "delete": delete}}
    groups = vease_routes.group_routes(vease_routes.collect_routes(controller))
    methods = {("data", "list"): vease_routes.ClientMethod("vease.data.list", "/client/DataResource#list")}
    markdown = vease_routes.render_page("data", groups["data"], "4.4.0", client=methods)
    assert markdown.index("## Example {#example}") < markdown.index("## GET /api/controller/data/list")
    assert (
        "## Example {#example}\n\n"
        "With `VEASE_URL` set to the `url` that `python -m vease status` prints, "
        "this calls [`POST /api/controller/data/delete`](#post-data-delete) with its required "
        "parameters; the values in `<…>` are placeholders. "
        "[Drive Vease over HTTP](/reference/vease/#drive-vease-over-http) shows the whole flow, "
        "from loading a file to a screenshot.\n\n"
        '```bash\ncurl -X POST "$VEASE_URL/api/controller/data/delete" \\\n'
        '  -H "Content-Type: application/json" \\\n'
        '  -d \'{"ids": ["<ids>"]}\'\n```'
    ) in markdown
    assert "Python: [`vease.data.list`](/client/DataResource#list)" in markdown
    # Without parameters: no placeholders
    general = vease_routes.group_routes(vease_routes.collect_routes(CONTROLLER))["general"]
    markdown = vease_routes.render_page("general", general, "4.4.0")
    assert "this calls [`GET /api/controller/colormaps`](#get-colormaps). [Drive Vease over HTTP]" in markdown
    assert '```bash\ncurl "$VEASE_URL/api/controller/colormaps"\n```' in markdown


# --- examples ---------------------------------------------------------------


def test_curl_example_of_a_get_route_without_parameters():
    found = Route(("data", "list"), ("GET",), route("api/controller/data/list", methods=["GET"]))
    assert vease_routes.curl_example(found) == 'curl "$VEASE_URL/api/controller/data/list"'


def test_curl_example_of_a_get_route_sends_its_required_parameters_in_the_query():
    schema = route(
        "api/controller/data/details",
        methods=["GET"],
        properties={
            "id": {"title": "DataId", "type": "string"},
            "viewerId": {"type": "string"},
            "verbose": {"type": "boolean"},
        },
        required=["id", "verbose"],
    )
    assert vease_routes.curl_example(Route(("data", "details"), ("GET",), schema)) == (
        'curl -G "$VEASE_URL/api/controller/data/details" '
        "--data-urlencode 'id=<DataId>' --data-urlencode verbose=true"
    )


def test_curl_example_of_a_post_route_sends_its_required_parameters_as_json():
    schema = route(
        "api/controller/style/mesh/color",
        properties={
            "ids": {"type": "array", "items": {"$ref": "#/$defs/DataId"}, "minItems": 1},
            "name": {"type": "string"},
            "kind": {"type": "string", "enum": ["it's", "other"]},
            "opacity": {"type": "number", "minimum": 0.5, "maximum": 1},
            "size": {"type": "number", "exclusiveMinimum": 0},
            "count": {"type": "integer", "default": 2},
            "visible": {"type": "boolean"},
            "points": {
                "type": "array",
                "items": {"type": "array", "items": {"type": "number"}, "minItems": 3},
                "minItems": 1,
            },
            "plane": {
                "type": "object",
                "properties": {"axis": {"const": "x"}, "label": {"type": "string"}},
                "required": ["axis"],
            },
            "either": {"oneOf": [{"type": "integer"}, {"type": "string"}]},
            "viewerId": {"type": "string"},
        },
        required=["ids", "name", "kind", "opacity", "size", "count", "visible", "points", "plane", "either"],
        **{"$defs": {"DataId": {"title": "DataId", "type": "string"}}},
    )
    body = (
        '{"ids": ["<DataId>"], "name": "<name>", "kind": "it\'"\'"\'s", "opacity": 0.5, "size": 1, '
        '"count": 2, "visible": true, "points": [[0, 0, 0]], "plane": {"axis": "x"}, "either": 0}'
    )
    assert vease_routes.curl_example(Route(("style", "mesh", "color"), ("POST",), schema)) == (
        'curl -X POST "$VEASE_URL/api/controller/style/mesh/color" \\\n'
        '  -H "Content-Type: application/json" \\\n'
        f"  -d '{body}'"
    )


def test_curl_example_of_a_post_route_without_required_parameters_sends_an_empty_object():
    schema = route("api/controller/view/reset", properties={"viewerId": {"type": "string"}})
    assert vease_routes.curl_example(Route(("view", "reset"), ("POST",), schema)).endswith("-d '{}'")


def test_curl_example_of_an_upload_sends_a_multipart_form():
    upload = {"file": {"type": "string", "contentMediaType": "application/octet-stream"}}
    schema = route("api/controller/data/load", properties=upload, required=["file"])
    assert vease_routes.curl_example(Route(("data", "load"), ("POST",), schema)) == (
        'curl -F file=@model.og_brep "$VEASE_URL/api/controller/data/load"'
    )


def test_example_route_prefers_an_upload_then_a_get_with_parameters_then_parameters():
    def make(segments, methods=("POST",), required=(), properties=None):
        schema = route("api/controller/" + "/".join(segments), methods=methods, required=required)
        schema["properties"] = properties or {name: {"type": "string"} for name in required}
        return Route(segments, methods, schema)

    plain = make(("data", "list"), ("GET",))
    post = make(("data", "delete"), required=["ids"])
    get = make(("data", "details"), ("GET",), required=["id"])
    upload = make(("data", "import"), properties={"file": {"type": "string", "contentMediaType": "model/gltf"}})
    assert vease_routes.example_route({(): [plain, post, get, upload]}) == upload
    assert vease_routes.example_route({(): [plain, post, get]}) == get
    assert vease_routes.example_route({(): [plain, post]}) == post
    assert vease_routes.example_route({(): [plain]}) == plain


# --- Python client ----------------------------------------------------------

CLIENT = "/reference/vease/client"
STYLE = "vease.resources.style"


def entry(kind, link, **extra):
    return {"name": link.rsplit(".", 1)[-1], "kind": kind, "package": "vease", "link": link, **extra}


PYTHON_INDEX = {
    "vease.Vease": entry("class", f"{CLIENT}/Vease"),
    "vease.Vease.client": entry("attribute", f"{CLIENT}/Vease#vease.Vease.client"),
    "vease.Vease.close": entry("method", f"{CLIENT}/Vease#vease.Vease.close"),
    "vease.Vease.data": entry(
        "attribute", f"{CLIENT}/Vease#vease.Vease.data", type="vease.resources.data.DataResource"
    ),
    "vease.Vease.style": entry("attribute", f"{CLIENT}/Vease#vease.Vease.style", type=f"{STYLE}.StyleResource"),
    "vease.resources.data.DataResource.list": entry(
        "method", f"{CLIENT}/DataResource#vease.resources.data.DataResource.list"
    ),
    # A cycle: never followed twice
    "vease.resources.data.DataResource.owner": entry("attribute", f"{CLIENT}/DataResource#owner", type="vease.Vease"),
    f"{STYLE}.StyleResource.model": entry("attribute", f"{CLIENT}/StyleResource#model", type=f"{STYLE}.ModelStyle"),
    f"{STYLE}.ModelStyle.surfaces": entry(
        "attribute", f"{CLIENT}/ModelStyle#surfaces", type=f"{STYLE}.ModelSurfacesStyle"
    ),
    f"{STYLE}.ModelComponentsStyle.coloring": entry(
        "method", f"{CLIENT}/ModelComponentsStyle#{STYLE}.ModelComponentsStyle.coloring"
    ),
    f"{STYLE}.ModelComponentsStyle.vertex": entry(
        "attribute", f"{CLIENT}/ModelComponentsStyle#vertex", type=f"{STYLE}.AttributeStyle"
    ),
    f"{STYLE}.AttributeStyle.attribute": entry("method", f"{CLIENT}/AttributeStyle#{STYLE}.AttributeStyle.attribute"),
}
INHERITED = {
    f"{STYLE}.ModelSurfacesStyle.coloring": {
        **PYTHON_INDEX[f"{STYLE}.ModelComponentsStyle.coloring"],
        "inherited_from": f"{STYLE}.ModelComponentsStyle",
    },
    f"{STYLE}.ModelSurfacesStyle.vertex": {
        **entry("attribute", f"{CLIENT}/ModelComponentsStyle#vertex"),
        "inherited_from": f"{STYLE}.ModelComponentsStyle",
    },
}


def test_client_methods_follow_the_typed_attributes_from_vease_and_the_inherited_members():
    ClientMethod = vease_routes.ClientMethod
    assert vease_routes.client_methods(PYTHON_INDEX, INHERITED) == {
        ("close",): ClientMethod("vease.close", f"{CLIENT}/Vease#vease.Vease.close"),
        ("data", "list"): ClientMethod(
            "vease.data.list", f"{CLIENT}/DataResource#vease.resources.data.DataResource.list"
        ),
        ("style", "model", "surfaces", "coloring"): ClientMethod(
            "vease.style.model.surfaces.coloring",
            f"{CLIENT}/ModelComponentsStyle#{STYLE}.ModelComponentsStyle.coloring",
        ),
        ("style", "model", "surfaces", "vertex", "attribute"): ClientMethod(
            "vease.style.model.surfaces.vertex.attribute",
            f"{CLIENT}/AttributeStyle#{STYLE}.AttributeStyle.attribute",
        ),
    }


def write_client_pages(root):
    client = root / "reference" / "vease" / "client"
    client.mkdir(parents=True)
    (client / "DataResource.md").write_text(
        "# DataResource {#vease.resources.data.DataResource}\n\n### list {#vease.resources.data.DataResource.list}\n"
    )
    (client / "Vease.md").write_text("# Vease {#vease.Vease}\n")
    return client


def test_load_client_methods_keeps_the_methods_whose_anchor_is_on_a_page(monkeypatch, tmp_path):
    write_client_pages(tmp_path)
    index, inherited = tmp_path / "python-index.json", tmp_path / "python-inherited.json"
    monkeypatch.setattr(vease_routes, "PYTHON_INDEX", index)
    monkeypatch.setattr(vease_routes, "PYTHON_INHERITED", inherited)
    assert vease_routes.load_client_methods(tmp_path) == {}
    index.write_text(json.dumps(PYTHON_INDEX))
    inherited.write_text(json.dumps(INHERITED))
    assert vease_routes.load_client_methods(tmp_path) == {
        ("data", "list"): vease_routes.ClientMethod(
            "vease.data.list", f"{CLIENT}/DataResource#vease.resources.data.DataResource.list"
        )
    }


def test_link_client_pages_puts_the_routes_under_their_method_and_is_idempotent(tmp_path):
    client = write_client_pages(tmp_path)
    routes = vease_routes.collect_routes(CONTROLLER)
    link = f"{CLIENT}/DataResource#vease.resources.data.DataResource.list"
    methods = {("data", "list"): vease_routes.ClientMethod("vease.data.list", link)}
    vease_routes.link_client_pages(routes, methods, tmp_path)
    vease_routes.link_client_pages(routes, methods, tmp_path)
    assert (client / "DataResource.md").read_text() == (
        "# DataResource {#vease.resources.data.DataResource}\n\n### list {#vease.resources.data.DataResource.list}\n\n"
        "HTTP: [`GET /api/controller/data/list`](/reference/vease/routes/data#get-data-list) <!-- crosslink -->\n"
    )
    vease_routes.link_client_pages(routes, {}, tmp_path)
    assert "HTTP:" not in (client / "DataResource.md").read_text()


def test_sidebar_is_one_group_with_one_item_per_page():
    groups = vease_routes.group_routes(vease_routes.collect_routes(CONTROLLER))
    assert vease_routes.sidebar(groups) == [
        {
            "text": "HTTP routes",
            "collapsed": False,
            "items": [
                {"text": "General", "link": "/reference/vease/routes/general"},
                {"text": "Data", "link": "/reference/vease/routes/data"},
                {"text": "Style", "link": "/reference/vease/routes/style"},
            ],
        }
    ]
    json.dumps(vease_routes.sidebar(groups))


def test_flatten_boolean_schemas_accept_any_value_or_none():
    schema = {
        "type": "object",
        "properties": {
            "anything": True,
            "nothing": False,
            "either": {"oneOf": [True, {"type": "string"}]},
            "list": {"type": "array", "items": True},
            "all": {"allOf": [True, {"properties": {"id": {"type": "string"}}}]},
        },
        "required": ["anything"],
    }
    assert vease_routes.flatten(schema) == [
        Row("anything", "any", True, []),
        Row("nothing", "never", False, []),
        Row("either", "any | string", False, []),
        Row("list", "array", False, []),
        Row("all", "object", False, []),
        Row("all.id", "string", False, []),
    ]


@pytest.mark.parametrize("schema, expected", [(True, "any"), (False, "never")])
def test_type_label_of_a_boolean_schema(schema, expected):
    assert vease_routes.type_label(schema) == expected


# --- main -------------------------------------------------------------------


def test_main_reads_the_schemas_of_vease_schemas_without_caching_them(monkeypatch, tmp_path, caplog):
    schemas = tmp_path / "local" / "vease_schemas.json"
    schemas.parent.mkdir()
    schemas.write_text(json.dumps({"api": {"controller": CONTROLLER}}))
    routes_dir = tmp_path / "reference" / "vease" / "routes"
    monkeypatch.setenv("VEASE_SCHEMAS", str(schemas))
    monkeypatch.setattr(vease_routes, "ROOT", tmp_path)
    monkeypatch.setattr(vease_routes, "ROUTES_DIR", routes_dir)
    monkeypatch.setattr(vease_routes, "VEASE_CACHE", tmp_path / "cache")
    monkeypatch.setattr(vease_routes, "PYTHON_INDEX", tmp_path / "python-index.json")
    monkeypatch.setattr(vease_routes, "vease_version", lambda: "4.4.0")
    monkeypatch.setattr(vease_routes, "fetch_schemas", lambda version: pytest.fail("fetched the release schemas"))
    with caplog.at_level("INFO"):
        assert vease_routes.main() == 0
    assert sorted(path.name for path in routes_dir.iterdir()) == ["data.md", "general.md", "sidebar.json", "style.md"]
    assert "Vease 4.4.0" in (routes_dir / "data.md").read_text()
    assert str(schemas) in caplog.text and "VEASE_SCHEMAS" in caplog.text
    assert not (tmp_path / "cache").exists()
