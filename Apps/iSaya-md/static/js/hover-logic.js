// The Page's hover marks, pure parts. A link (a.wl) or a mention (code.lp) that names a file marks it on the Map.
const SEL = "a.wl[data-file], code.lp[data-file]";

// The file a pointer over `target` points at, or null: not a link to a file, or the open file itself.
export function hoverFile(target, openId) {
  const id = target?.closest?.(SEL)?.dataset.file;
  return id && id !== openId ? id : null;
}

// true when the pointer really left the link: it did not just move to something inside it.
export function leftLink(target, related) {
  const link = target?.closest?.(SEL);
  return !!link && !(related && link.contains(related));
}
