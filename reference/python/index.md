---
description: "The Python API of the Geode-solutions modules: the classes and functions of the wheels on PyPI, by package, with how to install them."
---

# Python API

The Python bindings shipped in the wheels: their classes and functions, with the documentation of
the bound C++ code.

## Install

```bash
pip install opengeode-core
```

The other modules ship as their own wheels, such as `opengeode-io`, `opengeode-geosciences` or
`opengeode-inspector`.

## Example

```python
import opengeode

mesh = opengeode.SurfaceMesh3D.create()
```
