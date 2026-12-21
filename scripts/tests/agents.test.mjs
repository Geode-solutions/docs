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
  sortPackageList,
  shortTitle,
  veaseOverviewPages,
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
    "reference/vease/agents.md",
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

test("veaseOverviewPages gives the hand-written Vease pages, the overview first", () => {
  const pages = [
    "reference/vease/agents.md",
    "reference/vease/client.md",
    "reference/vease/index.md",
    "reference/vease/routes/data.md",
    "reference/formats.md",
  ];
  assert.deepEqual(veaseOverviewPages(pages), [
    "reference/vease/index.md",
    "reference/vease/agents.md",
  ]);
  assert.deepEqual(veaseOverviewPages(["reference/vease/client.md"]), []);
});

test("referencedPackages gives the packages whose reference a page links to", () => {
  const markdown =
    "[a](/reference/python/opengeode-core/BRep) [b](/reference/cpp/opengeode-io) " +
    "[c](/reference/python/opengeode-core/basic#opengeode.load) [d](/reference/cpp/) " +
    "[e](/reference/vease/client) [f](/reference/formats)";
  assert.deepEqual(referencedPackages(markdown), ["opengeode-core", "opengeode-io", "vease"]);
  assert.deepEqual(referencedPackages("No link."), []);
});

