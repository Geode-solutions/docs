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
  const { problems, pages, links } = checkAnchors(dist);
  assert.deepEqual(problems, [
    "reference/python/opengeode-core/BRep.html: /search?q=a&b=c#save: search.html does not exist",
  ]);
  assert.equal(pages, 5);
  assert.equal(links, 10);
});

test("links to missing anchors and pages are reported; external links, assets and Markdown are not checked", () => {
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
  const { problems, pages } = checkAnchors(dist);
  assert.equal(pages, 2);
  assert.deepEqual(problems, [
    'guides/files.html: #nowhere: no id "nowhere" in guides/files.html',
    'guides/files.html: /reference/python/opengeode-core/model.html#opengeode.BRep: no id "opengeode.BRep" in reference/python/opengeode-core/model.html',
    "guides/files.html: /reference/gone#x: reference/gone.html does not exist",
  ]);
});
