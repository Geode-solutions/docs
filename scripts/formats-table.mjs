// Writes the format tables of reference/formats.md into reference/_partials/formats.md
// (git-ignored), which the page includes with <!--@include: ./_partials/formats.md-->.
// scripts/reference/formats_ref.py generates them into .reference-cache/formats.md, from the
// formats the released packages register, with the reference (npm run reference). Without it,
// the page says so instead: the site still builds. Run by the predocs:dev and predocs:build
// npm scripts.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = fileURLToPath(new URL("..", import.meta.url));
export const GENERATED = path.join(ROOT, ".reference-cache", "formats.md");
export const FORMATS_TABLE = path.join(ROOT, "reference", "_partials", "formats.md");

export const PLACEHOLDER = [
  "::: warning Format tables not generated",
  "The tables are generated from the released packages with the reference: run `npm run reference`.",
  ":::",
  "",
].join("\n");

export function writeFormatsTable(generated = GENERATED, output = FORMATS_TABLE) {
  const content = fs.existsSync(generated) ? fs.readFileSync(generated, "utf-8") : PLACEHOLDER;
  fs.mkdirSync(path.dirname(output), { recursive: true });
  fs.writeFileSync(output, content);
  return content !== PLACEHOLDER;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  if (!writeFormatsTable()) {
    console.warn(`${path.relative(ROOT, GENERATED)} missing: reference/formats.md has no tables`);
  }
}
