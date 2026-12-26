import io
import json
import re
import shutil
import subprocess
import tarfile
import textwrap
import urllib.error
import xml.etree.ElementTree as ET

import pytest

import cpp_ref
import download
import render
import versions
from versions import Module

# --- release assets -----------------------------------------------------------


def test_select_asset_prefers_the_public_ubuntu_archive():
    names = [
        "Lib-1.0.0-rhel.tar.gz",
        "Lib-1.0.0-ubuntu-private.tar.gz",
        "Lib-1.0.0-ubuntu.tar.gz",
        "Lib-1.0.0-win64.zip",
        "lib-1.0.0-cp314-cp314-manylinux_2_28_x86_64.whl",
    ]
    assert cpp_ref.select_asset(names) == "Lib-1.0.0-ubuntu.tar.gz"


def test_select_asset_falls_back_to_the_private_ubuntu_archive():
    names = ["Lib-1.0.0-rhel-private.tar.gz", "Lib-1.0.0-ubuntu-private.tar.gz", "Lib-1.0.0-win64-private.zip"]
    assert cpp_ref.select_asset(names) == "Lib-1.0.0-ubuntu-private.tar.gz"


@pytest.mark.parametrize(
    "names",
    [
        [],
        ["Lib-1.0.0-rhel.tar.gz", "Lib-1.0.0-win64.zip"],
        ["lib-1.0.0-cp314-cp314-manylinux_2_28_x86_64.whl"],
    ],
)
def test_select_asset_without_an_ubuntu_archive_is_none(names):
    assert cpp_ref.select_asset(names) is None


# --- header extraction ------------------------------------------------------------


def make_tarball(path, members):
    """A gzipped tarball of (name, content | None for a directory | ('link', target))."""
    with tarfile.open(path, "w:gz") as tar:
        for name, content in members:
            info = tarfile.TarInfo(name)
            if content is None:
                info.type = tarfile.DIRTYPE
                tar.addfile(info)
            elif isinstance(content, tuple):
                info.type = tarfile.SYMTYPE
                info.linkname = content[1]
                tar.addfile(info)
            else:
                data = content.encode()
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
    return path


def test_extract_headers_keeps_only_the_geode_headers(tmp_path):
    tarball = make_tarball(
        tmp_path / "Lib-1.0.0-ubuntu.tar.gz",
        [
            ("Lib-1.0.0-ubuntu/", None),
            ("Lib-1.0.0-ubuntu/LICENSE", "license"),
            ("Lib-1.0.0-ubuntu/include/", None),
            ("Lib-1.0.0-ubuntu/include/absl/base.h", "absl"),
            ("Lib-1.0.0-ubuntu/include/geode/", None),
            ("Lib-1.0.0-ubuntu/include/geode/mesh/", None),
            ("Lib-1.0.0-ubuntu/include/geode/mesh/surface.hpp", "surface"),
            ("Lib-1.0.0-ubuntu/include/geode/basic/types.hpp", "types"),
            ("Lib-1.0.0-ubuntu/lib/libgeode.so", "binary"),
        ],
    )
    dest = tmp_path / "out" / "include"
    count = cpp_ref.extract_headers(tarball, dest)
    assert count == 2
    assert (dest / "geode/mesh/surface.hpp").read_text() == "surface"
    assert (dest / "geode/basic/types.hpp").read_text() == "types"
    found = sorted(p.relative_to(tmp_path / "out").as_posix() for p in (tmp_path / "out").rglob("*") if p.is_file())
    assert found == ["include/geode/basic/types.hpp", "include/geode/mesh/surface.hpp"]


def test_extract_headers_rejects_path_traversal_and_links(tmp_path):
    tarball = make_tarball(
        tmp_path / "evil.tar.gz",
        [
            ("Lib/include/geode/../../../escape.hpp", "escape"),
            ("/abs/include/geode/abs.hpp", "absolute"),
            ("Lib/include/geode/link.hpp", ("link", "/etc/passwd")),
            ("Lib/include/geode/ok.hpp", "ok"),
        ],
    )
    dest = tmp_path / "out" / "include"
    assert cpp_ref.extract_headers(tarball, dest) == 1
    assert (dest / "geode/ok.hpp").read_text() == "ok"
    assert not (tmp_path / "escape.hpp").exists()
    assert not (dest / "geode/link.hpp").exists()
    assert not list(tmp_path.glob("**/abs.hpp"))


def test_header_path_strips_the_archive_folder():
    assert cpp_ref.header_path("Lib-1.0.0-ubuntu/include/geode/mesh/a.hpp") == "geode/mesh/a.hpp"
    assert cpp_ref.header_path("Lib-1.0.0-ubuntu/include/absl/a.h") is None
    assert cpp_ref.header_path("Lib-1.0.0-ubuntu/include/geode/") is None
    assert cpp_ref.header_path("Lib/include/geode/../x.hpp") is None
    assert cpp_ref.header_path("Lib/include/geode/a/../../x.hpp") is None


# --- fetching without gh, skipped packages ----------------------------------------------


def gh_fails(*args):
    raise subprocess.CalledProcessError(1, ["gh", *args], stderr="gh auth login")


def test_release_assets_fall_back_to_https_when_gh_fails(monkeypatch):
    urls = []

    def urlopen(url, timeout):
        urls.append(url)
        return io.BytesIO(json.dumps({"assets": [{"name": "Lib-1.0.0-ubuntu.tar.gz"}]}).encode())

    monkeypatch.setattr(cpp_ref, "_gh", gh_fails)
    monkeypatch.setattr(download.urllib.request, "urlopen", urlopen)
    assert cpp_ref.release_assets("Lib", "1.0.0") == ["Lib-1.0.0-ubuntu.tar.gz"]
    assert urls == ["https://api.github.com/repos/Geode-solutions/Lib/releases/tags/v1.0.0"]


def test_download_asset_falls_back_to_https_when_gh_fails(monkeypatch, tmp_path):
    urls = []

    def urlopen(url, timeout):
        urls.append(url)
        return io.BytesIO(b"archive")

    monkeypatch.setattr(cpp_ref, "_gh", gh_fails)
    monkeypatch.setattr(download.urllib.request, "urlopen", urlopen)
    path = cpp_ref.download_asset("Lib", "1.0.0", "Lib-1.0.0-ubuntu.tar.gz", tmp_path)
    assert path.read_bytes() == b"archive"
    assert urls == ["https://github.com/Geode-solutions/Lib/releases/download/v1.0.0/Lib-1.0.0-ubuntu.tar.gz"]


def module(name):
    return Module(name=name, import_name=name, title=name, section="open-source")


@pytest.mark.parametrize(
    "error",
    [
        json.JSONDecodeError("Expecting value", "", 0),
        KeyError("assets"),
        subprocess.CalledProcessError(1, ["gh"], stderr="not found"),
        urllib.error.HTTPError("https://api.github.com", 404, "Not Found", None, None),
    ],
)
def test_fetch_all_skips_a_package_whose_release_cannot_be_read(monkeypatch, tmp_path, caplog, error):
    cached = tmp_path / "cached"
    (cached / "include" / "geode").mkdir(parents=True)
    (cached / "version").write_text("1.0.0\n")

    def release_assets(repo, version):
        raise error

    monkeypatch.setattr(cpp_ref, "CPP_CACHE", tmp_path)
    monkeypatch.setattr(cpp_ref, "release_assets", release_assets)
    modules = [module("broken"), module("cached")]
    entries = [{"python": "broken", "repo": "Broken"}, {"python": "cached", "repo": "Cached"}]
    includes = cpp_ref.fetch_all(modules, {"broken": "1.0.0", "cached": "1.0.0"}, entries)
    assert includes == {"cached": cached / "include"}
    assert "broken: cannot fetch the headers" in caplog.text


@pytest.mark.parametrize("section", ["commercial", "a-future-section"])
def test_only_open_source_packages_work_in_the_cache(section):
    assert cpp_ref.package_dir(module("lib")) == cpp_ref.CPP_CACHE / "lib"
    commercial = cpp_ref.package_dir(Module("lib", "lib", "Lib", section))
    assert commercial == cpp_ref.COMMERCIAL_DIR / "lib"
    assert not commercial.is_relative_to(versions.CACHE_DIR)


def test_no_commercial_package_of_modules_yml_works_in_the_cache():
    for found in versions.load_modules():
        in_cache = cpp_ref.package_dir(found).is_relative_to(versions.CACHE_DIR)
        assert in_cache == (found.section == "open-source"), found.name


def test_fetch_all_keeps_commercial_headers_out_of_the_cache(monkeypatch, tmp_path):
    cache, commercial = tmp_path / "cache" / "cpp", tmp_path / "commercial"
    (cache / "geode-lib" / "include").mkdir(parents=True)  # left by an older layout
    downloads = []

    def download_asset(repo, version, asset, directory):
        downloads.append(directory)
        return make_tarball(directory / asset, [("Lib/include/geode/lib/a.hpp", "class A;")])

    monkeypatch.setattr(cpp_ref, "CPP_CACHE", cache)
    monkeypatch.setattr(cpp_ref, "COMMERCIAL_DIR", commercial)
    monkeypatch.setattr(cpp_ref, "release_assets", lambda repo, version: ["Lib-1.0.0-ubuntu-private.tar.gz"])
    monkeypatch.setattr(cpp_ref, "download_asset", download_asset)
    modules = [Module("geode-lib", "geode_lib", "Lib", "commercial")]
    includes = cpp_ref.fetch_all(modules, {"geode-lib": "1.0.0"}, [{"python": "geode-lib", "repo": "Lib"}])
    assert includes == {"geode-lib": commercial / "geode-lib" / "include"}
    assert (commercial / "geode-lib" / "include" / "geode" / "lib" / "a.hpp").exists()
    assert all(directory.is_relative_to(commercial) for directory in downloads)
    assert not (cache / "geode-lib").exists()


