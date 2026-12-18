// Unit tests of scripts/check-anchors.mjs: npm test
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";

import { checkAnchors } from "../check-anchors.mjs";

// A built site: each file with its HTML
function makeDist(files) {
  const dist = fs.mkdtempSync(path.join(os.tmpdir(), "anchors-"));
  for (const [file, html] of Object.entries(files)) {
    fs.mkdirSync(path.dirname(path.join(dist, file)), { recursive: true });
    fs.writeFileSync(path.join(dist, file), html);
  }
  return dist;
}

const page = (body) => `<!DOCTYPE html><html><body><div id="VPContent">${body}</div></body></html>`;

test("links to existing anchors resolve, in every form of link", () => {
  const dist = makeDist({
    "index.html": page('<a href="#VPContent">Skip</a><a href="/guides/files.html#save">Save</a>'),
    "guides/files.html": page(
      '<h2 id="save" tabindex="-1">Save <a class="header-anchor" href="#save">​</a></h2>' +
        '<a href="./models.html#brep">BRep</a><a href="../reference/#install">Install</a>',
    ),
    "guides/models.html": page(
      '<h2 id="brep">BRep</h2><a href="/reference/python/opengeode-core/BRep#opengeode.BRep.__init__">init</a>',
    ),
    "reference/index.html": page(
      '<h2 id="install">Install</h2><a href="/reference/index.html#install">Self</a>',
    ),
    "reference/python/opengeode-core/BRep.html": page(
      '<h1 id="opengeode.BRep">BRep</h1><h3 id="opengeode.BRep.__init__">__init__</h3>' +
        '<a href="/guides/files#save">Save</a><a href="#%C3%A9t%C3%A9">été</a><h2 id="été">été</h2>' +
        '<a href="/search?q=a&amp;b=c#save">Query</a>',
    ),
  });
  // The query string does not change the page: /search.html does not exist
  const { problems, files, anchors, pages } = checkAnchors(dist);
  assert.deepEqual(problems, [
    "reference/python/opengeode-core/BRep.html: /search?q=a&b=c#save: search.html does not exist",
  ]);
  assert.equal(files, 5);
  assert.equal(anchors, 10);
  assert.equal(pages, 0);
});

test("links to missing anchors and pages are reported; external links and assets are not checked", () => {
  const dist = makeDist({
    "guides/files.html": page(
      '<a href="#nowhere">Here</a>' +
        '<a href="/reference/python/opengeode-core/model.html#opengeode.BRep">Old anchor</a>' +
        '<a href="/reference/gone#x">Gone</a>' +
        '<a href="https://example.com/#x">External</a><a href="mailto:a@b.c#x">Mail</a>' +
        '<a href="/llms.txt#x">Text</a><a href="/guides/files">No anchor</a>',
    ),
    "reference/python/opengeode-core/model.html": page(
      '<h2 id="opengeode.load_brep">load_brep</h2>',
    ),
    "llms.txt": "# Site\n",
    "assets/chunk.html": page('<a href="#broken">Not a page</a>'),
    "pagefind/ui.html": page('<a href="#broken">Not a page</a>'),
  });
  const { problems, files } = checkAnchors(dist);
  assert.equal(files, 2);
  assert.deepEqual(problems, [
    'guides/files.html: #nowhere: no id "nowhere" in guides/files.html',
    'guides/files.html: /reference/python/opengeode-core/model.html#opengeode.BRep: no id "opengeode.BRep" in reference/python/opengeode-core/model.html',
    "guides/files.html: /reference/gone#x: reference/gone.html does not exist",
  ]);
});

test("links without an anchor must name an existing file", () => {
  const dist = makeDist({
    "index.html": page(
      '<a href="/">Home</a><a href="/guides">Guides</a><a href="/guides/files.html">Files</a>' +
        '<a href="/reference/">Reference</a><a href="/llms.txt">llms</a><a href="#">Top</a>' +
        '<a href="/guides/gone.html">Gone</a><a href="/llms/gone.txt">Gone list</a>',
    ),
    "guides.html": page(""),
    "guides/files.html": page(""),
    "reference/index.html": page(""),
    "llms.txt": "# Site\n",
  });
  const { problems, pages } = checkAnchors(dist);
  assert.equal(pages, 8);
  assert.deepEqual(problems, [
    "index.html: /guides/gone.html: guides/gone.html does not exist",
    "index.html: /llms/gone.txt: llms/gone.txt does not exist",
  ]);
});

test("the anchors of links to Markdown sources are checked against their HTML page, else their source", () => {
  const dist = makeDist({
    "index.html": page(
      '<a href="/guides/files.md#save">Twin</a><a href="/guides/files.md#gone">Twin, no anchor</a>' +
        '<a href="/notes.md#kept">Source</a><a href="/notes.md#lost">Source, no anchor</a>',
    ),
    "guides/files.html": page('<h2 id="save">Save</h2>'),
    "guides/files.md": "## Save\n",
    "notes.md": "## Kept {#kept}\n",
  });
  assert.deepEqual(checkAnchors(dist).problems, [
    'index.html: /guides/files.md#gone: no id "gone" in guides/files.md',
    'index.html: /notes.md#lost: no id "lost" in notes.md',
  ]);
});

test("the targets of the redirects are checked", () => {
  const dist = makeDist({
    "guides/cpp-project.html": page('<h2 id="compile-from-the-sources">Compile</h2>'),
    _redirects:
      "# Old guides\n" +
      "/guides/compile /guides/cpp-project#compile-from-the-sources 301\n" +
      "/guides/old.html /guides/cpp-project.html#gone 301\n" +
      "/guides/moved /guides/moved-again 301\n" +
      "/external https://example.com/ 302\n",
  });
  const { problems, redirects } = checkAnchors(dist);
  assert.equal(redirects, 3);
  assert.deepEqual(problems, [
    '_redirects /guides/old.html: /guides/cpp-project.html#gone: no id "gone" in guides/cpp-project.html',
    "_redirects /guides/moved: /guides/moved-again: guides/moved-again.html does not exist",
  ]);
});
