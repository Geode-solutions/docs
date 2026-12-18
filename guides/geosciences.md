---
title: "Geological models — OpenGeode-Geosciences guide (C++ and Python)"
description: "How to build, query, save and load the geological models of OpenGeode-Geosciences: StructuralModel, CrossSection and Well, with their Faults, Horizons, FaultBlocks and StratigraphicUnits, in C++ and Python."
---

# Geological models

[OpenGeode-Geosciences](/reference/python/opengeode-geosciences) adds geological models
to OpenGeode. They are the models of OpenGeode (see [Models](/guides/models)) with
geological collections on top of their components:

| Model             | Built on  | Geological collections                                      |
| ----------------- | --------- | ----------------------------------------------------------- |
| `StructuralModel` | `BRep`    | Faults and Horizons (of Surfaces), FaultBlocks and StratigraphicUnits (of Blocks) |
| `CrossSection`    | `Section` | Faults and Horizons (of Lines), FaultBlocks and StratigraphicUnits (of Surfaces) |
| `Well`            | `Wire`    | Horizons (of Corners) and StratigraphicUnits (of Lines)     |

A `StructuralModel` is a `BRep`: every function of the `BRep` works on it.

## Install and initialize

Install the `opengeode-geosciences` wheel, or link the `OpenGeode-Geosciences::explicit`
CMake target (see [Install](/guides/install) and
[Use OpenGeode in a C++ project](/guides/cpp-project)). In C++, initialize the library
once: it registers the model types and their file formats.

::: code-group

```cpp [C++]
#include <geode/geosciences/explicit/common.hpp>

geode::OpenGeodeGeosciencesExplicitLibrary::initialize();
```

```python [Python]
import opengeode
import opengeode_geosciences as geosciences
```

:::

## Build a structural model

A `StructuralModel` can start empty, or from a `BRep`. Here, it takes the BRep of a box
(see [Models](/guides/models)): its top and bottom Surfaces become two Horizons, and its
Block a StratigraphicUnit. As for any model, the changes go through the builder.

::: code-group

```cpp [C++]
#include <geode/geometry/bounding_box.hpp>
#include <geode/geometry/point.hpp>
#include <geode/geosciences/explicit/mixin/core/fault.hpp>
#include <geode/geosciences/explicit/mixin/core/horizon.hpp>
#include <geode/geosciences/explicit/mixin/core/stratigraphic_unit.hpp>
#include <geode/geosciences/explicit/representation/builder/structural_model_builder.hpp>
#include <geode/geosciences/explicit/representation/core/structural_model.hpp>
#include <geode/mesh/core/surface_mesh.hpp>
#include <geode/model/helpers/simplicial_brep_creator.hpp>
#include <geode/model/mixin/core/block.hpp>
#include <geode/model/mixin/core/surface.hpp>

geode::BoundingBox3D box;
box.add_point( geode::Point3D{ { 0., 0., 0. } } );
box.add_point( geode::Point3D{ { 1., 1., 1. } } );
geode::StructuralModel model{ geode::create_model_from_bounding_box( box ) };
geode::StructuralModelBuilder builder{ model };

const auto& top_id = builder.add_horizon();
const auto& bottom_id = builder.add_horizon();
builder.set_horizon_name( model.horizon( top_id ), "top" );
builder.set_horizon_name( model.horizon( bottom_id ), "bottom" );
for( const auto& surface : model.surfaces() )
{
    const auto surface_box = surface.mesh().bounding_box();
    if( surface_box.min().value( 2 ) == 1. )
    {
        builder.add_surface_in_horizon( surface, model.horizon( top_id ) );
    }
    else if( surface_box.max().value( 2 ) == 0. )
    {
        builder.add_surface_in_horizon( surface, model.horizon( bottom_id ) );
    }
}

const auto& unit_id = builder.add_stratigraphic_unit();
for( const auto& block : model.blocks() )
{
    builder.add_block_in_stratigraphic_unit(
        block, model.stratigraphic_unit( unit_id ) );
}
const auto& fault_id = builder.add_fault( geode::Fault3D::FAULT_TYPE::normal );
// model.nb_horizons(): 2, model.nb_faults(): 1
```

