// One file being edited, and the disk around it (decisions 0001, 0008). Nothing here writes without save() or keepMine(), and a save is
// conditional on the hash of the version the editor is based on. No DOM, so tests run it in node with a fake api.
//
// session = createSession({api, path, file, host}). file: the /api/file answer the editor opened with. host:
//   state()              the editor's current state
//   dispatch(spec)       change it
//   note(text)           a small message
//   changed()            dirty, saving or conflict may be different now
//   refused(reason)      this text cannot be sent, or the file cannot be edited any more
// session.save(), reload(), keepMine(): true when it went through.
// session.poll(): one look at the disk. start() does that every POLL_MS, stop() ends it.
// session.conflict: null, "changed" (the disk is not the base, and the editor holds unsaved work) or "gone" (the file left).
//
// `generation` moves whenever the base moves: an answer asked for before that says nothing about the new base. So the app's own save
// can never look like a change on disk.
import {givesBack, isDirty, keptDisk, markSent, refusal, reloadSpec, saved, textToSave, unmarkSent} from "./editor-bytes.js";

export const POLL_MS = 2000;

const REASONS = {0: "The server cannot be reached. Your text is still here."};

export function createSession({api, path, file, host}) {
  let hash = file.hash;
  let known = {mtime_ns: file.mtime_ns, size: file.size};
  let saving = false;
  let busy = false;
  let polling = false;
  let timer = null;
  let stopped = false;
  let generation = 0;

  const session = {conflict: null};

  const setConflict = value => {
    session.conflict = value;
    host.changed();
  };

  // A restarted server has a new token, so one 403 is worth one try with a fresh token.
  async function call(fn) {
    try {
      return await fn();
    } catch (e) {
      if (e.status !== 403 || !await api.renewToken()) throw e;
      return fn();
    }
  }

  const reasonOf = e => e.body?.reason || REASONS[e.status] || e.message;
  const isGone = e => e.status === 404 || e.status === 403;
  const read = () => call(() => api.get("/api/file", {path}));

  // Puts this disk version in the editor. False when it can no longer be edited here.
  function follow(fresh) {
    const reason = refusal(fresh);
    if (reason) {
      host.refused(reason);
      return false;
    }
    generation++;
    hash = fresh.hash;
    known = {mtime_ns: fresh.mtime_ns, size: fresh.size};
    host.dispatch(reloadSpec(host.state(), fresh.text));
    if (!givesBack(host.state())) {
      host.refused("This file cannot be given back byte for byte after the reload.");
      return false;
    }
    setConflict(null);
    return true;
  }

  session.save = async () => {
    if (saving || busy) return false;
    const state = host.state();
    if (!isDirty(state)) return true;
    const text = textToSave(state);
    if (text === null) {
      host.refused("The text to save is not the file with your changes in it, so nothing was written.");
      return false;
    }
    saving = true;
    host.dispatch({effects: markSent.of(null)});
    host.changed();
    try {
      const answer = await call(() => api.post("/api/save", {path, text, base_hash: hash}));
      generation++;
      hash = answer.hash;
      known = {mtime_ns: answer.mtime_ns, size: answer.size};
      host.dispatch({effects: saved.of({text, doc: state.doc})});
      saving = false;
      setConflict(null);
      host.note("Saved");
      host.saved?.();
      return true;
    } catch (e) {
      host.dispatch({effects: unmarkSent.of(null)});
      saving = false;
      if (e.status === 409) setConflict(e.body?.hash ? "changed" : "gone");
      else if (isGone(e)) setConflict("gone");
      else {
        host.changed();
        host.note(reasonOf(e));
      }
      return false;
    }
  };

  session.reload = async () => {
    if (saving || busy) return false;
    busy = true;
    try {
      const fresh = await read();
      busy = false;
      if (stopped) return false;
      return follow(fresh);
    } catch (e) {
      busy = false;
      if (isGone(e)) setConflict("gone");
      else host.note(reasonOf(e));
      return false;
    }
  };

  // The disk version is safe in a copy, so the next save may go over it. The file itself is not touched.
  session.keepMine = async () => {
    if (saving || busy) return false;
    busy = true;
    try {
      const answer = await call(() => api.post("/api/keep-copy", {path}));
      generation++;
      hash = answer.hash;
      known = null; // the next look at the disk reads it again, and the hash there says nothing changed
      host.dispatch({effects: keptDisk.of(null)});
      busy = false;
      setConflict(null);
      host.note(`The disk version is kept in ${answer.copy}`);
      return true;
    } catch (e) {
      busy = false;
      if (isGone(e)) setConflict("gone");
      else host.note(reasonOf(e));
      return false;
    }
  };

  async function look() {
    const at = generation;
    const current = () => !stopped && !saving && !busy && at === generation;
    let stat;
    let fresh;
    try {
      stat = await call(() => api.get("/api/stat", {path}));
      if (!current()) return;
      if (known && !session.conflict && stat.mtime_ns === known.mtime_ns && stat.size === known.size) return;
      fresh = await read();
    } catch (e) {
      if (current() && isGone(e)) setConflict("gone"); // anything else: the server is away for a moment, and the next look tries again
      return;
    }
    if (!current()) return;
    known = {mtime_ns: fresh.mtime_ns, size: fresh.size};
    if (fresh.hash === hash) {
      if (session.conflict) setConflict(null);
    } else if (isDirty(host.state())) {
      if (session.conflict !== "changed") setConflict("changed");
    } else if (follow(fresh)) host.note("Updated from disk");
  }

  session.poll = async () => {
    if (stopped || saving || busy || polling) return;
    polling = true;
    try {
      await look();
    } finally {
      polling = false;
    }
  };

  session.start = () => { timer = setInterval(session.poll, POLL_MS); };

  session.stop = () => {
    stopped = true;
    clearInterval(timer);
  };

  session.isSaving = () => saving;
  session.hash = () => hash;

  return session;
}
