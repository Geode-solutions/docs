// Unit tests of .vitepress/agents.mjs and scripts/check-agent-files.mjs: npm test
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";

import {
  languageOf,
  packageEntryDescription,
  packageOf,
  pageOfLink,
  referencedPackages,
  scopeOf,
  shortTitle,
  writeAgentFiles,
} from "../../.vitepress/agents.mjs";
import { checkAgentFiles } from "../check-agent-files.mjs";

test("pageOfLink gives the source page of a site link", () => {
  assert.equal(pageOfLink("/"), "index.md");
  assert.equal(pageOfLink("/reference/"), "reference/index.md");
  assert.equal(pageOfLink("/guides"), "guides.md");
  assert.equal(
    pageOfLink("/reference/cpp/opengeode-core/SurfaceMesh#geode.SurfaceMesh.create"),
    "reference/cpp/opengeode-core/SurfaceMesh.md",
  );
  assert.equal(pageOfLink("/reference/formats.html"), "reference/formats.md");
});

test("packageOf gives the package a reference page documents", () => {
  assert.equal(packageOf("reference/cpp/opengeode-core.md"), "opengeode-core");
  assert.equal(packageOf("reference/cpp/opengeode-core/SurfaceMesh.md"), "opengeode-core");
  assert.equal(packageOf("reference/python/opengeode-core/mesh.md"), "opengeode-core");
  assert.equal(packageOf("reference/python/opengeode-core/SurfaceMesh3D.md"), "opengeode-core");
  assert.equal(packageOf("reference/vease/client/DataResource.md"), "vease");
  assert.equal(packageOf("reference/vease/client.md"), "vease");
  assert.equal(packageOf("reference/vease/routes/data.md"), "vease");
  for (const page of [
    "reference/cpp/index.md",
    "reference/python/index.md",
    "reference/vease/index.md",
    "reference/formats.md",
    "guides/models.md",
  ]) {
    assert.equal(packageOf(page), null, page);
  }
});

test("languageOf gives the language of the list of a reference page", () => {
  assert.equal(languageOf("reference/cpp/opengeode-core/SurfaceMesh.md"), "cpp");
  assert.equal(languageOf("reference/python/opengeode-core.md"), "python");
  assert.equal(languageOf("reference/vease/client.md"), "python");
  assert.equal(languageOf("reference/vease/client/DataResource.md"), "python");
  assert.equal(languageOf("reference/vease/routes/data.md"), "http");
  assert.equal(languageOf("reference/vease/index.md"), null);
  assert.equal(languageOf("guides/models.md"), null);
});

test("referencedPackages gives the packages whose reference a page links to", () => {
  const markdown =
    "[a](/reference/python/opengeode-core/BRep) [b](/reference/cpp/opengeode-io) " +
    "[c](/reference/python/opengeode-core/basic#opengeode.load) [d](/reference/cpp/) " +
    "[e](/reference/vease/client) [f](/reference/formats)";
  assert.deepEqual(referencedPackages(markdown), ["opengeode-core", "opengeode-io", "vease"]);
  assert.deepEqual(referencedPackages("No link."), []);
});

test("scopeOf gives the enclosing scope of a qualified name", () => {
  assert.equal(scopeOf("geode::BRep::Range", "cpp"), "geode::BRep");
  assert.equal(scopeOf("geode::A< geode::B >", "cpp"), "geode");
  assert.equal(scopeOf("opengeode.BRep.nb_blocks", "python"), "opengeode.BRep");
  assert.equal(scopeOf("opengeode", "python"), "");
});

test("packageEntryDescription drops what the list of a package says", () => {
  assert.equal(
    packageEntryDescription("C++ class geode::BRep of opengeode-core 20.8.0: A model."),
    "geode::BRep: A model.",
  );
  assert.equal(
    packageEntryDescription("Python class opengeode.BRep of opengeode-core 20.8.0: A model."),
    "opengeode.BRep: A model.",
  );
  assert.equal(
    packageEntryDescription("Python class opengeode.Empty of opengeode-core 20.8.0."),
    "opengeode.Empty",
  );
  assert.equal(
    packageEntryDescription("Python API of opengeode-core 20.8.0."),
    "Python API of opengeode-core 20.8.0.",
  );
});

test("shortTitle drops what a title adds for the browser tab", () => {
  assert.equal(shortTitle("SurfaceMesh — C++ API (opengeode-core 20.8.0)"), "SurfaceMesh");
  assert.equal(shortTitle("Vease Python client (vease 4.4.0)"), "Vease Python client");
  assert.equal(shortTitle("Models (and meshes)"), "Models (and meshes)");
});

