// Phosphor icons (https://phosphoricons.com), the icon set of the Geode-solutions brand,
// in the regular weight. The SVGs come from @geode/style, which pins the Phosphor version:
// nothing is requested from a third-party site.
import { iconSvg } from "@geode/style/icons";

// The VitePress icons (vpi-*, Lucide icons drawn as CSS masks) and their Phosphor icon
const VITEPRESS_ICONS = {
  "align-left": "text-align-left",
  "arrow-down": "arrow-down",
  "arrow-left": "arrow-left",
  "arrow-right": "arrow-right",
  "arrow-up": "arrow-up",
  "chevron-down": "caret-down",
  "chevron-left": "caret-left",
  "chevron-right": "caret-right",
  "chevron-up": "caret-up",
  "corner-down-left": "arrow-elbow-down-left",
  delete: "backspace",
  heart: "heart",
  languages: "translate",
  "layout-list": "list",
  moon: "moon",
  "more-horizontal": "dots-three",
  plus: "plus",
  search: "magnifying-glass",
  "square-pen": "pencil-simple",
  sun: "sun",
};

// CSS that draws every VitePress icon with its Phosphor icon. The ":root" prefix outranks
// the VitePress rules, whatever the order of the stylesheets.
export function phosphorIconsCss() {
  return Object.entries(VITEPRESS_ICONS)
    .map(([vitepress, phosphor]) => {
      const uri = `data:image/svg+xml,${encodeURIComponent(iconSvg(phosphor))}`;
      return `:root .vpi-${vitepress} {\n  --icon: url("${uri}");\n}`;
    })
    .join("\n");
}

// Vite plugin serving that CSS as the module "virtual:phosphor-icons.css"
export function phosphorIconsPlugin() {
  const id = "virtual:phosphor-icons.css";
  const resolved = `\0${id}`;
  return {
    name: "geode-phosphor-icons",
    resolveId(source) {
      return source === id ? resolved : undefined;
    },
    load(source) {
      return source === resolved ? phosphorIconsCss() : undefined;
    },
  };
}
