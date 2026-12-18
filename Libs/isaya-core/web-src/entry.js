// The core's one browser bundle (`npm run build` -> isaya_core/web/isaya-blocks.js, served at /core/isaya-blocks.js).
// It carries Lezer itself, whole, so an app's own bundle can take Lezer from here (esbuild aliases plus external) and a page
// holds one instance of each package: two copies of @lezer/common would make node types from one parser unknown to the other,
// two of @lezer/highlight would make the editor's style tags unknown to the parser's.
// The core's own names (blocks.js, comments-logic.js) never clash with Lezer's: `parser` stays Lezer's CommonMark parser.
export * from "@lezer/common";
export * from "@lezer/markdown";
export * from "@lezer/highlight";
export * from "./blocks.js";
export * from "./comments-logic.js";
