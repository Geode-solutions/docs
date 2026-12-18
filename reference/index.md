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
agents, [`/llms.txt`](/llms.txt) lists every section and the documented versions, each
linked to the index of its package, `/llms/<package>.txt`. That index gives how to install
the package, the guides that use it and its lists of pages by language,
`/llms/<package>/<cpp|python|http>.txt`. [`/symbols.json`](/symbols.json) gives the page
of any C++ or Python name, and [`/symbols-inherited.json`](/symbols-inherited.json) that of
each member a class inherits, by its name on the class (`geode::BRep::nb_corners`).

## Install

Every module is a C++ library with Python bindings. The Python wheels are on PyPI: install
with `pip install <package>`, or pin the documented version with
`pip install <package>==<version>`. The C++ libraries come as archives of headers and
binaries (Ubuntu, RHEL, Windows) attached to the GitHub release `v<version>` of the
open-source modules; the commercial ones are provided by Geode-solutions.

<!--@include: ./_partials/install-table.md-->

The commercial modules (`geode-*`) need a license from Geode-solutions
([contact@geode-solutions.com](mailto:contact@geode-solutions.com)), in Python as in C++.
Installing `vease` installs the Python client only: `python -m vease install` then
installs the Vease app it drives (see [Vease](/reference/vease/)).