def test_document_all_skips_a_package_whose_xml_does_not_parse(monkeypatch, tmp_path, caplog):
    def run_doxygen(name, include_dir, macros):
        xml_dir = tmp_path / name / "xml"
        xml_dir.mkdir(parents=True)
        (xml_dir / "index.xml").write_text("<doxygenindex>" if name == "broken" else "<doxygenindex/>")
        return xml_dir

    monkeypatch.setattr(cpp_ref, "run_doxygen", run_doxygen)
    includes = {"broken": tmp_path / "broken-include", "good": tmp_path / "good-include"}
    packages = cpp_ref.document_all([module("broken"), module("good")], {"broken": "1.0.0", "good": "2.0.0"}, includes)
    assert [(package.module.name, package.version) for package in packages] == [("good", "2.0.0")]
    assert "broken: cannot read the Doxygen XML" in caplog.text


@pytest.mark.parametrize("actions, masked", [("true", ["::add-mask::Secret-Repo"]), (None, [])])
def test_private_repos_are_masked_on_github_actions(monkeypatch, capsys, actions, masked):
    if actions:
        monkeypatch.setenv("GITHUB_ACTIONS", actions)
    else:
        monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    modules = [module("opengeode-core"), Module("geode-common", "geode_common", "Geode-Common", "commercial")]
    entries = [{"python": "opengeode-core", "repo": "OpenGeode"}, {"python": "geode-common", "repo": "Secret-Repo"}]
    cpp_ref.mask_private_repos(modules, entries)
    assert capsys.readouterr().out.splitlines() == masked


def test_find_doxygen_exits_with_one_line_when_missing(monkeypatch):
    monkeypatch.setattr(cpp_ref.shutil, "which", lambda name: None)
    with pytest.raises(SystemExit, match="^error: doxygen not found on PATH"):
        cpp_ref.find_doxygen()


# --- Doxygen configuration ------------------------------------------------------------


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text))
    return path


def test_export_macros_are_found_in_the_export_headers(tmp_path):
    include = tmp_path / "include"
    write(
        include / "geode/mesh/opengeode_mesh_export.hpp",
        """
        #ifndef opengeode_mesh_api_H
        #define opengeode_mesh_api_H
        #  ifndef opengeode_mesh_api
        #      define opengeode_mesh_api __attribute__((visibility("default")))
        #  endif
        """,
    )
    write(include / "geode/common/core/export.hpp", "#  define geode_common_core_api\n")
    write(include / "geode/common/core/a.hpp", "class geode_common_core_api A {};\n")
    assert cpp_ref.export_macros(include) == ["geode_common_core_api", "opengeode_mesh_api"]


def test_function_macros_are_found_with_their_names(tmp_path):
    include = tmp_path / "include"
    write(
        include / "geode/basic/common.hpp",
        """
        #define OPENGEODE_DISABLE_COPY( Class ) \\
        public: \\
            Class( const Class & ) = delete
        #  define BITSERY_WRITE( Mesh ) x
        #define NOT_A_FUNCTION 1
        """,
    )
    assert cpp_ref.function_macros(include) == ["BITSERY_WRITE", "OPENGEODE_DISABLE_COPY"]


def test_predefined_empties_export_and_unknown_macros_and_expands_the_helpers():
    predefined = cpp_ref.predefined(["opengeode_mesh_api"], ["BITSERY_WRITE", "ALIAS_2D_AND_3D"])
    assert "opengeode_mesh_api=" in predefined
    assert "BITSERY_WRITE(...)=" in predefined
    assert "ALIAS_2D_AND_3D(Class)=using Class##2D = Class< 2 >; using Class##3D = Class< 3 >" in predefined
    assert "OPENGEODE_DISABLE_COPY(Class)=public:" in predefined
    assert "IMPLEMENTATION_MEMBER(impl)=" in predefined
    # A helper macro is never also emptied
    assert not any(entry.startswith("ALIAS_2D_AND_3D(...)") for entry in predefined)


def test_doxyfile_fills_every_value():
    template = (cpp_ref.DOXYFILE_IN).read_text()
    text = cpp_ref.doxyfile(
        template,
        project="opengeode-core",
        input_dir="/cache/cpp/opengeode-core/include/geode",
        output_dir="/cache/cpp/opengeode-core/doxygen",
        strip="/cache/cpp/opengeode-core/include",
        predefined=["a_api=", "ALIAS_2D(Class)=using Class##2D = Class< 2 >"],
    )
    assert "@" not in text
    assert 'INPUT                  = "/cache/cpp/opengeode-core/include/geode"' in text
    assert '"ALIAS_2D(Class)=using Class##2D = Class< 2 >"' in text
    for setting in (
        "GENERATE_XML           = YES",
        "GENERATE_HTML          = NO",
        "EXTRACT_ALL            = NO",
        "EXTRACT_PRIVATE        = NO",
        "HIDE_UNDOC_MEMBERS     = NO",
        "MACRO_EXPANSION        = YES",
        "EXPAND_ONLY_PREDEF     = YES",
    ):
        assert setting in text
    assert "*/internal/* */detail/*" in text
    assert "*::internal::* *::detail::* *::detail *::internal" in text
    assert "*license*" in text
    assert "*LicenseChecker* *LicenseScope*" in text


# --- Doxygen XML ------------------------------------------------------------------------

