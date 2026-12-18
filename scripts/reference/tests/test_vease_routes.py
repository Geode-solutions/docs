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
    assert "**Parameters**\n\n| Name | Type | Required | Values |" in markdown
    assert "| `color` | `string` | yes |  |" in markdown
    assert "**Response**\n\n| Name | Type | Required | Values |" in markdown
    assert "| `statusCode` | `integer` | yes |  |" in markdown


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
    flat = vease_routes.render_page("data", groups["data"], "4.4.0")
    assert "## GET /api/controller/data/list {#get-data-list}" in flat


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
