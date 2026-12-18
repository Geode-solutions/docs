---
description: "The file extensions read and written by OpenGeode, OpenGeode-Geosciences, OpenGeode-IO and OpenGeode-GeosciencesIO, by object type."
---

# File formats

The file extensions each open-source package reads (input) and writes (output), by object
type. The tables are generated from the readers and writers the released packages register:
a package adds its formats once imported in Python, or once its library is initialized in
C++.

At runtime, list the extensions of a type with `opengeode.input_extensions(opengeode.BRep)`
and `opengeode.output_extensions(opengeode.BRep)` in Python, or with
`geode::BRepInputFactory::list_creators()` and `geode::BRepOutputFactory::list_creators()` in
C++.

<!--@include: ./_partials/formats.md-->