CLASS_XML = """\
<?xml version='1.0' encoding='UTF-8' standalone='no'?>
<doxygen version="1.15.0">
  <compounddef id="classgeode_1_1SurfaceMesh" kind="class" language="C++" prot="public">
    <compoundname>geode::SurfaceMesh</compoundname>
    <basecompoundref refid="classgeode_1_1VertexSet" prot="public" virt="non-virtual">geode::VertexSet</basecompoundref>
    <basecompoundref prot="public" virt="non-virtual">CoordinateReferenceSystemManagers&lt; dimension &gt;</basecompoundref>
    <basecompoundref prot="private" virt="non-virtual">Hidden</basecompoundref>
    <innerclass refid="classgeode_1_1SurfaceMesh_1_1Impl" prot="private">geode::SurfaceMesh::Impl</innerclass>
    <innerclass refid="structgeode_1_1SurfaceMesh_1_1Info" prot="public">geode::SurfaceMesh::Info</innerclass>
    <includes refid="surface__mesh_8hpp" local="no">geode/mesh/core/surface_mesh.hpp</includes>
    <templateparamlist>
      <param>
        <type>index_t</type>
        <declname>dimension</declname>
        <defname>dimension</defname>
      </param>
    </templateparamlist>
    <sectiondef kind="public-type">
      <memberdef kind="typedef" id="t1" prot="public" static="no">
        <type><ref refid="classgeode_1_1SurfaceMeshBuilder" kindref="compound">SurfaceMeshBuilder</ref>&lt; dimension &gt;</type>
        <definition>using geode::SurfaceMesh&lt; dimension &gt;::Builder =  SurfaceMeshBuilder&lt; dimension &gt;</definition>
        <argsstring></argsstring>
        <name>Builder</name>
        <qualifiedname>geode::SurfaceMesh::Builder</qualifiedname>
        <briefdescription><para>The builder type. </para></briefdescription>
        <detaileddescription></detaileddescription>
        <location file="geode/mesh/core/surface_mesh.hpp" line="170"/>
      </memberdef>
      <memberdef kind="enum" id="e1" prot="public" static="no" strong="yes">
        <type></type>
        <name>Kind</name>
        <qualifiedname>geode::SurfaceMesh::Kind</qualifiedname>
        <enumvalue id="e1a" prot="public">
          <name>polygonal</name>
          <briefdescription><para>Any polygon. </para></briefdescription>
          <detaileddescription></detaileddescription>
        </enumvalue>
        <enumvalue id="e1b" prot="public">
          <name>triangulated</name>
          <initializer>= 3</initializer>
          <briefdescription></briefdescription>
          <detaileddescription></detaileddescription>
        </enumvalue>
        <briefdescription><para>Kinds of surfaces. </para></briefdescription>
        <detaileddescription></detaileddescription>
        <location file="geode/mesh/core/surface_mesh.hpp" line="175"/>
      </memberdef>
    </sectiondef>
    <sectiondef kind="public-func">
      <memberdef kind="function" id="f1" prot="public" static="no" const="no" explicit="yes" inline="no" virt="non-virtual">
        <type></type>
        <definition>geode::SurfaceMesh&lt; dimension &gt;::SurfaceMesh</definition>
        <argsstring>(index_t nb)</argsstring>
        <name>SurfaceMesh</name>
        <qualifiedname>geode::SurfaceMesh::SurfaceMesh</qualifiedname>
        <param><type>index_t</type><declname>nb</declname></param>
        <briefdescription></briefdescription>
        <detaileddescription></detaileddescription>
        <location file="geode/mesh/core/surface_mesh.hpp" line="180"/>
      </memberdef>
      <memberdef kind="function" id="f2" prot="public" static="no" const="no" explicit="no" inline="no" virt="non-virtual">
        <type></type>
        <definition>geode::SurfaceMesh&lt; dimension &gt;::~SurfaceMesh</definition>
        <argsstring>()</argsstring>
        <name>~SurfaceMesh</name>
        <qualifiedname>geode::SurfaceMesh::~SurfaceMesh</qualifiedname>
        <briefdescription></briefdescription>
        <detaileddescription></detaileddescription>
        <location file="geode/mesh/core/surface_mesh.hpp" line="181"/>
      </memberdef>
      <memberdef kind="function" id="f3" prot="public" static="no" const="yes" explicit="no" inline="no" virt="virtual">
        <templateparamlist>
          <param><type>typename</type><declname>T</declname><defname>T</defname></param>
        </templateparamlist>
        <type>index_t</type>
        <definition>index_t geode::SurfaceMesh&lt; dimension &gt;::polygon_vertex</definition>
        <argsstring>(const PolygonVertex &amp;polygon_vertex, T value={}) const</argsstring>
        <name>polygon_vertex</name>
        <qualifiedname>geode::SurfaceMesh::polygon_vertex</qualifiedname>
        <param>
          <type>const <ref refid="structgeode_1_1PolygonVertex" kindref="compound">PolygonVertex</ref> &amp;</type>
          <declname>polygon_vertex</declname>
        </param>
        <param><type>T</type><declname>value</declname><defval>{}</defval></param>
        <briefdescription>
<para>Return the index in the mesh of a local vertex in a polygon. </para>
        </briefdescription>
        <detaileddescription>
<para>Uses <computeroutput>a&lt;b&gt;</computeroutput> and {{ braces }}.</para>
<para><parameterlist kind="param"><parameteritem>
<parameternamelist><parametername direction="in">polygon_vertex</parametername></parameternamelist>
<parameterdescription><para>Local index of vertex in polygon </para></parameterdescription>
</parameteritem></parameterlist>
<simplesect kind="return"><para>the vertex index</para></simplesect></para>
        </detaileddescription>
        <location file="geode/mesh/core/surface_mesh.hpp" line="213"/>
      </memberdef>
      <memberdef kind="function" id="f4" prot="public" static="no" const="no" explicit="no" inline="no" virt="non-virtual">
        <type><ref refid="classgeode_1_1SurfaceMesh" kindref="compound">SurfaceMesh</ref> &amp;</type>
        <definition>SurfaceMesh &amp; geode::SurfaceMesh::operator=</definition>
        <argsstring>(const SurfaceMesh &amp;)=delete</argsstring>
        <name>operator=</name>
        <qualifiedname>geode::SurfaceMesh::operator=</qualifiedname>
        <briefdescription></briefdescription>
        <detaileddescription></detaileddescription>
        <location file="geode/mesh/core/surface_mesh.hpp" line="190"/>
      </memberdef>
    </sectiondef>
    <sectiondef kind="public-static-func">
      <memberdef kind="function" id="f5" prot="public" static="yes" const="no" explicit="no" inline="no" virt="non-virtual">
        <type>std::unique_ptr&lt; SurfaceMesh&lt; dimension &gt; &gt;</type>
        <definition>static std::unique_ptr&lt; SurfaceMesh&lt; dimension &gt; &gt; geode::SurfaceMesh::create</definition>
        <argsstring>()</argsstring>
        <name>create</name>
        <qualifiedname>geode::SurfaceMesh::create</qualifiedname>
        <briefdescription><para>Create a new <ref refid="classgeode_1_1SurfaceMesh" kindref="compound">SurfaceMesh</ref> using default data structure. </para></briefdescription>
        <detaileddescription></detaileddescription>
        <location file="geode/mesh/core/surface_mesh.hpp" line="182"/>
      </memberdef>
    </sectiondef>
    <sectiondef kind="protected-func">
      <memberdef kind="function" id="f6" prot="protected" static="no" const="no" explicit="no" inline="no" virt="non-virtual">
        <type>void</type>
        <definition>void geode::SurfaceMesh::set_polygon</definition>
        <argsstring>()</argsstring>
        <name>set_polygon</name>
        <qualifiedname>geode::SurfaceMesh::set_polygon</qualifiedname>
        <briefdescription></briefdescription>
        <detaileddescription></detaileddescription>
        <location file="geode/mesh/core/surface_mesh.hpp" line="300"/>
      </memberdef>
    </sectiondef>
    <sectiondef kind="private-attrib">
      <memberdef kind="variable" id="v1" prot="private" static="no" mutable="no">
        <type>PImpl&lt; Impl &gt;</type>
        <definition>PImpl&lt; Impl &gt; geode::SurfaceMesh::impl_</definition>
        <argsstring></argsstring>
        <name>impl_</name>
        <qualifiedname>geode::SurfaceMesh::impl_</qualifiedname>
        <briefdescription></briefdescription>
        <detaileddescription></detaileddescription>
        <location file="geode/mesh/core/surface_mesh.hpp" line="400"/>
      </memberdef>
    </sectiondef>
    <briefdescription></briefdescription>
    <detaileddescription>
<para>This class represents a Surface made up with polygons. </para>
    </detaileddescription>
    <location file="geode/mesh/core/surface_mesh.hpp" line="160"/>
  </compounddef>
</doxygen>
"""

NAMESPACE_XML = """\
<?xml version='1.0' encoding='UTF-8' standalone='no'?>
<doxygen version="1.15.0">
  <compounddef id="namespacegeode" kind="namespace" language="C++">
    <compoundname>geode</compoundname>
    <innerclass refid="classgeode_1_1SurfaceMesh" prot="public">geode::SurfaceMesh</innerclass>
    <innernamespace refid="namespacegeode_1_1internal">geode::internal</innernamespace>
    <sectiondef kind="typedef">
      <memberdef kind="typedef" id="a3" prot="public" static="no">
        <type><ref refid="classgeode_1_1SurfaceMesh" kindref="compound">SurfaceMesh</ref>&lt; 3 &gt;</type>
        <definition>typedef SurfaceMesh&lt; 3 &gt; geode::SurfaceMesh3D =   SurfaceMesh &lt; 3 &gt;</definition>
        <argsstring></argsstring>
        <name>SurfaceMesh3D</name>
        <qualifiedname>geode::SurfaceMesh3D</qualifiedname>
        <briefdescription></briefdescription>
        <detaileddescription></detaileddescription>
        <location file="geode/mesh/core/surface_mesh.hpp" line="535"/>
      </memberdef>
      <memberdef kind="typedef" id="a4" prot="public" static="no">
        <type>unsigned int</type>
        <definition>using geode::index_t = unsigned int</definition>
        <argsstring></argsstring>
        <name>index_t</name>
        <qualifiedname>geode::index_t</qualifiedname>
        <briefdescription></briefdescription>
        <detaileddescription></detaileddescription>
        <location file="geode/basic/types.hpp" line="30"/>
      </memberdef>
    </sectiondef>
    <sectiondef kind="func">
      <memberdef kind="function" id="n1" prot="public" static="no" const="no" explicit="no" inline="no" virt="non-virtual">
        <type>double</type>
        <definition>double geode::polygon_area</definition>
        <argsstring>(const Polygon2D &amp;polygon)</argsstring>
        <name>polygon_area</name>
        <qualifiedname>geode::polygon_area</qualifiedname>
        <param><type>const Polygon2D &amp;</type><declname>polygon</declname></param>
        <briefdescription><para>Area of a polygon. </para></briefdescription>
        <detaileddescription></detaileddescription>
        <location file="geode/geometry/mensuration.hpp" line="40"/>
      </memberdef>
    </sectiondef>
    <briefdescription></briefdescription>
    <detaileddescription></detaileddescription>
    <location file="geode/basic/types.hpp" line="28"/>
  </compounddef>
</doxygen>
"""

INTERNAL_XML = """\
<?xml version='1.0' encoding='UTF-8' standalone='no'?>
<doxygen version="1.15.0">
  <compounddef id="namespacegeode_1_1internal" kind="namespace" language="C++">
    <compoundname>geode::internal</compoundname>
    <sectiondef kind="func">
      <memberdef kind="function" id="i1" prot="public" static="no" const="no" explicit="no" inline="no" virt="non-virtual">
        <type>void</type>
        <definition>void geode::internal::helper</definition>
        <argsstring>()</argsstring>
        <name>helper</name>
        <qualifiedname>geode::internal::helper</qualifiedname>
        <briefdescription></briefdescription>
        <detaileddescription></detaileddescription>
        <location file="geode/basic/internal/helper.hpp" line="10"/>
      </memberdef>
    </sectiondef>
    <briefdescription></briefdescription>
    <detaileddescription></detaileddescription>
    <location file="geode/basic/internal/helper.hpp" line="8"/>
  </compounddef>
</doxygen>
"""


def parse(xml):
    return cpp_ref.parse_compound(ET.fromstring(xml).find("compounddef"))


def test_parse_class_name_template_bases_and_include():
    cls = parse(CLASS_XML)
    assert cls.kind == "class"
    assert cls.qualname == "geode::SurfaceMesh"
    assert cls.name == "SurfaceMesh"
    assert cls.template_params == ["index_t dimension"]
    assert [base.name for base in cls.bases] == ["geode::VertexSet", "CoordinateReferenceSystemManagers< dimension >"]
    assert cls.include == "geode/mesh/core/surface_mesh.hpp"
    assert cls.inner_classes == ["geode::SurfaceMesh::Info"]
    assert "Surface made up with polygons" in cls.detail


def test_parse_class_keeps_the_public_api_only():
    cls = parse(CLASS_XML)
    names = [member.name for member in cls.members]
    # protected, private, PIMPL, destructor and deleted members are left out
    assert names == ["Builder", "Kind", "SurfaceMesh", "polygon_vertex", "create"]


def test_parse_member_function_signature_and_descriptions():
    cls = parse(CLASS_XML)
    function = next(member for member in cls.members if member.name == "polygon_vertex")
    assert function.kind == "function"
    assert function.brief == "Return the index in the mesh of a local vertex in a polygon."
    assert cpp_ref.signature(function) == (
        # Longer than SIGNATURE_WIDTH: one parameter per line
        "template < typename T >\n"
        "virtual index_t polygon_vertex(\n"
        "    const PolygonVertex& polygon_vertex,\n"
        "    T value = {} ) const"
    )
    detail = function.detail
    assert "Uses `a<b>` and &#123;&#123; braces &#125;&#125;." in detail
    assert "- `polygon_vertex`: Local index of vertex in polygon" in detail
    assert "**Returns:** the vertex index" in detail


