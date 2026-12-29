---
description: "How the Vease controller works: from an HTTP route to the open Vease window, errors and timeouts, the desktop app and cloud instances, data ids, object types, style targets, viewers and coordinates."
---

# How the controller works

The [HTTP routes](/reference/vease/routes/general), the
[Python client](/reference/vease/client) and the [MCP endpoint](/reference/vease/agents) all
drive Vease through its controller. This page explains what they share. For a first script,
start with [Drive Vease over HTTP](/reference/vease/#drive-vease-over-http).

## From a route to the Vease window {#how-it-works}

The routes are served by the Vease server, but most of the work happens in the Vease window,
which holds the loaded data, their style and the views:

1. A program calls a route, for instance `POST /api/controller/view/orient`.
2. The server checks the parameters, then sends a command to the open Vease window.
3. The window runs the command and replies to the server.
4. The server answers the program with the result, or with the reason of the failure.

As a consequence:

- **A Vease window must be open.** Without one, only the routes that need no window answer:
  [`version`](/reference/vease/routes/general#get-version) and
  [`colormaps`](/reference/vease/routes/general#get-colormaps).
- **Commands run one after the other**, in the order the window receives them. A request
  answers once its command is done, so a script can send the next one right away.
- **When several windows or tabs show the same Vease**, the commands go to the one that
  connected last.

## Errors and timeouts {#errors-and-timeouts}

A failed request gets an error status and a JSON body, with the reason in `description`:

```json
{
  "code": 503,
  "name": "Service Unavailable",
  "description": "Vease is not ready: ..."
}
```

| Status | Meaning | What to do |
| --- | --- | --- |
| `400` | The parameters are not valid, or Vease refuses the command. | Fix the request: `description` names the problem. |
| `401` | Cloud instance only: the request has no token, or a wrong one. | Send the [token of the instance](#cloud-token). |
| `409` | [`data/load`](/reference/vease/routes/data#post-data-load) only: a project import is still running, and would replace the data loaded now. | Retry once the import is done. |
| `503` | Vease is not ready: no window is open, or it did not finish loading. | Open Vease or wait for it, then retry. |
| `500` | The command failed, did not answer in time, or lost its window. | Read `description`. After a timeout or a lost connection, check the state of Vease first. |

A command may also fail with the status of the request that failed behind it.

The server does not wait forever:

- A request sent while no window is connected waits up to 20 seconds for one, then gets
  the `503`.
- A command has 30 seconds to answer.
- Loading a file and exporting a screenshot or a project have 2 minutes. A load also takes the
  time to upload and read the file, so give your HTTP client a longer timeout: the Python
  client uses 5 minutes.

A command that timed out may still be running in the window. Check the state with
[`data/list`](/reference/vease/routes/data#get-data-list) or
[`viewer/state`](/reference/vease/routes/viewer#get-viewer-state) before sending it again.

## Reach the controller {#reach-the-controller}

The routes are under `/api/controller` of the Vease URL:

| Vease | Vease URL |
| --- | --- |
| Desktop app | `http://127.0.0.1:<port>` |
| Cloud instance | `https://<host>/server` |

### Desktop app {#desktop-app}

Vease chooses its port when it starts. Start it with the
[`vease` package](/reference/vease/#install) to get its URL:

```bash
python -m vease start   # prints the url as JSON; python -m vease status prints it again
```

The routes need no token. Vease itself starts only once logged in to a Vease account.

### Cloud instance {#cloud-instance}

In the cloud, the Vease window is a browser tab, connected to an instance that runs on a
remote host. This link opens a tab on an instance already running:

```text
https://vease.geode-solutions.com/?cloud_url=<host>#cloud_token=<token>
```

The Geode-solutions Cloud API gives the `<host>` and the `<token>` when it starts the
instance, as `url` and `token`. The tab connects at once, and shows the app after a login.

- **The tab must stay open**, as the window of the desktop app: the controller works
  through it.
- **Sign the tab in** by hand, or from a program with
  [`auth/login`](/reference/vease/routes/auth#post-auth-login), which takes a Firebase custom
  token instead of a password.
- **Keep the token and the link private.** The token gives full access to the instance until
  it is closed, and the link holds it: treat them like a password.
- **Exports are written on the instance**, not on the machine of the caller.

[Demo-VeaseAPI](https://github.com/Geode-solutions/Demo-VeaseAPI) shows the whole flow: it
starts an instance, opens and signs in its tab, then loads a file through the controller.

#### Send the token {#cloud-token}

Every request to a cloud instance needs its token, in the `Authorization: Bearer <token>`
header. Without it, or with a wrong one, the instance answers `401`. A program needs two
values, the Vease URL and the token:

- in the Vease tab, the **Infos** page gives both, with snippets ready to paste, in
  its card **Connect a script or an agent**;
- a program that starts the instance gets them from the answer of the Cloud API: the Vease
  URL is `https://<url>/server`.

With `curl`:

```bash
export VEASE_URL="https://<host>/server"
export VEASE_TOKEN="<token>"
curl -sS -H "Authorization: Bearer $VEASE_TOKEN" "$VEASE_URL/api/controller/data/list"
```

With the [Python client](/reference/vease/client):

```python no-run
from vease import Vease

vease = Vease.connect("https://<host>/server", token="<token>")
print(vease.data.list())
```

To keep the token out of the script, set the `VEASE_URL` and `VEASE_TOKEN` environment
variables: `Vease.connect()` then needs no argument. `VEASE_TOKEN` goes with `VEASE_URL`
only: with a URL passed to `connect`, pass `token` too.

An AI agent sends the same header: see
[Connect an agent to a cloud Vease](/reference/vease/agents#connect-an-agent-cloud).

## Data, types and targets {#data-types-and-targets}

[`data/load`](/reference/vease/routes/data#post-data-load) and
[`data/list`](/reference/vease/routes/data#get-data-list) give the `id` of each data, which
the other routes take. One file may hold several objects: each gets its own `id`.

Each data has two types:

- `geodeObjectType`, its type in OpenGeode, such as `BRep` or `TriangulatedSurface3D`;
- `viewerObjectType`, how Vease shows it: `image`, `mesh` or `model`. It tells which
  [style routes](/reference/vease/routes/style) apply: `style/image`, `style/mesh` or
  `style/model`.

The style routes act on a **target**, a part of the data:

| `viewerObjectType` | Targets |
| --- | --- |
| `image` | None: the image as a whole. |
| `mesh` | `points`, `edges`, `cells`, `polygons`, `polyhedra` |
| `model` | `points`, `edges`, `corners`, `lines`, `surfaces`, `blocks` |

A data has only some of these targets.
[`data/details`](/reference/vease/routes/data#get-data-details) lists them, with what a style
request needs:

- `targets`, the targets of this data;
- `components`, for a model: the `geodeId` of each corner, line, surface and block. Pass some of
  them as `componentIds` to style these components only, with a single model in `ids`;
- `attributes`: the `target`, the `location` and the `name` of each attribute, with its range of
  values;
- `style`, the current style.

An attribute is stored on a **location**: `vertex`, `edge`, `cell`, `polygon` or `polyhedron`.
The route that colors by an attribute follows from these fields:

```text
style/<viewerObjectType>/<target>/<location>/attribute
```

For instance, `style/model/surfaces/vertex/attribute` colors the surfaces of a model by an
attribute stored on their vertices.

A style request on several `ids` styles all those it can. It fails only when none could be
styled, so check `failed` in the response: it lists the others, each with the reason.

## Viewers and coordinates {#viewers-and-coordinates}

Vease shows up to 4 viewers, each with its own camera, style, filters and z scaling. The
routes that act on a viewer take a `viewerId`, from
[`viewers/list`](/reference/vease/routes/viewers#get-viewers-list). Without it, they act on the
first viewer.

The z scaling of a viewer, set by [`view/scene`](/reference/vease/routes/view#post-view-scene),
stretches the view vertically. It does not change the data, but it makes two kinds of
coordinates:

- **Data coordinates**, as stored in the data:
  [`view/look_at`](/reference/vease/routes/view#post-view-look_at) takes them.
- **Scene coordinates**, the data coordinates with z multiplied by the z scaling:
  [`view/camera`](/reference/vease/routes/view#post-view-camera) takes them, and
  [`viewer/state`](/reference/vease/routes/viewer#get-viewer-state) returns the camera in them.

With a z scaling of 1, both are the same.

## Versions {#versions}

The routes may change from one Vease release to the next, and this reference describes the
version named at the top of each route page.
[`version`](/reference/vease/routes/general#get-version) returns the version of the running
Vease: check it before anything else in a script that calls the routes directly. The Python
client does it for you, as a `vease` package drives the Vease release of the same version only.
