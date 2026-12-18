---
title: "Models — OpenGeode guide (C++ and Python)"
description: "The OpenGeode model data structure on the example of BRep: components (Corners, Lines, Surfaces, Blocks) identified by uuid, their meshes, boundary and internal relationships, collections and unique vertices, in C++ and Python."
---

# Models

A model describes an object by its parts and how they connect, each part having its own
mesh. [`BRep`](/reference/cpp/opengeode-core/BRep), for Boundary Representation, is the
3D model of OpenGeode: this guide uses it as an example.

![A cube with an ellipse drawn on its right face: the object that a BRep describes in the figures of this guide.](datamodel1.svg)

## A model to work with

`create_model_from_bounding_box` (C++) and
[`create_brep_from_bounding_box`](/reference/python/opengeode-core/model#opengeode.create_brep_from_bounding_box)
(Python) build the BRep of a box: 8 Corners, 12 Lines, 6 Surfaces and 1 Block, with
their meshes. The rest of the guide reads this model; [Builders](/guides/builders)
explains how to build one yourself.

::: tip C++ blocks
The C++ blocks of this page follow each other in the body of `main()`. They initialize
the libraries they use, as every program must do once before any other call: see
[Initialize the libraries](/guides/cpp-project#initialize-the-libraries).
:::

::: code-group

```cpp [C++]
#include <geode/geometry/bounding_box.hpp>
#include <geode/geometry/point.hpp>
#include <geode/mesh/core/surface_mesh.hpp>
#include <geode/model/common.hpp>
#include <geode/model/helpers/simplicial_brep_creator.hpp>
#include <geode/model/mixin/core/block.hpp>
#include <geode/model/mixin/core/line.hpp>
#include <geode/model/mixin/core/surface.hpp>
#include <geode/model/representation/core/brep.hpp>

geode::OpenGeodeModelLibrary::initialize();

geode::BoundingBox3D box;
box.add_point( geode::Point3D{ { 0., 0., 0. } } );
box.add_point( geode::Point3D{ { 1., 1., 1. } } );
const auto brep = geode::create_model_from_bounding_box( box );
```

```python [Python]
import opengeode

box = opengeode.BoundingBox3D()
box.add_point(opengeode.Point3D([0, 0, 0]))
box.add_point(opengeode.Point3D([1, 1, 1]))
brep = opengeode.create_brep_from_bounding_box(box)
```

:::

## Components

A `BRep` is made of four types of components, each one with a mesh:

| Component | Mesh                                | Role                           |
| --------- | ----------------------------------- | ------------------------------ |
| Corner    | a `PointSet3D`, usually one vertex  | the end of Lines               |
| Line      | an `EdgedCurve3D`                   | the border of Surfaces         |
| Surface   | a `SurfaceMesh3D` (polygons)        | the border of Blocks           |
| Block     | a `SolidMesh3D` (polyhedra)         | a volume                       |

![The Surfaces of the cube, in gray, drawn apart: one per face, the right face split along the ellipse into a disc and the ring around it.](datamodel2.svg)

![The Lines, in blue, added to the Surfaces: the 12 edges of the cube and the ellipse, which bound the Surfaces.](datamodel3.svg)

![The Corners, in green, added to the Lines and Surfaces: one at each vertex of the cube, at the ends of its edges; the closed ellipse has none.](datamodel4.svg)

The model gives the number of components of each type, and iterates on them:

::: code-group

```cpp [C++]
const auto nb_surfaces = brep.nb_surfaces(); // 6
for( const auto& surface : brep.surfaces() )
{
    // surface is a const geode::Surface3D&
    const auto& mesh = surface.mesh(); // a geode::SurfaceMesh3D
    const auto nb_polygons = mesh.nb_polygons(); // 2: each face is two triangles
}
```

```python [Python]
assert brep.nb_corners() == 8 and brep.nb_lines() == 12
assert brep.nb_surfaces() == 6 and brep.nb_blocks() == 1
for surface in brep.surfaces():
    mesh = surface.mesh()
    assert mesh.nb_polygons() == 2
```

:::

Components are not numbered: each one is identified by a
[`uuid`](/reference/cpp/opengeode-core/uuid), which stays valid when other components are
added or removed. The model returns a component from its `uuid`. A
[`ComponentID`](/reference/cpp/opengeode-core/ComponentID) is the `uuid` with the type
of the component.

::: code-group

```cpp [C++]
const auto& first_surface = *brep.surfaces().begin();
const auto& surface_id = first_surface.id();
const auto& same_surface = brep.surface( surface_id );
const auto component_id = same_surface.component_id();
// component_id.type(): geode::Surface3D::component_type_static()
```

```python [Python]
surface_id = brep.surfaces()[0].id()
same_surface = brep.surface(surface_id)
assert same_surface.component_id().id == surface_id
assert same_surface.component_id().type == opengeode.Surface3D.component_type_static()
```

:::

A component is accessed through a constant reference in C++: it is modified only by the
[builder](/guides/builders) of the model. In Python, a component object refers to the
component inside the model: once the component is removed, do not use it anymore, and
keep its `uuid` instead.

## Relationships

![Boundary relationships, drawn as curved teal arrows: from each Corner to the Lines it bounds, and from each Line to the Surfaces it bounds.](datamodel5.svg)

The components are related to each other. The relationships are of two kinds, each one
with its opposite:

- **boundary** and **incidence**: Corners bound Lines, Lines bound Surfaces, Surfaces
  bound Blocks. The Lines are the boundaries of the Surface, and the Surface is incident
  to its Lines.
- **internal** and **embedding**: a component lies inside another one without bounding
  it, as a fault Line inside a Surface. Corners and Lines can be internal to a Surface,
  Corners, Lines and Surfaces internal to a Block.

![Incidence relationships, drawn as straight brown arrows next to the teal boundary arrows: from each Line to its Corners, and from each Surface to its Lines.](datamodel6.svg)

The model gives, for each component, its related components:

::: code-group

```cpp [C++]
const auto nb_boundary_lines = brep.nb_boundaries( surface_id ); // 4
for( const auto& line : brep.boundaries( first_surface ) )
{
    // line is a const geode::Line3D&
    for( const auto& incident : brep.incidences( line ) )
    {
        // incident is a const geode::Surface3D&: 2 for each line of the cube
    }
}
for( const auto& block : brep.incidences( first_surface ) )
{
    // the Block of the cube
}
```

```python [Python]
assert brep.nb_boundaries(surface_id) == 4
for line in brep.boundary_lines(same_surface):
    assert len(brep.incident_surfaces(line)) == 2
assert len(brep.incident_blocks(same_surface)) == 1
```

:::

Each Surface of the box, a face, has 4 boundary Lines, and each Line bounds 2 Surfaces.

A Line is closed if it has no boundary Corner, or a single one that both its ends share.
A Line with more than two boundary Corners is not valid: a Line has only two ends.
A Surface is closed if it has no boundary Line. The internal components do not change
whether a component is closed.

## Collections

![The cube with its right face in red: the Surfaces of this side, gathered in a collection.](datamodel7.svg)

A collection gathers components, its **items**, under a name: the Surfaces of one side
of the box, the Blocks of one geological layer. A `BRep` has a collection type for each
component type (`CornerCollection`, `LineCollection`, `SurfaceCollection`,
`BlockCollection`), and the `ModelBoundary`, a collection of the Surfaces at the border
of the model. The [builder](/guides/builders) creates the collections and their items:

::: code-group

```cpp [C++]
#include <geode/model/mixin/core/model_boundary.hpp>
#include <geode/model/representation/builder/brep_builder.hpp>

auto boxed = geode::create_model_from_bounding_box( box );
geode::BRepBuilder boxed_builder{ boxed };
const auto& boundary_id = boxed_builder.add_model_boundary();
for( const auto& surface : boxed.surfaces() )
{
    boxed_builder.add_surface_in_model_boundary(
        surface, boxed.model_boundary( boundary_id ) );
}
for( const auto& item :
    boxed.model_boundary_items( boxed.model_boundary( boundary_id ) ) )
{
    // item is a const geode::Surface3D&
}
```

```python [Python]
brep_builder = opengeode.BRepBuilder(brep)
boundary_id = brep_builder.add_model_boundary()
for surface in brep.surfaces():
    brep_builder.add_surface_in_model_boundary(surface, brep.model_boundary(boundary_id))
assert brep.nb_items(boundary_id) == 6
assert len(brep.model_boundary_items(brep.model_boundary(boundary_id))) == 6
```

:::

## Unique vertices

![Unique vertices: at a vertex of the cube and on an edge, the vertices of several component meshes at the same point, circled by a dashed line.](datamodel8.svg)

Each component mesh has its own vertices, numbered from 0. At a corner of the box, a
Corner, three Lines and three Surfaces each have a vertex: they represent a single
point of the model. A **unique vertex** identifies them. Each mesh vertex of a unique
vertex is a [`ComponentMeshVertex`](/reference/cpp/opengeode-core/ComponentMeshVertex):
the `ComponentID` of the component and the index of the vertex in its mesh.

::: code-group

```cpp [C++]
#include <geode/model/mixin/core/vertex_identifier.hpp>

const auto nb_unique_vertices = brep.nb_unique_vertices(); // 8
for( const auto& mesh_vertex : brep.component_mesh_vertices( 0 ) )
{
    // mesh_vertex.component_id: the component
    // mesh_vertex.vertex: the vertex in the mesh of the component
}
const auto unique_vertex =
    brep.unique_vertex( geode::ComponentMeshVertex{ same_surface.component_id(), 0 } );
// in [0, 8)
```

```python [Python]
assert brep.nb_unique_vertices() == 8
mesh_vertices = brep.component_mesh_vertices(0)
corner_vertices = [vertex for vertex in mesh_vertices
                   if vertex.component_id.type == opengeode.Corner3D.component_type_static()]
assert len(corner_vertices) == 1
unique_vertex = brep.unique_vertex(
    opengeode.ComponentMeshVertex(same_surface.component_id(), 0))
assert unique_vertex < 8
```

:::

Not every mesh vertex has a unique vertex: only the ones shared between components need
one. Together, the relationships and the unique vertices are the **topology** of the
model (the `Topology` class).

## Model classes

A model class is a combination of mixins: one for each component type, collection type
and topology. The declaration of `BRep` in OpenGeode 20.8.0 is:

```cpp no-run [C++]
class BRep : public Topology,
             public Corners3D,
             public Lines3D,
             public Surfaces3D,
             public Blocks3D,
             public ModelBoundaries3D,
             public CornerCollections3D,
             public LineCollections3D,
             public SurfaceCollections3D,
             public BlockCollections3D,
             public PhysicalProperties,
             public Identifier
{
    // ...
};
```

So `brep.nb_surfaces()` comes from `Surfaces3D`, and `brep.nb_boundaries( id )` from
`Relationships`, a base of `Topology`. In Python, the classes have the same bases: the
[Python page of `BRep`](/reference/python/opengeode-core/BRep) lists its own functions
and links to the page of each base.

OpenGeode has two other models made the same way:

- [`Section`](/reference/cpp/opengeode-core/Section): the 2D model, made of Corners,
  Lines and Surfaces in 2D, and their collections.
- [`Wire`](/reference/cpp/opengeode-core/Wire): the 1D model, made of Corners and Lines,
  as the trajectory of a well.

Your own model can follow the same design, with your own component and collection
mixins. [OpenGeode-Geosciences](/guides/geosciences) does so: its `StructuralModel` is a
`BRep` with geological collections, such as Faults and Horizons.
