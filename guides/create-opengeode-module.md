---
title: "Create an OpenGeode module — C++ library with CMake"
description: "How to create your own C++ module on top of OpenGeode: start from OpenGeode-ModuleTemplate, declare libraries with add_geode_library, declare and initialize the library class, add tests with add_geode_test, build and install."
---

# Create an OpenGeode module

A module is a CMake project of C++ libraries built on OpenGeode, as OpenGeode-IO or
OpenGeode-Geosciences. OpenGeode installs the CMake functions they use:
`add_geode_library`, `add_geode_test`, and their Python counterparts. This guide shows
the files of a module with one library, `mylib`, checked against OpenGeode 20.8.0.

You need what [Use OpenGeode in a C++ project](/guides/cpp-project) lists, and OpenGeode
installed: an extracted archive, or your own build.

## Start from the template

[OpenGeode-ModuleTemplate](https://github.com/Geode-solutions/OpenGeode-ModuleTemplate)
is a GitHub template repository: click **Use this template** to create your repository,
then clone it. It holds:

- `CMakeLists.txt`: the project, its options and its libraries;
- `include/` and `src/`: the headers and sources of each library;
- `tests/`: the C++ tests, run with `ctest`;
- `bindings/python/`: the Python bindings, built with the `..._WITH_PYTHON` option;
- `cmake/`: the CMake package configuration installed with the module, and the Doxygen
  configuration;
- `.github/workflows/`: the continuous integration of Geode-solutions, to adapt or remove;
- `.clang-format`, `.clang-tidy`: the code style of OpenGeode.

Rename `MyModule`, `mymodule` and `mylib` everywhere, files and folders included. The
headers of the template predate OpenGeode 20: write the library declaration as shown in
[The library class](#the-library-class) below.

The template puts the files of a library in `include/mylib/` and `src/mylib/`. This guide
uses the layout of the OpenGeode modules instead, `include/geode/<module>/<library>/`
and `src/geode/<module>/<library>/`, here `geode/mymodule/mylib`: the headers are then
included as `<geode/mymodule/mylib/...>`, next to the ones of OpenGeode. Either layout
works: `FOLDER` gives it to `add_geode_library`.

## CMakeLists.txt

The project finds OpenGeode, then declares each library with `add_geode_library`:

- `NAME`: the library name; the target is `<project>::<name>`, here
  `OpenGeode-MyModule::mylib`;
- `FOLDER`: the folder of its files, under `include/` for the headers and under `src/`
  for the sources;
- `PUBLIC_HEADERS` and `SOURCES`: its files, relative to that folder;
- `PUBLIC_DEPENDENCIES` and `PRIVATE_DEPENDENCIES`: the targets it links, publicly
  (inherited by the targets linking it) or not.

`add_geode_library` also generates the export header of the library,
`<folder>/<project>_<name>_export.hpp`, which defines the `..._api` macro of its symbols.

```cmake [CMakeLists.txt]
cmake_minimum_required(VERSION 3.19)
project(OpenGeode-MyModule CXX)

option(OPENGEODE_MYMODULE_WITH_TESTS "Compile test projects" ON)

find_package(OpenGeode REQUIRED CONFIG)

add_geode_library(
    NAME mylib
    FOLDER "geode/mymodule/mylib"
    SOURCES
        "common.cpp"
        "hello_world.cpp"
    PUBLIC_HEADERS
        "common.hpp"
        "hello_world.hpp"
    PUBLIC_DEPENDENCIES
        OpenGeode::mesh
)

if(OPENGEODE_MYMODULE_WITH_TESTS)
    enable_testing()
    add_subdirectory(tests)
endif()
```

## The library class

Each library declares a library class with `OPENGEODE_LIBRARY( export_api, Project,
Library )`. The class is `<Project><Library>Library`; its static `initialize()` runs the
`OPENGEODE_LIBRARY_IMPLEMENTATION` once, where the library initializes the libraries it
uses and registers its content. The macro also declares the exception class of the
library, `<Project><Library>Exception`, which derives from a project exception class to
declare first. As in OpenGeode and its modules, write them in the `geode` namespace:

```cpp [include/geode/mymodule/project.hpp]
#pragma once

#include <geode/basic/assert.hpp>

namespace geode
{
    class MyModuleException : public OpenGeodeException
    {
    protected:
        using OpenGeodeException::OpenGeodeException;
    };
} // namespace geode
```

```cpp [include/geode/mymodule/mylib/common.hpp]
#pragma once

#include <geode/basic/library.hpp>

#include <geode/mymodule/mylib/opengeode_mymodule_mylib_export.hpp>
#include <geode/mymodule/project.hpp>

namespace geode
{
    OPENGEODE_LIBRARY( opengeode_mymodule_mylib_api, MyModule, MyLib );
} // namespace geode
```

```cpp [src/geode/mymodule/mylib/common.cpp]
#include <geode/mymodule/mylib/common.hpp>

#include <geode/mesh/common.hpp>

namespace geode
{
    OPENGEODE_LIBRARY_IMPLEMENTATION( MyModule, MyLib )
    {
        OpenGeodeMeshLibrary::initialize();
        // Register here the content of the library: data structures, file formats...
    }
} // namespace geode
```

## The code of the library

The functions and classes of the library carry its export macro. They may live in your
own namespace:

```cpp [include/geode/mymodule/mylib/hello_world.hpp]
#pragma once

#include <geode/mymodule/mylib/common.hpp>

namespace mymodule
{
    /// Number of triangles of a new square, triangulated
    geode::index_t opengeode_mymodule_mylib_api square_triangles();
} // namespace mymodule
```

```cpp [src/geode/mymodule/mylib/hello_world.cpp]
#include <geode/mymodule/mylib/hello_world.hpp>

#include <geode/geometry/point.hpp>
#include <geode/mesh/builder/triangulated_surface_builder.hpp>
#include <geode/mesh/core/triangulated_surface.hpp>

namespace mymodule
{
    geode::index_t square_triangles()
    {
        auto surface = geode::TriangulatedSurface2D::create();
        auto builder = geode::TriangulatedSurfaceBuilder2D::create( *surface );
        builder->create_point( geode::Point2D{ { 0., 0. } } );
        builder->create_point( geode::Point2D{ { 1., 0. } } );
        builder->create_point( geode::Point2D{ { 1., 1. } } );
        builder->create_point( geode::Point2D{ { 0., 1. } } );
        builder->create_triangle( { 0, 1, 2 } );
        builder->create_triangle( { 0, 2, 3 } );
        return surface->nb_polygons();
    }
} // namespace mymodule
```

## Tests

`add_geode_test` builds a test executable from a source file and registers it in CTest.
A test initializes the library, then checks its results: the static `test` function of
the exception class of the library logs the message and exits with an error when its
condition is false.

```cmake [tests/CMakeLists.txt]
add_geode_test(
    SOURCE "test-hello-world.cpp"
    DEPENDENCIES
        OpenGeode-MyModule::mylib
)
```

```cpp [tests/test-hello-world.cpp]
#include <geode/basic/assert.hpp>
#include <geode/basic/logger.hpp>

#include <geode/mymodule/mylib/hello_world.hpp>

int main()
{
    try
    {
        geode::MyModuleMyLibLibrary::initialize();
        geode::MyModuleMyLibException::test(
            mymodule::square_triangles() == 2, "Wrong number of triangles" );
        geode::Logger::info( "TEST SUCCESS" );
        return 0;
    }
    catch( ... )
    {
        return geode::geode_lippincott();
    }
}
```

## Build, test and install

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_PREFIX_PATH="/path/to/OpenGeode"
cmake --build build --config Release --parallel
ctest --test-dir build -C Release --output-on-failure
cmake --install build --prefix /path/to/install
```

A project using the module then finds it like the other packages:
`find_package(OpenGeode-MyModule REQUIRED CONFIG)` and the target
`OpenGeode-MyModule::mylib`. The template's `cmake/OpenGeode-MyModuleConfig.cmake.in`
is that package configuration: list in it the targets of your libraries, and
`find_dependency` the packages they need.

For Python bindings, see the `bindings/python` folder of the template and the
`add_geode_python_binding` function, used the same way by OpenGeode and its modules.
