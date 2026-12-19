// Check the internal links of a built site: VitePress checks that the page of a Markdown
// link exists, not that its #anchor does, nor the links written in raw HTML.
//
//     node scripts/check-anchors.mjs [.vitepress/dist]
//
// - Every `<a href>` of every HTML page of the site (assets/ and pagefind/ left out) that
//   names a file of the site must name an existing file: `/guides/files.html`,
//   `/reference/python/opengeode-core/BRep` (clean URL), `./other.html`, `/llms.txt`...
// - When it holds a fragment (`#id`, `/guides/files.html#id`...), the fragment must be an
//   `id` of the HTML page. A link to the Markdown source of a page (`/guides/files.md#id`)
//   is checked against the ids of its HTML page, else the `{#id}` and `id="id"` of the
//   source.
// - The targets of the redirects of `_redirects` (Netlify, copied from public/) too.
//
// Exits with 1 and lists the problems when there are some.
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

const SKIPPED_DIRS = new Set(["assets", "pagefind"]);
const ID_RE = /\sid="([^"]*)"/g;
const LINK_RE = /<a\b[^>]*?\shref="([^"]*)"/g;
const EXTERNAL_RE = /^(?:[a-z][a-z\d+.-]*:|\/\/)/i;
const ENTITIES = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'" };

function decodeEntities(text) {
  return text.replace(/&(#x[\da-f]+|#\d+|\w+);/gi, (entity, name) => {
    if (name[0] === "#") {
      const code =
        name[1] === "x" || name[1] === "X" ? parseInt(name.slice(2), 16) : Number(name.slice(1));
      return String.fromCodePoint(code);
    }
    return ENTITIES[name] ?? entity;
  });
}

function decode(text) {
  try {
    return decodeURIComponent(text);
  } catch {
    return text;
  }
}

function htmlFiles(dir, root = dir) {
  const files = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const file = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (!(dir === root && SKIPPED_DIRS.has(entry.name))) files.push(...htmlFiles(file, root));
    } else if (entry.name.endsWith(".html")) {
      files.push(file);
    }
  }
  return files;
}

// The file of the site a URL path names, as the server finds it: /a/ -> a/index.html,
// /a -> a.html (clean URLs), /a.html -> a.html
function fileOf(dist, pathname) {
  const relative = decode(pathname).replace(/^\//, "");
  if (relative === "" || relative.endsWith("/")) return path.join(dist, relative, "index.html");
  if (path.extname(relative)) return path.join(dist, relative);
  return path.join(dist, `${relative}.html`);
}

// Whether the Markdown source of a page declares an anchor
function hasMarkdownAnchor(markdown, anchor) {
  return markdown.includes(`{#${anchor}}`) || markdown.includes(`id="${anchor}"`);
}

// The problems of the internal links of a built site, and what was checked
export function checkAnchors(dist) {
  const files = htmlFiles(dist);
  const ids = new Map();
  const links = new Map();
  for (const file of files) {
    const html = fs.readFileSync(file, "utf-8");
    ids.set(file, new Set(Array.from(html.matchAll(ID_RE), ([, id]) => decodeEntities(id))));
    const found = new Set();
    for (const [, href] of html.matchAll(LINK_RE)) {
      const link = decodeEntities(href);
      if (link && !EXTERNAL_RE.test(link)) found.add(link);
    }
    if (found.size) links.set(file, found);
  }

  const existing = new Map();
  const exists = (file) => {
    if (!existing.has(file)) existing.set(file, fs.existsSync(file));
    return existing.get(file);
  };
  const sources = new Map();
  const hasAnchor = (target, anchor) => {
    if (target.endsWith(".html")) return ids.get(target)?.has(anchor) ?? false;
    const twin = target.replace(/\.md$/, ".html");
    if (twin !== target && ids.has(twin)) return ids.get(twin).has(anchor);
    if (!target.endsWith(".md")) return true; // another file: no ids to check
    if (!sources.has(target)) sources.set(target, fs.readFileSync(target, "utf-8"));
    return hasMarkdownAnchor(sources.get(target), anchor);
  };

  const problems = [];
  const counts = { anchors: 0, pages: 0, redirects: 0 };
  // A link of a page (page: its path in the site) or of _redirects
  const check = (where, page, href, file) => {
    const hash = href.indexOf("#");
    const fragment = hash < 0 ? "" : decode(href.slice(hash + 1));
    const address = hash < 0 ? href : href.slice(0, hash);
    const target = address ? fileOf(dist, new URL(address, `https://site/${page}`).pathname) : file;
    const name = path.relative(dist, target).split(path.sep).join("/");
    if (!exists(target)) return problems.push(`${where}: ${href}: ${name} does not exist`);
    if (!fragment) return;
    if (!hasAnchor(target, fragment))
      problems.push(`${where}: ${href}: no id "${fragment}" in ${name}`);
  };
  for (const [file, hrefs] of links) {
    const page = path.relative(dist, file).split(path.sep).join("/");
    for (const href of hrefs) {
      const hash = href.indexOf("#");
      counts[hash >= 0 && hash < href.length - 1 ? "anchors" : "pages"]++;
      check(page, page, href, file);
    }
  }
  const redirects = path.join(dist, "_redirects");
  if (fs.existsSync(redirects)) {
    for (const line of fs.readFileSync(redirects, "utf-8").split("\n")) {
      const [from, to] = line.trim().split(/\s+/);
      if (!from || from.startsWith("#") || !to?.startsWith("/")) continue;
      counts.redirects++;
      check(`_redirects ${from}`, "", to, null);
    }
  }
  return { problems, files: files.length, ...counts };
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  const dist = process.argv[2] || ".vitepress/dist";
  const start = performance.now();
  const { problems, files, anchors, pages, redirects } = checkAnchors(dist);
  const seconds = ((performance.now() - start) / 1000).toFixed(1);
  if (problems.length) {
    console.error(`${problems.length} broken internal link(s) in ${dist}:`);
    for (const problem of problems.slice(0, 50)) console.error(`- ${problem}`);
    if (problems.length > 50) console.error(`- ... and ${problems.length - 50} more`);
    process.exit(1);
  }
  console.log(
    `links of ${dist}: ${anchors} links with an anchor and ${pages} links to a page in ${files} ` +
      `pages, and ${redirects} redirects, resolve (${seconds}s)`,
  );
}
