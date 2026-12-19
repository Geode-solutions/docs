---
title: "Install OpenGeode — Python wheels and C++ packages"
description: "How to install OpenGeode and its modules: the Python wheels on PyPI (Python 3.11 to 3.15, Linux and Windows x86-64), the pre-compiled C++ archives of each GitHub release, and the platforms they support."
---

# Install

OpenGeode and each of its modules are C++ libraries with Python bindings. Use them from
Python with the wheels of PyPI, or from C++ with the archives of their GitHub releases.

## Python

The wheels support Python 3.11 to 3.15, on Linux x86-64 (glibc 2.28 or newer:
manylinux_2_28) and Windows x64. There is no wheel for macOS or for ARM processors.

```bash
pip install opengeode-core opengeode-io
```

Each module is a wheel of its own, which installs the wheels it depends on:

| Package                   | Import                       | Content                                         |
| ------------------------- | ---------------------------- | ----------------------------------------------- |
| `opengeode-core`          | `opengeode`                  | meshes, models, attributes, native file formats |
| `opengeode-io`            | `opengeode_io`               | common mesh and model file formats              |
| `opengeode-geosciences`   | `opengeode_geosciences`      | geological models                               |
| `opengeode-geosciencesio` | `opengeode_geosciencesio`    | geosciences file formats                        |
| `opengeode-inspector`     | `opengeode_inspector`        | validity checks of meshes and models            |

The modules are released together: the [Reference](/reference/#install) page lists the
versions documented on this site, and the other packages, commercial ones included. To
install exactly these versions, pin every package you use:
`pip install opengeode-core==20.8.0 opengeode-io==8.7.1`.

Then import the packages:

```python
import opengeode
import opengeode_io

point = opengeode.Point3D([0.1, 42, 54.9])
assert point.value(1) == 42
```

Everything of a package is at its top level: `import opengeode` is enough. Importing
`opengeode_io`, or another IO package, registers its file formats (see
[Load and save files](/guides/files)).

## C++

Each open-source release on GitHub has pre-compiled archives of the headers and the
libraries, for Ubuntu, RHEL and Windows x64, such as the
[OpenGeode releases](https://github.com/Geode-solutions/OpenGeode/releases).
[Use OpenGeode in a C++ project](/guides/cpp-project) explains how to use them with
CMake, and how to compile the libraries from their sources instead.

## Commercial modules

The `geode-*` packages are the commercial modules of Geode-solutions. Their wheels are
on PyPI too, but they need a license, in Python as in C++: contact
[contact@geode-solutions.com](mailto:contact@geode-solutions.com).
