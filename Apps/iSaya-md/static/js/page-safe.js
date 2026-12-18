// The two DOMPurify nets for the read view. The files are untrusted and the page holds a token that can overwrite real files.
//
// safe = makeSafe(window), once, then:
//   safe.raw(html, ctx)   one piece of raw HTML from a file, before it joins the output. Short allowlist, and the same link and
//                         image rules as Markdown: what the page would refuse from [x](y) it refuses from <a href=y> too.
//   safe.final(html, {remote})  the whole joined HTML: only the renderer's own tags, classes and data- attributes pass. Then innerHTML.
//                         remote: the reader allowed this file's remote images (decision 0020); without it no remote <img> passes.
//
// Each net is its own DOMPurify instance, because hooks belong to an instance. The server's CSP is a third layer, not relied on.
import {DOMPurify} from "../vendor/isaya-vendor.js";
import {OWN_ATTRS, OWN_CLASSES, OWN_TAGS, RAW_ATTRS, RAW_TAGS, imageHTML, linkFor, remoteImageAttrs} from "./markdown.js";
import {remoteImage} from "./page-links.js";

const OFF = {ALLOW_DATA_ATTR: false, ALLOW_ARIA_ATTR: false, ALLOW_UNKNOWN_PROTOCOLS: false, FORCE_BODY: true};
const RAW = {...OFF, ALLOWED_TAGS: RAW_TAGS, ALLOWED_ATTR: RAW_ATTRS, RETURN_DOM_FRAGMENT: true};
const OWN_ADDRESS = /^(?:https?:|mailto:|#|\/api\/asset\?path=)/i;
// DOMPurify holds every attribute to the address rule unless told it is no address: only href and src are.
const FINAL = {...OFF, ALLOWED_TAGS: [...RAW_TAGS, ...OWN_TAGS], ALLOWED_ATTR: [...RAW_ATTRS, ...OWN_ATTRS], ALLOWED_URI_REGEXP: OWN_ADDRESS,
  ADD_URI_SAFE_ATTR: [...RAW_ATTRS, ...OWN_ATTRS].filter(name => name !== "href" && name !== "src")};
const CLASSES = new Set(OWN_CLASSES);

function parts(doc, html) {
  const box = doc.createElement("template"); // inert: nothing inside it loads or runs
  box.innerHTML = html;
  return box.content;
}

// What the final net lets an image load: this server's assets, and remote https once allowed, by the same rule as imageFor. data: passes DOMPurify's own image rule, so it is refused here.
function mayLoad(src, remote) {
  return Boolean(src?.startsWith("/api/asset?path=") || (remote && src?.startsWith("https://") && remoteImage(src)));
}

function applyLink(a, ctx) {
  const doc = a.ownerDocument;
  const link = a.hasAttribute("href") ? linkFor(a.getAttribute("href"), ctx) : null;
  if (!link) return a.replaceWith(...a.childNodes); // plain text, as in Markdown
  const el = doc.createElement(link.tag);
  for (const [name, value] of Object.entries(link.attrs)) el.setAttribute(name, value);
  if (a.title) el.title = a.title;
  el.append(...a.childNodes);
  a.replaceWith(el);
}

function applyImage(img, ctx) {
  const url = img.getAttribute("src") ?? "";
  const found = ctx.image?.(url);
  if (found?.src) {
    img.setAttribute("src", found.src);
    for (const [name, value] of Object.entries(remoteImageAttrs(found.src))) img.setAttribute(name, value);
  } else img.replaceWith(parts(img.ownerDocument, imageHTML(img.alt, url, "", ctx)));
}

export function makeSafe(win) {
  const rawNet = DOMPurify(win);
  const finalNet = DOMPurify(win);
  let remote = false; // for the one final() call running: sanitize is synchronous
  if (!rawNet.isSupported || !finalNet.isSupported) throw new Error("This browser cannot clean HTML, so nothing is shown.");

  finalNet.addHook("uponSanitizeAttribute", (_, data) => {
    if (data.attrName === "class") data.attrValue = data.attrValue.split(/\s+/).filter(name => CLASSES.has(name)).join(" ");
  });
  finalNet.addHook("afterSanitizeAttributes", node => {
    const name = node.nodeName;
    if (name === "IMG" && !mayLoad(node.getAttribute("src"), remote)) node.remove();
    if (name === "A" && node.getAttribute("target")) node.setAttribute("rel", "noopener noreferrer");
  });

  return {
    raw(html, ctx = {}) {
      // Only for a quiet console: <base> sets off a CSP report even in the inert copy DOMPurify parses. It removes the tag either way.
      const clean = rawNet.sanitize(html.replace(/<base\b/gi, "<x-base"), RAW);
      for (const a of [...clean.querySelectorAll("a")]) applyLink(a, ctx);
      for (const img of [...clean.querySelectorAll("img")]) applyImage(img, ctx);
      const box = clean.ownerDocument.createElement("template");
      box.content.append(clean);
      return box.innerHTML;
    },
    final(html, opts = {}) {
      remote = opts.remote === true;
      try {
        return finalNet.sanitize(html, FINAL);
      } finally {
        remote = false;
      }
    },
  };
}
