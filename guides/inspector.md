---
title: "Check validity — OpenGeode-Inspector guide (C++ and Python)"
description: "How to check that OpenGeode meshes and models are valid with OpenGeode-Inspector: full inspections, single criteria (isolation, degeneration, manifold, intersections...) and the is_*_valid functions, in C++ and Python."
---

# Check validity

A mesh or a model may be built or loaded with errors: isolated or colocated vertices,
degenerated or intersecting elements, wrong adjacencies, a broken model topology.
[OpenGeode-Inspector](/reference/python/opengeode-inspector) finds them. Install the
`opengeode-inspector` wheel, or link the `OpenGeode-Inspector::inspection` and
`OpenGeode-Inspector::validity` CMake targets (see
[Use OpenGeode in a C++ project](/guides/cpp-project)).

::: tip C++ blocks
The C++ blocks of this page follow each other in the body of `main()`. They initialize
the libraries they use, as every program must do once before any other call: see
[Initialize the libraries](/guides/cpp-project#initialize-the-libraries).
:::

## The example surface

The surface below has a triangle and an isolated vertex, vertex 3, used by no triangle:

::: code-group

```cpp [C++]
#include <geode/geometry/point.hpp>
#include <geode/inspector/inspection/common.hpp>
#include <geode/mesh/builder/triangulated_surface_builder.hpp>
#include <geode/mesh/core/triangulated_surface.hpp>

geode::OpenGeodeInspectorInspectionLibrary::initialize();

auto surface = geode::TriangulatedSurface2D::create();
auto builder = geode::TriangulatedSurfaceBuilder2D::create( *surface );
builder->create_point( geode::Point2D{ { 0., 0. } } );
builder->create_point( geode::Point2D{ { 1., 0. } } );
builder->create_point( geode::Point2D{ { 0., 1. } } );
builder->create_point( geode::Point2D{ { 5., 5. } } );
builder->create_triangle( { 0, 1, 2 } );
```

```python [Python]
import opengeode
import opengeode_inspector as inspector

surface = opengeode.TriangulatedSurface2D.create()
builder = opengeode.builder(surface)
for x, y in [(0, 0), (1, 0), (0, 1), (5, 5)]:
    builder.create_point(opengeode.Point2D([x, y]))
builder.create_triangle([0, 1, 2])
```

:::

## Inspect a mesh or a model

Each mesh type has an inspector, which checks every criterion that applies to it:
`PointSetInspector`, `EdgedCurveInspector`, `SurfaceMeshInspector`,
`SolidMeshInspector`. Each model type too: `SectionInspector`, `BRepInspector`. The
result lists the issues found for each criterion, and prints them as a report:

::: code-group

```cpp [C++]
#include <geode/inspector/inspection/surface_inspector.hpp>

const geode::SurfaceMeshInspector2D surface_inspector{ *surface };
const auto result = surface_inspector.inspect_surface();
// result.nb_issues(): 1
// result.isolated_vertices.issues(): { 3 }
// result.string(): the full report, with a message per issue
```

```python [Python]
result = inspector.inspect_surface2D(surface)
assert result.nb_issues() == 1
assert result.isolated_vertices.issues() == [3]
print(result.string())
```

:::

The result of a model gathers the results of its component meshes
(`result.meshes`) and of its topology (`result.topology`), and gives the issues of each
component by its `uuid`. The box of the [Models](/guides/models) guide has none:

::: code-group

```cpp [C++]
#include <geode/geometry/bounding_box.hpp>
#include <geode/inspector/inspection/brep_inspector.hpp>
#include <geode/model/helpers/simplicial_brep_creator.hpp>
#include <geode/model/representation/core/brep.hpp>

geode::BoundingBox3D box;
box.add_point( geode::Point3D{ { 0., 0., 0. } } );
box.add_point( geode::Point3D{ { 1., 1., 1. } } );
const auto brep = geode::create_model_from_bounding_box( box );
const geode::BRepInspector brep_inspector{ brep };
const auto brep_result = brep_inspector.inspect_brep();
// brep_result.nb_issues(): 0
```

```python [Python]
box = opengeode.BoundingBox3D()
box.add_point(opengeode.Point3D([0, 0, 0]))
box.add_point(opengeode.Point3D([1, 1, 1]))
brep = opengeode.create_brep_from_bounding_box(box)
assert inspector.inspect_brep(brep).nb_issues() == 0
```

:::

## Check one criterion

Each criterion has its own inspector, with a function telling whether there is an issue,
which is cheaper, and a function listing the issues:

::: code-group

```cpp [C++]
#include <geode/inspector/inspection/criterion/degeneration/surface_degeneration.hpp>
#include <geode/inspector/inspection/criterion/isolation/surface_isolation.hpp>

const geode::SurfaceMeshIsolation2D isolation{ *surface };
const auto has_isolated = isolation.mesh_has_isolated_vertices(); // true
const geode::SurfaceMeshDegeneration2D degeneration{ *surface };
const auto has_degenerated = degeneration.is_mesh_degenerated(); // false
```

```python [Python]
isolation = inspector.SurfaceMeshIsolation2D(surface)
assert isolation.mesh_has_isolated_vertices()
assert isolation.isolated_vertices().nb_issues() == 1
degeneration = inspector.SurfaceMeshDegeneration2D(surface)
assert not degeneration.is_mesh_degenerated()
```

:::

The degeneration criteria use the tolerance of OpenGeode, `GLOBAL_EPSILON` (1e-6): an
edge shorter than it, or a polygon flatter than it, is degenerated.

## Is it valid?

The `is_*_valid` functions run the inspection and return an `ObjectValidity`: true when
the object has no issue, else the list of the issues.

::: code-group

```cpp [C++]
#include <geode/inspector/validity/brep_validity.hpp>
#include <geode/inspector/validity/common.hpp>
#include <geode/inspector/validity/object_validity.hpp>
#include <geode/inspector/validity/surface_validity.hpp>

geode::OpenGeodeInspectorValidityLibrary::initialize();

const auto surface_validity = geode::is_surface_valid( *surface );
// static_cast< bool >( surface_validity ): false, surface_validity.nb_issues(): 1
const auto brep_validity = geode::is_brep_valid( brep );
// static_cast< bool >( brep_validity ): true
```

```python [Python]
surface_validity = inspector.is_surface_valid2D(surface)
assert not surface_validity and surface_validity.nb_issues() == 1
assert inspector.is_brep_valid(brep)
```

:::

An inspector keeps a reference to the object it inspects: keep the object alive as long
as the inspector.
