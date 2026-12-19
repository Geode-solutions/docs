"""List the file formats registered once a package is imported.

Run by formats_ref.py with the interpreter of the wheels venv (.reference-cache/py), one
process per package so that each one starts from a clean registry:

    python -I formats_probe.py OUTPUT IMPORT_NAME [DOCUMENTED_IMPORT_NAME...]

Imports IMPORT_NAME, then writes to OUTPUT (JSON):
  formats:  {type name: {"input": [extensions], "output": [extensions]}}, from the generic
            registry of opengeode (registered_types, input_extensions, output_extensions)
            and from the <Type>InputFactory / <Type>OutputFactory classes the imported
            packages expose (a factory may not be a registered type: BRepTimeSeries);
  loaded:   the documented import names now imported, IMPORT_NAME's dependencies included,
            whose own formats formats_ref.py subtracts;
  exports:  {type name: public name}, e.g. "BRep": "opengeode.BRep", for the links to the
            Python reference;
  version:  the installed version of the package, checked against the lock.

Only the standard library and the wheels: this file is not run by the uv project.
The output goes to a file, not stdout, which the libraries may write to when imported.
"""

import importlib
import importlib.metadata
import json
import sys

FACTORY_SUFFIXES = ("InputFactory", "OutputFactory")


def _extensions(function, cls):
    try:
        return sorted(function(cls))
    except TypeError:  # no input_extensions / output_extensions registered for cls
        return []


def probe(import_name, documented):
    package = importlib.import_module(import_name)
    import opengeode

    loaded = [name for name in documented if name in sys.modules]
    modules = [sys.modules[name] for name in loaded]
    formats, exports = {}, {}

    def add(name, direction, extensions):
        entry = formats.setdefault(name, {"input": [], "output": []})
        entry[direction] = sorted(set(entry[direction]) | set(extensions))

    for cls in opengeode.registered_types():
        add(cls.__name__, "input", _extensions(opengeode.input_extensions, cls))
        add(cls.__name__, "output", _extensions(opengeode.output_extensions, cls))
    for module in modules:
        for attribute in dir(module):
            for suffix, direction in zip(FACTORY_SUFFIXES, ("input", "output")):
                if attribute.endswith(suffix):
                    factory = getattr(module, attribute)
                    if hasattr(factory, "list_creators"):
                        add(attribute[: -len(suffix)], direction, factory.list_creators())
    formats = {name: entry for name, entry in formats.items() if entry["input"] or entry["output"]}
    for name in formats:
        for module in modules:
            if isinstance(getattr(module, name, None), type):
                exports[name] = f"{module.__name__}.{name}"
                break
    distribution = importlib.metadata.packages_distributions().get(package.__name__, [None])[0]
    version = importlib.metadata.version(distribution) if distribution else None
    return {"formats": formats, "loaded": loaded, "exports": exports, "version": version}


def main(argv):
    output, import_name, *documented = argv
    result = probe(import_name, documented or [import_name])
    with open(output, "w", encoding="utf-8") as file:
        json.dump(result, file, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
