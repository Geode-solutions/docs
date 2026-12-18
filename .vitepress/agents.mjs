// The machine-readable entry points of the site, written into the built site at the end of
// `vitepress build` (buildEnd), for AI agents and other programs:
//
// - /<page>.md: the Markdown source of every page, next to its HTML (/<page>.html);
// - /llms.txt: the sections of the site and their pages, the documented package versions,
//   in the llms.txt format (https://llmstxt.org);
// - /llms/<package>.txt: every page of a documented package, with its description;
// - /symbols.json: qualified C++ and Python name -> language, kind, package and page URL.
//
// The site build needs the generated reference (`npm run reference`): hand-written pages link
// to generated ones. This module still runs without the reference pages and indexes: the
// files then list the hand-written pages only, and there is no symbols.json.
// scripts/check-agent-files.mjs checks the links of the files in the built site.
import fs from "node:fs";
import path from "node:path";

const CACHE_DIR = ".reference-cache";
const CPP_INDEX = "cpp-index.json";
const PYTHON_INDEX = "python-index.json";
const VERSIONS_LOCK = "versions.lock.json";
const DESCRIPTION_LENGTH = 200;

// --- Markdown sources -----------------------------------------------------------------

function frontMatter(source) {
  const found = source.match(/^---\r?\n([\s\S]*?)\r?\n---\r?\n/);
  if (!found) return { data: {}, body: source };
  const data = {};
  for (const line of found[1].split(/\r?\n/)) {
    const entry = line.match(/^([A-Za-z_][\w-]*):\s*(.*)$/);
    if (!entry || !entry[2]) continue;
    let value = entry[2].trim();
    if (value.startsWith('"')) {
      try {
        value = JSON.parse(value);
      } catch {
        value = value.slice(1, -1);
      }
    } else if (value.startsWith("'") && value.endsWith("'")) {
      value = value.slice(1, -1).replaceAll("''", "'");
    }
    data[entry[1]] = value;
  }
  return { data, body: source.slice(found[0].length) };
}

