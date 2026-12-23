// The order of the search results. Pagefind ranks a class page below the many short pages
// that repeat its name in theirs (BRep below BRepInspector), and its ranking weights do not
// make up for it: the pages titled exactly as the query come first, then the guides, then
// the other pages, each group in the order of Pagefind.
//
// vitepress-plugin-pagefind copies the source of these functions into the client bundle:
// each one must stand alone, without any name of this module. Its sort option does not get
// the query, so customSearchQuery, called with it before each search, keeps it on window.

export function keepSearchQuery(input) {
  globalThis.geodeSearchQuery = input;
  return input;
}

export function compareSearchResults(a, b) {
  const query = (globalThis.geodeSearchQuery ?? "").trim().toLowerCase();
  const rank = (item) => {
    if ((item.result.meta.title ?? "").trim().toLowerCase() === query) return 0;
    return /^\/guides\b/u.test(item.route) ? 1 : 2;
  };
  return rank(a) - rank(b);
}
