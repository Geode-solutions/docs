// Check the machine-readable files of a built site (see .vitepress/agents.mjs):
//
//     node scripts/check-agent-files.mjs [.vitepress/dist]
//
// - llms.txt, sitemap.xml and robots.txt exist;
// - every site link `](/...)` of llms.txt, llms/<package>.txt and
//   llms/<package>/<language>.txt names a file of the site;
// - every URL of symbols.json, when there is one, has its Markdown source (<path>.md), and
//   that source has the anchor of the URL.
//
// Exits with 1 and lists the problems when there are some.
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

const REQUIRED = ["llms.txt", "sitemap.xml", "robots.txt"];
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

  const symbolsFile = path.join(dist, "symbols.json");
  if (fs.existsSync(symbolsFile)) {
    const { symbols } = JSON.parse(fs.readFileSync(symbolsFile, "utf-8"));
    const sources = new Map();
    for (const [name, { url }] of Object.entries(symbols)) {
      const [page, anchor] = url.split("#");
      const markdown = fileOf(dist, `${page}.md`);
      if (!sources.has(markdown)) {
        sources.set(markdown, fs.existsSync(markdown) ? fs.readFileSync(markdown, "utf-8") : null);
      }
      const source = sources.get(markdown);
      if (source === null) problems.push(`symbols.json: ${name}: ${page}.md does not exist`);
      else if (anchor && !hasAnchor(source, anchor)) {
        problems.push(`symbols.json: ${name}: no anchor #${anchor} in ${page}.md`);
      }
    }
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
  const size = largest ? `; largest llms file: ${largest[0]}, ${(largest[1] / 1024).toFixed(1)} KiB` : "";
  console.log(`agent files of ${dist}: every link and symbol URL resolves${size}`);
}
