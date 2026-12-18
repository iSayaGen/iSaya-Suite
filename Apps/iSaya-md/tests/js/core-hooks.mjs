// For node only (tests): the page imports isaya-core's bundle as "/core/isaya-blocks.js", the route the server answers. Here that
// name is the file in the core's web folder: $ISAYA_CORE_WEB (test_page_js.py sets it to the core the tests loaded), else
// <repo>\Libs\isaya-core\isaya_core\web two levels above this app's folder. Used as: node --import ./tests/js/core-hooks.mjs --test ...
import {existsSync} from "node:fs";
import {registerHooks} from "node:module";
import {join, resolve} from "node:path";
import {fileURLToPath, pathToFileURL} from "node:url";

const repo = resolve(fileURLToPath(new URL("../..", import.meta.url)));
const web = process.env.ISAYA_CORE_WEB || join(repo, "..", "..", "Libs", "isaya-core", "isaya_core", "web");
const bundle = join(web, "isaya-blocks.js");
if (!existsSync(bundle)) throw new Error(`isaya-core's bundle is missing: ${bundle} (set ISAYA_CORE_WEB, or run npm run build in the core)`);

registerHooks({
  resolve(specifier, context, next) {
    if (specifier === "/core/isaya-blocks.js") return {url: pathToFileURL(bundle).href, format: "module", shortCircuit: true};
    return next(specifier, context);
  },
});
