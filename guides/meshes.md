---
title: "Meshes — OpenGeode guide (C++ and Python)"
description: "The OpenGeode mesh types and their vocabulary (vertices, polygons, edges, PolygonVertex, PolygonEdge), and the topological and geometrical queries of a surface, in C++ and Python."
---

# Meshes

This guide presents the mesh types of OpenGeode, then the queries of a mesh on the
example of a `PolygonalSurface2D`. The code is in C++ and Python; the
[Python API](/reference/python/opengeode-core/mesh) and the
[C++ API](/reference/cpp/opengeode-core) list every function.

## Mesh types

![Inheritance diagram of the OpenGeode meshes: VertexSet is the base of Graph and of the meshes with points; PointSet, EdgedCurve, SurfaceMesh (PolygonalSurface, TriangulatedSurface) and SolidMesh (PolyhedralSolid, TetrahedralSolid, HybridSolid) derive from it.](mesh-hierarchy.svg)

| Mesh                                                                         | Elements                               | Dimensions |
| ---------------------------------------------------------------------------- | -------------------------------------- | ---------- |
| [`VertexSet`](/reference/cpp/opengeode-core/VertexSet)                       | vertices, without coordinates          | none       |
| [`Graph`](/reference/cpp/opengeode-core/Graph)                               | vertices and edges, without coordinates | none       |
| [`PointSet`](/reference/cpp/opengeode-core/PointSet)                         | points                                 | 1D, 2D, 3D |
| [`EdgedCurve`](/reference/cpp/opengeode-core/EdgedCurve)                     | points and edges                       | 1D, 2D, 3D |
| [`PolygonalSurface`](/reference/cpp/opengeode-core/PolygonalSurface)         | points and polygons                    | 2D, 3D     |
| [`TriangulatedSurface`](/reference/cpp/opengeode-core/TriangulatedSurface)   | points and triangles                   | 2D, 3D     |
| [`PolyhedralSolid`](/reference/cpp/opengeode-core/PolyhedralSolid)           | points and polyhedra                   | 3D         |
| [`TetrahedralSolid`](/reference/cpp/opengeode-core/TetrahedralSolid)         | points and tetrahedra                  | 3D         |
| [`HybridSolid`](/reference/cpp/opengeode-core/HybridSolid)                   | tetrahedra, hexahedra, prisms, pyramids | 3D         |
| `RegularGrid` ([2D](/reference/cpp/opengeode-core/RegularGrid-2), [3D](/reference/cpp/opengeode-core/RegularGrid-3)) | cells of a regular grid, with points   | 2D, 3D     |
| [`LightRegularGrid`](/reference/cpp/opengeode-core/LightRegularGrid)         | cells of a regular grid, no mesh storage | 2D, 3D     |

The dimension is a template parameter in C++ (`geode::PolygonalSurface< 2 >`), with an
alias for each dimension: `geode::PolygonalSurface2D`, `geode::PolygonalSurface3D`. In
Python, the class name always ends with the dimension: `opengeode.PolygonalSurface2D`.
`SurfaceMesh` and `SolidMesh` are the interfaces shared by all the surfaces and all the
solids: a function written for a `SurfaceMesh2D` takes a polygonal or a triangulated
surface.

A mesh is created empty with the static `create()` and modified through its builder
(see [Builders](/guides/builders)). The mesh itself only answers queries.

## The example surface

![A polygonal surface of 11 vertices and 6 polygons: a pentagon, a quadrangle, three triangles and another pentagon.](mesh_surface.svg)

The code below builds this surface: 11 vertices and 6 polygons. The next guide,
[Builders](/guides/builders), explains each call.

