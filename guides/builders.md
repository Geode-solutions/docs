---
title: "Builders — OpenGeode guide (C++ and Python)"
description: "How to create and modify OpenGeode meshes and models through their builders: points, polygons, adjacencies, deletions and index mappings, then the components, relationships and unique vertices of a Section, in C++ and Python."
---

# Builders

Meshes and models are read-only: their own functions only answer queries. Every change
goes through a builder. This makes the code that modifies an object easy to find, and
keeps the objects consistent: a builder updates the attributes, the edges and the other
data that depend on the elements it changes.

Each mesh and model has its builder: `PolygonalSurfaceBuilder2D` for a
`PolygonalSurface2D`, `BRepBuilder` for a `BRep`, `SectionBuilder` for a `Section`. The
builders follow the inheritance of the objects: a `PolygonalSurfaceBuilder2D` is a
`SurfaceMeshBuilder2D`.

## Create a builder

A mesh builder is created from the mesh it modifies. The generic `create` returns the
builder matching the real type of the mesh; in Python,
[`opengeode.builder`](/reference/python/opengeode-core/basic#opengeode.builder) does the
same for any mesh or model. A model builder is constructed on its model.

::: tip C++ blocks
The C++ blocks of this page follow each other in the body of `main()`. They initialize
the libraries they use, as every program must do once before any other call: see
[Initialize the libraries](/guides/cpp-project#initialize-the-libraries).
:::

::: code-group

```cpp [C++]
#include <geode/mesh/builder/surface_mesh_builder.hpp>
#include <geode/mesh/builder/triangulated_surface_builder.hpp>
#include <geode/mesh/core/triangulated_surface.hpp>
#include <geode/model/common.hpp>
#include <geode/model/representation/builder/brep_builder.hpp>
#include <geode/model/representation/core/brep.hpp>

geode::OpenGeodeModelLibrary::initialize();

auto mesh = geode::TriangulatedSurface3D::create();
// The builder of the exact type, to use its own functions (create_triangle...)
auto mesh_builder = geode::TriangulatedSurfaceBuilder3D::create( *mesh );
// The builder of the interface, enough for the functions of any surface
auto surface_builder = geode::SurfaceMeshBuilder3D::create( *mesh );

geode::BRep brep;
geode::BRepBuilder brep_builder{ brep };
```

```python [Python]
import opengeode

mesh = opengeode.TriangulatedSurface3D.create()
mesh_builder = opengeode.TriangulatedSurfaceBuilder3D.create(mesh)
# The builder of the exact type of any mesh or model
assert isinstance(opengeode.builder(mesh), opengeode.TriangulatedSurfaceBuilder3D)

brep = opengeode.BRep()
brep_builder = opengeode.BRepBuilder(brep)
```

:::

In C++, `create` returns a `std::unique_ptr`; the mesh must outlive its builder. In
Python, a builder keeps its mesh alive.

## Build a mesh

![A polygonal surface of 5 vertices, a triangle (polygon 0) and a quadrangle (polygon 1); the local edges of each polygon are numbered from its first vertex.](builders.svg)

A surface has three kinds of data: the points (vertices with coordinates), the polygons,
and the adjacencies between polygons. The code below builds the surface of the figure.

::: code-group

```cpp [C++]
#include <geode/geometry/point.hpp>
#include <geode/mesh/builder/polygonal_surface_builder.hpp>
#include <geode/mesh/core/polygonal_surface.hpp>

auto surface = geode::PolygonalSurface2D::create();
auto builder = geode::PolygonalSurfaceBuilder2D::create( *surface );

// Points: each call returns the index of the new vertex
builder->create_point( geode::Point2D{ { 0., 0. } } ); // 0
builder->create_point( geode::Point2D{ { 1., 0. } } ); // 1
builder->create_point( geode::Point2D{ { 1., 1. } } ); // 2
builder->create_point( geode::Point2D{ { 2., 0. } } ); // 3
builder->create_point( geode::Point2D{ { 2., 1. } } ); // 4

// Polygons: each call returns the index of the new polygon
const auto triangle = builder->create_polygon( { 0, 1, 2 } ); // 0
const auto quad = builder->create_polygon( { 1, 3, 4, 2 } ); // 1

// Adjacencies, one polygon edge at a time...
builder->set_polygon_adjacent( { triangle, 1 }, quad );
builder->set_polygon_adjacent( { quad, 3 }, triangle );
// ...or all of them, from the vertices shared by the polygons
builder->compute_polygon_adjacencies();
```

```python [Python]
surface = opengeode.PolygonalSurface2D.create()
builder = opengeode.builder(surface)

# Points: each call returns the index of the new vertex
for x, y in [(0, 0), (1, 0), (1, 1), (2, 0), (2, 1)]:
    builder.create_point(opengeode.Point2D([x, y]))

# Polygons: each call returns the index of the new polygon
triangle = builder.create_polygon([0, 1, 2])
quad = builder.create_polygon([1, 3, 4, 2])

# Adjacencies, one polygon edge at a time...
builder.set_polygon_adjacent(opengeode.PolygonEdge(triangle, 1), quad)
builder.set_polygon_adjacent(opengeode.PolygonEdge(quad, 3), triangle)
# ...or all of them, from the vertices shared by the polygons
builder.compute_polygon_adjacencies()
assert surface.polygon_adjacent(opengeode.PolygonEdge(triangle, 1)) == quad
```

:::

In Python, the numpy functions create many elements in one call, much faster than a
loop: `create_points` for any mesh with points, `create_triangles` for a triangulated
surface, `create_polygons` for a polygonal surface, `create_tetrahedra` for a
tetrahedral solid. Each one returns the index of the first new element:

```python
import numpy

triangulated = opengeode.TriangulatedSurface3D.create()
triangulated_builder = opengeode.builder(triangulated)
triangulated_builder.create_points(numpy.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0]]))
triangulated_builder.create_triangles(numpy.array([[0, 1, 2], [1, 3, 2]]))
triangulated_builder.compute_polygon_adjacencies()
assert triangulated.nb_polygons() == 2
```

## Delete elements

The deletion functions take one flag per element: `true` deletes the element. The
remaining elements are renumbered to keep a continuous indexing, and the function returns
the mapping from the old indices to the new ones, with `NO_ID` for a deleted element.

Deleting polygon 0 leaves the quadrangle, now polygon 0. The vertices are kept: vertex 0
is now isolated.

::: code-group

```cpp [C++]
const auto old2new = builder->delete_polygons( { true, false } );
// old2new: { geode::NO_ID, 0 }
```

```python [Python]
old2new = builder.delete_polygons([True, False])
assert old2new == [opengeode.NO_ID, 0]
assert surface.nb_polygons() == 1 and surface.nb_vertices() == 5
```

:::

![Deleting polygon 0, the triangle: the quadrangle becomes polygon 0, and vertex 0 is left isolated.](builders1.svg)

A vertex can be deleted only once no polygon uses it.
`delete_isolated_vertices` deletes all the vertices that no polygon uses, here vertex 0,
and returns the mapping of the vertices:

::: code-group

```cpp [C++]
const auto vertices_old2new = builder->delete_isolated_vertices();
// vertices_old2new: { geode::NO_ID, 0, 1, 2, 3 }
// The quadrangle is now made of the vertices 0, 2, 3, 1
```

```python [Python]
vertices_old2new = builder.delete_isolated_vertices()
assert vertices_old2new == [opengeode.NO_ID, 0, 1, 2, 3]
assert surface.polygon_vertices(0) == [0, 2, 3, 1]
```

:::

![Deleting the isolated vertex 0: the vertices 1, 2, 3 and 4 become 0, 1, 2 and 3, and the quadrangle is made of the vertices 0, 2, 3, 1.](builders2.svg)

The builders of the other meshes have the same functions for their own elements:
`delete_edges` for an `EdgedCurve`, `delete_polyhedra` and `delete_isolated_vertices`
for a solid, and so on. The `permute_*` functions reorder the elements.

## Build a model

A model is made of components (Corners, Lines, Surfaces, Blocks), the relationships
between them, and the unique vertices that glue their meshes together (see
[Models](/guides/models)). Its builder creates the three. The example below builds a
`Section`, a 2D model, made of a square Surface bounded by 4 Lines and 4 Corners:

![A Section: 4 Corners (0 bottom left, 1 top right, 2 top left, 3 bottom right), 4 Lines (0 top, 1 left, 2 right, 3 bottom) and 1 Surface.](builders3.svg)

### Components

`add_corner`, `add_line` and `add_surface` create a component with an empty mesh, and
return its `uuid`. A component is then reached through the model with this `uuid`.

::: code-group

```cpp [C++]
#include <geode/model/mixin/core/corner.hpp>
#include <geode/model/mixin/core/line.hpp>
#include <geode/model/mixin/core/surface.hpp>
#include <geode/model/representation/builder/section_builder.hpp>
#include <geode/model/representation/core/section.hpp>

geode::Section section;
geode::SectionBuilder section_builder{ section };
std::vector< geode::uuid > corners;
std::vector< geode::uuid > lines;
for( geode::index_t i = 0; i < 4; i++ )
{
    corners.push_back( section_builder.add_corner() );
    lines.push_back( section_builder.add_line() );
}
const auto square = section_builder.add_surface();
```

```python [Python]
section = opengeode.Section()
section_builder = opengeode.SectionBuilder(section)
corners = [section_builder.add_corner() for _ in range(4)]
lines = [section_builder.add_line() for _ in range(4)]
square = section_builder.add_surface()
assert section.nb_corners() == 4 and section.nb_surfaces() == 1
```

:::

### Relationships

The boundary relationships say which Corners bound each Line, and which Lines bound the
Surface:

::: code-group

```cpp [C++]
// { corner, line }: the corner is a boundary of the line
const std::array< std::array< geode::index_t, 2 >, 8 > corner_lines{ { { 2, 0 },
    { 1, 0 }, { 0, 1 }, { 2, 1 }, { 3, 2 }, { 1, 2 }, { 0, 3 }, { 3, 3 } } };
for( const auto& [corner, line] : corner_lines )
{
    section_builder.add_corner_line_boundary_relationship(
        section.corner( corners[corner] ), section.line( lines[line] ) );
}
for( const auto& line : lines )
{
    section_builder.add_line_surface_boundary_relationship(
        section.line( line ), section.surface( square ) );
}
```

```python [Python]
# (corner, line): the corner is a boundary of the line
for corner, line in [(2, 0), (1, 0), (0, 1), (2, 1), (3, 2), (1, 2), (0, 3), (3, 3)]:
    section_builder.add_corner_line_boundary_relationship(
        section.corner(corners[corner]), section.line(lines[line]))
for line in lines:
    section_builder.add_line_surface_boundary_relationship(
        section.line(line), section.surface(square))
assert section.nb_boundaries(square) == 4
```

:::

### Component meshes and unique vertices

Each component has its own mesh: a point set for a Corner, an edged curve for a Line, a
polygonal surface for a Surface. Their builders come from the model builder. Here, each
Corner gets one vertex, each Line two vertices and an edge, and the Surface four vertices
and a polygon:

::: code-group

```cpp [C++]
#include <geode/mesh/builder/edged_curve_builder.hpp>
#include <geode/mesh/builder/point_set_builder.hpp>

for( const auto& corner : corners )
{
    section_builder.corner_mesh_builder( section.corner( corner ) )
        ->create_vertex();
}
for( const auto& line : lines )
{
    auto line_builder = section_builder.line_mesh_builder( section.line( line ) );
    line_builder->create_vertices( 2 );
    line_builder->create_edge( 0, 1 );
}
auto square_builder =
    section_builder.surface_mesh_builder< geode::PolygonalSurface2D >(
        section.surface( square ) );
square_builder->create_vertices( 4 );
square_builder->create_polygon( { 0, 1, 2, 3 } );
```

```python [Python]
for corner in corners:
    section_builder.corner_mesh_builder(section.corner(corner)).create_vertex()
for line in lines:
    line_builder = section_builder.line_mesh_builder(section.line(line))
    line_builder.create_vertices(2)
    line_builder.create_edge_with_vertices(0, 1)
square_builder = section_builder.surface_mesh_builder(section.surface(square))
square_builder.create_vertices(4)
square_builder.create_polygon([0, 1, 2, 3])
```

:::

The four corners of the square are each represented by a vertex in four meshes: the
Corner, the two Lines it bounds, and the Surface. A unique vertex identifies them as one
point of the model. Each one is identified by a `ComponentMeshVertex`: the
`ComponentID` of the component and the index of the vertex in its mesh. Then
`set_point` moves all the mesh vertices of a unique vertex at once:

::: code-group

```cpp [C++]
#include <geode/basic/range.hpp>
#include <geode/model/mixin/core/vertex_identifier.hpp>

// For each corner of the square: its point, then its vertex in each mesh
// ({ line, vertex in the line }, then the vertex in the surface)
struct SquareCorner
{
    geode::Point2D point;
    std::array< std::array< geode::index_t, 2 >, 2 > line_vertices;
    geode::index_t surface_vertex;
};
const std::array< SquareCorner, 4 > square_corners{ {
    { geode::Point2D{ { 0., 0. } }, { { { 1, 0 }, { 3, 0 } } }, 0 },
    { geode::Point2D{ { 1., 1. } }, { { { 0, 1 }, { 2, 1 } } }, 2 },
    { geode::Point2D{ { 0., 1. } }, { { { 0, 0 }, { 1, 1 } } }, 3 },
    { geode::Point2D{ { 1., 0. } }, { { { 2, 0 }, { 3, 1 } } }, 1 },
} };
section_builder.create_unique_vertices( 4 );
for( const auto corner : geode::Range{ 4 } )
{
    const auto& data = square_corners[corner];
    section_builder.set_unique_vertex(
        { section.corner( corners[corner] ).component_id(), 0 }, corner );
    for( const auto& [line, vertex] : data.line_vertices )
    {
        section_builder.set_unique_vertex(
            { section.line( lines[line] ).component_id(), vertex }, corner );
    }
    section_builder.set_unique_vertex(
        { section.surface( square ).component_id(), data.surface_vertex },
        corner );
    section_builder.set_point( corner, data.point );
}
```

```python [Python]
# For each corner of the square: its point, then its vertex in each mesh
# ((line, vertex in the line) pairs, then the vertex in the surface)
square_corners = [
    ([0, 0], [(1, 0), (3, 0)], 0),
    ([1, 1], [(0, 1), (2, 1)], 2),
    ([0, 1], [(0, 0), (1, 1)], 3),
    ([1, 0], [(2, 0), (3, 1)], 1),
]
section_builder.create_unique_vertices(4)
for corner, (point, line_vertices, surface_vertex) in enumerate(square_corners):
    section_builder.set_unique_vertex(
        opengeode.ComponentMeshVertex(section.corner(corners[corner]).component_id(), 0), corner)
    for line, vertex in line_vertices:
        section_builder.set_unique_vertex(
            opengeode.ComponentMeshVertex(section.line(lines[line]).component_id(), vertex), corner)
    section_builder.set_unique_vertex(
        opengeode.ComponentMeshVertex(section.surface(square).component_id(), surface_vertex), corner)
    section_builder.set_point(corner, opengeode.Point2D(point))

assert section.nb_unique_vertices() == 4
assert len(section.component_mesh_vertices(0)) == 4
assert section.surface(square).mesh().point(2).value(0) == 1
```

:::

The model is complete: [OpenGeode-Inspector](/guides/inspector) checks that its
topology is valid. A `BRepBuilder` works the same way, with Blocks bounded by Surfaces.
For a whole model at once, `geode::create_model_from_bounding_box` (C++) and
`opengeode.create_brep_from_bounding_box` (Python) build the `BRep` of a box, and the
conversion functions build models from meshes (`convert_surface_into_section`, ...).
