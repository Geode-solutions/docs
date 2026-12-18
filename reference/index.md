---
description: "The reference of the Geode-solutions APIs (C++, Python, Vease) generated from each ecosystem release, and how to install each package."
---

# Reference

The reference of the Geode-solutions APIs, generated from the sources of each ecosystem release.

- [C++ API](/reference/cpp/): the classes and functions of the public C++ headers.
- [Python API](/reference/python/): the Python bindings shipped in the wheels.
- [Vease](/reference/vease/): the `vease` Python client and the HTTP routes of the Vease controller.
- [File formats](/reference/formats): the native and supported file formats.

The pages of a package say which version they were generated from. For programs and AI
agents, [`/llms.txt`](/llms.txt) lists every section, the documented versions and the
pages of each package, and [`/symbols.json`](/symbols.json) gives the page of any C++ or
Python name.

## Install

Every module is a C++ library with Python bindings. The Python wheels are on PyPI: install
with `pip install <package>`, or pin the documented version with
`pip install <package>==<version>`. The C++ libraries come as archives of headers and
binaries (Ubuntu, RHEL, Windows) attached to the GitHub release `v<version>` of the
open-source modules; the commercial ones are provided by Geode-solutions.

| Package | Language | Python | C++ |
| --- | --- | --- | --- |
| `opengeode-core` | C++, Python | `pip install opengeode-core`, then `import opengeode` | [OpenGeode releases](https://github.com/Geode-solutions/OpenGeode/releases) |
| `opengeode-io` | C++, Python | `pip install opengeode-io`, then `import opengeode_io` | [OpenGeode-IO releases](https://github.com/Geode-solutions/OpenGeode-IO/releases) |
| `opengeode-geosciences` | C++, Python | `pip install opengeode-geosciences`, then `import opengeode_geosciences` | [OpenGeode-Geosciences releases](https://github.com/Geode-solutions/OpenGeode-Geosciences/releases) |
| `opengeode-geosciencesio` | C++, Python | `pip install opengeode-geosciencesio`, then `import opengeode_geosciencesio` | [OpenGeode-GeosciencesIO releases](https://github.com/Geode-solutions/OpenGeode-GeosciencesIO/releases) |
| `opengeode-inspector` | C++, Python | `pip install opengeode-inspector`, then `import opengeode_inspector` | [OpenGeode-Inspector releases](https://github.com/Geode-solutions/OpenGeode-Inspector/releases) |
| `opengeode-inspector_geosciences` | C++, Python | `pip install opengeode-inspector_geosciences`, then `import opengeode_inspector_geosciences` | [OpenGeode-Inspector_Geosciences releases](https://github.com/Geode-solutions/OpenGeode-Inspector_Geosciences/releases) |
| `geode-common` | C++, Python | `pip install geode-common`, then `import geode_common` | commercial |
| `geode-conversion` | C++, Python | `pip install geode-conversion`, then `import geode_conversion` | commercial |
| `geode-background` | C++, Python | `pip install geode-background`, then `import geode_background` | commercial |
| `geode-simplex` | C++, Python | `pip install geode-simplex`, then `import geode_simplex` | commercial |
| `geode-hybrid` | C++, Python | `pip install geode-hybrid`, then `import geode_hybrid` | commercial |
| `geode-viewables` | C++, Python | `pip install geode-viewables`, then `import geode_viewables` | commercial |
| `geode-explicit` | C++, Python | `pip install geode-explicit`, then `import geode_explicit` | commercial |
| `geode-explicit_geosciences` | C++, Python | `pip install geode-explicit_geosciences`, then `import geode_explicit_geosciences` | commercial |
| `geode-implicit` | C++, Python | `pip install geode-implicit`, then `import geode_implicit` | commercial |
| `vease` | Python client, HTTP | `pip install vease`, then `import vease` | — |

The commercial modules (`geode-*`) need a license from Geode-solutions
([contact@geode-solutions.com](mailto:contact@geode-solutions.com)), in Python as in C++.
Installing `vease` installs the Python client only: `python -m vease install` then
installs the Vease app it drives (see [Vease](/reference/vease/)).
