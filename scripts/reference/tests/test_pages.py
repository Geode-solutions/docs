"""The committed landing pages agree with modules.yml."""

import re

import versions
from versions import ROOT


def test_the_install_table_lists_every_package_of_modules_yml():
    page = (ROOT / "reference" / "index.md").read_text()
    rows = re.findall(r"^\| `([^`]+)` \|[^|]+\| `pip install ([^`]+)`, then `import (\w+)` \|", page, re.M)
    listed = {name: (pip, import_name) for name, pip, import_name in rows}
    expected = {module.name: (module.name, module.import_name) for module in versions.load_modules()}
    assert listed == expected


def test_the_install_table_names_the_releases_of_the_open_source_packages_only():
    page = (ROOT / "reference" / "index.md").read_text()
    sections = {module.name: module.section for module in versions.load_modules()}
    for name, cpp in re.findall(r"^\| `([^`]+)` \|.*\| ([^|]+) \|$", page, re.M):
        assert ("github.com" in cpp) == (sections[name] == "open-source"), name
