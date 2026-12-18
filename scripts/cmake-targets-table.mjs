// Writes the CMake table of guides/cpp-project.md from scripts/guides/cmake-targets.yml into
// guides/_partials/cmake-targets.md (git-ignored). The page includes it with
// <!--@include: ./_partials/cmake-targets.md-->. scripts/guides/check_guides.py links the code
// of the guides with the same file, and checks it against the reference and the installed
// packages. Run by the predocs:dev and predocs:build npm scripts.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { parse } from "yaml";

const ROOT = fileURLToPath(new URL("..", import.meta.url));
const TARGETS_YML = path.join(ROOT, "scripts", "guides", "cmake-targets.yml");
export const CMAKE_TABLE = path.join(ROOT, "guides", "_partials", "cmake-targets.md");

export function cmakeTable(targets) {
  const rows = targets.map(
    (entry) =>
      `| \`geode/${entry.headers}/...\` | \`${entry.package}\` | \`${entry.target}\` | ` +
      `\`${entry.library}\` |`,
  );
  return [
    "<!-- Generated from scripts/guides/cmake-targets.yml by scripts/cmake-targets-table.mjs -->",
    "",
    "| Headers | CMake package | Target | Library to initialize |",
    "| --- | --- | --- | --- |",
    ...rows,
    "",
  ].join("\n");
}

export function readTargets(file = TARGETS_YML) {
  return parse(fs.readFileSync(file, "utf-8")).targets;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  fs.mkdirSync(path.dirname(CMAKE_TABLE), { recursive: true });
  fs.writeFileSync(CMAKE_TABLE, cmakeTable(readTargets()));
}
