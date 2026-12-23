---
title: "Guides — OpenGeode in C++ and Python"
description: "Step-by-step guides to OpenGeode and its modules, with C++ and Python code side by side: install, meshes, builders, attributes, models, files, geological models, validity checks, C++ projects and modules."
---

# Guides

The guides explain OpenGeode and its open-source modules, with each example in C++ and
in Python. Their code is tested against the released versions listed on the
[Reference](/reference/#install) page. The [Reference](/reference/) documents every
class and function.

## Start

- [Install](/guides/install): the Python wheels and the C++ packages, and the platforms
  they support.
- [Concepts](/guides/concepts): the words of OpenGeode, in one page.

## Use OpenGeode

- [Meshes](/guides/meshes): the mesh types and how to walk a mesh: vertices, polygons,
  edges, adjacencies, borders.
- [Builders](/guides/builders): create and modify meshes and models.
- [Attributes](/guides/attributes): store values on the elements of a mesh.
- [Models](/guides/models): BRep, Section and Wire: components, relationships,
  collections and unique vertices.
- [Load and save files](/guides/files): the native formats and the formats of
  OpenGeode-IO.

## Modules

- [Geological models](/guides/geosciences): the StructuralModel of
  OpenGeode-Geosciences: horizons, faults and stratigraphic units.
- [Check validity](/guides/inspector): find the issues of a mesh or a model with
  OpenGeode-Inspector.

## Vease

- [Drive Vease](/reference/vease/): the desktop app to view and style geomodels and meshes,
  from the `vease` Python client, over HTTP or from an AI agent.
- [How the controller works](/reference/vease/controller): errors and timeouts, the desktop
  app and cloud instances, data ids and style targets.

## C++

- [Use OpenGeode in a C++ project](/guides/cpp-project): CMake packages, targets, library
  initialization, and how to compile from the sources.
- [Create an OpenGeode module](/guides/create-opengeode-module): your own C++ library on
  top of OpenGeode.
