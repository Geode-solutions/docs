---
description: "The file extensions read and written by OpenGeode, OpenGeode-Geosciences, OpenGeode-IO and OpenGeode-GeosciencesIO, by object type."
---

# File formats

The file extensions each open-source package reads (input) and writes (output), by object
type. The tables are generated from the readers and writers the released packages register:
a package adds its formats once imported in Python, or once its library is initialized in
C++.

At runtime, list the extensions of a type in Python with
[`opengeode.input_extensions`](/reference/python/opengeode-core/basic#opengeode.input_extensions)
and [`opengeode.output_extensions`](/reference/python/opengeode-core/basic#opengeode.output_extensions),
for example `opengeode.input_extensions(opengeode.BRep)`; the types they accept are those of
[`opengeode.registered_types`](/reference/python/opengeode-core/basic#opengeode.registered_types).
In C++, use `geode::BRepInputFactory::list_creators()` and
`geode::BRepOutputFactory::list_creators()`.

<!--@include: ./_partials/formats.md-->