// A small site: hand-written pages, plus a generated reference when `reference` is true
function makeSite(reference) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "agents-"));
  const write = (file, text) => {
    fs.mkdirSync(path.dirname(path.join(root, file)), { recursive: true });
    fs.writeFileSync(path.join(root, file), text);
  };
  write("index.md", "---\nlayout: home\n---\n");
  write("guides/models.md", "# Models\n\nA [BRep](/reference/python/opengeode-core/BRep) is a model.\n");
  write("reference/index.md", "# Reference\n\nThe reference.\n");
  write("reference/vease/index.md", '---\ndescription: "Drive Vease."\n---\n\n# Vease\n');
  const pages = ["index.md", "guides/models.md", "reference/index.md", "reference/vease/index.md"];
  if (reference) {
    write(
      "reference/cpp/opengeode-core/SurfaceMesh.md",
      '---\ntitle: "SurfaceMesh — C++ API (opengeode-core 1.0.0)"\n' +
        'description: "C++ class geode::SurfaceMesh of opengeode-core 1.0.0: A surface."\n---\n\n' +
        "# SurfaceMesh {#geode.SurfaceMesh}\n\n### create {#geode.SurfaceMesh.create}\n",
    );
    write(
      "reference/python/opengeode-core.md",
      '---\ntitle: "OpenGeode — Python API (opengeode-core 1.0.0)"\n---\n\n# OpenGeode\n\n' +
        "Generated from opengeode-core 1.0.0: `pip install opengeode-core==1.0.0`, then `import opengeode`.\n\n" +
        "#### load_brep {#opengeode.load_brep}\n",
    );
    write(
      "reference/python/opengeode-core/BRep.md",
      '---\ntitle: "BRep — Python API (opengeode-core 1.0.0)"\n' +
        'description: "Python class opengeode.BRep of opengeode-core 1.0.0: A model."\n---\n\n' +
        "# BRep {#opengeode.BRep}\n\n### nb_blocks {#opengeode.BRep.nb_blocks}\n",
    );
    write(
      "reference/vease/client.md",
      '---\ntitle: "Vease Python client (vease 4.4.0)"\n---\n\n# Vease Python client\n',
    );
    pages.push(
      "reference/cpp/opengeode-core/SurfaceMesh.md",
      "reference/python/opengeode-core.md",
      "reference/python/opengeode-core/BRep.md",
      "reference/vease/client.md",
    );
    const brep = "/reference/python/opengeode-core/BRep";
    const link = "/reference/cpp/opengeode-core/SurfaceMesh";
    write(
      ".reference-cache/cpp-index.json",
      JSON.stringify({
        "geode::SurfaceMesh": {
          name: "SurfaceMesh",
          kind: "class",
          package: "opengeode-core",
          link,
        },
        "geode::SurfaceMesh::create": {
          name: "create",
          kind: "function",
          package: "opengeode-core",
          link: `${link}#geode.SurfaceMesh.create`,
        },
      }),
    );
    write(
      ".reference-cache/python-index.json",
      JSON.stringify({
        "opengeode.load_brep": {
          name: "load_brep",
          kind: "function",
          package: "opengeode-core",
          link: "/reference/python/opengeode-core#opengeode.load_brep",
        },
        // A class page: the class is the page, its members are anchors of it
        "opengeode.BRep": { name: "BRep", kind: "class", package: "opengeode-core", link: brep },
        "opengeode.BRep.nb_blocks": {
          name: "nb_blocks",
          kind: "method",
          package: "opengeode-core",
          link: `${brep}#opengeode.BRep.nb_blocks`,
        },
      }),
    );
    write(
      ".reference-cache/versions.lock.json",
      JSON.stringify({ packages: { "opengeode-core": "1.0.0", vease: "4.4.0" } }),
    );
  }
  const outDir = path.join(root, "dist");
  fs.mkdirSync(outDir);
  // Written by VitePress (sitemap) and copied from public/ (robots.txt)
  fs.writeFileSync(path.join(outDir, "sitemap.xml"), "<urlset/>");
  fs.writeFileSync(path.join(outDir, "robots.txt"), "User-agent: *\n");
  const sidebar = {
    "/reference/": [
      {
        text: "Vease",
        items: [
          { text: "Overview", link: "/reference/vease/" },
          { text: "Python client", link: "/reference/vease/client" },
        ],
      },
    ],
  };
  const siteConfig = {
    root,
    srcDir: root,
    outDir,
    pages,
    site: { title: "Geode-solutions", themeConfig: { sidebar } },
  };
  return { siteConfig, outDir, read: (file) => fs.readFileSync(path.join(outDir, file), "utf-8") };
}

