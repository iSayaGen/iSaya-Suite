// How one open file's links and images resolve: the `ctx` for markdown.js. Pure, so tests run in node.
//
// pageContext(row, {remote})  {link, image, held} for this row of the file list. The server resolved the links and the mentions (a path in
//                    backticks, kind "path"); this only finds them. remote: the reader clicked Load remote images for this file (decision 0020).
//                    held() counts the remote images this ctx kept back, so the Page knows whether to offer the button.
// imageFor(src, row, {remote})  {src} for a local image, through /api/asset, or (remote only) a remote https image; else {href?, held?},
//                    and nothing is asked of any server. held: a remote image that may load after the click.
// remoteImage(src)   the address a remote image may load from once allowed, or null. The final net asks this too.
import {percentDecode} from "./markdown.js";

const SHOWN = /\.(png|jpe?g|gif|webp|svg)$/i; // what /api/asset serves (access.py), so the rest is never asked for; svg only as an <img> (0023)
const SCHEME = /^[a-z][a-z0-9+.-]+:/i; // two letters at least: C: is a drive
const DRIVE = /^[a-z]:[\\/]/i;
// This computer, as the URL parser writes it: it has already folded 127.1, 2130706433, 0x7f.1 and upper case.
const THIS_COMPUTER = /^(?:localhost|.+\.localhost|(?:127|0)\.\d+\.\d+\.\d+)$/;
// The local network, as the URL parser writes an IPv4 address (it has folded the odd spellings to a.b.c.d): private ranges, link-local
// and 100.64.0.0/10 (carrier-grade NAT, which Tailscale uses).
const LOCAL_NETWORK = /^(?:10\.\d+\.\d+\.\d+|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+|192\.168\.\d+\.\d+|169\.254\.\d+\.\d+|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d+\.\d+)$/;
// Names only the local network answers: mDNS, the common home-router names and the reserved home and internal endings. Not .box as a whole: it is a public ending too.
const LOCAL_NAME = /(?:^|\.)(?:local|lan|internal|home\.arpa|fritz\.box)$/;

// `base` joined with `rel`, with . and .. worked out. Stops at the top: a path cannot climb above its drive.
function join(base, rel) {
  const sep = base.includes("\\") ? "\\" : "/";
  const [top, ...parts] = `${base}/${rel}`.split(/[\\/]+/);
  const clean = [];
  for (const part of parts) {
    if (part === "..") clean.pop();
    else if (part && part !== ".") clean.push(part);
  }
  return [top, ...clean].join(sep);
}

const folderOf = path => path.replace(/[\\/][^\\/]*$/, "");

// https only, and never this computer or the local network: an image must not become a way to call the other local apps or devices. Every IPv6 literal counts, because
// [::1] has too many spellings ([::], [::ffff:7f00:1], 6to4) and no real image lives on one. A public name that resolves here (nip.io) cannot be seen from the page:
// that is why a remote image waits for the reader's click (imageFor).
export function remoteImage(src) {
  let url;
  try {
    url = new URL(src);
  } catch {
    return null;
  }
  const host = url.hostname.replace(/\.+$/, ""); // localhost. is localhost
  if (url.protocol !== "https:" || url.username || url.password || host.startsWith("[") || THIS_COMPUTER.test(host)) return null;
  if (LOCAL_NETWORK.test(host) || LOCAL_NAME.test(host) || !host.includes(".")) return null; // router, printer, a name only the local network knows
  return url.href;
}

export function imageFor(src, row, {remote = false} = {}) {
  const raw = String(src).trim();
  const away = remoteImage(raw);
  if (away) return remote ? {src: away} : {href: raw, held: true};
  if (/^https?:/i.test(raw)) return {href: raw};
  if (raw.startsWith("//")) return {href: `https:${raw}`};
  if (raw.startsWith("\\\\") || !raw || SCHEME.test(raw)) return {};
  const path = percentDecode(raw.replace(/[?#].*$/, ""));
  if (!SHOWN.test(path)) return {};
  const full = DRIVE.test(path) ? join(path, "") : /^[\\/]/.test(path) ? join(row.root ?? folderOf(row.path), path) : join(folderOf(row.path), path);
  return {src: `/api/asset?path=${encodeURIComponent(full)}`};
}

export function pageContext(row, {remote = false} = {}) {
  const found = new Map((row.links ?? []).map(link => [`${link.kind}|${link.target}`, link]));
  for (const {target, to} of row.mentions ?? []) { // a path in backticks the server found as a file: resolved ones only
    if (typeof target === "string" && typeof to === "string" && to) found.set(`path|${target}`, {status: "ok", to});
  }
  const held = new Set(); // by address: the raw net and the renderer may both ask about one image
  return {
    link: ({kind, target}) => found.get(`${kind}|${target}`) ?? {status: "missing"},
    image: src => {
      const got = imageFor(src, row, {remote});
      if (got.held) held.add(got.href);
      return got;
    },
    held: () => held.size,
  };
}
