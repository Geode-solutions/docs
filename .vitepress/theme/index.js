// https://vitepress.dev/guide/custom-theme
// The theme without VitePress's Inter font: the fonts come from @geode/style.
import DefaultTheme from "vitepress/theme-without-fonts";
import "@geode/style/fonts.css";
import "@geode/style/style.css";
import "./style.css";

export default DefaultTheme;
