---
description: "The C++ API of the Geode-solutions modules: the classes and free functions of their public headers, by module, with how to get the pre-compiled packages."
---

# C++ API

The classes and functions of the public C++ headers of each module, with their documentation.

## Install

Pre-compiled packages are attached to each
[OpenGeode release on GitHub](https://github.com/Geode-solutions/OpenGeode/releases). To build
from the sources instead, follow [Compile OpenGeode](/guides/compile-opengeode).

## Example

```cpp
#include <geode/mesh/core/surface_mesh.hpp>

auto mesh = geode::SurfaceMesh3D::create();
```