::: tip C++ blocks
The C++ blocks of this page follow each other in the body of `main()`. They initialize
the libraries they use, as every program must do once before any other call: see
[Initialize the libraries](/guides/cpp-project#initialize-the-libraries).
:::

::: code-group

```cpp [C++]
#include <geode/geometry/bounding_box.hpp>
#include <geode/geometry/point.hpp>
#include <geode/mesh/builder/polygonal_surface_builder.hpp>
#include <geode/mesh/common.hpp>
#include <geode/mesh/core/polygonal_surface.hpp>
#include <geode/mesh/core/surface_edges.hpp>

geode::OpenGeodeMeshLibrary::initialize();

auto surface = geode::PolygonalSurface2D::create();
auto builder = geode::PolygonalSurfaceBuilder2D::create( *surface );
for( const auto& [x, y] : std::vector< std::array< double, 2 > >{ { 12.4, 25.2 },
         { 5.3, 22.2 }, { 4.2, 13.4 }, { 4.9, 6.9 }, { 11.6, 12.8 },
         { 19.8, 19.8 }, { 23.2, 11.0 }, { 15.5, 7.0 }, { 19.1, 26.7 },
         { 25.9, 24.3 }, { 27.3, 18.0 } } )
{
    builder->create_point( geode::Point2D{ { x, y } } );
}
for( const auto& polygon : std::vector< std::vector< geode::index_t > >{
         { 6, 5, 8, 9, 10 }, { 6, 4, 5 }, { 6, 7, 4 }, { 1, 0, 8, 5, 4 },
         { 1, 4, 2 }, { 2, 4, 7, 3 } } )
{
    builder->create_polygon( polygon );
}
builder->compute_polygon_adjacencies();
```

```python [Python]
import opengeode

surface = opengeode.PolygonalSurface2D.create()
builder = opengeode.builder(surface)
for x, y in [(12.4, 25.2), (5.3, 22.2), (4.2, 13.4), (4.9, 6.9), (11.6, 12.8),
             (19.8, 19.8), (23.2, 11.0), (15.5, 7.0), (19.1, 26.7), (25.9, 24.3),
             (27.3, 18.0)]:
    builder.create_point(opengeode.Point2D([x, y]))
for polygon in [[6, 5, 8, 9, 10], [6, 4, 5], [6, 7, 4], [1, 0, 8, 5, 4],
                [1, 4, 2], [2, 4, 7, 3]]:
    builder.create_polygon(polygon)
builder.compute_polygon_adjacencies()
```

:::

## Vertices and polygons

![The surface with the indices of its 11 vertices (left) and of its 6 polygons (right).](mesh_surface2.svg)

Vertices are indexed from `0` to `nb_vertices() - 1`, and polygons from `0` to
`nb_polygons() - 1`. An index is a `geode::index_t` in C++ (a 32-bit unsigned integer)
and an `int` in Python.

::: code-group

```cpp [C++]
const auto nb_vertices = surface->nb_vertices(); // 11
const auto nb_polygons = surface->nb_polygons(); // 6
```

```python [Python]
assert surface.nb_vertices() == 11
assert surface.nb_polygons() == 6
```

:::

A polygon is an ordered list of vertices. Polygon 0 is made of the vertices 6, 5, 8, 9
and 10. Each position in a polygon is a
[`PolygonVertex`](/reference/python/opengeode-core/mesh#opengeode.PolygonVertex): the
polygon index and the local index of the vertex in the polygon.
[`polygon_vertex`](/reference/cpp/opengeode-core/SurfaceMesh#geode.SurfaceMesh.polygon_vertex)
returns the vertex at that position:

::: code-group

```cpp [C++]
const auto first = surface->polygon_vertex( geode::PolygonVertex{ 0, 0 } ); // 6
const auto second = surface->polygon_vertex( geode::PolygonVertex{ 0, 1 } ); // 5
const auto vertices = surface->polygon_vertices( 0 ); // 6, 5, 8, 9, 10
```

```python [Python]
assert surface.polygon_vertex(opengeode.PolygonVertex(0, 0)) == 6
assert surface.polygon_vertex(opengeode.PolygonVertex(0, 1)) == 5
assert surface.polygon_vertices(0) == [6, 5, 8, 9, 10]
```

:::

![The polygon vertices of polygon 0: (0, 0) is vertex 6, (0, 1) is vertex 5, (0, 2) is vertex 8.](mesh_surface3.svg)

The same idea holds for the other meshes: a solid has `PolyhedronVertex`,
`PolyhedronFacet` and `PolyhedronFacetVertex`.

## Edges

A `PolygonEdge` is the edge of a polygon that starts at the `PolygonVertex` of the same
indices: `PolygonEdge(2, 1)` goes from `PolygonVertex(2, 1)` to `PolygonVertex(2, 2)`.

![The polygon edges of the surface: each one starts at the polygon vertex of the same indices.](mesh_surface5.svg)

Two adjacent polygons share an edge, seen as two polygon edges, one in each polygon. To
work with the edges themselves, each one with a single index, enable them. They are
disabled by default, as they take memory; once enabled, the builders keep them up to
date. The edges are numbered in the order they are found in the polygons:

::: code-group

```cpp [C++]
surface->enable_edges();
const auto& edges = surface->edges();
const auto nb_edges = edges.nb_edges(); // 16
const auto& edge_vertices = edges.edge_vertices( 3 ); // 9, 10
const auto edge = edges.edge_from_vertices( { 8, 0 } ); // 10
```

```python [Python]
surface.enable_edges()
edges = surface.edges()
assert edges.nb_edges() == 16
assert edges.edge_vertices(3) == [9, 10]
assert edges.edge_from_vertices([8, 0]) == 10
```

:::

## Topological queries

[`polygon_adjacent`](/reference/cpp/opengeode-core/SurfaceMesh#geode.SurfaceMesh.polygon_adjacent)
gives the polygon on the other side of a polygon edge, and
[`polygon_adjacent_edge`](/reference/cpp/opengeode-core/SurfaceMesh#geode.SurfaceMesh.polygon_adjacent_edge)
the same edge seen from that polygon:

![Polygon 0 and its adjacent polygons: across its edge 0, polygon 1, where the shared edge is PolygonEdge(1, 2).](mesh_surface6.svg)

::: code-group

```cpp [C++]
const auto adjacent = surface->polygon_adjacent( { 0, 0 } ); // 1
const auto adjacent_edge = surface->polygon_adjacent_edge( { 0, 0 } ); // { 1, 2 }
```

```python [Python]
assert surface.polygon_adjacent(opengeode.PolygonEdge(0, 0)) == 1
assert surface.polygon_adjacent_edge(opengeode.PolygonEdge(0, 0)) == opengeode.PolygonEdge(1, 2)
```

:::

On a border, there is no adjacent polygon: in C++, both functions return an empty
`std::optional`; in Python, they return `None`.
[`is_edge_on_border`](/reference/cpp/opengeode-core/SurfaceMesh#geode.SurfaceMesh.is_edge_on_border)
tells it directly:

::: code-group

```cpp [C++]
const auto inside = surface->is_edge_on_border( { 0, 0 } ); // false
const auto border = surface->is_edge_on_border( { 0, 2 } ); // true
```

```python [Python]
assert not surface.is_edge_on_border(opengeode.PolygonEdge(0, 0))
assert surface.is_edge_on_border(opengeode.PolygonEdge(0, 2))
assert surface.polygon_adjacent(opengeode.PolygonEdge(0, 2)) is None
```

:::

![The border of the surface, walked from PolygonEdge(0, 2) to (0, 3), (0, 4), then (2, 0).](mesh_surface7.svg)

`next_on_border` and `previous_on_border` walk along the border, from a polygon edge on
the border to the next one. "Next" turns in the direction of the polygon vertices, and
"previous" in the other direction. A polygon edge that is not on the border raises an
exception.

::: code-group

```cpp [C++]
auto border_edge = surface->next_on_border( { 0, 2 } ); // { 0, 3 }
border_edge = surface->next_on_border( border_edge ); // { 0, 4 }
border_edge = surface->next_on_border( border_edge ); // { 2, 0 }
const auto previous = surface->previous_on_border( border_edge ); // { 0, 4 }
```

```python [Python]
border_edge = surface.next_on_border(opengeode.PolygonEdge(0, 2))
assert border_edge == opengeode.PolygonEdge(0, 3)
border_edge = surface.next_on_border(border_edge)
assert border_edge == opengeode.PolygonEdge(0, 4)
border_edge = surface.next_on_border(border_edge)
assert border_edge == opengeode.PolygonEdge(2, 0)
assert surface.previous_on_border(border_edge) == opengeode.PolygonEdge(0, 4)
```

:::

[`polygons_around_vertex`](/reference/cpp/opengeode-core/SurfaceMesh#geode.SurfaceMesh.polygons_around_vertex)
returns the polygons around a vertex, as the `PolygonVertex` of the vertex in each one:

![The five polygons around vertex 4: polygons 5, 4, 3, 1 and 2.](mesh_surface8.svg)

::: code-group

```cpp [C++]
for( const auto& polygon_vertex : surface->polygons_around_vertex( 4 ) )
{
    // polygon_vertex.polygon_id: 5, 4, 3, 1, 2
    // polygon_vertex.vertex_id: the position of vertex 4 in that polygon
}
```

```python [Python]
around = surface.polygons_around_vertex(4)
assert [polygon_vertex.polygon_id for polygon_vertex in around] == [5, 4, 3, 1, 2]
```

:::

## Geometrical queries

A mesh with points also answers geometrical queries: the coordinates of a vertex, the
area, barycenter or normal of a polygon, the length of an edge, and the axis-aligned
bounding box of the mesh.

![The bounding box of the surface.](mesh_surface9.svg)

::: code-group

```cpp [C++]
const auto& point = surface->point( 4 ); // ( 11.6, 12.8 )
const auto barycenter = surface->polygon_barycenter( 1 );
const auto length = surface->edge_length( geode::PolygonEdge{ 0, 0 } );
const auto box = surface->bounding_box(); // min ( 4.2, 6.9 ), max ( 27.3, 26.7 )
```

```python [Python]
assert surface.point(4).value(0) == 11.6
barycenter = surface.polygon_barycenter(1)
length = surface.polygon_edge_length(opengeode.PolygonEdge(0, 0))
box = surface.bounding_box()
assert box.min().value(0) == 4.2 and box.max().value(1) == 26.7
```

:::

In Python, the numpy functions read a whole table in one call, much faster than a loop
over the elements. `points_array()` gives the coordinates, one row per vertex, and
`polygons_array()` the polygons as a pair (vertices, offsets): polygon `i` is
`vertices[offsets[i]:offsets[i + 1]]`.

```python
vertices, offsets = surface.polygons_array()
assert surface.points_array().shape == (11, 2)
assert vertices[offsets[0]:offsets[1]].tolist() == [6, 5, 8, 9, 10]
```

## Next steps

- Create and modify meshes: [Builders](/guides/builders).
- Store values on vertices or polygons: [Attributes](/guides/attributes).
- Read and write mesh files: [Load and save files](/guides/files).
