// Unit tests of scripts/formats-table.mjs and of the include in reference/formats.md: npm test
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import { PLACEHOLDER, writeFormatsTable } from "../formats-table.mjs";

const ROOT = fileURLToPath(new URL("../..", import.meta.url));

function tempDir() {
  return fs.mkdtempSync(path.join(os.tmpdir(), "formats-"));
}

test("the generated format tables are copied into the partial", () => {
  const dir = tempDir();
  const generated = path.join(dir, "formats.md");
  const output = path.join(dir, "_partials", "formats.md");
  fs.writeFileSync(generated, "## Native file formats\n");
  assert.equal(writeFormatsTable(generated, output), true);
  assert.equal(fs.readFileSync(output, "utf-8"), "## Native file formats\n");
});

test("without generated tables, the partial says how to generate them", () => {
  const dir = tempDir();
  const output = path.join(dir, "_partials", "formats.md");
  fs.mkdirSync(path.dirname(output));
  fs.writeFileSync(output, "stale tables\n");
  assert.equal(writeFormatsTable(path.join(dir, "missing.md"), output), false);
  assert.equal(fs.readFileSync(output, "utf-8"), PLACEHOLDER);
  assert.match(PLACEHOLDER, /npm run reference/u);
});

test("reference/formats.md keeps its front matter and includes the format tables", () => {
  const page = fs.readFileSync(path.join(ROOT, "reference", "formats.md"), "utf-8");
  assert.match(page, /^---\ndescription: ".+"\n---\n/u);
  assert.match(page, /<!--@include: \.\/_partials\/formats\.md-->/u);
});
