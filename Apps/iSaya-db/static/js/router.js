// The address: #/s/<sourceId>/<schema>/<table>?sort=asc:title&f=["col","text"]&q=text&limit=200
// A route is {source, table: {schema, name} | null, sort: [{column, direction}], filters: [[column, text]], search, limit}.
// Changes made by the page go in with replaceState or pushState (no event); back and forward fire popstate.
export const LIMITS = [50, 200, 1000];
const SOURCE_ID = /^[0-9a-f]{16}$/;

const unescape = (s) => { try { return decodeURIComponent(s); } catch { return s; } };

export function parse(hash = location.hash) {
  const route = {source: null, table: null, sort: [], filters: [], search: "", limit: LIMITS[0]};
  const [path, query = ""] = hash.replace(/^#/, "").split("?", 2);
  const parts = path.split("/"); // "", "s", id, schema, table
  if (parts[1] !== "s" || !SOURCE_ID.test(parts[2] || "")) return route;
  route.source = parts[2];
  if (parts.length === 5 && parts[4] !== "") route.table = {schema: unescape(parts[3]), name: unescape(parts[4])};
  const params = new URLSearchParams(query);
  for (const item of params.getAll("sort").slice(0, 4)) {
    const at = item.indexOf(":");
    const direction = item.slice(0, at);
    if (at > 0 && (direction === "asc" || direction === "desc")) route.sort.push({column: item.slice(at + 1), direction});
  }
  for (const item of params.getAll("f").slice(0, 20)) {
    try {
      const pair = JSON.parse(item);
      if (Array.isArray(pair) && pair.length === 2 && typeof pair[0] === "string" && typeof pair[1] === "string") route.filters.push(pair);
    } catch { /* a broken filter is left out */ }
  }
  route.search = (params.get("q") || "").slice(0, 200);
  const limit = Number(params.get("limit"));
  if (LIMITS.includes(limit)) route.limit = limit;
  return route;
}

export function href(route) {
  if (!route.source) return location.pathname;
  let hash = `#/s/${route.source}`;
  if (route.table) hash += `/${encodeURIComponent(route.table.schema)}/${encodeURIComponent(route.table.name)}`;
  const params = new URLSearchParams();
  for (const s of route.sort || []) params.append("sort", `${s.direction}:${s.column}`);
  for (const f of route.filters || []) params.append("f", JSON.stringify(f));
  if (route.search) params.set("q", route.search);
  if (route.limit && route.limit !== LIMITS[0]) params.set("limit", String(route.limit));
  const query = params.toString();
  return query ? `${hash}?${query}` : hash;
}

export function push(route) {
  const target = href(route);
  if (target !== location.pathname + location.hash) history.pushState(null, "", target);
}

export function replace(route) {
  const target = href(route);
  if (target !== location.pathname + location.hash) history.replaceState(null, "", target);
}

export function back() {
  history.back();
}

// onRoute(route) after back, forward or a hand-edited address.
export function start(onRoute) {
  addEventListener("popstate", () => onRoute(parse()));
}
