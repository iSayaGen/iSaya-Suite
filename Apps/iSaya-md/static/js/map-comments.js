// Comments in the Map: the open file's pins in #mapComments, and the lost pins. Pin text always goes in as text, never as HTML.
//
// view = createComments({list, lost, count})   list: #mapComments. lost: the row under it. count: the section's number.
// view.setFile(file)                           the open row, or null
//
// Clicking a comment sends isaya-md:pin {id}, and the Page goes to the block. "Pin again" sends isaya-md:repin {id}.
// While Edit is on nothing here writes to the store: the rows only show.
import {btn, make, pinCard, remove, send} from "./pin-card.js";
import {listFor, onPins, pins} from "./pins.js";
import {store} from "./store.js";
import {note, popup, toast} from "./ui.js";

const CHOICES = 30; // files shown at once when attaching by hand

// The Map's words for pins that are not on an open file.
export const lostWords = (count, searching) => `Lost pins · ${count}${searching ? " · looking for moved files" : ""}`;
export const waitingWords = count => `${count} comment${count === 1 ? " waits" : "s wait"} for the file list: not every source could be read right now.`;

export function createComments({list, lost, count}) {
  let file = null;
  let writing = null; // the id of the comment being rewritten: nothing redraws under the person's hands
  let drawn = "";
  let noticed = "";
  let told = false;
  let closeLost = null;
  let drawLost = null;
  const notices = make("div", "pinnotes");
  const rows = make("div");
  const slot = make("div", "crow");
  slot.id = "mapHand";
  const hand = btn("Hand to harness", "btn cmd");
  hand.addEventListener("click", () => dispatchEvent(new CustomEvent("isaya-md:hand")));
  slot.append(hand);
  list.replaceChildren(rows, slot);
  list.before(notices);
  const lostButton = btn("");
  lostButton.title = "Pins whose file is gone from the list";
  lostButton.addEventListener("click", () => openLost());
  lost.append(lostButton);

  const card = item => pinCard(item, {
    go: true,
    excerpt: true,
    writing: () => writing,
    start: id => { writing = id; },
    stop: () => { writing = null; drawn = ""; draw(); },
  });

  function showNotices() {
    const now = JSON.stringify([pins.notices, pins.aside, pins.waiting]);
    if (now === noticed) return; // the OK button stays the same button
    noticed = now;
    const lines = pins.notices.map(text => make("div", "pinnote", text));
    if (pins.aside) {
      const ok = btn("OK");
      ok.addEventListener("click", () => send({op: "dismiss"}));
      lines.at(0)?.append(ok);
      if (!told) toast({title: "Comments", text: pins.notices[0] ?? ""});
    }
    told = pins.aside;
    if (pins.waiting) lines.push(make("div", "pinnote", waitingWords(pins.waiting)));
    notices.replaceChildren(...lines);
  }

  function showLost() {
    const n = pins.lost.reduce((sum, group) => sum + group.pins.length, 0);
    lost.hidden = !n;
    lostButton.textContent = lostWords(n, pins.searching);
  }

  function draw() {
    showNotices();
    showLost();
    hand.disabled = pins.editing;
    hand.title = pins.editing ? "Possible again after Edit" : "Start a session in the right folder with this file";
    const items = file ? listFor(file.id) : [];
    count.textContent = String(items.length);
    if (writing) return;
    const now = JSON.stringify([file?.id, pins.editing, items.map(i => [i.pin, i.n, i.at, i.detached])]);
    if (now === drawn) return;
    drawn = now;
    rows.replaceChildren(...(items.length ? items.map(card)
      : [make("div", "empty", "No comments on this file. Click Comment, then pin one on a paragraph, code box or table.")]));
  }

  // ---- lost pins, by hand

  function chooser(group, body, close) {
    drawLost = null; // from here on the person is choosing: the list must not come back under the cursor
    const near = group.near.map(id => store.byId.get(id)).filter(Boolean);
    const find = make("input", "pinfind");
    find.type = "text";
    find.placeholder = "Find a file";
    find.setAttribute("aria-label", "Find a file");
    const picks = make("div", "mdpick");
    const fill = () => {
      const words = find.value.trim().toLowerCase();
      const hits = f => !words || f.path.toLowerCase().includes(words);
      const files = [...near.filter(hits), ...store.visible().filter(f => !near.includes(f) && hits(f))];
      picks.replaceChildren(...files.slice(0, CHOICES).map(f => {
        const b = btn("", "");
        b.append(make("b", "", f.name + (near.includes(f) ? " · holds these blocks" : "")), make("span", "", f.path));
        b.addEventListener("click", async () => {
          if (await send({op: "attach", group: group.group, path: f.path})) {
            close();
            note(`Attached to ${f.name}`);
          }
        });
        return b;
      }));
    };
    find.addEventListener("input", fill);
    fill();
    body.replaceChildren(make("div", "pinpath", `For the pins of ${group.path}`), find, picks);
    find.focus();
  }

  function openLost() {
    const body = make("div", "pinlost");
    const close = popup({title: "Lost pins", body});
    closeLost = close;
    drawLost = () => {
      const say = "Their file is gone from the list, and no single file clearly holds their blocks. They stay here until you attach or delete them.";
      body.replaceChildren(make("div", "empty", say), ...pins.lost.map(group => {
        const box = make("div", "pingroup");
        box.append(make("b", "", group.name), make("div", "pinpath", group.path));
        for (const pin of group.pins) {
          const line = make("div", "cmt");
          const del = btn("✕", "del");
          del.title = "Delete (undo for 6 s)";
          del.setAttribute("aria-label", "Delete comment");
          del.disabled = pins.editing;
          del.addEventListener("click", () => remove(pin.id));
          line.append(del, make("div", "ex", pin.anchor.excerpt), make("div", "txt", pin.text));
          box.append(line);
        }
        const attach = btn("Attach to a file");
        attach.disabled = pins.editing;
        attach.title = pins.editing ? "Possible again after Edit" : "";
        attach.addEventListener("click", () => chooser(group, body, close));
        box.append(attach);
        return box;
      }));
    };
    drawLost();
  }

  onPins(() => {
    draw();
    if (!closeLost) return;
    if (!pins.lost.length) {
      closeLost();
      closeLost = drawLost = null;
    } else drawLost?.();
  });

  return {
    setFile(next) {
      if (next?.id !== file?.id) writing = null;
      file = next ?? null;
      draw();
    },
  };
}