def test_parse_constructor_and_static_function_groups():
    cls = parse(CLASS_XML)
    groups = {member.name: cpp_ref.member_group(member, cls.name) for member in cls.members}
    assert groups == {
        "Builder": "Types",
        "Kind": "Types",
        "SurfaceMesh": "Constructors",
        "polygon_vertex": "Methods",
        "create": "Static functions",
    }
    constructor = next(member for member in cls.members if member.name == "SurfaceMesh")
    assert cpp_ref.signature(constructor) == "explicit SurfaceMesh( index_t nb )"
    create = next(member for member in cls.members if member.name == "create")
    assert cpp_ref.signature(create) == "static std::unique_ptr< SurfaceMesh< dimension > > create()"


def test_parse_enum_values():
    cls = parse(CLASS_XML)
    kind = next(member for member in cls.members if member.name == "Kind")
    assert kind.kind == "enum"
    assert kind.strong
    assert [(value.name, value.initializer, value.brief) for value in kind.values] == [
        ("polygonal", "", "Any polygon."),
        ("triangulated", "= 3", ""),
    ]
    assert cpp_ref.signature(kind) == "enum class Kind"


def test_parse_typedef_signature():
    cls = parse(CLASS_XML)
    builder = next(member for member in cls.members if member.name == "Builder")
    assert cpp_ref.signature(builder) == "using Builder = SurfaceMeshBuilder< dimension >"


def test_internal_namespaces_and_their_members_are_skipped():
    assert parse(INTERNAL_XML) is None
    assert not cpp_ref.is_public_name("geode::internal::helper")
    assert not cpp_ref.is_public_name("geode::detail::Foo")
    assert not cpp_ref.is_public_name("geode::SurfaceMesh::Impl")
    assert cpp_ref.is_public_name("geode::AttributeLinearInterpolationImpl")
    assert cpp_ref.is_public_name("geode::SurfaceMesh")


def test_namespace_aliases_of_a_class_are_found():
    namespace = parse(NAMESPACE_XML)
    assert namespace.kind == "namespace"
    aliases = cpp_ref.class_aliases(namespace)
    assert aliases == {"classgeode_1_1SurfaceMesh": ["SurfaceMesh3D"]}
    function = next(member for member in namespace.members if member.name == "polygon_area")
    assert function.header == "geode/geometry/mensuration.hpp"


def test_split_qualname_ignores_scopes_inside_template_arguments():
    assert cpp_ref.split_qualname("geode::A< geode::B< 2 > >::C") == ["geode", "A< geode::B< 2 > >", "C"]


@pytest.mark.parametrize(
    ("qualname", "expected"),
    [
        ("geode::SurfaceMesh", "SurfaceMesh"),
        ("geode::SurfaceMesh::Info", "SurfaceMesh-Info"),
        ("geode::GenericMeshAccessor< SurfaceMesh< dimension > >", "GenericMeshAccessor-SurfaceMesh-dimension"),
        ("geode::io::Reader", "io-Reader"),
    ],
)
def test_page_slug(qualname, expected):
    assert cpp_ref.page_slug(qualname) == expected


# --- class pages ------------------------------------------------------------------------


def test_class_page_renders_declaration_bases_members_and_aliases():
    cls = parse(CLASS_XML)
    info = cpp_ref.CppClass(
        qualname="geode::SurfaceMesh::Info", name="Info", kind="struct", refid="s", include=cls.include
    )
    links = {"geode::VertexSet": "/reference/cpp/opengeode-core/VertexSet"}
    page = cpp_ref.render_class_page(
        cls,
        package_title="OpenGeode",
        package_link="/reference/cpp/opengeode-core",
        aliases=["SurfaceMesh2D", "SurfaceMesh3D"],
        nested={"geode::SurfaceMesh::Info": ("/reference/cpp/opengeode-core/SurfaceMesh-Info", info)},
    )
    markdown = cpp_ref.resolve_links(page, links)
    assert markdown.startswith('---\ntitle: "SurfaceMesh — C++ API"\n')
    assert "\n---\n\n# SurfaceMesh {#geode.SurfaceMesh}\n" in markdown
    assert (
        "```cpp\n#include <geode/mesh/core/surface_mesh.hpp>\n\ntemplate < index_t dimension >\n"
        "class SurfaceMesh\n    : public geode::VertexSet,\n"
        "      public CoordinateReferenceSystemManagers< dimension >\n```"
    ) in markdown
    assert "Bases: [`geode::VertexSet`](/reference/cpp/opengeode-core/VertexSet), " in markdown
    assert "`CoordinateReferenceSystemManagers< dimension >`" in markdown
    assert "Aliases: `SurfaceMesh2D`, `SurfaceMesh3D`" in markdown
    assert "## Types" in markdown
    assert "## Constructors" in markdown
    assert "## Static functions" in markdown
    assert "## Methods" in markdown
    assert markdown.index("## Constructors") < markdown.index("## Static functions") < markdown.index("## Methods")
    assert "### polygon_vertex {#geode.SurfaceMesh.polygon_vertex}" in markdown
    assert "- `polygonal`: Any polygon." in markdown
    assert "[`Info`](/reference/cpp/opengeode-core/SurfaceMesh-Info)" in markdown
    # Nothing reaches the Vue template parser unescaped outside fences
    outside = re.sub(r"```cpp\n.*?\n```", "", markdown.split("\n---\n", 1)[1], flags=re.S)
    outside = re.sub(r"`[^`]*`", "", outside)
    assert "<" not in outside.replace("<code v-pre>", "").replace("</code>", "")
    assert "{{" not in outside


def test_class_page_anchors_are_unique():
    cls = parse(CLASS_XML)
    page = cpp_ref.render_class_page(cls, package_title="T", package_link="/l", aliases=[], nested={})
    anchors = re.findall(r"\{#([^}]+)\}", page)
    assert len(anchors) == len(set(anchors))


def test_operator_names_are_escaped_in_headings():
    assert cpp_ref.heading_text("operator<") == "operator&lt;"
    # heading() writes a name holding `*` as raw HTML, escaped there
    assert cpp_ref.heading_text("operator*") == "operator*"
    assert render.heading(3, cpp_ref.heading_text("operator*"), "a").startswith('<h3 id="a" tabindex="-1">operator* ')
    assert cpp_ref.heading_text("nb_polygons") == "nb_polygons"


def test_passkey_members_are_left_out():
    # PASSKEY( SurfaceMeshBuilder< dimension >, SurfaceMeshKey ): only the builder calls them
    element = ET.fromstring(
        """<memberdef kind="function" id="k" prot="public" static="no" virt="non-virtual">
        <type>void</type><name>set_polygon_vertex</name>
        <qualifiedname>geode::SurfaceMesh::set_polygon_vertex</qualifiedname>
        <argsstring>(const PolygonVertex &amp;polygon_vertex, SurfaceMeshKey)</argsstring>
        <param><type>const PolygonVertex &amp;</type><declname>polygon_vertex</declname></param>
        <param><type>SurfaceMeshKey</type></param>
        </memberdef>"""
    )
    assert cpp_ref.parse_member(element) is None


def member_element(args, params, type_="void"):
    xml_params = "".join(
        f"<param><type>{t}</type>{f'<declname>{n}</declname>' if n else ''}</param>" for t, n in params
    )
    return ET.fromstring(
        f"""<memberdef kind="function" id="k" prot="public" static="no" virt="non-virtual">
        <type>{type_}</type><name>load</name><qualifiedname>geode::Faults::load</qualifiedname>
        <argsstring>{args}</argsstring>{xml_params}</memberdef>"""
    )


def test_named_passkey_parameters_are_left_out_too():
    element = member_element("(index_t id, FaultsBuilderKey key)", [("index_t", "id"), ("FaultsBuilderKey", "key")])
    assert cpp_ref.parse_member(element) is None


def test_members_using_internal_or_detail_types_are_left_out():
    element = member_element("(const detail::InputFiles &amp;files)", [("const detail::InputFiles &amp;", "files")])
    assert cpp_ref.parse_member(element) is None
    element = member_element("()", [], type_="internal::Helper")
    assert cpp_ref.parse_member(element) is None
    element = member_element("(index_t internal_id)", [("index_t", "internal_id")])
    assert cpp_ref.parse_member(element) is not None


def test_detail_bases_are_left_out():
    xml = CLASS_XML.replace(
        '<basecompoundref prot="private" virt="non-virtual">Hidden</basecompoundref>',
        '<basecompoundref prot="public" virt="non-virtual">detail::Mixin&lt; BRep &gt;</basecompoundref>',
    )
    assert [base.name for base in parse(xml).bases] == [
        "geode::VertexSet",
        "CoordinateReferenceSystemManagers< dimension >",
    ]


def test_document_all_keeps_commercial_macros_out_of_the_open_source_doxyfiles(monkeypatch, tmp_path):
    macros_of = {"open": ["OPEN_MACRO"], "secret": ["SECRET_MACRO"]}
    used = {}

    def run_doxygen(name, include_dir, macros):
        used[name] = macros
        return tmp_path / name

    monkeypatch.setattr(cpp_ref, "function_macros", lambda include_dir: macros_of[include_dir.name])
    monkeypatch.setattr(cpp_ref, "run_doxygen", run_doxygen)
    monkeypatch.setattr(cpp_ref, "load_xml", lambda xml_dir: ([], []))
    modules = [module("open"), Module("secret", "secret", "Secret", "commercial")]
    includes = {"open": tmp_path / "open", "secret": tmp_path / "secret"}
    cpp_ref.document_all(modules, {"open": "1.0.0", "secret": "1.0.0"}, includes)
    assert used == {"open": ["OPEN_MACRO"], "secret": ["OPEN_MACRO", "SECRET_MACRO"]}