test("with the reference: twins, llms files and symbols that all resolve", async () => {
  const { siteConfig, outDir, read } = makeSite(true);
  await writeAgentFiles(siteConfig);
  assert.deepEqual(checkAgentFiles(outDir), []);
  assert.equal(read("guides/models.md"), "# Models\n\nA [BRep](/reference/python/opengeode-core/BRep) is a model.\n");
  const symbols = JSON.parse(read("symbols.json")).symbols;
  // Class members are on their class page, not in symbols.json
  assert.deepEqual(Object.keys(symbols), [
    "geode::SurfaceMesh",
    "opengeode.BRep",
    "opengeode.load_brep",
  ]);
  assert.equal(symbols["opengeode.load_brep"].language, "python");
  assert.equal(symbols["opengeode.BRep"].url, "/reference/python/opengeode-core/BRep");
  const llms = read("llms.txt");
  assert.match(llms, /\[\/symbols\.json\]\(\/symbols\.json\)/);
  assert.match(llms, /- \[Vease Python client\]\(\/reference\/vease\/client\.md\)/);
  // The index of a package: install line, lists of pages by language, guides
  const core = read("llms/opengeode-core.txt");
  assert.match(core, /pip install opengeode-core==1\.0\.0/);
  assert.match(core, /- \[C\+\+ API\]\(\/llms\/opengeode-core\/cpp\.txt\): 1 page, from \[SurfaceMesh\]/);
  assert.match(
    core,
    /- \[Python API\]\(\/llms\/opengeode-core\/python\.txt\): 2 pages, from \[OpenGeode\]\(\/reference\/python\/opengeode-core\.md\)/,
  );
  assert.match(core, /## Guides\n\n- \[Models\]\(\/guides\/models\.md\)/);
  assert.doesNotMatch(core, /SurfaceMesh\.md\): geode::SurfaceMesh/);
  // The lists of pages, by language
  assert.match(
    read("llms/opengeode-core/python.txt"),
    /- \[BRep\]\(\/reference\/python\/opengeode-core\/BRep\.md\): opengeode\.BRep: A model\./,
  );
  assert.match(
    read("llms/opengeode-core/cpp.txt"),
    /- \[SurfaceMesh\]\(\/reference\/cpp\/opengeode-core\/SurfaceMesh\.md\): geode::SurfaceMesh: A surface\./,
  );
  assert.ok(!fs.existsSync(path.join(outDir, "llms/opengeode-core/http.txt")));
  // Vease: the hand-written overview in its index, the client in its Python list
  const vease = read("llms/vease.txt");
  assert.match(vease, /## Overview\n\n- \[Vease\]\(\/reference\/vease\/index\.md\): Drive Vease\./);
  assert.match(vease, /- \[Python API\]\(\/llms\/vease\/python\.txt\): 1 page/);
  assert.match(read("llms/vease/python.txt"), /- \[Vease Python client\]\(\/reference\/vease\/client\.md\)/);
  assert.match(read("llms.txt"), /- \[opengeode-core 1\.0\.0\]\(\/llms\/opengeode-core\.txt\)/);
});

test("without the reference: hand-written pages only, no symbols.json", async () => {
  const { siteConfig, outDir, read } = makeSite(false);
  await writeAgentFiles(siteConfig);
  assert.deepEqual(checkAgentFiles(outDir), []);
  assert.ok(!fs.existsSync(path.join(outDir, "symbols.json")));
  assert.ok(!fs.existsSync(path.join(outDir, "llms")));
  assert.doesNotMatch(read("llms.txt"), /symbols\.json/);
  assert.match(read("llms.txt"), /\[Vease\]\(\/reference\/vease\/index\.md\): Drive Vease\./);
});

test("checkAgentFiles reports dead links, missing pages and missing anchors", async () => {
  const { siteConfig, outDir } = makeSite(true);
  await writeAgentFiles(siteConfig);
  fs.appendFileSync(path.join(outDir, "llms.txt"), "\n- [Gone](/reference/gone.md)\n");
  fs.appendFileSync(path.join(outDir, "llms/opengeode-core/python.txt"), "\n- [Gone](/reference/python/gone.md)\n");
  fs.writeFileSync(
    path.join(outDir, "symbols.json"),
    JSON.stringify({
      symbols: {
        "geode::Gone": { url: "/reference/cpp/gone" },
        "geode::SurfaceMesh::nope": {
          url: "/reference/cpp/opengeode-core/SurfaceMesh#geode.SurfaceMesh.nope",
        },
      },
    }),
  );
  fs.rmSync(path.join(outDir, "robots.txt"));
  assert.deepEqual(checkAgentFiles(outDir), [
    "robots.txt: missing",
    "llms.txt: /reference/gone.md does not exist",
    "llms/opengeode-core/python.txt: /reference/python/gone.md does not exist",
    "symbols.json: geode::Gone: /reference/cpp/gone.md does not exist",
    "symbols.json: geode::SurfaceMesh::nope: no anchor #geode.SurfaceMesh.nope in /reference/cpp/opengeode-core/SurfaceMesh.md",
  ]);
});
