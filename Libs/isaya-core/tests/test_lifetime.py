"""lifetime: when a server stops. Every clock here is a fake; check() is called by hand, as its loop would."""
import threading

import pytest

from isaya_core import lifetime


class World:
    def __init__(self, window=False):
        self.now, self.window = 1000.0, window
        self.life = lifetime.Lifetime(lambda: self.window, lambda: self.now)
        self.life.check()

    def run(self, seconds, beats=(), every=1):
        """Lets time pass, checking each second; the pages in `beats` report every `every` seconds. True when it decided to stop."""
        for n in range(int(seconds)):
            self.now += 1
            if n % every == 0:
                for page in beats:
                    self.life.seen(page)
            if self.life.check():
                return True
        return False


@pytest.fixture
def world():
    return World()


def test_the_last_goodbye_stops_it_after_a_short_wait(world):
    world.life.seen("a")
    world.life.bye("a")
    assert not world.run(lifetime.CLOSING_SECONDS - 1)
    assert world.run(2) and world.life.stopping
    assert not world.life.check()  # said once


def test_a_reload_is_heard_again(world):
    world.life.seen("a")
    world.life.bye("a")
    world.run(1)
    world.life.loading()  # the browser asks for the page; a slow start may take long to its first heartbeat
    assert not world.run(40)
    world.life.seen("b")
    assert not world.run(100, beats="b")


def test_a_page_that_never_comes_after_its_request(world):
    world.life.seen("a")
    world.life.bye("a")
    world.life.loading()
    assert world.run(lifetime.LOADING_SECONDS + lifetime.CLOSING_SECONDS + 2)


def test_a_page_closed_before_its_first_heartbeat(world):
    world.life.loading()
    world.life.bye("a")
    assert world.run(lifetime.CLOSING_SECONDS + 1)


def test_a_goodbye_never_counts_for_a_hidden_window(world):
    """The main window is minimized and reports once a minute; a second one closes."""
    world.life.seen("main")
    world.life.seen("popout")
    world.life.bye("popout")
    assert not world.run(600, beats=["main"], every=60)
    assert "closed" not in world.life.ping()


def test_the_main_window_closes_and_the_popout_stays(world):
    world.life.seen("main")
    world.life.seen("popout")
    world.life.bye("main")
    assert not world.run(100, beats=["popout"])
    world.life.bye("popout")
    assert world.run(10)


def test_a_crash_stops_it_only_after_a_long_silence(world):
    world.life.seen("a")
    assert not world.run(lifetime.SILENCE_SECONDS - 2)
    assert world.run(5)


def test_silence_with_a_window_on_the_screen_never_stops_it():
    world = World(window=True)
    world.life.seen("a")
    assert not world.run(3 * lifetime.SILENCE_SECONDS)
    world.window = False
    assert world.run(lifetime.SILENCE_SECONDS + 5)


def test_nobody_ever_came(world):
    assert not world.run(lifetime.SILENCE_SECONDS - 5)
    assert world.run(10)


def test_sleep_does_not_count(world):
    world.life.seen("a")
    world.run(10, beats="a")
    world.now += 9 * 3600
    assert not world.life.check() and not world.run(60)
    assert not world.run(60, beats="a")
    world.life.bye("a")
    world.now += 9 * 3600  # asleep right after the goodbye
    assert not world.life.check()
    assert world.run(10)


def test_running_work_is_finished_first(world):
    world.life.seen("a")
    world.life.bye("a")
    with world.life.work():
        assert not world.run(1000)
    assert world.run(2)


def test_a_page_that_comes_back_during_the_work_keeps_it(world):
    world.life.seen("a")
    world.life.bye("a")
    with world.life.work():
        world.run(20)
        world.life.seen("b")
    assert not world.run(60, beats="b")


def test_a_hold_ends_once_a_page_is_heard(world):
    # a click on the shortcut of an open window: closing it right after must not wait for the hold
    world.life.seen("a")
    world.life.hold()
    world.life.seen("a")
    world.life.bye("a")
    assert world.run(lifetime.CLOSING_SECONDS + 1)


def test_a_launcher_holds_it(world):
    world.life.seen("a")
    world.life.bye("a")
    world.run(3)
    assert world.life.hold() is True
    assert not world.run(lifetime.HOLD_SECONDS - 1)
    world.life.loading()
    assert not world.run(30)


def test_a_launcher_that_comes_too_late_is_told(world):
    world.life.seen("a")
    world.life.bye("a")
    assert world.run(10)
    assert world.life.hold() is False and world.life.ping()["stopping"] is True


def test_ping(world):
    assert world.life.ping() == {"since_poll": None}
    world.life.seen("a")
    world.now += 2.04
    assert world.life.ping() == {"since_poll": 2.0}
    world.life.bye("a")
    assert world.life.ping()["closed"] is True
    world.life.seen("b")
    assert "closed" not in world.life.ping()


@pytest.mark.parametrize("sent, kept", [("a-1", "a-1"), (None, ""), (7, ""), ("x" * 65, ""), ("a b", ""), ("ä", "")])
def test_page_ids(sent, kept):
    assert lifetime.page_id(sent) == kept


def test_without_start_nothing_ever_stops():
    life = lifetime.Lifetime()
    life.seen("a")
    life.bye("a")
    assert not [t for t in threading.enumerate() if t.name == "lifetime"] and not life.stopping


def test_start_calls_stop_once():
    world, done = World(), threading.Event()
    world.life.seen("a")
    world.life.bye("a")

    def sleep(_):
        world.now += 1
    world.life.start(done.set, sleep)
    assert done.wait(5) and world.life.stopping


def test_quit_waits_for_the_work():
    life, done = lifetime.Lifetime(), threading.Event()
    with life.work():
        life.quit(done.set)
        assert life.ping()["stopping"] is True and not done.wait(0.1)
    assert done.wait(5)
