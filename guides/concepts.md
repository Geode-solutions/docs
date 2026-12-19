---
title: "Concepts — OpenGeode glossary"
description: "A one-page glossary of OpenGeode: meshes, builders, attributes, models, components, uuids, relationships, collections, unique vertices, dimensions, library initialization and native formats, with links to the guides and the reference."
---

# Concepts

The words of OpenGeode, in the order you meet them. Each one links to the guide that
explains it.

## Meshes

- **Mesh**: a set of elements with their connectivity: `PointSet`, `EdgedCurve`,
  `PolygonalSurface`, `TriangulatedSurface`, `TetrahedralSolid`, `RegularGrid`... See
  [Meshes](/guides/meshes).
- **Dimension**: the number of coordinates of the points, a template parameter in C++
  (`geode::PolygonalSurface< 2 >`, alias `geode::PolygonalSurface2D`) and a suffix in
  Python (`opengeode.PolygonalSurface2D`). Solids are 3D only.
- **Vertex** and **point**: a vertex is an index, from 0 to `nb_vertices() - 1`; its
  point is its coordinates.
- **Index**: elements are numbered continuously from 0 (`geode::index_t`, 32 bits).
  `NO_ID` means "no element".
- **PolygonVertex**, **PolygonEdge**: a position in a polygon, as the polygon index and
  the local index (`PolygonVertex(2, 1)`: the second vertex of polygon 2). Solids have
  `PolyhedronVertex`, `PolyhedronFacet`...
- **Builder**: the only way to modify a mesh or a model; each type has its own, such as
  `PolygonalSurfaceBuilder2D`. See [Builders](/guides/builders).
- **Attribute**: values attached to the elements of a mesh (one per vertex, per
  polygon...), stored in the **AttributeManager** of the element set and found by their
  `uuid`. See [Attributes](/guides/attributes).

## Models

- **Model**: an object described by components and their relationships: `BRep` (3D),
  `Section` (2D), `Wire` (1D). See [Models](/guides/models).
- **Component**: a part of a model with its own mesh: **Corner** (points), **Line**
  (edges), **Surface** (polygons), **Block** (polyhedra).
- **uuid**: the identifier of a component, stable when other components are added or
  removed. A **ComponentID** is a `uuid` with the component type.
- **Relationships**: **boundary** (a Line bounds a Surface) and its opposite
  **incidence**; **internal** (a Line inside a Surface) and its opposite **embedding**.
- **Collection**: a named group of components, its **items**; the **ModelBoundary**
  gathers the Surfaces at the border of a BRep.
- **Unique vertex**: a point of the model, shared by the vertices of several component
  meshes. Each of these vertices is a **ComponentMeshVertex**: a `ComponentID` and a
  vertex index.
- **Topology**: the relationships and the unique vertices together.
- **Geological model**: a model with geological collections (Faults, Horizons,
  StratigraphicUnits...), such as the `StructuralModel` of OpenGeode-Geosciences. See
  [Geological models](/guides/geosciences).

## Libraries and files

- **Library initialization**: in C++, each library registers its data structures and
  file formats when its `initialize()` is called, such as
  `geode::OpenGeodeModelLibrary::initialize()`. In Python, importing a package does it.
  See [Use OpenGeode in a C++ project](/guides/cpp-project).
- **Native format**: the format of OpenGeode for each type, with an `og_` extension
  (`og_tsf3d`, `og_brep`). Other formats come from the IO modules. See
  [Load and save files](/guides/files) and [File formats](/reference/formats).
- **Inspection**: the checks of the validity of a mesh or a model by
  OpenGeode-Inspector. See [Check validity](/guides/inspector).
