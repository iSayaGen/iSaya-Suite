// The one vendored bundle (decision 0006): `npm run build:vendor` turns this file into static/vendor/isaya-vendor.js.
// Everything that uses Lezer or CodeMirror must come through this entry, so the page holds one instance of each: two copies of
// @lezer/common would make node types from one parser unknown to the other.
//
// Lezer and DOMPurify are exported whole. CodeMirror is exported by name, for two reasons: @codemirror/state and @lezer/markdown
// share names, and only what is named here is bundled. `markdown()` from lang-markdown stays out on purpose: it would pull in
// the HTML, CSS and JavaScript languages and mount them in the tree. The editor builds its Language from commonmarkLanguage.
export * from "@lezer/common";
export * from "@lezer/markdown";
export {default as DOMPurify} from "dompurify";
export {ChangeSet, Compartment, EditorSelection, EditorState, Prec, StateEffect, StateField, Text, Transaction} from "@codemirror/state";
export {BlockWrapper, Decoration, EditorView, ViewPlugin, WidgetType, drawSelection, dropCursor, keymap} from "@codemirror/view";
export {defaultKeymap, deleteCharBackward, history, historyKeymap, indentWithTab, insertNewlineKeepIndent, isolateHistory, redo, toggleComment, undo} from "@codemirror/commands";
export {Language, ensureSyntaxTree, syntaxTree} from "@codemirror/language";
export {commonmarkLanguage, deleteMarkupBackward, insertNewlineContinueMarkupCommand} from "@codemirror/lang-markdown";
export {search, searchKeymap, searchPanelOpen} from "@codemirror/search";