test("sortPackageList puts the package page first, then the modules, then the classes", () => {
  const descriptions = {
    "reference/python/p/A.md": "Python class p.A of p 1.0: A.",
    "reference/python/p/mesh.md": "Python API of the mesh submodule of p 1.0 (import p).",
    "reference/python/p.md": "Python API of p 1.0 (import p).",
    "reference/python/p/B.md": "Python class p.B of p 1.0.",
    "reference/cpp/p/namespace-geode.md": "The C++ free functions...",
    "reference/cpp/p/C.md": "C++ struct geode::C of p 1.0.",
    "reference/vease/client/D.md": "Python class vease.D of vease 1.0.",
    "reference/vease/client.md": "Python API of vease 1.0 (import vease).",
  };
  const sorted = sortPackageList(Object.keys(descriptions), (page) => descriptions[page]);
  assert.deepEqual(sorted, [
    "reference/python/p.md",
    "reference/vease/client.md",
    "reference/python/p/mesh.md",
    "reference/cpp/p/namespace-geode.md",
    "reference/python/p/A.md",
    "reference/python/p/B.md",
    "reference/cpp/p/C.md",
    "reference/vease/client/D.md",
  ]);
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
  write(
    "guides/models.md",
    "# Models\n\nA [BRep](/reference/python/opengeode-core/BRep) is a model.\n",
  );
  write("reference/index.md", "# Reference\n\nThe reference.\n");
  write("reference/vease/index.md", '---\ndescription: "Drive Vease."\n---\n\n# Vease\n');
  write(
    "reference/vease/agents.md",
    '---\ndescription: "Drive Vease from an AI agent."\n---\n\n# AI agents\n',
  );
  const pages = [
    "index.md",
    "guides/models.md",
    "reference/index.md",
    "reference/vease/agents.md",
    "reference/vease/index.md",
  ];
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
      "reference/python/opengeode-core/model.md",
      '---\ntitle: "OpenGeode model — Python API (opengeode-core 1.0.0)"\n' +
        'description: "Python API of the model submodule of opengeode-core 1.0.0 (import opengeode)."\n---\n\n# OpenGeode: model\n',
    );
    write(
      "reference/python/opengeode-core/BRep.md",
      '---\ntitle: "BRep — Python API (opengeode-core 1.0.0)"\n' +
        'description: "Python class opengeode.BRep of opengeode-core 1.0.0: A model."\n---\n\n' +
        "# BRep {#opengeode.BRep}\n\n### nb_blocks {#opengeode.BRep.nb_blocks}\n\n" +
        "## Inherited members {#inherited-members}\n",
    );
    write(
      "reference/vease/client.md",
      '---\ntitle: "Vease Python client (vease 4.4.0)"\n---\n\n# Vease Python client\n',
    );
    pages.push(
      "reference/cpp/opengeode-core/SurfaceMesh.md",
      "reference/python/opengeode-core.md",
      "reference/python/opengeode-core/BRep.md",
      "reference/python/opengeode-core/model.md",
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
        "opengeode.Corners3D": {
          name: "Corners3D",
          kind: "class",
          package: "opengeode-core",
          link: "/reference/python/opengeode-core/Corners3D",
        },
      }),
    );
    // BRep gets nb_corners from Corners3D, and create from geode::SurfaceMesh (in the
    // fixture's terms); a member of a class left out of the build is dropped
    write(
      "reference/python/opengeode-core/Corners3D.md",
      '---\ntitle: "Corners3D — Python API (opengeode-core 1.0.0)"\n' +
        'description: "Python class opengeode.Corners3D of opengeode-core 1.0.0: Corners."\n---\n\n' +
        "# Corners3D {#opengeode.Corners3D}\n\n### nb_corners {#opengeode.Corners3D.nb_corners}\n",
    );
    pages.push("reference/python/opengeode-core/Corners3D.md");
    write(
      ".reference-cache/python-inherited.json",
      JSON.stringify({
        "opengeode.BRep.nb_corners": {
          name: "nb_corners",
          kind: "method",
          package: "opengeode-core",
          link: "/reference/python/opengeode-core/Corners3D#opengeode.Corners3D.nb_corners",
          inherited_from: "opengeode.Corners3D",
        },
        "opengeode.Gone.nb_corners": {
          name: "nb_corners",
          kind: "method",
          package: "opengeode-core",
          link: "/reference/python/opengeode-core/Corners3D#opengeode.Corners3D.nb_corners",
          inherited_from: "opengeode.Corners3D",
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
        text: "Python API",
        items: [
          {
            text: "Open source",
            items: [{ text: "OpenGeode", link: "/reference/python/opengeode-core" }],
          },
        ],
      },
      {
        text: "Vease",
        items: [
          { text: "Overview", link: "/reference/vease/" },
          { text: "AI agents", link: "/reference/vease/agents" },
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
  assert.equal(
    read("guides/models.md"),
    "# Models\n\nA [BRep](/reference/python/opengeode-core/BRep) is a model.\n",
  );
  const symbols = JSON.parse(read("symbols.json")).symbols;
  // Class members are on their class page, not in symbols.json
  assert.deepEqual(Object.keys(symbols), [
    "geode::SurfaceMesh",
    "opengeode.BRep",
    "opengeode.Corners3D",
    "opengeode.load_brep",
  ]);
  // The inherited members, by their name on the class, in a file of their own
  const symbolsFile = JSON.parse(read("symbols.json"));
  assert.equal(symbolsFile.inherited, "/symbols-inherited.json");
  assert.match(symbolsFile.description, /symbols-inherited\.json/);
  assert.deepEqual(JSON.parse(read("symbols-inherited.json")).symbols, {
    "opengeode.BRep.nb_corners": {
      language: "python",
      kind: "method",
      package: "opengeode-core",
      url: "/reference/python/opengeode-core/Corners3D#opengeode.Corners3D.nb_corners",
      inherited_from: "opengeode.Corners3D",
    },
  });
  assert.equal(
    read("symbols-inherited.json")
      .split("\n")
      .filter((line) => line.startsWith('"opengeode.')).length,
    1,
  );
  assert.match(read("llms.txt"), /\[\/symbols-inherited\.json\]\(\/symbols-inherited\.json\)/);
  assert.match(read("llms.txt"), /- \[Inherited members\]\(\/symbols-inherited\.json\): 1 members/);
  assert.equal(symbols["opengeode.load_brep"].language, "python");
  assert.equal(symbols["opengeode.BRep"].url, "/reference/python/opengeode-core/BRep");
  const llms = read("llms.txt");
  assert.match(llms, /\[\/symbols\.json\]\(\/symbols\.json\)/);
  assert.match(llms, /- \[Vease Python client\]\(\/reference\/vease\/client\.md\)/);
  // The index of a package: install line, lists of pages by language, guides
  const core = read("llms/opengeode-core.txt");
  assert.match(core, /pip install opengeode-core==1\.0\.0/);
  assert.match(
    core,
    /- \[C\+\+ API\]\(\/llms\/opengeode-core\/cpp\.txt\): 1 page, starting at \[SurfaceMesh\]/,
  );
  assert.match(
    core,
    /- \[Python API\]\(\/llms\/opengeode-core\/python\.txt\): 4 pages, starting at \[OpenGeode\]\(\/reference\/python\/opengeode-core\.md\)/,
  );
  assert.match(core, /## Guides\n\n- \[Models\]\(\/guides\/models\.md\)/);
  assert.doesNotMatch(core, /SurfaceMesh\.md\): geode::SurfaceMesh/);
  // The lists of pages, by language: the package page, the modules, then the classes,
  // with the install line of the language only
  const python = read("llms/opengeode-core/python.txt");
  assert.match(
    python,
    /- \[BRep\]\(\/reference\/python\/opengeode-core\/BRep\.md\): opengeode\.BRep: A model\./,
  );
  const order = ["opengeode-core.md", "opengeode-core/model.md", "opengeode-core/BRep.md"];
  const positions = order.map((page) => python.indexOf(`(/reference/python/${page})`));
  assert.ok(
    positions.every((position, i) => position > 0 && (i === 0 || position > positions[i - 1])),
    positions,
  );
  assert.match(
    python,
    /> The Python API pages of opengeode-core 1\.0\.0\. Python: `pip install opengeode-core==1\.0\.0`/,
  );
  assert.doesNotMatch(python, /C\+\+: the public headers/);
  assert.doesNotMatch(read("llms/opengeode-core/cpp.txt"), /pip install/);
  assert.match(
    read("llms/opengeode-core/cpp.txt"),
    /- \[SurfaceMesh\]\(\/reference\/cpp\/opengeode-core\/SurfaceMesh\.md\): geode::SurfaceMesh: A surface\./,
  );
  assert.ok(!fs.existsSync(path.join(outDir, "llms/opengeode-core/http.txt")));
  // Vease: the hand-written overview and AI agents pages in its index, the client in its
  // Python list
  const vease = read("llms/vease.txt");
  assert.match(
    vease,
    /## Overview\n\n- \[Vease\]\(\/reference\/vease\/index\.md\): Drive Vease\.\n- \[AI agents\]\(\/reference\/vease\/agents\.md\): Drive Vease from an AI agent\.\n/,
  );
  // llms.txt: the hand-written Vease pages, then the client
  assert.match(
    llms,
    /## Reference: Vease\n\n- \[Vease\]\(\/reference\/vease\/index\.md\): Drive Vease\.\n- \[AI agents\]\(\/reference\/vease\/agents\.md\): .*\n\n## Reference: Vease client\n\n- \[Vease Python client\]/,
  );
  assert.match(vease, /- \[Python API\]\(\/llms\/vease\/python\.txt\): 1 page/);
  assert.match(
    read("llms/vease/python.txt"),
    /- \[Vease Python client\]\(\/reference\/vease\/client\.md\)/,
  );
  assert.match(read("llms.txt"), /- \[opengeode-core 1\.0\.0\]\(\/llms\/opengeode-core\.txt\)/);
  // The package pages of the Python and C++ sections link to their language list
  assert.match(
    read("llms.txt"),
    /- \[OpenGeode\]\(\/reference\/python\/opengeode-core\.md\): .*all its pages in \[\/llms\/opengeode-core\/python\.txt\]/,
  );
});

test("without the reference: hand-written pages only, no symbols.json", async () => {
  const { siteConfig, outDir, read } = makeSite(false);
  await writeAgentFiles(siteConfig);
  assert.deepEqual(checkAgentFiles(outDir), []);
  assert.ok(!fs.existsSync(path.join(outDir, "symbols.json")));
  assert.ok(!fs.existsSync(path.join(outDir, "symbols-inherited.json")));
  assert.ok(!fs.existsSync(path.join(outDir, "llms")));
  assert.doesNotMatch(read("llms.txt"), /symbols\.json/);
  assert.match(read("llms.txt"), /\[Vease\]\(\/reference\/vease\/index\.md\): Drive Vease\./);
  assert.match(read("llms.txt"), /\[AI agents\]\(\/reference\/vease\/agents\.md\)/);
});

test("checkAgentFiles reports dead links, missing pages and missing anchors", async () => {
  const { siteConfig, outDir } = makeSite(true);
  await writeAgentFiles(siteConfig);
  fs.appendFileSync(path.join(outDir, "llms.txt"), "\n- [Gone](/reference/gone.md)\n");
  fs.appendFileSync(
    path.join(outDir, "llms/opengeode-core/python.txt"),
    "\n- [Gone](/reference/python/gone.md)\n",
  );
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
    // The symbols.json written above names neither the inherited members nor their classes
    "symbols.json: does not name /symbols-inherited.json as its inherited members",
    "symbols-inherited.json: opengeode.BRep.nb_corners: its class is not in symbols.json",
    "symbols-inherited.json: opengeode.BRep.nb_corners: opengeode.Corners3D is not in symbols.json",
  ]);
});

test("checkAgentFiles checks the inherited members", async () => {
  const { siteConfig, outDir } = makeSite(true);
  await writeAgentFiles(siteConfig);
  const file = path.join(outDir, "symbols-inherited.json");
  const inherited = JSON.parse(fs.readFileSync(file, "utf-8"));
  const member = inherited.symbols["opengeode.BRep.nb_corners"];
  inherited.symbols = {
    "opengeode.BRep.nope": {
      ...member,
      url: `${member.url.split("#")[0]}#opengeode.Corners3D.nope`,
    },
    "opengeode.Lost.nb_corners": member,
    "opengeode.BRep.elsewhere": { ...member, url: "/reference/python/opengeode-core/BRep" },
    "opengeode.BRep.orphan": { ...member, inherited_from: "opengeode.Gone" },
  };
  fs.writeFileSync(file, JSON.stringify(inherited));
  assert.deepEqual(checkAgentFiles(outDir), [
    "symbols-inherited.json: opengeode.BRep.nope: no anchor #opengeode.Corners3D.nope in /reference/python/opengeode-core/Corners3D.md",
    "symbols-inherited.json: opengeode.Lost.nb_corners: its class is not in symbols.json",
    "symbols-inherited.json: opengeode.BRep.elsewhere: /reference/python/opengeode-core/BRep is not on the page of opengeode.Corners3D",
    "symbols-inherited.json: opengeode.BRep.orphan: opengeode.Gone is not in symbols.json",
  ]);
  // Class pages that list inherited members, but no member of their language
  fs.writeFileSync(file, JSON.stringify({ ...inherited, symbols: {} }));
  assert.deepEqual(checkAgentFiles(outDir), [
    "symbols-inherited.json: no python member, though 1 python class pages list inherited members: " +
      "regenerate the reference (npm run reference -- --force)",
  ]);
  fs.rmSync(file);
  assert.deepEqual(checkAgentFiles(outDir), [
    "llms.txt: /symbols-inherited.json does not exist",
    "llms.txt: /symbols-inherited.json does not exist",
    "symbols.json: its inherited members, /symbols-inherited.json, do not exist",
    "symbols-inherited.json: no python member, though 1 python class pages list inherited members: " +
      "regenerate the reference (npm run reference -- --force)",
  ]);
});