// Markdown inline text as plain text: links as their text, no code, emphasis or HTML
function plain(text) {
  return text
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/<[^>]+>/g, "")
    .replace(/\{#[^}]*\}/g, "")
    .replace(/[`*]/g, "")
    .replace(/\\([\\`*_{}[\]()#+\-.!<>|])/g, "$1")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&amp;/g, "&")
    .replace(/\s+/g, " ")
    .trim();
}

function shorten(text, limit = DESCRIPTION_LENGTH) {
  if (text.length <= limit) return text;
  const cut = text.slice(0, limit);
  return `${cut.slice(0, cut.lastIndexOf(" ")).replace(/[,;:]$/, "")}…`;
}

// The title and description of a page: its front matter, else its first heading and its
// first prose paragraph
function pageInfo(source, fallbackTitle) {
  const { data, body } = frontMatter(source);
  const prose = body.replace(/^(```|~~~)[^\n]*\n[\s\S]*?^\1\s*$/gm, "");
  const heading = prose.match(/^# (.+)$/m);
  const title = data.title || (heading ? plain(heading[1]) : fallbackTitle);
  let description = data.description || "";
  if (!description) {
    const paragraph = prose
      .split(/\n\s*\n/)
      .map((block) => block.replace(/^#.*(\n|$)/gm, "").trim())
      .find((block) => block && !/^(#|\||[-*+] |\d+\. |<|:::|>|!\[|---)/.test(block));
    description = paragraph ? shorten(plain(paragraph)) : "";
  }
  return { title, description, body };
}

// --- packages -------------------------------------------------------------------------

// The package a reference page documents: reference/cpp/<package>[/...],
// reference/python/<package>[/...], or vease for reference/vease/*
export function packageOf(page) {
  const found = page.match(/^reference\/(cpp|python)\/([^/]+?)(?:\.md|\/.+)$/);
  if (found && found[2] !== "index") return found[2];
  if (/^reference\/vease\/.+/.test(page) && page !== "reference/vease/index.md") return "vease";
  return null;
}

// The pip and import names of a package, from the header of its Python page:
// "Generated from <package> <version>: `pip install <package>==<version>`, then `import <name>`."
function pythonInstall(body) {
  const found = body.match(/`pip install ([^`=]+)==([^`]+)`, then `import ([\w.]+)`/);
  return found ? { pip: found[1], version: found[2], importName: found[3] } : null;
}

function readJson(file) {
  return fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, "utf-8")) : null;
}

// --- sidebar --------------------------------------------------------------------------

// The links of sidebar items, depth first, each with the title of the group it is in
function sidebarLinks(items, group = "") {
  const links = [];
  for (const item of items || []) {
    if (item.link) links.push({ link: item.link, text: item.text, group });
    if (item.items) links.push(...sidebarLinks(item.items, item.link ? group : item.text));
  }
  return links;
}

// The source page of a site link: /reference/ -> reference/index.md
export function pageOfLink(link) {
  const clean = link.split("#")[0].replace(/\.html$/, "");
  const relative = clean.replace(/^\//, "");
  return relative === "" || relative.endsWith("/") ? `${relative}index.md` : `${relative}.md`;
}

// --- writers --------------------------------------------------------------------------

const markdownUrl = (page) => `/${page}`;

// The name of a page in a list, without what its title adds for a browser tab:
// "SurfaceMesh — C++ API (opengeode-core 20.8.0)" -> SurfaceMesh,
// "Vease Python client (vease 4.4.0)" -> Vease Python client
export function shortTitle(title) {
  return title.split(" — ")[0].replace(/ \([^()]*\d+\.\d+[^()]*\)$/, "");
}

function entry(info, page, description = info.description) {
  const text = shortTitle(info.title);
  return `- [${text}](${markdownUrl(page)})${description ? `: ${description}` : ""}`;
}

// The description of a page in the list of its package, without what the list says:
// "C++ class geode::X of opengeode-core 20.8.0: Summary" -> "geode::X: Summary",
// "Python class opengeode.X of opengeode-core 20.8.0: Summary" -> "opengeode.X: Summary"
export function packageEntryDescription(description) {
  return description
    .replace(/^(?:C\+\+ (?:class|struct|union)|Python class) (\S+) of \S+ \S+(?:: |\.$)/, "$1: ")
    .replace(/: $/, "");
}

const CLASS_KINDS = new Set(["class", "struct", "union"]);

// The scope of a qualified name: geode::BRep::Range -> geode::BRep, opengeode.BRep.nb -> opengeode.BRep
// A separator inside template arguments does not count: geode::A< geode::B > -> geode
export function scopeOf(qualname, language) {
  const separator = language === "cpp" ? "::" : ".";
  let depth = 0;
  let last = -1;
  for (let index = 0; index < qualname.length; index++) {
    const char = qualname[index];
    if (char === "<") depth++;
    else if (char === ">") depth--;
    else if (depth === 0 && qualname.startsWith(separator, index)) last = index;
  }
  return last < 0 ? "" : qualname.slice(0, last);
}

// The symbols of the indexes that are not class members (methods, attributes...): classes,
// nested classes included, free functions, constants and type aliases. A member is on the
// page of its class, under the anchor <class anchor>.<member>.
function writeSymbols(root, outDir, pages, versions) {
  const sources = [
    ["cpp", readJson(path.join(root, CACHE_DIR, CPP_INDEX))],
    ["python", readJson(path.join(root, CACHE_DIR, PYTHON_INDEX))],
  ];
  if (!sources.some(([, index]) => index)) return 0;
  const symbols = {};
  for (const [language, index] of sources) {
    for (const [qualname, symbol] of Object.entries(index || {})) {
      if (!pages.has(pageOfLink(symbol.link))) continue; // a page left out of this build
      const kind = symbol.kind || "class";
      const scope = index[scopeOf(qualname, language)];
      if (!CLASS_KINDS.has(kind) && scope && CLASS_KINDS.has(scope.kind || "class")) continue;
      symbols[qualname] = {
        language,
        kind,
        package: symbol.package,
        url: symbol.link,
      };
    }
  }
  const sorted = Object.fromEntries(Object.entries(symbols).sort(([a], [b]) => (a < b ? -1 : 1)));
  const document = {
    description:
      "Qualified C++ (geode::...) and Python (opengeode...., vease....) names of the Geode-solutions " +
      "reference: classes, free functions, constants and type aliases, with their language, kind, " +
      "package and page URL (with the anchor of the symbol). The members of a class are on its page. " +
      "Add .md to the path of a URL, before its #anchor, for the Markdown source of the page.",
    versions,
    symbols: sorted,
  };
  // One symbol per line, for the programs that read it line by line (grep)
  const symbolLines = Object.entries(sorted).map(
    ([name, value]) => `${JSON.stringify(name)}:${JSON.stringify(value)}`,
  );
  const head = JSON.stringify({ description: document.description, versions }).slice(0, -1);
  fs.writeFileSync(
    path.join(outDir, "symbols.json"),
    `${head},\n"symbols":{\n${symbolLines.join(",\n")}\n}}\n`,
  );
  return Object.keys(sorted).length;
}

// The Markdown of a page with its <!--@include: path--> lines replaced by the included files, as
// VitePress renders them (paths relative to the page; no line ranges or regions)
const INCLUDE = /<!--\s*@include:\s*(\S+?)\s*-->/gu;
export function inlineIncludes(file) {
  return fs
    .readFileSync(file, "utf-8")
    .replace(INCLUDE, (_, included) => inlineIncludes(path.resolve(path.dirname(file), included)));
}

export async function writeAgentFiles(siteConfig) {
  const { srcDir, outDir, root } = siteConfig;
  const pages = [...siteConfig.pages].sort();
  const pageSet = new Set(pages);
  const versions = readJson(path.join(root, CACHE_DIR, VERSIONS_LOCK))?.packages || {};

  // Markdown twins, and what each page is about
  const info = new Map();
  for (const page of pages) {
    const source = inlineIncludes(path.join(srcDir, page));
    const target = path.join(outDir, page);
    fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.writeFileSync(target, source);
    info.set(page, pageInfo(source, page === "index.md" ? siteConfig.site.title : page));
  }

  const symbolCount = writeSymbols(root, outDir, pageSet, versions);

  // Pages of each package, and how to install it
  const packages = new Map();
  for (const page of pages) {
    const name = packageOf(page);
    if (!name) continue;
    if (!packages.has(name)) packages.set(name, { cpp: [], python: [], vease: [], install: null });
    const found = packages.get(name);
    const kind = page.split("/")[1];
    found[kind].push(page);
    found.install ||= pythonInstall(info.get(page).body);
  }
  // The Vease overview (hand-written) comes first in the pages of the generated Vease reference
  if (packages.has("vease") && pageSet.has("reference/vease/index.md")) {
    packages.get("vease").vease.unshift("reference/vease/index.md");
  }
  const packageTitle = (name) => {
    const landing = [`reference/cpp/${name}.md`, `reference/python/${name}.md`].find((page) =>
      pageSet.has(page),
    );
    return landing ? shortTitle(info.get(landing).title) : name;
  };

  const llmsDir = path.join(outDir, "llms");
  if (packages.size) fs.mkdirSync(llmsDir, { recursive: true });
  for (const [name, found] of packages) {
    const version = versions[name] || found.install?.version || "";
    const release = version ? `${name} ${version}` : name;
    const lines = [`# ${name === "vease" ? "Vease" : packageTitle(name)} (${release})`, ""];
    const summary = [];
    if (found.install) {
      summary.push(
        `Python: \`pip install ${found.install.pip}==${found.install.version}\`, then \`import ${found.install.importName}\`.`,
      );
    }
    if (found.cpp.length) summary.push(`C++: the public headers of ${release}.`);
    lines.push(`> The reference pages of ${release}. ${summary.join(" ")}`.trim(), "");
    lines.push(
      "Each link is the Markdown source of a page: drop `.md` for its HTML." +
        (symbolCount ? " Symbols of every package: [/symbols.json](/symbols.json)." : ""),
      "",
    );
    const groups = [
      ["C++ API", found.cpp],
      ["Python API", found.python],
      ["Vease", found.vease],
    ];
    for (const [title, list] of groups) {
      if (!list.length) continue;
      lines.push(`## ${title}`, "");
      for (const page of list) {
        lines.push(
          entry(info.get(page), page, packageEntryDescription(info.get(page).description)),
        );
      }
      lines.push("");
    }
    fs.writeFileSync(path.join(llmsDir, `${name}.txt`), lines.join("\n"));
  }

  // llms.txt: the sections of the site, from its sidebars
  const sidebar = siteConfig.site.themeConfig.sidebar || {};
  const reference = Object.fromEntries(
    (sidebar["/reference/"] || []).map((group) => [group.text, group.items]),
  );
  const lines = [
    `# ${siteConfig.site.title} documentation`,
    "",
    "> The documentation of the Geode-solutions geomodeling software: OpenGeode, its open-source " +
      "modules and the commercial Geode modules (C++ libraries with Python bindings), the Vease app " +
      "and its `vease` Python client and HTTP routes. The reference is generated from the released " +
      "packages listed below.",
    "",
    [
      "Every page has a Markdown source: the links below point to it (`<page>.md`); drop `.md` " +
        "for the HTML page.",
      symbolCount
        ? "To find a class or function by name, use [/symbols.json](/symbols.json) " +
          "(qualified C++ or Python name → page URL with anchor)."
        : "",
      packages.size ? "Each package lists all its pages in `/llms/<package>.txt`." : "",
    ]
      .filter(Boolean)
      .join(" "),
    "",
  ];
  const versionEntries = Object.entries(versions).filter(([name]) => packages.has(name));
  if (versionEntries.length) {
    lines.push("Documented package versions, each linked to the list of its pages:", "");
    for (const [name, version] of versionEntries) {
      lines.push(`- [${name} ${version}](/llms/${name}.txt)`);
    }
    lines.push("");
  }
  lines.push("## Machine-readable indexes", "");
  if (symbolCount) {
    lines.push(`- [Symbol index](/symbols.json): ${symbolCount} C++ and Python symbols → page URL`);
  }
  lines.push("- [Sitemap](/sitemap.xml): every HTML page");
  lines.push("");

  const listed = new Set();
  const section = (title, links) => {
    const items = [];
    for (const { link, group } of links) {
      const page = pageOfLink(link);
      if (!pageSet.has(page) || listed.has(page)) continue;
      listed.add(page);
      const name = packageOf(page);
      const pageInfo = info.get(page);
      const groupNote = group && !["User", "Developer"].includes(group) ? ` (${group})` : "";
      let line = entry(pageInfo, page);
      if (name && name !== "vease" && /^reference\/(cpp|python)\/[^/]+\.md$/.test(page)) {
        const version = versions[name] ? ` ${versions[name]}` : "";
        line = `- [${shortTitle(pageInfo.title)}](${markdownUrl(page)}): ${name}${version}${groupNote}, all pages in [/llms/${name}.txt](/llms/${name}.txt)`;
      }
      items.push(line);
    }
    if (items.length) lines.push(`## ${title}`, "", ...items, "");
  };
  const guidePages = pages.filter((page) => page === "guides.md" || page.startsWith("guides/"));
  section("Guides", [
    ...sidebarLinks([{ link: "/guides" }]),
    ...sidebarLinks(sidebar["/guides"]),
    ...guidePages.map((page) => ({ link: `/${page.replace(/\.md$/, "")}` })),
  ]);
  section("Reference", [{ link: "/reference/" }]);
  section("Reference: C++ API", sidebarLinks(reference["C++ API"]));
  section("Reference: Python API", sidebarLinks(reference["Python API"]));
  const vease = sidebarLinks(reference["Vease"]);
  section(
    "Reference: Vease client",
    vease.filter(({ link }) => !link.startsWith("/reference/vease/routes/")),
  );
  section(
    "Reference: Vease HTTP routes",
    vease.filter(({ link }) => link.startsWith("/reference/vease/routes/")),
  );
  section("Reference: File formats", sidebarLinks(reference["File formats"]));
  // Any other page, so that none is missing
  section(
    "Other pages",
    pages
      .filter((page) => !packageOf(page))
      .map((page) => ({ link: `/${page.replace(/(index)?\.md$/, "")}` })),
  );
  fs.writeFileSync(path.join(outDir, "llms.txt"), lines.join("\n"));

  console.log(
    `✓ agent files: ${pages.length} Markdown pages, llms.txt, ${packages.size} llms/<package>.txt, ` +
      (symbolCount
        ? `symbols.json (${symbolCount} symbols)`
        : "no symbols.json (no reference index)"),
  );
}
