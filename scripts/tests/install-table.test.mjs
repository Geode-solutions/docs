// Unit tests of scripts/install-table.mjs and of the include in reference/index.md: npm test
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import { inlineIncludes } from "../../.vitepress/agents.mjs";
import { installTable, readModules } from "../install-table.mjs";

const ROOT = fileURLToPath(new URL("../..", import.meta.url));

test("the install table has a row per package of modules.yml", () => {
  const modules = readModules();
  const table = installTable(modules);
  for (const module of modules) {
    assert.match(
      table,
      new RegExp(
        `\\| \`${module.name}\` \\|.*\`pip install ${module.name}\`, then \`import ${module.import}\``,
      ),
    );
  }
  assert.equal(table.split("\n").filter((line) => line.startsWith("| `")).length, modules.length);
});

test("only the open-source packages link to their GitHub releases", () => {
  const table = installTable([
    {
      name: "opengeode-inspector_geosciences",
      import: "x",
      title: "OpenGeode-Inspector Geosciences",
      section: "open-source",
    },
    { name: "geode-simplex", import: "y", title: "Geode-Simplex", section: "commercial" },
    { name: "vease", import: "vease", title: "Vease", section: "vease" },
  ]);
  assert.match(
    table,
    /\(https:\/\/github\.com\/Geode-solutions\/OpenGeode-Inspector_Geosciences\/releases\)/u,
  );
  assert.match(table, /`geode-simplex` \| C\+\+, Python \| .* \| commercial \|/u);
  assert.match(table, /`vease` \| Python client, HTTP \| .* \| — \|/u);
  assert.equal(table.match(/github\.com/gu).length, 1);
});

test("reference/index.md includes the generated install table", () => {
  const page = fs.readFileSync(path.join(ROOT, "reference", "index.md"), "utf-8");
  assert.match(page, /<!--@include: \.\/_partials\/install-table\.md-->/u);
});

test("inlineIncludes replaces include lines with the included files, recursively", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "include-"));
  fs.mkdirSync(path.join(dir, "_partials"));
  fs.writeFileSync(path.join(dir, "page.md"), "# Page\n\n<!--@include: ./_partials/a.md-->\nEnd\n");
  fs.writeFileSync(path.join(dir, "_partials", "a.md"), "A <!--@include: ./b.md-->");
  fs.writeFileSync(path.join(dir, "_partials", "b.md"), "B");
  assert.equal(inlineIncludes(path.join(dir, "page.md")), "# Page\n\nA B\nEnd\n");
});
