// Check the machine-readable files of a built site (see .vitepress/agents.mjs):
//
//     node scripts/check-agent-files.mjs [.vitepress/dist]
//
// - llms.txt, sitemap.xml and robots.txt exist;
// - every site link `](/...)` of llms.txt, llms/<package>.txt and
//   llms/<package>/<language>.txt names a file of the site;
// - every URL of symbols.json, when there is one, has its Markdown source (<path>.md), and
//   that source has the anchor of the URL;
// - the same of symbols-inherited.json, which symbols.json then names (its `inherited`),
//   and each of its members is a member of a class of symbols.json, inherited from
//   another class of symbols.json (inherited_from) on whose page its URL is;
// - a language (cpp, python) whose class pages have an Inherited members section has
//   entries in symbols-inherited.json.
//
// Exits with 1 and lists the problems when there are some.
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

import { INHERITED_SYMBOLS, scopeOf } from "../.vitepress/agents.mjs";

const REQUIRED = ["llms.txt", "sitemap.xml", "robots.txt"];
const INHERITED_ANCHOR = "inherited-members";
const LINK_RE = /\]\((\/[^)\s]*)\)/g;

// The file of the site a link path names: /a/b.md -> a/b.md, /reference/ -> reference/index.html
function fileOf(dist, link) {
  const relative = decodeURI(link.split("#")[0]).replace(/^\//, "");
  if (relative === "" || relative.endsWith("/")) return path.join(dist, relative, "index.html");
  return path.join(dist, relative);
}

function hasAnchor(markdown, anchor) {
  return markdown.includes(`{#${anchor}}`) || markdown.includes(`id="${anchor}"`);
}

// llms.txt and the files under llms/, as paths of the site
export function llmsFiles(dist) {
  const llmsDir = path.join(dist, "llms");
  const nested = fs.existsSync(llmsDir)
    ? fs
        .readdirSync(llmsDir, { recursive: true })
        .filter((name) => name.endsWith(".txt"))
        .map((name) => `llms/${name.split(path.sep).join("/")}`)
        .sort()
    : [];
  return [...(fs.existsSync(path.join(dist, "llms.txt")) ? ["llms.txt"] : []), ...nested];
}

export function checkAgentFiles(dist) {
  const problems = [];
  for (const name of REQUIRED) {
    if (!fs.existsSync(path.join(dist, name))) problems.push(`${name}: missing`);
  }

  const lists = llmsFiles(dist);
  for (const list of lists) {
    const file = path.join(dist, list);
    if (!fs.existsSync(file)) continue;
    for (const [, link] of fs.readFileSync(file, "utf-8").matchAll(LINK_RE)) {
      if (!fs.existsSync(fileOf(dist, link))) problems.push(`${list}: ${link} does not exist`);
    }
  }

  // Every URL of a symbol file names a page of the site, and its anchor an id of that page
  const sources = new Map();
  const checkUrls = (file, symbols) => {
    for (const [name, { url }] of Object.entries(symbols)) {
      const [page, anchor] = url.split("#");
      const markdown = fileOf(dist, `${page}.md`);
      if (!sources.has(markdown)) {
        sources.set(markdown, fs.existsSync(markdown) ? fs.readFileSync(markdown, "utf-8") : null);
      }
      const source = sources.get(markdown);
      if (source === null) problems.push(`${file}: ${name}: ${page}.md does not exist`);
      else if (anchor && !hasAnchor(source, anchor)) {
        problems.push(`${file}: ${name}: no anchor #${anchor} in ${page}.md`);
      }
    }
  };

  const symbolsFile = path.join(dist, "symbols.json");
  const inheritedFile = path.join(dist, INHERITED_SYMBOLS);
  if (fs.existsSync(symbolsFile)) {
    const { symbols, inherited: inheritedUrl } = JSON.parse(fs.readFileSync(symbolsFile, "utf-8"));
    checkUrls("symbols.json", symbols);
    if (inheritedUrl && !fs.existsSync(fileOf(dist, inheritedUrl))) {
      problems.push(`symbols.json: its inherited members, ${inheritedUrl}, do not exist`);
    }
    const inherited = fs.existsSync(inheritedFile)
      ? JSON.parse(fs.readFileSync(inheritedFile, "utf-8")).symbols
      : {};
    // A language whose class pages list inherited members has inherited entries: none
    // means a stale or emptied .reference-cache/<language>-inherited.json
    for (const language of ["cpp", "python"]) {
      const listing = Object.values(symbols).filter(
        (symbol) =>
          symbol.language === language &&
          !symbol.url.includes("#") &&
          sources.get(fileOf(dist, `${symbol.url}.md`))?.includes(`{#${INHERITED_ANCHOR}}`),
      ).length;
      const entries = Object.values(inherited).filter(
        (member) => member.language === language,
      ).length;
      if (listing && !entries) {
        problems.push(
          `${INHERITED_SYMBOLS}: no ${language} member, though ${listing} ${language} class pages ` +
            `list inherited members: regenerate the reference (npm run reference -- --force)`,
        );
      }
    }
    if (fs.existsSync(inheritedFile)) {
      if (inheritedUrl !== `/${INHERITED_SYMBOLS}`) {
        problems.push(`symbols.json: does not name /${INHERITED_SYMBOLS} as its inherited members`);
      }
      checkUrls(INHERITED_SYMBOLS, inherited);
      for (const [name, member] of Object.entries(inherited)) {
        const owner = symbols[scopeOf(name, member.language)];
        const base = symbols[member.inherited_from];
        if (!owner)
          problems.push(`${INHERITED_SYMBOLS}: ${name}: its class is not in symbols.json`);
        if (!base) {
          problems.push(
            `${INHERITED_SYMBOLS}: ${name}: ${member.inherited_from} is not in symbols.json`,
          );
        } else if (base.url.split("#")[0] !== member.url.split("#")[0]) {
          problems.push(
            `${INHERITED_SYMBOLS}: ${name}: ${member.url} is not on the page of ${member.inherited_from}`,
          );
        }
      }
    }
  } else if (fs.existsSync(inheritedFile)) {
    problems.push(`${INHERITED_SYMBOLS}: there is no symbols.json`);
  }
  return problems;
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  const dist = process.argv[2] || ".vitepress/dist";
  const problems = checkAgentFiles(dist);
  if (problems.length) {
    console.error(`${problems.length} problem(s) in the agent files of ${dist}:`);
    for (const problem of problems.slice(0, 50)) console.error(`- ${problem}`);
    process.exit(1);
  }
  const [largest] = llmsFiles(dist)
    .map((list) => [list, fs.statSync(path.join(dist, list)).size])
    .sort((a, b) => b[1] - a[1]);
  const size = largest
    ? `; largest llms file: ${largest[0]}, ${(largest[1] / 1024).toFixed(1)} KiB`
    : "";
  console.log(`agent files of ${dist}: every link and symbol URL resolves${size}`);
}
