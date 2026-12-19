---
title: "Load and save files — OpenGeode guide (C++ and Python)"
description: "How to load and save OpenGeode meshes and models: the native formats, the load_* and save_* functions, load_one, the format factories, and the OpenGeode-IO formats (obj, stl, vtk, msh...) with the library initialization they need, in C++ and Python."
---

# Load and save files

OpenGeode reads and writes every mesh and model in its own native format, and its
modules add others: [OpenGeode-IO](/reference/python/opengeode-io) for the common mesh
and model formats (obj, stl, ply, vtk, msh...),
[OpenGeode-GeosciencesIO](/reference/python/opengeode-geosciencesio) for the
geosciences ones. [File formats](/reference/formats) lists them all.

The format is chosen from the extension of the file name: `surface.og_tsf3d` is a
`TriangulatedSurface3D` in the native format, `surface.stl` an STL file. A format may be
read only, or written only: OpenGeode-IO reads OBJ files as polygonal surfaces, and
writes both polygonal and triangulated surfaces to OBJ.

## Save and load in the native format

The native extensions start with `og_`: `og_tsf3d` for a `TriangulatedSurface3D`,
`og_brep` for a `BRep`. They keep everything: the mesh, its attributes, and for a model
its components, relationships and unique vertices.

The `save_*` function of each type returns the files it wrote (some formats write several
files). The `load_*` function returns all the objects of the file, as some formats hold
several; `load_one` returns the only one, and raises an exception otherwise.

::: tip C++ blocks
The C++ blocks of this page follow each other in the body of `main()`. They initialize
the libraries they use, as every program must do once before any other call: see
[Initialize the libraries](/guides/cpp-project#initialize-the-libraries).
:::

::: code-group

```cpp [C++]
#include <geode/basic/input.hpp>
#include <geode/geometry/point.hpp>
#include <geode/mesh/builder/triangulated_surface_builder.hpp>
#include <geode/mesh/core/triangulated_surface.hpp>
#include <geode/mesh/io/triangulated_surface_input.hpp>
#include <geode/mesh/io/triangulated_surface_output.hpp>
#include <geode/model/common.hpp>

geode::OpenGeodeModelLibrary::initialize();

auto surface = geode::TriangulatedSurface3D::create();
auto builder = geode::TriangulatedSurfaceBuilder3D::create( *surface );
builder->create_point( geode::Point3D{ { 0., 0., 0. } } );
builder->create_point( geode::Point3D{ { 1., 0., 0. } } );
builder->create_point( geode::Point3D{ { 0., 1., 0. } } );
builder->create_triangle( { 0, 1, 2 } );

const auto written = geode::save_triangulated_surface( *surface, "surface.og_tsf3d" );
auto loaded = geode::load_one(
    geode::load_triangulated_surface< 3 >( "surface.og_tsf3d" ),
    "surface.og_tsf3d" );
// loaded is a std::unique_ptr< geode::TriangulatedSurface3D >
```

```python [Python]
import opengeode

surface = opengeode.TriangulatedSurface3D.create()
builder = opengeode.builder(surface)
for point in [[0, 0, 0], [1, 0, 0], [0, 1, 0]]:
    builder.create_point(opengeode.Point3D(point))
builder.create_triangle([0, 1, 2])

written = opengeode.save_triangulated_surface3D(surface, "surface.og_tsf3d")
assert written == ["surface.og_tsf3d"]
loaded = opengeode.load_one(
    opengeode.load_triangulated_surface3D("surface.og_tsf3d"), "surface.og_tsf3d")
assert loaded.nb_polygons() == 1
```

:::

In Python, the generic functions take any type:
[`save`](/reference/python/opengeode-core/basic#opengeode.save) selects the writer of
the object, and [`load`](/reference/python/opengeode-core/basic#opengeode.load) the
reader of the class given (an exception if the file holds more than one object;
[`load_all`](/reference/python/opengeode-core/basic#opengeode.load_all) returns them
all):

```python
opengeode.save(surface, "copy.og_tsf3d")
copy = opengeode.load(opengeode.TriangulatedSurface3D, "copy.og_tsf3d")
assert copy.nb_vertices() == 3
assert len(opengeode.load_all(opengeode.TriangulatedSurface3D, "copy.og_tsf3d")) == 1
```

## Check a file before loading it

`is_*_loadable` tells how well a file can be loaded as a type, as a `Percentage`: 0 when
no reader handles its extension. `is_*_saveable` tells if an object can be written to a
file name. In Python, `input_extensions` and `output_extensions` list the extensions of
a type:

::: code-group

```cpp [C++]
const auto loadable =
    geode::is_triangulated_surface_loadable< 3 >( "surface.og_tsf3d" );
// loadable.value(): 1
const auto saveable =
    geode::is_triangulated_surface_saveable( *surface, "surface.unknown" ); // false
```

```python [Python]
assert opengeode.is_loadable(opengeode.TriangulatedSurface3D, "surface.og_tsf3d")
assert not opengeode.is_saveable(surface, "surface.unknown")
assert opengeode.input_extensions(opengeode.TriangulatedSurface3D) == ["og_tsf3d"]
```

:::

A file that cannot be read or written raises an exception: a `geode::OpenGeodeException`
in C++. In Python, an unknown extension or a file that cannot be read raises an
`opengeode.OpenGeodeDataError`, and a failed write an `opengeode.OpenGeodeInternalError`.

## The formats of OpenGeode-IO

OpenGeode-IO adds its readers and writers to the format factories of OpenGeode. Once
they are registered, the same functions read and write the new formats.

In Python, importing the package registers them:

```python
import opengeode_io

assert "stl" in opengeode.output_extensions(opengeode.TriangulatedSurface3D)
opengeode.save(surface, "surface.stl")
from_stl = opengeode.load(opengeode.TriangulatedSurface3D, "surface.stl")
assert from_stl.nb_polygons() == 1
```

In C++, link the libraries of OpenGeode-IO (the CMake targets `OpenGeode-IO::mesh` and
`OpenGeode-IO::model`, see [Use OpenGeode in a C++ project](/guides/cpp-project)) and
initialize them once, before loading or saving:

```cpp [C++]
#include <geode/io/mesh/common.hpp>
#include <geode/io/model/common.hpp>

geode::OpenGeodeIOMeshLibrary::initialize();
geode::OpenGeodeIOModelLibrary::initialize();

geode::save_triangulated_surface( *surface, "surface.stl" );
auto from_stl = geode::load_one(
    geode::load_triangulated_surface< 3 >( "surface.stl" ), "surface.stl" );
```

Each library registers its formats when it is initialized: `OpenGeodeIOMeshLibrary` the
mesh formats, `OpenGeodeIOModelLibrary` the model formats, after the OpenGeode
libraries they need. An initialization runs once: the next calls do nothing. Without it,
a program that calls no other function of the library may not even load it, and the
formats are unknown.

The other modules work the same way. In Python, import the package
(`import opengeode_geosciencesio`); in C++, call the `initialize` function of each
library, such as `geode::OpenGeodeGeosciencesIOModelLibrary::initialize()`.

## Format factories

Each type has an input factory and an output factory, keyed by extension: the
`load_*` and `save_*` functions use them. In C++, the factories are
[`geode::Factory`](/reference/cpp/opengeode-core/Factory) classes:
`list_creators()` gives the extensions of a type, such as
`geode::TriangulatedSurfaceInputFactory3D::list_creators()`, and `register_creator`
adds your own reader or writer, a class deriving from the `*Input` or `*Output` class of
the type.

In Python, `opengeode.register_type` and `opengeode.extend_type` register the readers,
writers and builders of a new type in the generic functions.
