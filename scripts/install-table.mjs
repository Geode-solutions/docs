// Writes the install table of reference/index.md from scripts/reference/modules.yml, the list of
// the documented packages, into reference/_partials/install-table.md (git-ignored). The page
// includes it with <!--@include: ./_partials/install-table.md-->. Run by the predocs:dev and
// predocs:build npm scripts: adding a package to modules.yml adds its row.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { parse } from "yaml";

const ROOT = fileURLToPath(new URL("..", import.meta.url));
const MODULES_YML = path.join(ROOT, "scripts", "reference", "modules.yml");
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

export function installTable(modules) {
  const rows = modules.map(
    (module) =>
      `| \`${module.name}\` | ${languages(module)} | \`pip install ${module.name}\`, then ` +
      `\`import ${module.import}\` | ${cppColumn(module)} |`,
  );
  return [
    "<!-- Generated from scripts/reference/modules.yml by scripts/install-table.mjs -->",
    "",
    "| Package | Language | Python | C++ |",
    "| --- | --- | --- | --- |",
    ...rows,
    "",
  ].join("\n");
}

export function readModules(file = MODULES_YML) {
  return parse(fs.readFileSync(file, "utf-8")).modules;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  fs.mkdirSync(path.dirname(INSTALL_TABLE), { recursive: true });
  fs.writeFileSync(INSTALL_TABLE, installTable(readModules()));
}
