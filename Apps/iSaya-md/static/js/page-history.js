// The Page's Back list: the files left before, newest last. Pure (no DOM), so tests run in node. One list per window.
//
// createHistory({max = 50}) returns:
//   push({id, top}, to)   the page leaves file `id` (scrolled to `top`) for file `to`. The same id as the newest entry replaces it;
//                         past `max` the oldest is dropped. Nothing is kept when `to` is the file Back just opened, or `to` is `id`.
//   back(isKnown)         takes the newest entry whose id passes isKnown (default: every id) and returns it, or null. Entries that fail
//                         on the way are dropped. The next push that goes to the returned file is the Back move itself, and keeps nothing.
//   peekBack(isKnown)     the entry back() would return, changing nothing; null when there is none.
//   clear()               empties the list.
//   size()                how many entries it holds.
//
// The rule "going Back never pushes the file it leaves" lives here as state, not as a flag around the async focus change: back() notes
// the file it hands out (`going`), and a push that goes there is that same move coming round. Every push ends it, kept or not, so a
// later visit to that file by any other way is recorded as usual.
export function createHistory({max = 50} = {}) {
  let entries = [];
  let going = null; // the file back() handed out, until the move that opens it arrives as a push

  const all = () => true;

  return {
    push(entry, to) {
      if (!entry || typeof entry.id !== "string" || !entry.id) return;
      const backMove = going !== null && to === going;
      going = null;
      if (backMove || to === entry.id) return;
      const kept = {id: entry.id, top: Number.isFinite(entry.top) ? entry.top : 0};
      if (entries.at(-1)?.id === kept.id) entries[entries.length - 1] = kept;
      else entries.push(kept);
      if (entries.length > max) entries = entries.slice(entries.length - max);
    },
    back(isKnown = all) {
      while (entries.length) {
        const entry = entries.pop();
        if (isKnown(entry.id)) {
          going = entry.id;
          return {...entry};
        }
      }
      return null;
    },
    peekBack(isKnown = all) {
      for (let i = entries.length - 1; i >= 0; i--) if (isKnown(entries[i].id)) return {...entries[i]};
      return null;
    },
    clear() {
      entries = [];
      going = null;
    },
    size: () => entries.length,
  };
}
