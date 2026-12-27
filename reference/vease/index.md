---
description: "Vease, the Geode-solutions desktop app to view and style geomodels and meshes, driven from another program: the vease Python client, the HTTP routes of the Vease controller and its MCP endpoint for AI agents."
---

# Vease

Vease is the Geode-solutions desktop app to view and style geomodels and meshes: it loads the
files of the OpenGeode ecosystem (models, meshes, grids), styles them (colors, attributes,
colormaps), sets up the view and exports screenshots and projects.

Its controller lets another program drive it:

- the [`vease` Python client](/reference/vease/client), which installs, launches and drives
  Vease;
- the [HTTP routes](/reference/vease/routes/general) of the controller, which the client calls
  (routes used only by the Vease browser are not listed);
- the [MCP endpoint](/reference/vease/agents), through which AI agents drive Vease with
  tools.

[How the controller works](/reference/vease/controller) explains what the three share: errors
and timeouts, the desktop app and cloud instances, data ids and style targets.

## Install

```bash
pip install vease
python -m vease install  # the Vease release this package drives
```

The `vease` package of a version drives the Vease release of the same version only.

## Example

These examples drive the Vease app: they need it installed and logged in, so the checks
of this site do not run them.

```python no-run
from vease import Vease

with Vease.launch() as vease:  # starts Vease, closes it at the end of the block
    loaded = vease.data.load("model.og_brep")["data"]
    model_id = loaded[0]["id"]
    vease.style.model.surfaces.coloring(model_id, "random")
    vease.view.orient("zplus")
    vease.export.screenshot("model.png")
```

Vease starts only once logged in: `Vease.launch(email=..., password=...)` logs it in, as do
the `VEASE_EMAIL` and `VEASE_PASSWORD` environment variables, or a login done once in the app.

To keep one Vease open across scripts, start it once from a terminal, then connect to it:

```bash
python -m vease start  # then: python -m vease status, python -m vease stop
```

```python no-run
from vease import Vease

vease = Vease.connect()  # the running Vease, left open on close()
print(vease.data.list())
vease.close()
```

The [client reference](/reference/vease/client) lists the classes and functions of the
client; each class has its own page, with the parameters of its methods and what they
return, starting with [`Vease`](/reference/vease/client/Vease).

## Drive Vease over HTTP {#drive-vease-over-http}

Any program can call the [HTTP routes](/reference/vease/routes/general) of the controller,
as the client does. This shell script does what the [Python example](#example) does, with
`curl` and [`jq`](https://jqlang.org):

```bash
python -m vease start  # unless a Vease is running already
VEASE_URL=$(python -m vease status | jq -r .url)
CONTROLLER="$VEASE_URL/api/controller"

# data/load takes the file as a multipart/form-data field and answers with the loaded
# data, one per object of the file
MODEL_ID=$(curl -sS -F file=@model.og_brep "$CONTROLLER/data/load" | jq -r '.response.data[0].id')

# POST routes take a JSON body, GET routes take their parameters in the query string
curl -sS -X POST "$CONTROLLER/style/model/surfaces/coloring" \
  -H "Content-Type: application/json" \
  -d "{\"ids\": [\"$MODEL_ID\"], \"coloring\": \"random\"}"
curl -sS -X POST "$CONTROLLER/view/orient" \
  -H "Content-Type: application/json" \
  -d '{"orientation": "zplus"}'
# Vease writes the file itself: the path is absolute
curl -sS -X POST "$CONTROLLER/export/screenshot" \
  -H "Content-Type: application/json" \
  -d "{\"filePath\": \"$PWD/model.png\"}"
```

Every route answers with JSON, `{"statusCode": 200, "response": ...}`, the result being in
`response`. A failed request gets an error status, with the reason in the `description` of
its body: see [Errors and timeouts](/reference/vease/controller#errors-and-timeouts). The page of
each group of routes starts with a curl example, and each route links to the client method that
calls it.

A cloud Vease is driven the same way, once each request carries the token of its instance:
see [Cloud instance](/reference/vease/controller#cloud-instance).