```python [Python]
box = opengeode.BoundingBox3D()
box.add_point(opengeode.Point3D([0, 0, 0]))
box.add_point(opengeode.Point3D([1, 1, 1]))
model = geosciences.StructuralModel(opengeode.create_brep_from_bounding_box(box))
builder = geosciences.StructuralModelBuilder(model)

top_id = builder.add_horizon()
bottom_id = builder.add_horizon()
builder.set_horizon_name(model.horizon(top_id), "top")
builder.set_horizon_name(model.horizon(bottom_id), "bottom")
for surface in model.surfaces():
    surface_box = surface.mesh().bounding_box()
    if surface_box.min().value(2) == 1:
        builder.add_surface_in_horizon(surface, model.horizon(top_id))
    elif surface_box.max().value(2) == 0:
        builder.add_surface_in_horizon(surface, model.horizon(bottom_id))

unit_id = builder.add_stratigraphic_unit()
for block in model.blocks():
    builder.add_block_in_stratigraphic_unit(block, model.stratigraphic_unit(unit_id))
fault_id = builder.add_fault(geosciences.Fault3D.FaultType.normal)

assert model.nb_horizons() == 2 and model.nb_faults() == 1
assert model.fault(fault_id).type() == geosciences.Fault3D.FaultType.normal
```

:::

A Fault gathers the Surfaces of a fault (`add_surface_in_fault`), and a FaultBlock the
Blocks between faults (`add_block_in_fault_block`). A Horizon has a contact type, conformal
by default (`Horizon3D::CONTACT_TYPE` in C++, `Horizon3D.ContactType` in Python).

## Query a structural model

The geological components are collections: the model iterates on their items. Each
Surface of the box face at the top belongs to the "top" Horizon:

::: code-group

```cpp [C++]
for( const auto& horizon : model.horizons() )
{
    // horizon.name(): "top", then "bottom"
    for( const auto& surface : model.horizon_items( horizon ) )
    {
        // surface is a const geode::Surface3D&
    }
}
```

```python [Python]
names = sorted(horizon.name() for horizon in model.horizons())
assert names == ["bottom", "top"]
top_surfaces = model.horizon_items(model.horizon(top_id))
assert len(top_surfaces) == 1
assert model.nb_blocks() == 1
```

:::

## Save and load

The native format of a `StructuralModel` is `og_strm`; `og_xsctn` is the one of a
`CrossSection`, and `og_well` the one of a `Well`. The geological components are saved
with the model.

::: code-group

```cpp [C++]
#include <geode/basic/input.hpp>
#include <geode/geosciences/explicit/representation/io/structural_model_input.hpp>
#include <geode/geosciences/explicit/representation/io/structural_model_output.hpp>

geode::save_structural_model( model, "model.og_strm" );
const auto loaded = geode::load_one(
    geode::load_structural_model( "model.og_strm" ), "model.og_strm" );
// loaded.nb_horizons(): 2
```

```python [Python]
opengeode.save(model, "model.og_strm")
loaded = opengeode.load(geosciences.StructuralModel, "model.og_strm")
assert loaded.nb_horizons() == 2 and loaded.nb_faults() == 1
```

:::

[OpenGeode-GeosciencesIO](/reference/python/opengeode-geosciencesio) adds the formats
of geosciences software (GOCAD `ts` and `ml`, `grdecl`, `omf`, ...): import
`opengeode_geosciencesio` in Python, or initialize
`geode::OpenGeodeGeosciencesIOModelLibrary` and `geode::OpenGeodeGeosciencesIOMeshLibrary`
in C++ (see [Load and save files](/guides/files)).

## More in the package

- `CrossSection` and `Well` work like `StructuralModel`, with `CrossSectionBuilder` and
  `WellBuilder`.
- The implicit models (`ImplicitStructuralModel`, `ImplicitCrossSection`) add a scalar
  field on the vertices, and `HorizonsStack` orders the Horizons and StratigraphicUnits
  from bottom to top.
- `PhysicalProblem` describes a flow, solid mechanics or poromechanics simulation on a
  model, independently of any simulator.

The [Python](/reference/python/opengeode-geosciences) and
[C++](/reference/cpp/opengeode-geosciences) references list their functions.
