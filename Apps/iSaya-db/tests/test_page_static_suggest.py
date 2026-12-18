"""The query box's suggestion logic (suggest.js: context, aliases, matching, ranking, quoting) run with Node when it is installed,
and the wiring of suggestions, the list click rule and the table peek in the page's files."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from isaya_db import server

STATIC = Path(server.STATIC)
JS = STATIC / "js"
NODE = shutil.which("node")

SCRIPT = """
import {suggest, aliasMap, references, tokens, FUNCTIONS} from %(suggest)s;
const col = (name, type = "int") => ({name, type});
const T = [
  {schema: "main", name: "plays", kind: "table", columns: [col("id"), col("track_id"), col("played_at", "text"), col("ms")]},
  {schema: "main", name: "playlists", kind: "table", columns: [col("id"), col("name", "text")]},
  {schema: "main", name: "playlist_tracks", kind: "table", columns: [col("playlist_id"), col("track_id")]},
  {schema: "main", name: "tracks", kind: "table", columns: [col("id"), col("title", "text"), col("album_id")]},
  {schema: "main", name: "order", kind: "table", columns: [col("id"), col('artist "alias"', "text")]},
  {schema: "main", name: "top_tracks", kind: "view", columns: [col("title", "text"), col("plays")]},
  {schema: "aux", name: "notes", kind: "table", columns: [col("body", "text")]},
];
const at = (text, opts) => { const i = text.indexOf("|"); return suggest(text.replace("|", ""), i, T, opts); };
const names = (r) => (r ? r.items.map((x) => x.name) : null);
const brief = (r) => (r ? {from: r.from, to: r.to, prefix: r.prefix, context: r.context, names: names(r)} : null);
const out = {
  from: brief(at("SELECT * FROM pl|")),
  fromKinds: at("SELECT * FROM pl|").items.map((x) => x.kind),
  fromAll: names(at("SELECT * FROM |", {force: true})),
  fromEmptyAuto: at("SELECT * FROM |"),
  join: names(at("SELECT * FROM plays JOIN tr|")),
  comma: names(at("SELECT * FROM plays p, tr|")),
  commaSelect: at("SELECT a, |", {force: true}).context,
  commaInParens: at("SELECT * FROM plays WHERE id IN (1, |", {force: true}).context,
  alias: brief(at("SELECT * FROM plays p WHERE p.|")),
  aliasAs: names(at("SELECT * FROM tracks AS t WHERE t.ti|")),
  aliasQuoted: names(at('SELECT * FROM tracks "tt" WHERE tt.|')),
  tableName: names(at("SELECT * FROM plays WHERE plays.m|")),
  schemaName: names(at("SELECT * FROM main.pl|")),
  schemaDot: names(at("SELECT * FROM aux.|")),
  unknownDot: at("SELECT * FROM plays WHERE zz.|"),
  types: at("SELECT * FROM plays p WHERE p.|").items.map((x) => x.type),
  counts: at("SELECT * FROM pl|").items.map((x) => x.table),
  general: names(at("SELECT tr| FROM plays", {})),
  generalKw: names(at("SELECT * FROM plays WHERE id = 1 ORD|")),
  generalMixed: names(at("SELECT * FROM plays p JOIN tracks t ON p.track_id = t.id WHERE i|")),
  noTables: names(at("SEL|")),
  upper: at("SEL|").items[0].insert,
  lower: at("sel|").items[0].insert,
  force: names(at("SELECT * FROM plays |", {force: true})).slice(0, 5),
  forceEmpty: at("|", {force: true}) !== null,
  autoEmpty: at("SELECT |"),
  aliasSpot: at("SELECT * FROM plays p|"),
  aliasSpotAs: at("SELECT * FROM plays AS p|"),
  aliasSpotForced: at("SELECT * FROM plays p|", {force: true}) !== null,
  inString: at("SELECT * FROM plays WHERE name = 'pl|"),
  inComment: at("SELECT 1 -- pl|"),
  inBlock: at("SELECT /* pl|"),
  afterBlock: brief(at("SELECT /* x */ * FROM pl|")).names,
  afterString: at("SELECT 'a' |"),
  number: at("SELECT 12|"),
  exactOnly: at("SELECT * FROM tracks|"),
  shortFirst: names(suggest("SELECT * FROM pl", 16, [T[2], T[1], T[0]])),
  exactMore: names(at("SELECT * FROM play|")),
  rankExact: names(at("SELECT * FROM plays WHERE p|")).slice(0, 3),
  rankCase: names(at("SELECT * FROM T|")),
  quoteTable: at("SELECT * FROM or|").items.map((x) => x.insert),
  quoteColumn: at('SELECT * FROM "order" o WHERE o.|').items.map((x) => x.insert),
  openQuote: (() => { const r = at('SELECT * FROM "pl|'); return r && [r.from, r.prefix, names(r)]; })(),
  view: at("SELECT * FROM top|").items.map((x) => [x.kind, x.insert]),
  otherSchema: at("SELECT * FROM no|").items.map((x) => [x.name, x.insert]),
  midWord: (() => { const r = at("SELECT * FROM pl|ays WHERE 1"); return r && [r.from, r.to]; })(),
  refs: references("SELECT * FROM plays p JOIN tracks AS t ON 1, nope n, (SELECT 1) JOIN \\"order\\" o", T).map((r) => [r.table?.name ?? null, r.alias]),
  refsComma: references("SELECT * FROM plays p, tracks t, playlists WHERE 1", T).map((r) => [r.table?.name, r.alias]),
  refsKeywordIsNotAlias: references("SELECT * FROM plays WHERE 1 GROUP BY id", T).map((r) => [r.table.name, r.alias]),
  map: [...aliasMap("SELECT * FROM plays p JOIN tracks t", T)].map(([k, v]) => [k, v.name]),
  kwStart: names(at("sel|")),
  kwStartAfterSemi: names(at("SELECT 1; wi|")),
  kwClause: brief(at("SELECT * FROM plays w|")),
  kwClauseAll: names(at("SELECT * FROM plays g|")),
  kwClauseJoinAlias: names(at("SELECT * FROM plays p JOIN tracks t o|")),
  kwClauseAs: names(at("SELECT * FROM plays AS p o|")),
  kwClauseSchema: names(at("SELECT * FROM main.plays l|")),
  kwClauseComma: names(at("SELECT * FROM plays p, tracks t li|")),
  kwClauseNoColumns: names(at("SELECT * FROM plays i|")),
  kwAfterAs: at("SELECT a AS w|"),
  kwAfterWhere: names(at("SELECT * FROM plays WHERE m|")).slice(0, 4),
  kwAfterOn: names(at("SELECT * FROM plays p JOIN tracks t ON t.id = p.track_id AN|")),
  kwSelect: names(at("SELECT dis| FROM plays")),
  kwSelectCase: names(at("SELECT ca| FROM plays")),
  fnCount: at("SELECT co| FROM plays").items.filter((x) => x.kind === "function").map((x) => [x.name, x.insert, x.hint]),
  fnCase: [at("SELECT cou|").items[0].insert, at("SELECT COU|").items[0].insert, at("select cou|").items[0].insert],
  fnOrder: at("SELECT * FROM plays WHERE i|").items.map((x) => x.kind).filter((k, i, a) => a.indexOf(k) === i),
  fnNotAfterFrom: at("SELECT * FROM co|"),
  fnNotAtStart: at("co|"),
  fnMidWord: (() => { const r = at("SELECT co|unt(x) FROM plays"); return r && [r.from, r.to]; })(),
  fnPairRest: at("SELECT * FROM plays GRO| BY id").items.map((x) => x.insert),
  fnPairRestFull: at("SELECT * FROM plays GRO|UP BY id").items.map((x) => x.insert),
  fnPairMid: at("SELECT * FROM plays ORD|").items.map((x) => x.insert),
  fnList: FUNCTIONS,
  readOnlyStart: names(at("|", {force: true})),
  readOnlyWords: ["SELECT * FROM plays WHERE com|", "SELECT * FROM plays WHERE ins|", "SELECT * FROM plays WHERE dro|", "SELECT * FROM plays WHERE en|"]
    .map((s) => names(at(s, {force: true}) ?? {items: []})),
  fnHints: at("SELECT cou|").items.map((x) => x.hint),
  tokensJoin: ["SELECT 'a''b' -- c\\n/* d */ \\"e\\"\\"f\\" [g h] 12 x.y", "'open", '"open'].map((s) => tokens(s).map((t) => t.text).join("") === s),
};
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def out():
    if NODE is None:
        pytest.skip("Node is not installed")
    script = SCRIPT % {"suggest": json.dumps((JS / "suggest.js").as_uri())}
    done = subprocess.run([NODE, "--input-type=module", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_tables_after_from_join_and_comma(out):
    assert out["from"] == {"from": 14, "to": 16, "prefix": "pl", "context": "tables",
                           "names": ["plays", "playlists", "playlist_tracks"]}
    assert out["fromKinds"] == ["table"] * 3
    assert out["fromAll"][:3] == ["plays", "playlists", "playlist_tracks"] and "top_tracks" in out["fromAll"] and "aux.notes" in out["fromAll"]
    assert out["fromEmptyAuto"] is None  # only Ctrl+Space opens it with nothing typed
    assert out["join"] == ["tracks"]
    assert out["comma"] == ["tracks"]
    assert out["commaSelect"] == "general" and out["commaInParens"] == "general"


def test_columns_after_a_dot_with_aliases(out):
    assert out["alias"] == {"from": 30, "to": 30, "prefix": "", "context": "columns", "names": ["id", "track_id", "played_at", "ms"]}
    assert out["types"] == ["int", "int", "text", "int"]
    assert out["aliasAs"] == ["title"]
    assert out["aliasQuoted"] == ["id", "title", "album_id"]
    assert out["tableName"] == ["ms"]
    assert out["schemaName"] == ["plays", "playlists", "playlist_tracks"]  # main.pl: tables
    assert out["schemaDot"] == ["aux.notes"]
    assert out["unknownDot"] is None


def test_columns_then_keywords_otherwise(out):
    assert out["general"] == ["track_id", "trim(", "trunc("]  # a column of the named table, then functions, then keywords (no write-only words)
    assert out["generalKw"][:1] == ["ORDER BY"]
    assert out["generalMixed"].count("id") == 1  # one line per column name, not per table
    assert "IN" in out["generalMixed"] and "INSERT" not in out["generalMixed"]
    assert out["noTables"][0] == "SELECT"
    assert out["upper"] == "SELECT" and out["lower"] == "select"
    assert out["force"] == ["id", "track_id", "played_at", "ms", "ALL"]
    assert out["forceEmpty"] is True
    assert out["autoEmpty"] is None


def test_no_suggestions_where_a_name_does_not_go(out):
    assert out["inString"] is None and out["inComment"] is None and out["inBlock"] is None
    assert out["afterBlock"] == ["plays", "playlists", "playlist_tracks"]
    assert out["afterString"] is None and out["number"] is None
    assert out["aliasSpot"] is None and out["aliasSpotAs"] is None and out["aliasSpotForced"] is True
    assert out["exactOnly"] is None  # the typed word is the only choice: nothing to add
    assert out["shortFirst"] == ["plays", "playlists", "playlist_tracks"]  # the schema lists them the other way round: shorter first
    assert out["exactMore"][:3] == ["plays", "playlists", "playlist_tracks"]


def test_ranking_quoting_and_ranges(out):
    assert out["rankExact"] == ["played_at", "pi(", "pow("]  # columns, then functions, then keywords
    assert out["rankCase"] == ["tracks", "top_tracks"]  # same kind: the schema's order
    assert out["quoteTable"] == ['"order"']
    assert out["quoteColumn"] == ["id", '"artist ""alias"""']
    assert out["openQuote"] == [14, "pl", ["plays", "playlists", "playlist_tracks"]]
    assert out["view"] == [["view", "top_tracks"]]
    assert out["otherSchema"] == [["aux.notes", "aux.notes"]]
    assert out["midWord"] == [14, 19]  # the rest of the word is replaced too


def test_references_and_aliases(out):
    assert out["refs"] == [["plays", "p"], ["tracks", "t"], ["order", "o"]]  # a comma after ON is not a FROM list
    assert out["refsComma"] == [["plays", "p"], ["tracks", "t"], ["playlists", None]]
    assert out["refsKeywordIsNotAlias"] == [["plays", None]]
    assert out["map"] == [["p", "plays"], ["t", "tracks"]]
    assert out["tokensJoin"] == [True] * 3


def test_keywords_open_by_themselves(out):
    assert out["kwStart"][0] == "SELECT"
    assert out["kwStartAfterSemi"] == ["WITH"]
    assert out["kwClause"]["context"] == "clause" and out["kwClause"]["names"] == ["WHERE"]
    assert out["kwClauseAll"] == ["GROUP BY"]
    assert out["kwClauseJoinAlias"] == ["ON", "ORDER BY"] and out["kwClauseAs"] == ["ON", "ORDER BY"]
    assert out["kwClauseSchema"] == ["LEFT JOIN", "LIMIT"]
    assert out["kwClauseComma"] == ["LIMIT"]
    assert out["kwClauseNoColumns"] == ["INNER JOIN", "INTERSECT"]  # no column "id" here: a new word may be an alias
    assert out["kwAfterAs"] is None
    assert out["kwAfterWhere"][0] == "ms"  # columns first
    assert out["kwAfterOn"][0] == "AND"
    assert out["kwSelect"] == ["DISTINCT"] and out["kwSelectCase"][:2] == ["CASE", "CAST"]
    assert out["fnPairRest"] == ["GROUP"] and out["fnPairRestFull"] == ["GROUP"] and out["fnPairMid"] == ["ORDER BY"]


def test_functions(out):
    assert out["fnCount"] == [["count(", "count(", "count(x)"], ["concat(", "concat(", "concat(a, b)"],
                              ["coalesce(", "coalesce(", "coalesce(a, b)"], ["concat_ws(", "concat_ws(", "concat_ws(sep, a, b)"]]  # shorter first
    assert out["fnCase"] == ["count(", "COUNT(", "count("]  # the typed case: lower only for all-lower input
    assert out["fnOrder"][:3] == ["column", "function", "keyword"]
    assert out["fnNotAfterFrom"] is None and out["fnNotAtStart"] is None  # a statement starts with SELECT / WITH / VALUES only
    assert out["fnMidWord"] == [7, 12]  # the rest of the word is replaced; query.js keeps the bracket that is there
    assert out["fnHints"][0] == "count(x)"
    assert len(out["fnList"]) == len(set(out["fnList"])) > 50


def test_the_pieces_are_wired_in():
    query = (JS / "query.js").read_text(encoding="utf-8")
    assert 'from "./suggest.js"' in query and "suggest(" in query
    assert "Tab / Enter insert" in query and "Esc close" in query
    css = (STATIC / "css" / "query.css").read_text(encoding="utf-8")
    assert ".qsug" in css and ".qk.k-function" in css and "--yellow" in css
    main = (JS / "main.js").read_text(encoding="utf-8")
    assert "▦" in main and "◫" in main and "Rows ·" not in main
    assert "Open rows ›" in (JS / "tablepanel.js").read_text(encoding="utf-8")
    tables = (JS / "tables.js").read_text(encoding="utf-8")
    assert "dblclick" in tables and "dragstart" in tables and "altKey" in tables
    diagram = (JS / "diagram.js").read_text(encoding="utf-8")
    assert "altKey" in diagram and "justInserted" not in diagram
    assert not re.search(r"justInserted|armed", query)


def test_only_reading_keywords_are_offered(out):
    assert out["readOnlyStart"] == ["SELECT", "VALUES", "WITH"]
    com, ins, dro, en = out["readOnlyWords"]
    assert "COMMIT" not in com and "INSERT" not in ins and "DROP" not in dro
    assert "END" in en  # CASE ... END stays
