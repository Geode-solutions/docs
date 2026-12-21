"""Generate the whole reference: Python, file formats, Vease routes, C++, then the
cross-links.

    uv run --project scripts/reference scripts/reference/build.py [--force]
    npm run reference [-- --force]

1. Resolve the versions from the Versions files and write
   .reference-cache/versions.lock.json.
2. When the lock is unchanged, the previous run completed with this lock and these
   generators (their code, Doxyfile.in, modules.yml and format-notes.yml), and its
   outputs are still there, the C++ pages of every package included, stop: the pages are
   up to date. Otherwise, or with --force, run the generators in order: python_ref,
   formats_ref (in the venv python_ref installs), vease_routes, cpp_ref, crosslink.
   With VEASE_SCHEMAS (local Vease schemas, see vease_routes), always run them, and do not
   mark the run complete: the next run without it regenerates the released pages.

A generator that fails stops the run. cpp_ref fails when any C++ package cannot be
fetched or documented (no access to a commercial release: no `gh auth login`), unless
--allow-cpp-failure is given: the site is then built with the C++ packages that could be
documented, none at all included, and the next run regenerates the reference. The
individual generators still run alone (npm run reference:python, reference:formats...).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
from pathlib import Path

import cpp_ref
import crosslink
import formats_ref
import python_ref
import vease_routes
import versions
from versions import CACHE_DIR

LOCK_FILE = versions.LOCK_FILE
# Written after a complete run: the lock it was made with, and a hash of the generators
STAMP_FILE = CACHE_DIR / "reference.stamp.json"
GENERATORS_DIR = Path(__file__).resolve().parent
GENERATOR_FILES = ("*.py", "Doxyfile.in", "*.yml")
# One output of each generator; all must exist to skip
OUTPUTS = (
    python_ref.PYTHON_DIR / "sidebar.json",
    python_ref.INDEX_FILE,
    python_ref.INHERITED_FILE,
    formats_ref.OUTPUT_FILE,
    vease_routes.ROUTES_DIR / "sidebar.json",
    cpp_ref.CPP_DIR / "sidebar.json",
    cpp_ref.INDEX_FILE,
    cpp_ref.INHERITED_FILE,
)

GENERATORS = (
    ("python", python_ref),
    ("formats", formats_ref),
    ("vease", vease_routes),
    ("cpp", cpp_ref),
    ("crosslink", crosslink),
)

log = logging.getLogger("reference.build")


def generators_hash() -> str:
    """A hash of the code and the configuration of the generators."""
    digest = hashlib.sha256()
    paths = sorted({path for pattern in GENERATOR_FILES for path in GENERATORS_DIR.glob(pattern)})
    for path in paths:
        content = path.read_bytes()
        digest.update(f"{path.name}\0{len(content)}\0".encode() + content)
    return digest.hexdigest()


def stamp() -> str:
    """The stamp of a complete run with the current lock and generators."""
    return json.dumps({"lock": json.loads(LOCK_FILE.read_text()), "generators": generators_hash()}, indent=2) + "\n"


def up_to_date(lock_changed: bool, cpp_packages: list[str]) -> bool:
    """Whether the outputs were generated, completely, with the current lock and
    generators."""
    if lock_changed or not STAMP_FILE.exists() or STAMP_FILE.read_text() != stamp():
        return False
    outputs = [*OUTPUTS, *(cpp_ref.CPP_DIR / name for name in cpp_packages)]
    return all(path.exists() for path in outputs)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="regenerate even when up to date")
    parser.add_argument(
        "--allow-cpp-failure",
        action="store_true",
        help="build the rest of the reference when some or all C++ packages cannot be fetched",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    cpp_ref.find_doxygen()  # fail now rather than after the Python reference
    modules = versions.load_modules()
    resolved = versions.check_versions(modules, *versions.fetch_versions())
    changed = versions.write_lock(resolved, LOCK_FILE)
    cpp_packages = [module.name for module in modules if module.name in resolved and module.section != "vease"]
    local_schemas = vease_routes.schemas_override()
    if not args.force and not local_schemas and up_to_date(changed, cpp_packages):
        log.info("reference up to date with %s: skipped (--force to regenerate)", LOCK_FILE.name)
        return 0

    STAMP_FILE.unlink(missing_ok=True)
    complete = True
    for name, generator in GENERATORS:
        log.info("--- reference:%s", name)
        if name == "cpp":
            code = generator.main(["--allow-cpp-failure"] if args.allow_cpp_failure else [])
        else:
            code = generator.main()
        if code == 0:
            continue
        if name == "cpp" and args.allow_cpp_failure:
            log.warning("no C++ reference: building the site without it (--allow-cpp-failure)")
            complete = False
            continue
        log.error("reference:%s failed with exit code %d", name, code)
        return code
    if complete and not local_schemas:
        STAMP_FILE.write_text(stamp())
    return 0


if __name__ == "__main__":
    sys.exit(main())
