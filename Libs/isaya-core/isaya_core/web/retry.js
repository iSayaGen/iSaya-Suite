// Loaded first by every app's page, as a plain script: when one of the page's scripts or styles does not arrive (a server under
// load may turn a connection away), the page would stay dead. This loads it again once the server answers, five times at most.
// Only while the page is loading: a page that has started is never reloaded, so nothing typed can be lost.
(() => {
  const KEY = "isaya-retry", MOST = 5, WAIT_MS = 500;
  let failed = false;

  const again = async () => {
    let tries;
    try {
      tries = Number(sessionStorage.getItem(KEY)) || 0;
      if (tries >= MOST) return;
      sessionStorage.setItem(KEY, tries + 1);
    } catch { return; } // nothing can count the tries: better a dead page than one that reloads for ever
    for (;;) {
      await new Promise(done => setTimeout(done, WAIT_MS));
      try { if ((await fetch("/ping")).ok) break; } catch { /* still busy: ask again */ }
    }
    location.reload();
  };

  const onError = event => {
    const tag = event.target?.tagName;
    if (failed || !(tag === "SCRIPT" || (tag === "LINK" && event.target.rel === "stylesheet"))) return;
    failed = true;
    again();
  };

  addEventListener("error", onError, true); // capture: an element's load error does not bubble
  addEventListener("load", () => {
    removeEventListener("error", onError, true);
    if (failed) return;
    try { sessionStorage.removeItem(KEY); } catch { /* nothing was counted */ }
  });
})();