@pytest.fixture
def cpp_main(monkeypatch, tmp_path):
    """cpp_ref.main on two packages, one open-source and one commercial, with fake
    downloads: `fetched` lists the packages whose headers can be fetched."""
    modules = [module("opengeode-core"), Module("geode-secret", "geode_secret", "Secret", "commercial")]
    entries = [{"python": "opengeode-core", "repo": "OpenGeode"}, {"python": "geode-secret", "repo": "Secret-Repo"}]
    fetched = ["opengeode-core", "geode-secret"]

    def fetch_all(modules, resolved, entries):
        return {name: tmp_path / name for name in fetched}

    def document_all(modules, resolved, includes):
        return [cpp_ref.Package(found, resolved[found.name], [], []) for found in modules if found.name in includes]

    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(cpp_ref, "CPP_DIR", tmp_path / "cpp")
    monkeypatch.setattr(cpp_ref, "INDEX_FILE", tmp_path / "cpp-index.json")
    monkeypatch.setattr(cpp_ref, "INHERITED_FILE", tmp_path / "cpp-inherited.json")
    monkeypatch.setattr(cpp_ref, "find_doxygen", lambda: "doxygen")
    monkeypatch.setattr(cpp_ref.versions, "load_modules", lambda: modules)
    monkeypatch.setattr(cpp_ref.versions, "fetch_versions", lambda: (entries, []))
    monkeypatch.setattr(
        cpp_ref.versions, "resolve_versions", lambda modules, a, b: ({found.name: "1.0.0" for found in modules}, [])
    )
    monkeypatch.setattr(cpp_ref, "fetch_all", fetch_all)
    monkeypatch.setattr(cpp_ref, "document_all", document_all)
    monkeypatch.setattr(cpp_ref, "render_package", lambda package: ([], {}))
    return fetched


def test_main_succeeds_when_every_package_is_documented(cpp_main, tmp_path):
    assert cpp_ref.main([]) == 0
    assert cpp_ref.CPP_DIR.joinpath("sidebar.json").exists()
    # The outputs go where the module says, here under tmp_path: never the real cache
    assert cpp_ref.INDEX_FILE == tmp_path / "cpp-index.json"
    assert json.loads((tmp_path / "cpp-inherited.json").read_text()) == {}


def test_main_fails_when_a_package_is_skipped_but_documents_the_others(cpp_main, caplog):
    cpp_main.remove("geode-secret")
    assert cpp_ref.main([]) == 1
    assert "1 of 2 C++ packages not documented: geode-secret" in caplog.text
    sidebar = json.loads(cpp_ref.CPP_DIR.joinpath("sidebar.json").read_text())
    assert [item["text"] for group in sidebar for item in group["items"]] == ["opengeode-core"]


def test_main_allows_a_partial_reference_with_allow_cpp_failure(cpp_main):
    cpp_main.remove("geode-secret")
    assert cpp_ref.main(["--allow-cpp-failure"]) == 0


@pytest.mark.parametrize("argv", [[], ["--allow-cpp-failure"]])
def test_main_fails_when_no_package_is_fetched(cpp_main, caplog, argv):
    cpp_main.clear()
    assert cpp_ref.main(argv) == 1
    assert "no package could be fetched" in caplog.text


@pytest.mark.parametrize("actions", [True, False])
def test_main_annotates_each_skipped_package_by_its_pypi_name(cpp_main, monkeypatch, capsys, actions):
    if actions:
        monkeypatch.setenv("GITHUB_ACTIONS", "true")
    cpp_main.remove("geode-secret")
    cpp_ref.main(["--allow-cpp-failure"])
    out = capsys.readouterr().out
    annotations = [line for line in out.splitlines() if line.startswith("::warning")]
    expected = "::warning title=C++ reference::geode-secret: not documented, see the log of the run"
    assert annotations == ([expected] if actions else [])
    assert "Secret-Repo" not in out


# --- page titles and descriptions -------------------------------------------------------


def test_class_page_title_names_the_language_package_and_version():
    cls = parse(CLASS_XML)
    page = cpp_ref.render_class_page(
        cls,
        package_title="OpenGeode",
        package_link="/reference/cpp/opengeode-core",
        aliases=[],
        nested={},
        package="opengeode-core",
        version="20.8.0",
    )
    assert page.startswith(
        "---\n"
        'title: "SurfaceMesh — C++ API (opengeode-core 20.8.0)"\n'
        'description: "C++ class geode::SurfaceMesh of opengeode-core 20.8.0: '
        'This class represents a Surface made up with polygons."\n'
        "---\n"
    )
    assert "Generated from the C++ headers of opengeode-core 20.8.0." in page


def test_nested_class_titles_keep_their_enclosing_class():
    assert cpp_ref.display_name("geode::BRep::BoundaryCornerRange") == "BRep::BoundaryCornerRange"
    assert cpp_ref.display_name("geode") == "geode"
    assert cpp_ref.page_title("BRep::Range", "opengeode-core", "1.0.0") == "BRep::Range — C++ API (opengeode-core 1.0.0)"


def test_class_page_records_the_anchor_of_each_member():
    cls = parse(CLASS_XML)
    found = {}
    cpp_ref.render_class_page(cls, package_title="T", package_link="/l", aliases=[], nested={}, found=found)
    assert found["geode::SurfaceMesh::polygon_vertex"] == ("function", "geode.SurfaceMesh.polygon_vertex")
    assert found["geode::SurfaceMesh::Kind"] == ("enum", "geode.SurfaceMesh.Kind")


def test_render_package_indexes_classes_aliases_and_free_functions():
    opengeode = Module("opengeode-core", "opengeode", "OpenGeode", "open-source")
    package = cpp_ref.Package(opengeode, "20.8.0", [parse(CLASS_XML)], [parse(NAMESPACE_XML)])
    pages, entries = cpp_ref.render_package(package)
    assert entries["geode::SurfaceMesh"] == {
        "name": "SurfaceMesh",
        "kind": "class",
        "package": "opengeode-core",
        "link": "/reference/cpp/opengeode-core/SurfaceMesh",
    }
    assert entries["geode::SurfaceMesh3D"]["link"] == "/reference/cpp/opengeode-core/SurfaceMesh"
    assert entries["geode::SurfaceMesh3D"]["kind"] == "typedef"
    assert entries["geode::polygon_area"] == {
        "name": "polygon_area",
        "kind": "function",
        "package": "opengeode-core",
        "link": "/reference/cpp/opengeode-core/namespace-geode#geode.polygon_area",
    }
    assert entries["geode::SurfaceMesh::create"]["link"] == (
        "/reference/cpp/opengeode-core/SurfaceMesh#geode.SurfaceMesh.create"
    )
    index_page = pages[0].markdown
    assert index_page.startswith('---\ntitle: "OpenGeode — C++ API (opengeode-core 20.8.0)"\n')
    assert "outline: [2, 3]\n---\n" in index_page
    namespace_page = next(page for page in pages if page.link.endswith("/namespace-geode")).markdown
    assert 'title: "Namespace geode — C++ API (opengeode-core 20.8.0)"' in namespace_page


def test_plain_text_descriptions_drop_markdown():
    assert render.plain_text("Uses [`A`](/a) and `b\\_c` &lt;x&gt;.\n\nMore.") == "Uses A and b_c <x>."
    assert render.plain_text("```cpp\ncode\n```") == ""
    assert render.plain_text("word " * 100, limit=20) == "word word word word…"


@pytest.mark.parametrize(
    ("brief", "expected"),
    [
        ("This can be used to restrict which class can call methods Example:", "This can be used to restrict which class can call methods"),
        ("Generic factory Example of use with A the base class and B, C derived classes.", "Generic factory"),
        ("Strong typing. For example:", "Strong typing."),
        ("An example of a mesh.", "An example of a mesh."),
    ],
)
def test_descriptions_drop_the_lead_in_of_an_example(brief, expected):
    assert render.plain_text(brief) == expected


# --- generator artifacts ----------------------------------------------------------------

BREP_BASES_XML = """\
<compounddef id="classgeode_1_1BRep" kind="class" language="C++" prot="public">
  <compoundname>geode::BRep</compoundname>
  <basecompoundref refid="classgeode_1_1Corners" prot="public" virt="non-virtual">geode::Corners&lt; dimension &gt;</basecompoundref>
  <basecompoundref refid="classgeode_1_1PhysicalProperties" prot="public" virt="non-virtual">geode::PhysicalProperties</basecompoundref>
  <basecompoundref refid="classgeode_1_1Topology" prot="public" virt="non-virtual">geode::Topology</basecompoundref>
  <basecompoundref refid="classgeode_1_1Corners" prot="public" virt="non-virtual">geode::Corners&lt; 3 &gt;</basecompoundref>
  <basecompoundref refid="classgeode_1_1PhysicalProperties" prot="public" virt="non-virtual">geode::PhysicalProperties</basecompoundref>
  <basecompoundref refid="classgeode_1_1Identifier" prot="public" virt="non-virtual">geode::Identifier</basecompoundref>
  <briefdescription></briefdescription>
  <detaileddescription></detaileddescription>
</compounddef>
"""


def test_bases_are_listed_once_with_their_bound_arguments():
    cls = cpp_ref.parse_compound(ET.fromstring(BREP_BASES_XML))
    assert [base.name for base in cls.bases] == [
        "geode::PhysicalProperties",
        "geode::Topology",
        "geode::Corners< 3 >",
        "geode::Identifier",
    ]


