---
title: "Attributes — OpenGeode guide (C++ and Python)"
description: "How to store values on the vertices, polygons or other elements of an OpenGeode mesh: AttributeManager, attribute ids, variable, constant and sparse storages, properties, generic access and numpy arrays, in C++ and Python."
---

# Attributes

An attribute stores one value per element of a set: a height per vertex, a rock type per
polygon, a vector per cell. The values are kept apart from the mesh, in an
[`AttributeManager`](/reference/cpp/opengeode-core/AttributeManager), so any type of
value can be added without changing the mesh classes.

## Attribute managers

Each element set of a mesh has its attribute manager: the vertices of every mesh, the
polygons of a surface, the polyhedra of a solid, the edges once they are enabled. The
manager follows the mesh: when a builder creates, deletes or permutes elements, every
attribute of the manager is resized or reordered with them.

::: tip C++ blocks
The C++ blocks of this page follow each other in the body of `main()`. They initialize
the libraries they use, as every program must do once before any other call: see
[Initialize the libraries](/guides/cpp-project#initialize-the-libraries).
:::

::: code-group

```cpp [C++]
#include <geode/basic/attribute_manager.hpp>
#include <geode/geometry/point.hpp>
#include <geode/mesh/builder/triangulated_surface_builder.hpp>
#include <geode/mesh/common.hpp>
#include <geode/mesh/core/triangulated_surface.hpp>

geode::OpenGeodeMeshLibrary::initialize();

auto surface = geode::TriangulatedSurface3D::create();
auto builder = geode::TriangulatedSurfaceBuilder3D::create( *surface );
builder->create_point( geode::Point3D{ { 0., 0., 0. } } );
builder->create_point( geode::Point3D{ { 1., 0., 0. } } );
builder->create_point( geode::Point3D{ { 0., 1., 0. } } );
builder->create_point( geode::Point3D{ { 1., 1., 0. } } );
builder->create_triangle( { 0, 1, 2 } );
builder->create_triangle( { 1, 3, 2 } );

auto& vertex_manager = surface->vertex_attribute_manager();
auto& polygon_manager = surface->polygon_attribute_manager();
// vertex_manager.nb_elements(): 4, polygon_manager.nb_elements(): 2
```

```python [Python]
import opengeode

surface = opengeode.TriangulatedSurface3D.create()
builder = opengeode.builder(surface)
for x, y in [(0, 0), (1, 0), (0, 1), (1, 1)]:
    builder.create_point(opengeode.Point3D([x, y, 0]))
builder.create_triangle([0, 1, 2])
builder.create_triangle([1, 3, 2])

vertex_manager = surface.vertex_attribute_manager()
polygon_manager = surface.polygon_attribute_manager()
assert vertex_manager.nb_elements() == 4
assert polygon_manager.nb_elements() == 2
```

:::

## Create an attribute

An attribute has a name, a storage (see below), a value type and a default value, given
to every element. The manager gives it a `uuid`, its id: the attributes are found by
this id, as several attributes may share a name (the steps of a time series, for
instance).

::: code-group

```cpp [C++]
#include <geode/basic/variable_attribute.hpp>

geode::AttributeValues< double > height_values;
height_values.default_value = 0.;
const auto height_id =
    vertex_manager.create_attribute< geode::VariableAttribute, double >(
        "height", height_values, geode::AttributeProperties{} );
auto height = vertex_manager.find_attribute< geode::VariableAttribute, double >(
    height_id );
height->set_value( 3, 12.5 );
// height->value( 3 ): 12.5, height->value( 0 ): 0
```

```python [Python]
height_id = vertex_manager.create_attribute_variable_double("height", 0.0)
height = vertex_manager.find_attribute_variable_double(height_id)
height.set_value(3, 12.5)
assert height.value(3) == 12.5 and height.value(0) == 0.0
```

:::

In C++, the storage and the value type are template parameters, and the value type may
be any copyable type (see [Custom value types](#custom-value-types)). In Python, the
functions are named after both: `create_attribute_<storage>_<type>` and
`find_attribute_<storage>_<type>`, for the types `bool`, `int`, `uint`, `float`,
`double`, `arraydouble2`, `arraydouble3`, `vector2D` and `vector3D`.

To find an attribute by its name, use the ids matching it, or, in Python,
[`opengeode.find_attribute`](/reference/python/opengeode-core/basic#opengeode.find_attribute),
which returns the attribute with its exact storage and type:

::: code-group

```cpp [C++]
const auto ids = vertex_manager.attribute_ids_matching_name( "height" );
// ids: an optional vector holding height_id
```

```python [Python]
assert vertex_manager.attribute_ids_matching_name("height") == [height_id]
assert opengeode.find_attribute(vertex_manager, "height").value(3) == 12.5
```

:::

Creating an attribute with an id already in the manager raises an exception, and so
does finding an attribute with the wrong storage or value type.

## Storages

Three storages fit different uses:

- `VariableAttribute`: one value per element. The most common.
- `ConstantAttribute`: a single value, shared by all the elements.
- `SparseAttribute`: the default value for all the elements, except the ones given
  another value. It saves memory when few elements differ from the default value.

::: code-group

```cpp [C++]
#include <geode/basic/constant_attribute.hpp>
#include <geode/basic/sparse_attribute.hpp>

geode::AttributeValues< int > rock_values;
rock_values.default_value = 0;
const auto rock_id =
    polygon_manager.create_attribute< geode::SparseAttribute, int >(
        "rock", rock_values, geode::AttributeProperties{} );
polygon_manager.find_attribute< geode::SparseAttribute, int >( rock_id )
    ->set_value( 1, 7 ); // polygon 1 is rock 7, the others rock 0

geode::AttributeValues< double > porosity_values;
porosity_values.default_value = 0.2;
const auto porosity_id =
    polygon_manager.create_attribute< geode::ConstantAttribute, double >(
        "porosity", porosity_values, geode::AttributeProperties{} );
```

```python [Python]
rock_id = polygon_manager.create_attribute_sparse_int("rock", 0)
polygon_manager.find_attribute_sparse_int(rock_id).set_value(1, 7)
assert polygon_manager.find_attribute_sparse_int(rock_id).value(0) == 0

porosity_id = polygon_manager.create_attribute_constant_double("porosity", 0.2)
assert polygon_manager.find_attribute_constant_double(porosity_id).value(1) == 0.2
```

:::

## Read and modify values

`value` and `set_value` read and write one element. In C++, `modify_value` changes a
value in place, which avoids a copy for large values:

```cpp [C++]
height->modify_value( 1, []( double& value ) {
    value += 1.;
} );
// height->value( 1 ): 1
```

In Python, each call costs far more than the work of one element. For more than a few
elements, read and write all the values of a variable attribute at once, as a numpy
array:

```python
import numpy

height.set_values_array(numpy.array([0.0, 1.0, 2.0, 12.5]))
assert height.values_array().tolist() == [0.0, 1.0, 2.0, 12.5]
```

When the value type is unknown, read the values through the common interface of the
attributes: as their type with `find_read_only_attribute`, whatever the storage, or as a
`float` with the generic attribute:

::: code-group

```cpp [C++]
const auto read_only =
    vertex_manager.find_read_only_attribute< double >( height_id );
const auto generic = vertex_manager.find_generic_attribute( height_id );
// read_only->value( 3 ): 12.5, generic->generic_value( 3 ): 12.5f
// vertex_manager.attribute_type( height_id ): the typeid name of double
```

```python [Python]
read_only = vertex_manager.find_read_only_attribute_double(height_id)
generic = vertex_manager.find_generic_attribute(height_id)
assert read_only.value(3) == 12.5 and generic.generic_value(3) == 12.5
```

:::

## Properties

The [`AttributeProperties`](/reference/cpp/opengeode-core/AttributeProperties) of an
attribute tell how the managers and the builders handle its values:

- `assignable`: `assign_attribute_value( from, to )` copies the value of an element to
  another one, for instance when a builder splits an element.
- `interpolable`: `interpolate_attribute_value` computes the value of an element from
  the values of others, with weights.
- `transferable` (the default): the value is transferred when elements are copied or
  converted to another mesh.

These manager functions apply to every attribute of the manager having the property, and
they are C++ only:

```cpp [C++]
#include <geode/basic/attribute_utils.hpp>

geode::AttributeManager manager;
manager.resize( 6 );
geode::AttributeProperties properties;
properties.assignable = true;
properties.interpolable = true;
geode::AttributeValues< double > values;
values.default_value = 12.3;
const auto id = manager.create_attribute< geode::VariableAttribute, double >(
    "first_attribute", values, properties );
auto attribute = manager.find_attribute< geode::VariableAttribute, double >( id );
attribute->set_value( 1, 5. );
manager.assign_attribute_value( 1, 2 ); // value 2: 5
const geode::index_t indices[] = { 1, 3 };
const double weights[] = { 0.5, 0.5 };
manager.interpolate_attribute_value( { indices, weights }, 0 );
// value 0: 0.5 * 5 + 0.5 * 12.3 = 8.65
```

In Python, properties are given when the attribute is created:

```python
properties = opengeode.AttributeProperties()
properties.assignable = True
temperature_id = vertex_manager.create_attribute_variable_double("temperature", 15.0, properties)
assert vertex_manager.find_attribute_variable_double(temperature_id).properties().assignable
```

## Managers without a mesh

An `AttributeManager` can also be used alone, for any set of elements. Then `resize`
sets the number of elements of all its attributes, and `delete_elements` removes
elements, with one flag per element:

::: code-group

```cpp [C++]
geode::AttributeManager standalone;
standalone.resize( 6 );
const auto weight_id =
    standalone.create_attribute< geode::VariableAttribute, double >(
        "weight", values, geode::AttributeProperties{} );
std::vector< bool > to_delete( 6, false );
to_delete[0] = true;
to_delete[3] = true;
standalone.delete_elements( to_delete );
// standalone.nb_elements(): 4
standalone.delete_attribute( weight_id );
```

```python [Python]
standalone = opengeode.AttributeManager()
standalone.resize(6)
weight_id = standalone.create_attribute_variable_double("weight", 12.3)
standalone.delete_elements([True, False, False, True, False, False])
assert standalone.nb_elements() == 4
standalone.delete_attribute(weight_id)
assert not standalone.attribute_exists(weight_id)
```

:::

On a mesh, change the elements through its builder, never through its managers: the
builder keeps the mesh and its attributes consistent.

## Custom value types

In C++, an attribute may store values of your own type. The type needs `==` and `!=`.
To read its values as generic values (`generic_value`, used by viewers and file writers),
specialize `GenericAttributeConversion` for it. To save the attribute with the mesh in
the native format, the type needs a `serialize` function for
[Bitsery](https://github.com/fraillt/bitsery), the serialization library of OpenGeode,
and its attributes must be registered (see below): without it, saving the mesh throws an
exception.

```cpp [C++]
namespace mine
{
    struct Facies
    {
        bool operator==( const Facies& other ) const
        {
            return code == other.code && quality == other.quality;
        }
        bool operator!=( const Facies& other ) const
        {
            return !( *this == other );
        }
        template < typename Archive >
        void serialize( Archive& archive )
        {
            archive.value4b( code );
            archive.value8b( quality );
        }
        int code{ 0 };
        double quality{ 0 };
    };
} // namespace mine

namespace geode
{
    template <>
    struct GenericAttributeConversion< mine::Facies >
    {
        static float converted_value( const mine::Facies& value )
        {
            return static_cast< float >( value.code );
        }

        static float converted_item_value(
            const mine::Facies& value, local_index_t item )
        {
            return item == 0 ? static_cast< float >( value.code )
                             : static_cast< float >( value.quality );
        }

        static bool is_genericable()
        {
            return true;
        }

        static local_index_t nb_items()
        {
            return 2;
        }
    };
} // namespace geode
```

```cpp [C++]
geode::AttributeValues< mine::Facies > facies_values;
const auto facies_id =
    polygon_manager.create_attribute< geode::VariableAttribute, mine::Facies >(
        "facies", facies_values, geode::AttributeProperties{} );
polygon_manager
    .find_attribute< geode::VariableAttribute, mine::Facies >( facies_id )
    ->set_value( 0, mine::Facies{ 3, 0.8 } );
// polygon_manager.find_generic_attribute( facies_id )->generic_value( 0 ): 3
```

The native files store each attribute with the name of its class. Register the
attributes of the type under a name, once, before saving or loading: give
`BitseryExtensions::register_functions` a function for the writer and one for the reader,
each calling `register_attribute_type` (from `geode/basic/bitsery_attribute.hpp`). A
library does it in its initialization, as the mesh library of OpenGeode does for its own
types:

```cpp [C++]
#include <geode/basic/bitsery_archive.hpp>
#include <geode/basic/bitsery_attribute.hpp>
#include <geode/basic/input.hpp>
#include <geode/mesh/io/triangulated_surface_input.hpp>
#include <geode/mesh/io/triangulated_surface_output.hpp>

geode::BitseryExtensions::register_functions(
    []( geode::PContext& context ) {
        geode::register_attribute_type< mine::Facies, geode::Serializer >(
            context, "Facies" );
    },
    []( geode::PContext& context ) {
        geode::register_attribute_type< mine::Facies, geode::Deserializer >(
            context, "Facies" );
    } );

geode::save_triangulated_surface( *surface, "facies.og_tsf3d" );
const auto reloaded = geode::load_one(
    geode::load_triangulated_surface< 3 >( "facies.og_tsf3d" ), "facies.og_tsf3d" );
const auto reloaded_facies =
    reloaded->polygon_attribute_manager()
        .find_attribute< geode::VariableAttribute, mine::Facies >( facies_id )
        ->value( 0 );
// reloaded_facies.code: 3, reloaded_facies.quality: 0.8
```

In Python, the value types are the ones listed above.

## Time series

Several attributes may hold the same quantity at different times: they are the steps of
a time series, which share a name and have each a time in their properties.
`create_time_step_attribute` creates a step, `time_steps( name )` lists the steps of a
series by time, and `time_series_names()` lists the series of a manager. In Python, the
functions are `create_time_step_attribute_<storage>_<type>`.

```python
pressure_values = opengeode.AttributeValuesDouble()
pressure_values.default_value = 1.0
for time in [0.0, 10.0]:
    vertex_manager.create_time_step_attribute_variable_double(
        "pressure", time, pressure_values, opengeode.AttributeProperties())
assert [step.time for step in vertex_manager.time_steps("pressure")] == [0.0, 10.0]
assert vertex_manager.time_series_names() == ["pressure"]
```
