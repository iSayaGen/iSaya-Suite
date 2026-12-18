"""windowplace.py: the window's place is kept only when it makes sense, and used only while its screen is connected."""
import pytest

from isaya_core import windowplace as place

GOOD = {"x": -625.4, "y": -1440, "w": 1258, "h": 1398, "screen": {"w": 2560, "h": 1440}}


def test_a_place_is_cleaned_to_whole_pixels():
    assert place.clean(GOOD) == {"x": -625, "y": -1440, "w": 1258, "h": 1398, "screen": {"w": 2560, "h": 1440}}


@pytest.mark.parametrize("bad", [None, [], {}, {**GOOD, "x": "1"}, {**GOOD, "w": 10}, {**GOOD, "y": 10**9}, {**GOOD, "h": True},
                                 {**GOOD, "screen": None}, {**GOOD, "screen": {"w": 2560}}, {**GOOD, "x": float("nan")}])
def test_anything_else_is_not_a_place(bad):
    with pytest.raises(ValueError):
        place.clean(bad)


def test_save_and_load_round_trip(tmp_path):
    assert place.load(tmp_path) is None
    place.save(tmp_path, place.clean(GOOD))
    assert place.load(tmp_path)["x"] == -625 and not list(tmp_path.glob("*.tmp"))
    (tmp_path / place.FILE).write_text("{broken", encoding="utf-8")
    assert place.load(tmp_path) is None


def test_flags_only_while_a_screen_of_that_size_is_connected():
    saved = place.clean(GOOD)
    assert place.flags(saved, [(1536, 864), (2561, 1439)]) == ["--window-size=1258,1398", "--window-position=-625,-1440"]
    assert place.flags(saved, [(1536, 864)]) == []
    assert place.flags(saved, None) == [] and place.flags(None, [(2560, 1440)]) == []


def test_a_minimized_window_is_not_a_place():
    for parked in ({**GOOD, "x": -32000, "y": -32000}, {**GOOD, "x": -25600}, {**GOOD, "y": -10667}):
        with pytest.raises(ValueError):
            place.clean(parked)


def test_a_screen_of_the_same_size_elsewhere_does_not_bring_a_window_back_off_screen():
    main = place._reach(0, 0, 1920, 1080, 1.0, 1.0)
    beside = place._reach(1920, 0, 3840, 1080, 1.0, 1.0)
    saved = place.clean({"x": 2000, "y": 100, "w": 900, "h": 700, "screen": {"w": 1920, "h": 1080}})
    assert place.flags(saved, [main, beside]) == ["--window-size=900,700", "--window-position=2000,100"]
    assert place.flags(saved, [main]) == []


def test_a_screen_with_another_scale_above_the_main_one_is_reached():
    main = place._reach(0, 0, 1920, 1080, 1.25, 1.25)
    above = place._reach(-937, -2160, 2903, 0, 1.5, 1.25)
    assert above[:2] == (2560, 1440)
    saved = place.clean(GOOD)
    assert place.flags(saved, [main, above]) == ["--window-size=1258,1398", "--window-position=-625,-1440"]
