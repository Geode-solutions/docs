---
title: "Use OpenGeode in a C++ project — CMake packages, targets and initialization"
description: "How to use OpenGeode and its modules in a C++ project: the CMake packages and imported targets, the library initialization, a complete minimal CMakeLists.txt and main.cpp, the pre-compiled archives, and how to compile OpenGeode from its sources."
---

# Use OpenGeode in a C++ project

OpenGeode and its modules are C++17 libraries with a CMake configuration: a project
finds them with `find_package` and links their imported targets.

## Requirements

- A C++17 compiler. The releases are built on Ubuntu 22.04, on a RHEL 8 compatible
  image (manylinux_2_28), and on Windows with Visual Studio 2022.
- CMake 3.19 or newer.
- The libraries, x86-64 only: the pre-compiled archives of a release, or your own build
  (see [Compile from the sources](#compile-from-the-sources)).

Each open-source release on GitHub has an archive per platform:
`<Name>-<version>-ubuntu.tar.gz`, `<Name>-<version>-rhel.tar.gz` and
`<Name>-<version>-win64.zip`, as `OpenGeode-20.8.0-ubuntu.tar.gz` in the
[OpenGeode 20.8.0 release](https://github.com/Geode-solutions/OpenGeode/releases/tag/v20.8.0).
Each one also exists with a `-private` suffix: take the archives without it. Take the archives of the versions listed on the
[Reference](/reference/#install) page: they are released together. An archive holds the
headers, the libraries, the third-party libraries they need and the CMake configuration
files. Extract each one, and give their folders to CMake in `CMAKE_PREFIX_PATH`.

## CMake packages and targets

| Headers                            | CMake package             | Target                              | Library to initialize                          |
| ---------------------------------- | ------------------------- | ----------------------------------- | ---------------------------------------------- |
| `geode/basic/...`                  | `OpenGeode`               | `OpenGeode::basic`                  | `geode::OpenGeodeBasicLibrary`                 |
| `geode/geometry/...`               | `OpenGeode`               | `OpenGeode::geometry`               | `geode::OpenGeodeGeometryLibrary`              |
| `geode/mesh/...`                   | `OpenGeode`               | `OpenGeode::mesh`                   | `geode::OpenGeodeMeshLibrary`                  |
| `geode/model/...`                  | `OpenGeode`               | `OpenGeode::model`                  | `geode::OpenGeodeModelLibrary`                 |
| `geode/image/...`                  | `OpenGeode`               | `OpenGeode::image`                  | `geode::OpenGeodeImageLibrary`                 |
| `geode/io/mesh/...`                | `OpenGeode-IO`            | `OpenGeode-IO::mesh`                | `geode::OpenGeodeIOMeshLibrary`                |
| `geode/io/model/...`               | `OpenGeode-IO`            | `OpenGeode-IO::model`               | `geode::OpenGeodeIOModelLibrary`               |
| `geode/io/image/...`               | `OpenGeode-IO`            | `OpenGeode-IO::image`               | `geode::OpenGeodeIOImageLibrary`               |
| `geode/io/time_series/...`         | `OpenGeode-IO`            | `OpenGeode-IO::time_series`         | `geode::OpenGeodeIOTimeSeriesLibrary`          |
| `geode/geosciences/explicit/...`   | `OpenGeode-Geosciences`   | `OpenGeode-Geosciences::explicit`   | `geode::OpenGeodeGeosciencesExplicitLibrary`   |
| `geode/geosciences/implicit/...`   | `OpenGeode-Geosciences`   | `OpenGeode-Geosciences::implicit`   | `geode::OpenGeodeGeosciencesImplicitLibrary`   |
| `geode/geosciences/simulation/...` | `OpenGeode-Geosciences`   | `OpenGeode-Geosciences::simulation` | `geode::OpenGeodeGeosciencesSimulationLibrary` |
| `geode/geosciences_io/mesh/...`    | `OpenGeode-GeosciencesIO` | `OpenGeode-GeosciencesIO::mesh`     | `geode::OpenGeodeGeosciencesIOMeshLibrary`     |
| `geode/geosciences_io/model/...`   | `OpenGeode-GeosciencesIO` | `OpenGeode-GeosciencesIO::model`    | `geode::OpenGeodeGeosciencesIOModelLibrary`    |
| `geode/inspector/inspection/...`   | `OpenGeode-Inspector`     | `OpenGeode-Inspector::inspection`   | `geode::OpenGeodeInspectorInspectionLibrary`   |
| `geode/inspector/validity/...`     | `OpenGeode-Inspector`     | `OpenGeode-Inspector::validity`     | `geode::OpenGeodeInspectorValidityLibrary`     |

A target brings the targets it depends on: linking `OpenGeode::model` also links
`OpenGeode::mesh`, `OpenGeode::geometry` and `OpenGeode::basic`. The header of each
initializer is the `common.hpp` of its folder, such as `geode/model/common.hpp`.

## Initialize the libraries

Each library registers its content when it is initialized: the mesh data structures,
the model types, the file formats. Call the static `initialize()` of the libraries you
use once, at the start of the program, before any other call. Initializing a library
initializes the libraries it depends on, and a second call does nothing.

Without it, `geode::PolygonalSurface2D::create()` finds no data structure, and the
`load_*` functions do not know the formats of OpenGeode-IO: a program that calls no
function of a library may not even load it.

## A minimal project

This project creates the BRep of a box, saves it in the native format and in the VTK
format of OpenGeode-IO, and loads it back.

```cmake [CMakeLists.txt]
cmake_minimum_required(VERSION 3.19)
project(BoxModel CXX)

find_package(OpenGeode REQUIRED CONFIG)
find_package(OpenGeode-IO REQUIRED CONFIG)

add_executable(box_model main.cpp)
target_link_libraries(box_model PRIVATE OpenGeode::model OpenGeode-IO::model)
```

```cpp [main.cpp]
#include <geode/basic/assert.hpp>
#include <geode/basic/input.hpp>
#include <geode/basic/logger.hpp>
#include <geode/geometry/bounding_box.hpp>
#include <geode/geometry/point.hpp>
#include <geode/io/model/common.hpp>
#include <geode/model/common.hpp>
#include <geode/model/helpers/simplicial_brep_creator.hpp>
#include <geode/model/representation/core/brep.hpp>
#include <geode/model/representation/io/brep_input.hpp>
#include <geode/model/representation/io/brep_output.hpp>

int main()
{
    try
    {
        geode::OpenGeodeModelLibrary::initialize();
        geode::OpenGeodeIOModelLibrary::initialize();

        geode::BoundingBox3D box;
        box.add_point( geode::Point3D{ { 0., 0., 0. } } );
        box.add_point( geode::Point3D{ { 10., 5., 2. } } );
        const auto brep = geode::create_model_from_bounding_box( box );

        geode::save_brep( brep, "box.og_brep" );
        geode::save_brep( brep, "box.vtm" );
        const auto loaded =
            geode::load_one( geode::load_brep( "box.og_brep" ), "box.og_brep" );
        geode::Logger::info( "The box has ", loaded.nb_surfaces(), " surfaces" );
        return 0;
    }
    catch( ... )
    {
        return geode::geode_lippincott();
    }
}
```

`geode::geode_lippincott()` logs the exception caught and returns an error code.

Build and run it, with the folders of the extracted archives (or of your builds) in
`CMAKE_PREFIX_PATH`:

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_PREFIX_PATH="/path/to/OpenGeode;/path/to/OpenGeode-IO"
cmake --build build --config Release
```

The OpenGeode CMake configuration puts the executables in `build/bin`. The shared
libraries must be found at run time: on Linux, add the `lib` (or `lib64`) folders of the
packages to `LD_LIBRARY_PATH`; on Windows, add their `bin` folders to `PATH`.

## Compile from the sources

To build OpenGeode itself, you also need Git and an Internet access: the first
configuration downloads and builds the third-party libraries. From a clone of
[OpenGeode](https://github.com/Geode-solutions/OpenGeode), checked out at a release tag:

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release --parallel
```

On Windows, use the `Visual Studio 17 2022` generator, or Ninja from a Visual Studio
developer prompt. The main options:

- `OPENGEODE_WITH_TESTS` (`ON` by default): build the tests, run with `ctest`.
- `OPENGEODE_WITH_PYTHON` (`OFF` by default): build the Python bindings.
- `BUILD_SHARED_LIBS` (`ON` by default): shared or static libraries.

The libraries are installed in `build/opengeode/install`: give this folder in the
`CMAKE_PREFIX_PATH` of the modules you build next, and of your projects. A module is
built the same way, with the folders of the packages it needs:

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_PREFIX_PATH="/path/to/OpenGeode/build/opengeode/install"
cmake --build build --config Release --parallel
```

To write your own module, see [Create an OpenGeode module](/guides/create-opengeode-module).
