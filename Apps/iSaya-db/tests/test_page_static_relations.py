"""The diagram's relation-kind helpers (pure, no DOM), run with Node when it is installed: one-to-one versus many-to-one, the
zero-or-one end, link tables, and the words the Table tab shows for a table's neighbours."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from isaya_db import server

JS = Path(server.STATIC) / "js"
NODE = shutil.which("node")

SCRIPT = """
import {relationOf, linkOf, neighbours, endWords, route} from %(layout)s;
const col = (name, pk = false, nullable = true) => ({name, type: "INTEGER", pk, nullable});
const ref = (name) => ({schema: "main", name});
const fk = (id, columns, to, ref_columns = ["id"]) => ({id, columns, ref_table: ref(to), ref_columns});
const t = (name, columns, foreign_keys = [], unique_sets = []) => ({schema: "main", name, kind: "table", columns, foreign_keys, unique_sets});
const albums = t("albums", [col("id", true, false)]);
const tracks = t("tracks", [col("id", true, false), col("album_id", false, false), col("genre_id")],
  [fk("t#0", ["album_id"], "albums"), fk("t#1", ["genre_id"], "genres")]);
const genres = t("genres", [col("id", true, false)]);
const profile = t("profile", [col("id", true, false), col("album_id", false, false)], [fk("p#0", ["album_id"], "albums")], [["album_id"]]);
const pk_fk = t("extra", [col("album_id", true, false)], [fk("e#0", ["album_id"], "albums")]);
const playlists = t("playlists", [col("id", true, false)]);
const pt = t("playlist_tracks", [col("playlist_id", true, false), col("track_id", true, false), col("position")],
  [fk("l#0", ["playlist_id"], "playlists"), fk("l#1", ["track_id"], "tracks")]);
const composite = t("one_pk", [col("a", true, false), col("b", true, false), col("c")], [fk("c#0", ["a"], "albums"), fk("c#1", ["c"], "genres")]);
const all = [albums, tracks, genres, profile, pk_fk, playlists, pt, composite];
const named = (list) => list.map((x) => [x.table.name, x.kind, x.columns, x.via || null]);
const out = {
  manyToOne: relationOf(tracks, tracks.foreign_keys[0]),
  optional: relationOf(tracks, tracks.foreign_keys[1]),
  uniqueIndex: relationOf(profile, profile.foreign_keys[0]),
  pkIsFk: relationOf(pk_fk, pk_fk.foreign_keys[0]),
  words: [endWords(relationOf(tracks, tracks.foreign_keys[1])), endWords(relationOf(profile, profile.foreign_keys[0]))],
  links: all.map((x) => (linkOf(x) || []).map((f) => f.id)),
  tracksNear: {points: named(neighbours(all, tracks).points), pointed: named(neighbours(all, tracks).pointed)},
  albumsNear: named(neighbours(all, albums).pointed),
  playlistsNear: named(neighbours(all, playlists).pointed),
  ends: [route({x: 0, y: 0, w: 100, h: 50}, 10, {x: 300, y: 0, w: 100, h: 50}, 10, "a"), route({x: 300, y: 0, w: 100, h: 50}, 10, {x: 0, y: 0, w: 100, h: 50}, 10, "a")]
    .map((r) => [r.s1, r.s2]),
};
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(NODE is None, reason="Node is not installed")
def test_relation_kinds_and_link_tables():
    script = SCRIPT % {"layout": json.dumps((JS / "diagram_layout.js").as_uri())}
    done = subprocess.run([NODE, "--input-type=module", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["manyToOne"] == {"one": False, "optional": False}
    assert out["optional"] == {"one": False, "optional": True}
    assert out["uniqueIndex"] == {"one": True, "optional": False}  # a unique index makes it one-to-one
    assert out["pkIsFk"] == {"one": True, "optional": False}  # the FK is the whole primary key
    assert out["words"] == [["many", "zero or one"], ["one", "one"]]
    assert out["links"] == [[], [], [], [], [], [], ["l#0", "l#1"], []]  # only playlist_tracks; a PK of one FK plus a plain column is no link
    assert out["tracksNear"]["points"] == [["albums", "many → one", ["album_id"], None], ["genres", "many → zero or one", ["genre_id"], None]]
    assert out["tracksNear"]["pointed"] == [["playlist_tracks", "one → many", ["track_id"], None], ["playlists", "many ↔ many", [], "playlist_tracks"]]
    assert out["albumsNear"] == [["tracks", "one → many", ["album_id"], None], ["profile", "one → one", ["album_id"], None],
                                 ["extra", "one → one", ["album_id"], None], ["one_pk", "one → many", ["a"], None]]
    assert out["playlistsNear"] == [["playlist_tracks", "one → many", ["playlist_id"], None], ["tracks", "many ↔ many", [], "playlist_tracks"]]
    assert out["ends"] == [[1, -1], [-1, 1]]  # leaving right, arriving at the left edge; and the other way round
