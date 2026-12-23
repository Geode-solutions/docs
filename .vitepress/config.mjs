import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { iconSvg } from "@geode/style/icons";
import { defineConfig } from "vitepress";
import { pagefindPlugin } from "vitepress-plugin-pagefind";
import { writeAgentFiles } from "./agents.mjs";
import { phosphorIconsPlugin } from "./phosphor.mjs";
import { compareSearchResults, keepSearchQuery } from "./search.mjs";

const hostname = "https://docs.geode-solutions.com";

const referenceDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../reference");

// A sidebar fragment: a JSON array of sidebar items, written by a reference generator.
// A missing or empty file holds no items.
function readSidebarFragment(file) {
  if (!fs.existsSync(file)) return [];
  const content = fs.readFileSync(file, "utf-8").trim();
  if (!content) return [];
  const items = JSON.parse(content);
  if (!Array.isArray(items)) {
    throw new Error(`${file}: a sidebar fragment must be a JSON array of sidebar items`);
  }
  return items;
}

// Sidebar items of reference/<section>: its landing page and the given hand-written pages,
// then the section's own fragment reference/<section>/sidebar.json, then the fragments of
// its subfolders, reference/<section>/*/sidebar.json, sorted by subfolder name. Before
// generation, only the landing page and the hand-written pages.
function referenceSidebar(section, pages = []) {
  const dir = path.join(referenceDir, section);
  const subdirs = fs.existsSync(dir)
    ? fs
        .readdirSync(dir, { withFileTypes: true })
        .filter((entry) => entry.isDirectory())
        .map((entry) => entry.name)
        .sort()
    : [];
  const fragments = [
    path.join(dir, "sidebar.json"),
    ...subdirs.map((subdir) => path.join(dir, subdir, "sidebar.json")),
  ];
  return [
    { text: "Overview", link: `/reference/${section}/` },
    ...pages,
    ...fragments.flatMap(readSidebarFragment),
  ];
}

// https://vitepress.dev/reference/site-config
export default defineConfig({
  // The README documents the repository, not the site
  // _partials/: Markdown included in pages (<!--@include: -->), not pages of their own
  srcExclude: ["README.md", "**/_partials/**"],
  // sitemap.xml, which public/robots.txt points to
  sitemap: { hostname },
  // For AI agents and other programs: the Markdown source of each page, llms.txt,
  // llms/<package>.txt, llms/<package>/<language>.txt and symbols.json (see agents.mjs).
  // vitepress-plugin-pagefind runs
  // this hook, then indexes the built site.
  buildEnd: (siteConfig) => writeAgentFiles(siteConfig),
  // Each page points to its Markdown source
  transformHead: ({ pageData }) =>
    pageData.relativePath && !pageData.isNotFound
      ? [["link", { rel: "alternate", type: "text/markdown", href: `/${pageData.relativePath}` }]]
      : [],
  vite: {
    // Pagefind indexes the built site at the end of `vitepress build`, so there is no
    // separate indexing script. The language label of code blocks is not indexed.
    plugins: [
      pagefindPlugin({
        excludeSelector: ["div[class*='language-'] > span.lang"],
        customSearchQuery: keepSearchQuery,
        sort: compareSearchResults,
      }),
      phosphorIconsPlugin(),
    ],
  },
  head: [
    ["link", { rel: "icon", href: "/favicon.ico", sizes: "any" }],
    ["link", { rel: "icon", href: "/favicon.svg", type: "image/svg+xml" }],
    ["link", { rel: "apple-touch-icon", href: "/apple-touch-icon.png" }],
  ],
  title: "Geode-solutions",
  description:
    "Documentation of the Geode-solutions geomodeling software: OpenGeode and the Geode modules " +
    "(C++ and Python), and the Vease app.",
  // The page hash map and the site data (the whole reference sidebar) go to one cacheable
  // chunk instead of being inlined in the HTML of each of the thousands of pages.
  metaChunk: true,
  markdown: {
    // On the brand's tinted code background, the default github-light/dark comments and
    // keywords fall below WCAG AA; the high-contrast themes keep the tokens readable.
    theme: { light: "github-light-high-contrast", dark: "github-dark-high-contrast" },
  },
  themeConfig: {
    footer: {
      message: "Geode-solutions' documentation website",
      copyright: "Copyright © 2019 - 2026 — Geode-solutions SAS. All rights reserved.",
    },
    logo: { light: "/logo-light.svg", dark: "/logo-dark.svg", alt: "Geode-solutions" },
    siteTitle: false,
    // https://vitepress.dev/reference/default-theme-config
    nav: [
      { text: "Home", link: "/index" },
      { text: "Guides", link: "/guides" },
      { text: "Reference", link: "/reference/" },
    ],

    sidebar: {
      "/guides": [
        {
          text: "Start",
          items: [
            { text: "Install", link: "/guides/install" },
            { text: "Concepts", link: "/guides/concepts" },
          ],
        },
        {
          text: "Use OpenGeode",
          items: [
            { text: "Meshes", link: "/guides/meshes" },
            { text: "Builders", link: "/guides/builders" },
            { text: "Attributes", link: "/guides/attributes" },
            { text: "Models", link: "/guides/models" },
            { text: "Load and save files", link: "/guides/files" },
          ],
        },
        {
          text: "Modules",
          items: [
            { text: "Geological models", link: "/guides/geosciences" },
            { text: "Check validity", link: "/guides/inspector" },
          ],
        },
        {
          text: "Vease",
          items: [
            { text: "Drive Vease", link: "/reference/vease/" },
            { text: "How the controller works", link: "/reference/vease/controller" },
          ],
        },
        {
          text: "C++",
          items: [
            { text: "Use OpenGeode in a C++ project", link: "/guides/cpp-project" },
            { text: "Create an OpenGeode module", link: "/guides/create-opengeode-module" },
          ],
        },
      ],
      "/reference/": [
        { text: "C++ API", items: referenceSidebar("cpp") },
        { text: "Python API", items: referenceSidebar("python") },
        {
          text: "Vease",
          items: referenceSidebar("vease", [
            { text: "How the controller works", link: "/reference/vease/controller" },
            { text: "AI agents", link: "/reference/vease/agents" },
          ]),
        },
        {
          text: "File formats",
          items: [{ text: "Supported file formats", link: "/reference/formats" }],
        },
      ],
    },

    // Phosphor icons, as everywhere in the brand
    socialLinks: [
      {
        icon: { svg: iconSvg("github-logo") },
        link: "https://github.com/Geode-solutions",
        ariaLabel: "GitHub",
      },
      {
        icon: { svg: iconSvg("linkedin-logo") },
        link: "https://www.linkedin.com/company/geode-solutions/",
        ariaLabel: "LinkedIn",
      },
      {
        icon: { svg: iconSvg("slack-logo") },
        link: "https://geode-solutions.com/#slack",
        ariaLabel: "Slack",
      },
      {
        icon: { svg: iconSvg("envelope-simple") },
        link: "mailto:contact@geode-solutions.com",
        ariaLabel: "Email",
      },
    ],
  },
});