def test_bases_using_the_template_parameters_of_the_class_are_kept():
    bases = [
        cpp_ref.Base("geode::Corners< dimension >", refid="c"),
        cpp_ref.Base("geode::Corners< dimension >", refid="c"),
        cpp_ref.Base("geode::Lines< 2 >", refid="l"),
    ]
    unique = cpp_ref.unique_bases(bases, ["index_t dimension"])
    assert [base.name for base in unique] == ["geode::Corners< dimension >", "geode::Lines< 2 >"]


def test_extends_lines_are_removed_from_the_comments():
    header = textwrap.dedent(
        """\
        /*!
         * A BRep.
         * @extends Corners
         * @extends Lines
         */
        class BRep : public Corners3D, public Lines3D
        {
            // @extends is only removed from documentation blocks
        };
        """
    )
    cleaned = cpp_ref.clean_doc_comments(header)
    assert "@extends Corners" not in cleaned
    assert "@extends Lines" not in cleaned
    assert " * A BRep.\n */\nclass BRep" in cleaned
    assert "// @extends is only removed from documentation blocks" in cleaned


def test_bitsery_constructors_are_left_out():
    element = ET.fromstring(
        """<memberdef kind="function" id="b" prot="public" static="no" virt="non-virtual">
        <type></type><name>SurfaceMesh</name><qualifiedname>geode::SurfaceMesh::SurfaceMesh</qualifiedname>
        <argsstring>(BITSERY)</argsstring><param><type>BITSERY</type></param></memberdef>"""
    )
    assert cpp_ref.parse_member(element) is None
    element = member_element("(BITSERY tag, index_t id)", [("BITSERY", "tag"), ("index_t", "id")])
    assert cpp_ref.parse_member(element) is not None


def test_constexpr_constructors_say_constexpr_once():
    member = cpp_ref.Member(
        kind="function", name="TRange", qualname="geode::TRange::TRange", type="constexpr", constexpr=True,
        explicit=True, params=[cpp_ref.Param("T", "end")],
    )
    assert cpp_ref.signature(member) == "explicit constexpr TRange( T end )"


EXAMPLE_HEADER = """\
namespace geode
{
    /*!
     * This can be used to restrict which class can call methods
     * Example:
     *     class A
     *     {
     *         PASSKEY( B, KeyForB );
     *     };
     */
    template < typename T >
    class PassKey
    {
    };

    /*!
     * Generic factory
     * Example of use with A the base class
     *      using MyFactory = Factory< std::string, A >;
     * @tparam Key the key type
     */
    template < typename Key, typename A >
    class Factory
    {
    };

    /*!
     * Example values are given in meters.
     * The example below is not code
     *     because no line introduces it.
     */
    class Unit
    {
    };
}
"""


def test_examples_become_code_blocks():
    cleaned = cpp_ref.clean_doc_comments(EXAMPLE_HEADER)
    assert (
        "     * Example:\n     * \\code{.cpp}\n     *     class A\n     *     {\n"
        "     *         PASSKEY( B, KeyForB );\n     *     };\n     * \\endcode\n     */"
    ) in cleaned
    # Up to the next Doxygen command
    assert (
        "     * \\code{.cpp}\n     *      using MyFactory = Factory< std::string, A >;\n"
        "     * \\endcode\n     * @tparam Key the key type\n"
    ) in cleaned
    # A sentence starting with "Example" introduces no code
    assert cleaned.count("\\code{.cpp}") == 2
    assert cleaned.count("\\endcode") == 2


def test_program_listings_render_as_cpp_fences():
    element = ET.fromstring(
        """<detaileddescription><para>Example: <programlisting filename=".cpp">
        <codeline><highlight class="normal">for(<sp/>auto<sp/>i<sp/>:<sp/>Range{<sp/>n<sp/>}<sp/>)</highlight></codeline>
        <codeline><highlight class="normal">{</highlight></codeline>
        <codeline><highlight class="normal"><sp/><sp/><sp/><sp/>use(<sp/>i<sp/>);</highlight></codeline>
        <codeline><highlight class="normal">}</highlight></codeline>
        <codeline><highlight class="normal"></highlight></codeline>
        </programlisting></para></detaileddescription>"""
    )
    assert cpp_ref.description(element) == (
        "Example:\n\n```cpp\nfor( auto i : Range{ n } )\n{\n    use( i );\n}\n```"
    )


@pytest.mark.skipif(shutil.which("doxygen") is None, reason="needs Doxygen")
def test_doxygen_renders_cleaned_examples_and_bases(tmp_path):
    include = tmp_path / "pkg" / "include"
    write(
        include / "geode/basic/brep.hpp",
        textwrap.dedent(
            """\
            namespace geode
            {
                template < int dimension >
                class Corners
                {
                };
                enum struct BITSERY
                {
                    constructor
                };

                /*!
                 * A model.
                 * Example:
                 *     BRep brep;
                 *     brep.run();
                 * @extends Corners
                 */
                class BRep : public Corners< 3 >
                {
                public:
                    BRep();
                    BRep( BITSERY );
                };
            }
            """
        ),
    )
    xml_dir = cpp_ref.run_doxygen("pkg", include, [])
    classes, _ = cpp_ref.load_xml(xml_dir)
    brep = next(cls for cls in classes if cls.name == "BRep")
    assert [base.name for base in brep.bases] == ["geode::Corners< 3 >"]
    assert "```cpp\nBRep brep;\nbrep.run();\n```" in brep.detail
    assert [member.args for member in brep.members if member.name == "BRep"] == ["()"]
    assert brep.include == "geode/basic/brep.hpp"


def test_split_namespace_pages_say_which_headers_they_cover(monkeypatch):
    monkeypatch.setattr(cpp_ref, "SPLIT_BYTES", 0)
    opengeode = Module("opengeode-core", "opengeode", "OpenGeode", "open-source")
    namespace = parse(NAMESPACE_XML)
    package = cpp_ref.Package(opengeode, "20.8.0", [], [namespace])
    pages = cpp_ref.namespace_pages(package, namespace, "namespace-geode", set())
    geometry = next(page for page in pages if page.link.endswith("namespace-geode-geometry"))
    assert (
        'description: "The C++ free functions, types and constants of the namespace geode declared in '
        'the headers of geode/geometry/ in opengeode-core 20.8.0."'
    ) in geometry.markdown
    assert geometry.members == {"geode::polygon_area": ("function", "geode.polygon_area")}


def test_a_sentence_after_a_blank_line_ends_the_example():
    header = textwrap.dedent(
        """\
        /*!
         * Strong typing.
         * For example:
         *       using CustomType = NamedType< std::string, CustomTag >;
         *
         *       CustomType is a new type with a std::string as underlying storage.
         */
        """
    )
    assert cpp_ref.clean_doc_comments(header) == textwrap.dedent(
        """\
        /*!
         * Strong typing.
         * For example:
         * \\code{.cpp}
         *       using CustomType = NamedType< std::string, CustomTag >;
         * \\endcode
         *
         * CustomType is a new type with a std::string as underlying storage.
         */
        """
    )


def test_code_after_prose_in_an_example_opens_another_block():
    header = textwrap.dedent(
        """\
        /*!
         * Example:
         *     class A
         *     {
         *     };
         *
         *     Now, B class is the only class that can call A::run
         *     class B
         *     {
         *     };
         */
        """
    )
    cleaned = cpp_ref.clean_doc_comments(header)
    assert cleaned.count("\\code{.cpp}") == 2
    assert cleaned.count("\\endcode") == 2
    assert (
        " * \\endcode\n *\n * Now, B class is the only class that can call A::run\n"
        " * \\code{.cpp}\n *     class B\n"
    ) in cleaned


def test_an_example_in_its_own_code_block_is_left_alone():
    header = "/*!\n * Example:\n * @code\n * run();\n * @endcode\n */\n"
    assert cpp_ref.clean_doc_comments(header) == header


@pytest.mark.parametrize(
    "line",
    [
        'const char* pattern = "/** not a comment";',
        "int a; // /** not a documentation block",
        "/** one line */",
    ],
)
def test_only_documentation_blocks_are_cleaned(line):
    header = f"{line}\nExample:\n    code();\n@extends Corners\n"
    assert cpp_ref.clean_doc_comments(header) == header


# --- inherited members ------------------------------------------------------------------


def class_xml(qualname, bases=(), members=(), template=(), refid=None):
    """The compounddef of a class: bases are (name, refid) pairs, members (name, kind,
    brief) triples (kind: method, static, ctor, assign, typedef, private), template the
    names of its index_t parameters, or pack parameters written `...Name`."""
    refid = refid or "class" + qualname.replace("::", "_1_1")
    escape = {"<": "&lt;", ">": "&gt;"}
    lines = [f'<compounddef id="{refid}" kind="class" language="C++" prot="public">']
    lines.append(f"<compoundname>{qualname}</compoundname>")
    for name, base_refid in bases:
        attribute = f' refid="{base_refid}"' if base_refid else ""
        text = "".join(escape.get(char, char) for char in name)
        lines.append(f'<basecompoundref{attribute} prot="public" virt="non-virtual">{text}</basecompoundref>')
    if template:
        lines.append("<templateparamlist>")
        for param in template:
            if param.startswith("..."):
                lines.append(f"<param><type>class...</type><declname>{param[3:]}</declname></param>")
            else:
                lines.append(f"<param><type>index_t</type><declname>{param}</declname></param>")
        lines.append("</templateparamlist>")
    lines.append('<sectiondef kind="public-func">')
    short = qualname.rsplit("::", 1)[-1]
    for index, (name, kind, brief) in enumerate(members):
        member_kind = "typedef" if kind == "typedef" else "function"
        prot = "private" if kind == "private" else "public"
        static = "yes" if kind == "static" else "no"
        lines += [
            f'<memberdef kind="{member_kind}" id="{refid}_m{index}" prot="{prot}" static="{static}">',
            "<type>int</type>",
            "<argsstring>()</argsstring>" if member_kind == "function" else "<argsstring></argsstring>",
            f"<name>{name}</name>",
            f"<qualifiedname>{qualname}::{name}</qualifiedname>",
            f"<briefdescription><para>{brief}</para></briefdescription>" if brief else "<briefdescription/>",
            "<detaileddescription/>",
            f'<location file="geode/a/{short.lower()}.hpp" line="1"/>',
            "</memberdef>",
        ]
    lines += ["</sectiondef>", "<briefdescription/>", "<detaileddescription/>"]
    lines.append(f'<location file="geode/a/{short.lower()}.hpp" line="1"/>')
    lines.append("</compounddef>")
    return cpp_ref.parse_compound(ET.fromstring("\n".join(lines)))


