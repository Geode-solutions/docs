---
description: "Drive Vease from an AI agent: the MCP endpoint of a running Vease, how to connect Claude Code or another MCP client to it, and its tools and resources."
---

# AI agents

A running Vease serves an [MCP](https://modelcontextprotocol.io) endpoint, for AI agents.
Through its tools, an agent loads files, styles the data, moves the camera and takes
screenshots, which it can look at before going on. Through its resources, it reads what
Vease shows: the loaded data, their attributes and style, the viewers and their camera.

## The MCP endpoint {#mcp-endpoint}

The endpoint is the `/mcp` path of the Vease URL, for instance `http://127.0.0.1:3000/mcp`.
It uses the Streamable HTTP transport of MCP. The endpoint of the desktop app needs no token
or header; the one of a [cloud Vease](#connect-an-agent-cloud) needs its token.

The desktop app chooses its port when it starts, so the URL changes from one start to the next.
With the [`vease` package installed](/reference/vease/#install), start Vease from a
terminal: it prints the endpoint as `mcp_url`.

```bash
python -m vease start
```

```json
{
  "state": "started",
  "url": "http://127.0.0.1:3000",
  "mcp_url": "http://127.0.0.1:3000/mcp",
  "pid": 12345,
  "log_path": "..."
}
```

`python -m vease status` prints it again while this Vease runs. A Python script gets it
from [`Vease.mcp_url`](/reference/vease/client/Vease#vease.Vease.mcp_url), or from
[`VeaseClient.mcp_url`](/reference/vease/client/VeaseClient#vease.VeaseClient.mcp_url).

The tools act on the Vease window: Vease must stay open while the agent works.

## Connect an agent {#connect-an-agent}

In Claude Code, add the endpoint as an HTTP server named `vease`, here with
[`jq`](https://jqlang.org) to read it:

```bash
claude mcp add --transport http vease "$(python -m vease status | jq -r .mcp_url)"
```

Other MCP clients take the endpoint in an `mcpServers` entry of their configuration file;
some also ask for its transport, `"type": "http"`:

```json
{
  "mcpServers": {
    "vease": {
      "type": "http",
      "url": "http://127.0.0.1:3000/mcp"
    }
  }
}
```

When Vease starts again on another port, update the URL.

### Cloud Vease {#connect-an-agent-cloud}

The endpoint of a cloud Vease is `https://<host>/server/mcp`. It needs the token of the
instance, in an `Authorization` header: the client must be able to send a header.
[Send the token](/reference/vease/controller#cloud-token) tells where to find the Vease URL
and the token.

In Claude Code:

```bash
claude mcp add --transport http vease-cloud "https://<host>/server/mcp" \
  --header "Authorization: Bearer <token>"
```

In the configuration file of another MCP client:

```json
{
  "mcpServers": {
    "vease-cloud": {
      "type": "http",
      "url": "https://<host>/server/mcp",
      "headers": {
        "Authorization": "Bearer <token>"
      }
    }
  }
}
```

The configuration then holds the token: keep it private. Each instance has its own host and
token, so update both for another instance. In Claude Code, run
`claude mcp remove vease-cloud` before adding another instance.

The tools that take a file path, `load-file` and `export`, read and write on the instance,
not on the machine of the agent.

## Tools {#tools}

Each tool runs the [HTTP routes](/reference/vease/routes/general) of the group in its row.
A tool answers with the result of the route, or with the reason of its failure.

| Tool | Routes | What it does |
| --- | --- | --- |
| `load-file` | [Data](/reference/vease/routes/data) | Loads a file from an absolute path on disk, and returns the ID, name and type of each object it holds. A `.vease` project replaces everything loaded. |
| `manage-data` | [Data](/reference/vease/routes/data) | Creates a point, a curve or a surface from points, renames data or deletes them. |
| `create-horizon-stack` | [Horizon stack](/reference/vease/routes/horizon_stack) | Creates a horizon stack from horizon names, top to bottom, and optional unit names. |
| `set-style` | [Style](/reference/vease/routes/style) | Sets the visibility, opacity, color, size, width or coloring of data or of their parts, or colors them by an attribute. |
| `apply-filter` | [Filter](/reference/vease/routes/filter) | Applies a shrink, explode, slice, clip or threshold filter to data, or removes it. |
| `set-view` | [View](/reference/vease/routes/view) | Moves the camera (reset, focus, orient, look at, camera), saves and restores camera positions, and sets the scene: z scaling, background, axes, grid. |
| `manage-viewers` | [Viewers](/reference/vease/routes/viewers) | Opens and closes viewers, up to 4, and links their cameras. |
| `export` | [Export](/reference/vease/routes/export) | Takes a screenshot, returned to the agent and optionally saved, or saves the project to a `.vease` file. |

The tools that act on a viewer take a `viewerId`; without it, they act on the first viewer.

## Resources {#resources}

The resources are JSON documents, read from the same [routes](/reference/vease/routes/general).

| Resource | Routes | What it holds |
| --- | --- | --- |
| `vease://data` | [Data](/reference/vease/routes/data) | The loaded data: ID, name, type, viewer type and visibility of each. |
| `vease://data/{id}` | [Data](/reference/vease/routes/data) | One loaded item: what can be styled, its model components, its attributes with their range, and its style in the first viewer. |
| `vease://horizon-stack/{id}` | [Horizon stack](/reference/vease/routes/horizon_stack) | The horizons and units of a horizon stack, top to bottom. |
| `vease://colormaps` | [General](/reference/vease/routes/general) | The colormaps for coloring by attribute, by category. |
| `vease://viewer` | [Viewer](/reference/vease/routes/viewer) | The first viewer: its camera, z scaling and saved camera positions. |
| `vease://viewer/{viewerId}` | [Viewer](/reference/vease/routes/viewer) | The same, for another viewer. |
| `vease://viewer/{viewerId}/data/{id}` | [Data](/reference/vease/routes/data) | One loaded item, with its style in that viewer. |
| `vease://viewers` | [Viewers](/reference/vease/routes/viewers) | The open viewers, their links and the maximum number of viewers. |

## MCP, HTTP routes or Python client {#which-interface}

The three drive the same Vease, through the same routes of its controller:

- **MCP**, for an AI agent that works in a conversation: its tools check their parameters
  and tell the agent which resource to read next, and a screenshot comes back as an image.
- **[HTTP routes](/reference/vease/routes/general)**, for a program in any language: each
  route answers with JSON, as [Drive Vease over HTTP](/reference/vease/#drive-vease-over-http)
  shows.
- **[Python client](/reference/vease/client)**, for a Python script: it also installs and
  starts Vease, and checks that the Vease it drives is the right release.

An agent that writes and runs scripts, rather than calling tools, can use the Python
client or the HTTP routes as well.
