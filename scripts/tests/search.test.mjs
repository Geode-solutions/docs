// Unit tests of .vitepress/search.mjs: npm test
import assert from "node:assert/strict";
import { test } from "node:test";

import { compareSearchResults, keepSearchQuery } from "../../.vitepress/search.mjs";

const item = (route, title) => ({ route, result: { meta: { title } } });
const RESULTS = [
  item("/reference/cpp/opengeode-inspector/BRepInspector.html", "BRepInspector"),
  item("/reference/cpp/opengeode-core/BRepBuilder.html", "BRepBuilder"),
  item("/guides/models.html#brep", "Models"),
  item("/reference/cpp/opengeode-core/BRep.html", "BRep"),
  item("/guides.html", "Guides"),
  item("/reference/python/opengeode-core/BRep.html", "BRep"),
];
const search = (query) => {
  assert.equal(keepSearchQuery(query), query);
  return RESULTS.toSorted(compareSearchResults).map((result) => result.route);
};

test("the exact titles come first, then the guides, then the order of Pagefind", () => {
  assert.deepEqual(search(" brep "), [
    "/reference/cpp/opengeode-core/BRep.html",
    "/reference/python/opengeode-core/BRep.html",
    "/guides/models.html#brep",
    "/guides.html",
    "/reference/cpp/opengeode-inspector/BRepInspector.html",
    "/reference/cpp/opengeode-core/BRepBuilder.html",
  ]);
});

test("the functions stand alone: the plugin copies their source into the client", () => {
  const compare = new Function(`return ${compareSearchResults}`)();
  new Function(`return ${keepSearchQuery}`)()("BRep");
  assert.equal(RESULTS.toSorted(compare)[0].result.meta.title, "BRep");
});
