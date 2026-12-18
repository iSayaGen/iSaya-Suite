// Shared state and a tiny event bus. Events (data in braces):
//   source:open {source}  table:open {table}  page:loaded {columns, key_columns, rows}  row:select {table, key, row, columns}
//   fk:follow {table, fk, values}  nav:back  source:gone {id}  view:change {filters}
//   table:pick {table}  (a table was clicked in the list, a card or a panel line: the Table tab shows it)
//   column:pick {table, column}  (a heading name or a column in a card was clicked: the Column tab shows it)
//   query:select {columns, row, index}  (a query result row was clicked: the Row tab shows it)  query:result  (a new result)
const handlers = new Map();

export const state = {
  // source: {id, name, folder, capabilities, tables:[{schema,name,kind}]} or null. table: {schema, name} or null.
  // sort: [{column, direction}]. filters: [[column, text]] as typed (the page turns them into API filters).
  // cursor: the cursor of the shown page (null for the first); cursorStack: the cursors of the pages before it.
  // selected: the row key {column: value} or null.
  current: {source: null, table: null, sort: [], filters: [], search: "", limit: 50, cursor: null, cursorStack: [], selected: null},

  // Hooks other tasks fill in. chips: function (host, {columns, filters, onChange(filters)}) -> optional cleanup function.
  filterUI: {chips: null},

  on(event, fn) {
    if (!handlers.has(event)) handlers.set(event, new Set());
    handlers.get(event).add(fn);
    return fn;
  },

  off(event, fn) {
    handlers.get(event)?.delete(fn);
  },

  // One failing listener never stops the others.
  emit(event, data) {
    for (const fn of [...(handlers.get(event) || [])]) {
      try { fn(data); } catch (e) { console.error(`handler of ${event} failed`, e); }
    }
  },
};
