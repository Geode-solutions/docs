// Writes the parts of the pages that name the documented versions (git-ignored), from
// scripts/reference/modules.yml, the list of the documented packages, and
// .reference-cache/versions.lock.json, their versions, written by `npm run reference`:
// - reference/_partials/install-table.md, the install table of reference/index.md: adding a
//   package to modules.yml adds its row;
// - guides/_partials/install-pinned.md, the pinned pip command of guides/install.md.
// The pages include them with <!--@include: ./_partials/<file>.md-->. Run by the predocs:dev
// and predocs:build npm scripts. Without the lock (no reference generated yet), the versions
// are left out.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { parse } from "yaml";

const ROOT = fileURLToPath(new URL("..", import.meta.url));
const MODULES_YML = path.join(ROOT, "scripts", "reference", "modules.yml");
const VERSIONS_LOCK = path.join(ROOT, ".reference-cache", "versions.lock.json");
const PINNED_PACKAGES = ["opengeode-core", "opengeode-io"];
export const INSTALL_PINNED = path.join(ROOT, "guides", "_partials", "install-pinned.md");
export const INSTALL_TABLE = path.join(ROOT, "reference", "_partials", "install-table.md");

// Only the open-source packages publish their C++ archives: on the GitHub releases of their repo,
// named as their title with "_" for spaces (OpenGeode-Inspector Geosciences ->
// OpenGeode-Inspector_Geosciences)
function cppColumn(module) {
  if (module.section === "open-source") {
    const repo = module.title.replaceAll(" ", "_");
    return `[${module.title} releases](https://github.com/Geode-solutions/${repo}/releases)`;
  }
  if (module.section === "commercial") return "commercial";
  return "—";
}

function languages(module) {
  return module.section === "vease" ? "Python client, HTTP" : "C++, Python";
}

export function installTable(modules, versions = {}) {
  const rows = modules.map(
    (module) =>
      `| \`${module.name}\` | ${versions[module.name] ?? "—"} | ${languages(module)} | \`pip install ${module.name}\`, then ` +
      `\`import ${module.import}\` | ${cppColumn(module)} |`,
  );
  return [
    "<!-- Generated from scripts/reference/modules.yml by scripts/install-table.mjs -->",
    "",
    "| Package | Version | Language | Python | C++ |",
    "| --- | --- | --- | --- | --- |",
    ...rows,
    "",
  ].join("\n");
}

export function installPinned(versions = {}) {
  const packages = PINNED_PACKAGES.map((name) =>
    versions[name] ? `${name}==${versions[name]}` : name,
  );
  return [
    "<!-- Generated from .reference-cache/versions.lock.json by scripts/install-table.mjs -->",
    "",
    "```bash",
    `pip install ${packages.join(" ")}`,
    "```",
    "",
  ].join("\n");
}

export function readVersions(file = VERSIONS_LOCK) {
  return fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, "utf-8")).packages : {};
}

export function readModules(file = MODULES_YML) {
  return parse(fs.readFileSync(file, "utf-8")).modules;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const versions = readVersions();
  for (const [file, content] of [
    [INSTALL_TABLE, installTable(readModules(), versions)],
    [INSTALL_PINNED, installPinned(versions)],
  ]) {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, content);
  }
}