def inherited_pages(packages):
    """The pages of packages {name: [classes]}, their inherited members added."""
    built = [cpp_ref.Package(module(name), "1.0.0", classes, []) for name, classes in packages.items()]
    pages_of = {package.module.name: cpp_ref.render_package(package)[0] for package in built}
    cpp_ref.add_inherited_members(built, pages_of)
    return {page.qualname: page.markdown for pages in pages_of.values() for page in pages if page.qualname}


def inherited_section(markdown):
    return markdown.split("## Inherited members {#inherited-members}", 1)[1]


def group_headings(markdown):
    """The (base, link, anchor) of the `From <Base>` groups of a page."""
    pattern = r"^### From \[`(.+?)`\]\((.+?)\) \{#(inherited-[^}]+)\}$"
    return re.findall(pattern, inherited_section(markdown), re.MULTILINE)


def bases(markdown):
    return [base for base, _, _ in group_headings(markdown)]


def row(name, link, kind, description=""):
    return f"| [`{name}`]({link}) | {kind} | {description} |"


def test_inherited_members_are_grouped_by_base_nearest_first():
    pages = inherited_pages(
        {
            "core": [
                class_xml("geode::Root", members=[("root_method", "method", "")]),
                class_xml("geode::Left", [("geode::Root", "classgeode_1_1Root")], [("left_method", "method", "")]),
                class_xml("geode::Right", members=[("right_method", "static", "Right brief.")]),
                class_xml(
                    "geode::Model",
                    [("geode::Left", "classgeode_1_1Left"), ("geode::Right", "classgeode_1_1Right")],
                    [("own", "method", "")],
                ),
            ]
        }
    )
    model = pages["geode::Model"]
    assert group_headings(model) == [
        ("Left", "/reference/cpp/core/Left", "inherited-Left"),
        ("Right", "/reference/cpp/core/Right", "inherited-Right"),
        ("Root", "/reference/cpp/core/Root", "inherited-Root"),
    ]
    section = inherited_section(model)
    assert (
        "{#inherited-Left}\n\n| Member | Kind | Description |\n| --- | --- | --- |\n"
        + row("left_method", "/reference/cpp/core/Left#geode.Left.left_method", "method")
        + "\n"
    ) in section
    right = row("right_method", "/reference/cpp/core/Right#geode.Right.right_method", "static method", "Right brief.")
    assert right in section
    assert row("root_method", "/reference/cpp/core/Root#geode.Root.root_method", "method") in section
    assert "`own`" not in section
    # The section comes after the members of the class
    assert model.index("{#geode.Model.own}") < model.index("{#inherited-members}")


def test_overridden_and_hidden_members_are_not_inherited():
    pages = inherited_pages(
        {
            "core": [
                class_xml(
                    "geode::Base0",
                    members=[("deep", "method", ""), ("shadowed", "method", ""), ("kept", "method", "")],
                ),
                class_xml(
                    "geode::Base1",
                    [("geode::Base0", "classgeode_1_1Base0")],
                    [
                        ("Base1", "ctor", ""),
                        ("operator=", "assign", ""),
                        ("overridden", "method", ""),
                        ("shadowed", "method", ""),
                        ("secret", "private", ""),
                        ("Type", "typedef", "The type."),
                    ],
                ),
                class_xml(
                    "geode::Derived",
                    [("geode::Base1", "classgeode_1_1Base1")],
                    [("overridden", "method", ""), ("deep", "method", "")],
                ),
            ]
        }
    )
    section = inherited_section(pages["geode::Derived"])
    names = re.findall(r"^\| \[`([^`]+)`\]", section, re.MULTILINE)
    # Base1 first: its constructor, assignment and private members are not inherited, and
    # Derived overrides `overridden`; Base0: Derived hides `deep`, Base1 hides `shadowed`
    assert names == ["shadowed", "Type", "kept"]
    assert "| typedef | The type. |" in section


def test_template_bases_link_to_the_template_page_with_their_arguments():
    pages = inherited_pages(
        {
            "core": [
                class_xml("geode::Inner", members=[("inner", "method", "")], template=["dimension"]),
                class_xml(
                    "geode::Corners",
                    [("geode::Inner< dimension >", "classgeode_1_1Inner")],
                    [("nb_corners", "method", "Number of corners.")],
                    template=["dimension"],
                ),
                class_xml("geode::BRep", [("geode::Corners< 3 >", "classgeode_1_1Corners")], [("own", "method", "")]),
            ]
        }
    )
    brep = pages["geode::BRep"]
    assert group_headings(brep) == [
        ("Corners< 3 >", "/reference/cpp/core/Corners", "inherited-Corners-3"),
        ("Inner< 3 >", "/reference/cpp/core/Inner", "inherited-Inner-3"),
    ]
    section = inherited_section(brep)
    link = "/reference/cpp/core/Corners#geode.Corners.nb_corners"
    assert row("nb_corners", link, "method", "Number of corners.") in section
    # The anchors exist on the template page
    assert "{#geode.Corners.nb_corners}" in pages["geode::Corners"]
    assert "{#geode.Inner.inner}" in pages["geode::Inner"]


def test_two_instantiations_of_a_template_base_are_two_groups():
    pages = inherited_pages(
        {
            "core": [
                class_xml("geode::Coordinates", members=[("value", "method", "")], template=["dimension"]),
                class_xml(
                    "geode::Mixed",
                    [
                        ("geode::Coordinates< 2 >", "classgeode_1_1Coordinates"),
                        ("geode::Coordinates< 3 >", "classgeode_1_1Coordinates"),
                    ],
                    [("own", "method", "")],
                ),
            ]
        }
    )
    mixed = pages["geode::Mixed"]
    assert group_headings(mixed) == [
        ("Coordinates< 2 >", "/reference/cpp/core/Coordinates", "inherited-Coordinates-2"),
        ("Coordinates< 3 >", "/reference/cpp/core/Coordinates", "inherited-Coordinates-3"),
    ]
    # One value per base: a call on the class must name the base
    assert inherited_section(mixed).count("method, ambiguous") == 2
    assert "name it through its base (`Base::name`)" in inherited_section(mixed)


def test_bases_of_other_packages_link_to_their_pages():
    pages = inherited_pages(
        {
            "opengeode-core": [class_xml("geode::Identifier", members=[("id", "method", "")])],
            "geode-other": [
                class_xml("geode::Mixin", members=[("mix", "method", "")], refid="classgeode_1_1Mixin"),
                class_xml(
                    "geode::Model",
                    # A base of another Doxygen run has no refid, and is named as written
                    [("Identifier", None), ("geode::Mixin", "classgeode_1_1Mixin"), ("std::runtime_error", None)],
                    [("own", "method", "")],
                ),
            ],
        }
    )
    model = pages["geode::Model"]
    assert group_headings(model) == [
        ("Identifier", "/reference/cpp/opengeode-core/Identifier", "inherited-Identifier"),
        ("Mixin", "/reference/cpp/geode-other/Mixin", "inherited-Mixin"),
    ]
    section = inherited_section(model)
    assert row("id", "/reference/cpp/opengeode-core/Identifier#geode.Identifier.id", "method") in section
    assert row("mix", "/reference/cpp/geode-other/Mixin#geode.Mixin.mix", "method") in section
    assert "runtime_error" not in section


def test_a_parameter_pack_base_gives_one_group_per_class():
    pages = inherited_pages(
        {
            "core": [
                class_xml("geode::First", members=[("first", "method", ""), ("shared", "method", "")]),
                class_xml("geode::Second", members=[("second", "method", ""), ("shared", "method", "")]),
                class_xml("geode::Add", [("Inspectors...", None)], template=["Mesh", "...Inspectors"]),
                class_xml("geode::Inspector", [("geode::Add< Mesh, First, Second >", "classgeode_1_1Add")]),
            ]
        }
    )
    section = inherited_section(pages["geode::Inspector"])
    assert bases(pages["geode::Inspector"]) == ["First", "Second"]
    assert row("first", "/reference/cpp/core/First#geode.First.first", "method") in section
    # Declared by both bases: a call on the class is ambiguous
    assert row("shared", "/reference/cpp/core/First#geode.First.shared", "method, ambiguous") in section
    assert row("shared", "/reference/cpp/core/Second#geode.Second.shared", "method, ambiguous") in section
    assert "A member marked ambiguous is declared by several bases: name it through its base (`Base::name`)." in section


def test_no_inherited_section_without_inherited_members():
    pages = inherited_pages(
        {
            "core": [
                class_xml("geode::Empty", members=[("Empty", "ctor", "")]),
                class_xml("geode::Alone", [("geode::Empty", "classgeode_1_1Empty"), ("absl::Base", None)]),
                class_xml("geode::Plain", members=[("own", "method", "")]),
            ]
        }
    )
    assert "Inherited members" not in pages["geode::Alone"]
    assert "Inherited members" not in pages["geode::Plain"]
    assert cpp_ref.render_inherited(cpp_ref.parse_compound(ET.fromstring(BREP_BASES_XML)), []) == ""


