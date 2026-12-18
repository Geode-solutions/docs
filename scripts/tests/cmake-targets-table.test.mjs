// Unit tests of scripts/cmake-targets-table.mjs and of the include in guides/cpp-project.md:
// npm test
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import { cmakeTable, readTargets } from "../cmake-targets-table.mjs";

const ROOT = fileURLToPath(new URL("../..", import.meta.url));

test("the CMake table has a row per entry of cmake-targets.yml, in its order", () => {
  const targets = readTargets();
  const rows = cmakeTable(targets)
    .split("\n")
    .filter((line) => line.startsWith("| `"));
  assert.equal(rows.length, targets.length);
  assert.equal(
    rows[0],
    "| `geode/basic/...` | `OpenGeode` | `OpenGeode::basic` | `geode::OpenGeodeBasicLibrary` |",
  );
});

test("guides/cpp-project.md includes the generated table and has none of its own", () => {
  const page = fs.readFileSync(path.join(ROOT, "guides", "cpp-project.md"), "utf-8");
  assert.match(page, /^<!--@include: \.\/_partials\/cmake-targets\.md-->$/mu);
  assert.doesNotMatch(page, /^\| `geode\//mu);
});
