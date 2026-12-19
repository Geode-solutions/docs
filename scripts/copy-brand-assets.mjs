// Copies the Geode-solutions logos and icons from @geode/style into public/.
// Run by the predocs:dev and predocs:build npm scripts; the copies are git-ignored.
import { copyFile, mkdir } from "node:fs/promises";
import { fileURLToPath } from "node:url";

const ASSETS = {
  "wordmark-light.svg": "logo-light.svg",
  "wordmark-dark.svg": "logo-dark.svg",
  "favicon.svg": "favicon.svg",
  "favicon.ico": "favicon.ico",
  "mark-256.png": "apple-touch-icon.png",
};

const publicDir = new URL("../public/", import.meta.url);

// public/ is committed (it holds _redirects): this only guards against its removal
await mkdir(publicDir, { recursive: true });

await Promise.all(
  Object.entries(ASSETS).map(([source, target]) =>
    copyFile(
      fileURLToPath(import.meta.resolve(`@geode/style/logos/${source}`)),
      new URL(target, publicDir),
    ),
  ),
);
