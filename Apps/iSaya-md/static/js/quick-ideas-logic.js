// The Terminal's quick notes, as the Quick ideas popup lists them. Pure: tested in tests/js/quick-ideas.test.mjs.
//
// A note is what GET /api/later sends: {id, text, group, ts}, ts in seconds.

// The notes in groups: [{group, newest, notes}]. The groups go by their newest note (newest first, a tie by name), and the notes inside a
// group newest first. Entries that are not notes are left out.
export function groupNotes(items) {
  const groups = new Map();
  for (const n of items ?? []) {
    if (!n || typeof n.id !== "string" || typeof n.text !== "string") continue;
    const name = typeof n.group === "string" && n.group ? n.group : "General";
    if (!groups.has(name)) groups.set(name, []);
    groups.get(name).push({...n, group: name, ts: Number.isFinite(n.ts) ? n.ts : 0});
  }
  return [...groups].map(([group, notes]) => {
    notes.sort((a, b) => b.ts - a.ts);
    return {group, newest: notes[0].ts, notes};
  }).sort((a, b) => b.newest - a.newest || a.group.localeCompare(b.group));
}

// How many notes there are in all.
export const countNotes = groups => groups.reduce((sum, g) => sum + g.notes.length, 0);
