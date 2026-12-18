// The server's API. The per-run token comes from the page's meta tag. A failed call throws an Error with .status (0 when the
// server cannot be reached) and .body (the parsed answer, or null).
const TOKEN_HEADER = "X-Isaya-Db-Token";
const tokenTag = () => document.querySelector('meta[name="isaya-db-token"]');

async function call(url, init = {}) {
  let response;
  try {
    response = await fetch(url, {...init, headers: {[TOKEN_HEADER]: tokenTag().content, ...init.headers}});
  } catch {
    throw Object.assign(new Error("The server cannot be reached."), {status: 0, body: null});
  }
  let body = null;
  try { body = await response.json(); } catch { /* an answer without JSON keeps body null */ }
  if (response.ok) return body;
  throw Object.assign(new Error(body?.reason || body?.error || `HTTP ${response.status}`), {status: response.status, body});
}

export const api = {
  // options: fetch options, for example {signal}.
  get(path, params = {}, options = {}) {
    const query = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== null && v !== undefined)).toString();
    return call(query ? `${path}?${query}` : path, options);
  },

  post(path, body, options = {}) {
    return call(path, {...options, method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  },

  // A restarted server has a new token. Takes it from a fresh copy of the page, so nothing open here is lost to a reload.
  // True when the token changed.
  async renewToken() {
    try {
      const page = await (await fetch("/")).text();
      const fresh = /<meta name="isaya-db-token" content="([^"]+)"/.exec(page)?.[1];
      if (!fresh || fresh === tokenTag().content) return false;
      tokenTag().content = fresh;
      return true;
    } catch {
      return false;
    }
  },
};
