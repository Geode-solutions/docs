---
description: "Vease, the Geode-solutions desktop app to view and style geomodels and meshes, driven from another program: the vease Python client and the HTTP routes of the Vease controller."
---

# Vease

Vease is the Geode-solutions desktop app to view and style geomodels and meshes: it loads the
files of the OpenGeode ecosystem (models, meshes, grids), styles them (colors, attributes,
colormaps), sets up the view and exports screenshots and projects.

Its controller lets another program drive it:

- the [`vease` Python client](/reference/vease/client), which installs, launches and drives
  Vease;
- the [HTTP routes](/reference/vease/routes/general) of the controller, which the client calls
  (routes used only by the Vease browser are not listed).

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