def test_table_cells_escape_pipes_and_newlines():
    member = cpp_ref.InheritedMember("operator|", "method", "A `a | b`\nB.", "/b#x")
    group = cpp_ref.InheritedGroup("Base", "/b", [member])
    section = cpp_ref.render_inherited(parse(CLASS_XML), [group])
    assert "| [`operator\\|`](/b#x) | method | A `a \\| b` B. |" in section


def test_template_bindings_and_bound_bases():
    assert cpp_ref.template_bindings(["index_t dimension"], "geode::Corners< 3 >") == {"dimension": "3"}
    assert cpp_ref.template_bindings(["class Mesh", "class... Inspectors"], "Add< BRep, A< 1, 2 >, B >") == {
        "Mesh": "BRep",
        "Inspectors": ["A< 1, 2 >", "B"],
    }
    assert cpp_ref.bind_base("Inner< dimension >", {"dimension": "3"}) == ["Inner< 3 >"]
    assert cpp_ref.bind_base("Inspectors...", {"Inspectors": ["A", "B"]}) == ["A", "B"]
    assert cpp_ref.bind_base("Tuple< Ts... >", {"Ts": ["A", "B"]}) == ["Tuple< A, B >"]
    assert cpp_ref.bind_base("Inspectors...", {}) == ["Inspectors..."]



def test_the_inherited_members_are_indexed_by_their_name_on_the_class():
    built = [
        cpp_ref.Package(
            module("core"),
            "1.0.0",
            [
                class_xml("geode::Inner", members=[("inner", "method", "")], template=["dimension"]),
                class_xml(
                    "geode::Corners",
                    [("geode::Inner< dimension >", "classgeode_1_1Inner")],
                    [("nb_corners", "method", "Number of corners.")],
                    template=["dimension"],
                ),
                class_xml("geode::BRep", [("geode::Corners< 3 >", "classgeode_1_1Corners")], [("own", "method", "")]),
            ],
            [],
        )
    ]
    pages_of = {package.module.name: cpp_ref.render_package(package)[0] for package in built}
    inherited = cpp_ref.add_inherited_members(built, pages_of)
    assert inherited["geode::BRep::nb_corners"] == {
        "name": "nb_corners",
        "kind": "function",
        "package": "core",
        "link": "/reference/cpp/core/Corners#geode.Corners.nb_corners",
        "inherited_from": "geode::Corners",
    }
    # Through the bases of the base, to the page that declares it
    assert inherited["geode::BRep::inner"]["inherited_from"] == "geode::Inner"
    assert inherited["geode::Corners::inner"]["link"] == "/reference/cpp/core/Inner#geode.Inner.inner"
    # The members the class declares are its own
    assert "geode::BRep::own" not in inherited


def test_an_ambiguous_inherited_member_is_not_indexed():
    built = [
        cpp_ref.Package(
            module("core"),
            "1.0.0",
            [
                class_xml("geode::Coordinates", members=[("value", "method", "")], template=["dimension"]),
                class_xml(
                    "geode::Mixed",
                    [
                        ("geode::Coordinates< 2 >", "classgeode_1_1Coordinates"),
                        ("geode::Coordinates< 3 >", "classgeode_1_1Coordinates"),
                    ],
                    [("own", "method", "")],
                ),
            ],
            [],
        )
    ]
    pages_of = {package.module.name: cpp_ref.render_package(package)[0] for package in built}
    assert "geode::Mixed::value" not in cpp_ref.add_inherited_members(built, pages_of)


def test_member_types_are_the_names_of_its_type_and_parameters_from_its_scope():
    member = cpp_ref.Member(
        kind="function",
        name="boundaries",
        qualname="geode::BRep::boundaries",
        type="BoundaryCornerRange",
        params=[
            cpp_ref.Param("const Line3D &", "line"),
            cpp_ref.Param("const std::vector< geode::Point3D > &", "points"),
            cpp_ref.Param("index_t", "id"),
            cpp_ref.Param("const T &", "value"),
            cpp_ref.Param("absl::Span< const Corner< dimension > >", "corners"),
            cpp_ref.Param("const Grid< 3 >&", "grid"),
        ],
        template_params=["typename T"],
    )
    found = cpp_ref.member_types(member, {"dimension"})
    assert found == [
        ("geode::BRep::BoundaryCornerRange", "BoundaryCornerRange"),
        ("geode::BRep::const", "const"),
        ("geode::BRep::Line3D", "Line3D"),
        ("geode::BRep::const", "const"),
        ("geode::Point3D", "Point3D"),
        ("geode::BRep::index_t", "index_t"),
        ("geode::BRep::const", "const"),
        ("geode::BRep::const", "const"),
        ("geode::BRep::Corner<dimension>", "Corner"),
        ("geode::BRep::const", "const"),
        ("geode::BRep::Grid<3>", "Grid< 3 >"),
    ]


def types_line(members, index, page_link):
    """The Types lines of members rendered and resolved against index."""
    links = {}
    for name, entry in index.items():
        if entry["kind"] in cpp_ref.CLASS_KINDS:
            links.setdefault(cpp_ref.strip_template_args(name), entry["link"])
    markdown = "\n\n".join(cpp_ref._member_sections(members, 3, cpp_ref.Anchors())) + "\n"
    resolved = cpp_ref.resolve_links(markdown, links, cpp_ref.type_resolver(index), page_link)
    return [line for line in resolved.splitlines() if line.startswith("Types: ")]


def test_the_types_paragraph_links_classes_and_aliases_of_classes_only():
    index = {
        "geode::Line": {"kind": "class", "link": "/l/Line"},
        "geode::Line3D": {"kind": "typedef", "link": "/l/Line"},
        "geode::index_t": {"kind": "typedef", "link": "/l/basic#geode.index_t"},
        "geode::BRep": {"kind": "class", "link": "/l/BRep"},
        "geode::BRep::BoundaryCornerRange": {"kind": "class", "link": "/l/BRep-BoundaryCornerRange"},
    }
    member = cpp_ref.Member(
        kind="function",
        name="boundaries",
        qualname="geode::BRep::boundaries",
        type="BoundaryCornerRange",
        params=[cpp_ref.Param("const Line3D &", "line"), cpp_ref.Param("index_t", "id"), cpp_ref.Param("const BRep &")],
    )
    # The class itself (BRep) and the alias of no class (index_t) are not linked
    assert types_line([member], index, "/l/BRep") == [
        "Types: [`BoundaryCornerRange`](/l/BRep-BoundaryCornerRange), [`Line3D`](/l/Line)"
    ]


def test_a_member_typedef_hides_the_class_of_an_outer_scope():
    index = {
        "geode::Mapping": {"kind": "struct", "link": "/l/Mapping"},
        "geode::A": {"kind": "class", "link": "/l/A"},
        "geode::A::Mapping": {"kind": "typedef", "link": "/l/A#geode.A.Mapping"},
        "geode::B": {"kind": "class", "link": "/l/B"},
    }
    in_a = cpp_ref.Member(kind="function", name="mapping", qualname="geode::A::mapping", type="const Mapping &")
    in_b = cpp_ref.Member(kind="function", name="mapping", qualname="geode::B::mapping", type="const Mapping &")
    # In A, Mapping is A::Mapping, an alias of no class page: plain; in B, the class
    assert types_line([in_a], index, "/l/A") == []
    assert types_line([in_b], index, "/l/B") == ["Types: [`Mapping`](/l/Mapping)"]


def test_the_types_paragraph_links_an_explicit_specialization_to_its_page():
    index = {
        "geode::RegularGrid< 2 >": {"kind": "class", "link": "/l/RegularGrid-2"},
        "geode::RegularGrid< 3 >": {"kind": "class", "link": "/l/RegularGrid-3"},
        "geode::Corner": {"kind": "class", "link": "/l/Corner"},
        "geode::Builder< 3 >": {"kind": "class", "link": "/l/Builder-3"},
    }
    alias = cpp_ref.Member(kind="typedef", name="RegularGrid3D", qualname="geode::RegularGrid3D", type="RegularGrid< 3 >")
    corner = cpp_ref.Member(
        kind="function", name="f", qualname="geode::f", type="void", params=[cpp_ref.Param("const Corner< 3 >&", "c")]
    )
    dependent = cpp_ref.Member(
        kind="function",
        name="g",
        qualname="geode::g",
        type="void",
        params=[cpp_ref.Param("const RegularGrid< dimension >&", "grid")],
        template_params=["index_t dimension"],
    )
    assert types_line([alias], index, "/l/x") == ["Types: [`RegularGrid< 3 >`](/l/RegularGrid-3)"]
    # Without a page of its own, the specialization links to its template
    assert types_line([corner], index, "/l/x") == ["Types: [`Corner< 3 >`](/l/Corner)"]
    # Dependent arguments, and the template has no page: plain
    assert types_line([dependent], index, "/l/x") == []


def test_on_a_specialization_page_the_class_name_is_the_page_itself():
    index = {
        "geode::Builder< 2 >": {"kind": "class", "link": "/l/Builder-2"},
        "geode::Builder< 3 >": {"kind": "class", "link": "/l/Builder-3"},
        "geode::Grid": {"kind": "class", "link": "/l/Grid"},
    }
    member = cpp_ref.Member(
        kind="function",
        name="create",
        qualname="geode::Builder< 3 >::create",
        type="std::unique_ptr< Builder >",
        params=[cpp_ref.Param("Grid &", "grid")],
    )
    assert types_line([member], index, "/l/Builder-3") == ["Types: [`Grid`](/l/Grid)"]


def test_namespace_listings_have_no_types_paragraph():
    member = cpp_ref.Member(kind="function", name="f", qualname="geode::f", type="Grid")
    assert not any("Types" in part for part in cpp_ref._member_sections([member], 3, cpp_ref.Anchors(), types=False))
