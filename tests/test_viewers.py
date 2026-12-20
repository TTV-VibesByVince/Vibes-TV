"""3.1: goals, share moments, welcomes, loyalty streaks and !watchtime on TikTok."""
import pytest

from viewers import Viewers, duration

HOUR, DAY = 3600, 86400


def viewer(name, avatar=""):
    return {"user": name.lower(), "display": name, "avatar": avatar}


class Clock:
    def __init__(self):
        self.now = 1_800_000_000

    def __call__(self):
        return self.now


@pytest.fixture
def crowd(tmp_path):
    clock = Clock()
    v = Viewers(tmp_path / "v.db", clock=clock)
    v.t = clock
    yield v
    v.close()


def a_live(v, room, people=(), hours=2, gap=DAY):
    """A whole live: these people like something in it. Ends with the clock a day on."""
    v.went_live(room)
    out = {p: v.seen(viewer(p)) for p in people}
    v.t.now += int(hours * HOUR)
    v.tick(True)
    v.tick(False)
    v.t.now += int(gap)
    return out


@pytest.fixture
def live(srv):
    """Everything on, and TikTok connected to a live; nothing to learn first."""
    srv.S.data.update(tiktok_username="me", tiktok_welcome_new=True, tiktok_welcome_back=True, tiktok_welcome_away=True,
                      tiktok_streaks_on=True, tiktok_watch_on=True, tiktok_share_on=True, tiktok_welcome_learn=0.0)
    srv.crowd.clock = srv.crowd.t = Clock()
    srv.tiktok.state = "live"
    srv.tiktok_stats.new_live("now")
    return srv


def queued(srv):
    return [m["msg"] for m in srv.MOMENTS["queue"]] + list(srv.CARDS["queue"])


# ── the viewer list ──
def test_watch_time_counts_between_signs_but_not_after_they_left(crowd):
    crowd.went_live("a")
    assert crowd.seen(viewer("Ann"), active=False) is None                  # just joined: not kept yet
    assert crowd.person("ann") is None
    crowd.t.now += 10 * 60
    crowd.seen(viewer("Ann"), chat=True)                                     # ten minutes since they joined
    assert crowd.person("ann")["watched"] == 10 * 60
    crowd.t.now += 25 * 60
    crowd.seen(viewer("Ann"))
    assert crowd.person("ann")["watched"] == 35 * 60
    crowd.t.now += 2 * HOUR                                                  # a long silence counts for half an hour at most
    crowd.seen(viewer("Ann"))
    assert crowd.person("ann")["watched"] == 65 * 60
    crowd.t.now += 20 * 60
    crowd.seen(viewer("Ann"), active=False)                                  # joined again: they'd left somewhere in between
    assert crowd.person("ann")["watched"] == 70 * 60


def test_time_between_two_lives_never_counts(crowd):
    a_live(crowd, "a", ["Ann"])
    was = crowd.person("ann")["watched"]
    crowd.went_live("b")
    assert crowd.seen(viewer("Ann"))["arrived"]
    assert crowd.person("ann")["watched"] == was
    crowd.t.now += 20 * 60                                                   # dropped, back in a new room: the same live...
    live = crowd.live
    crowd.went_live("c")
    assert crowd.live == live
    crowd.seen(viewer("Ann"))
    assert crowd.person("ann")["watched"] == was                             # ... but not the time it was down


def test_streaks_grow_forgive_once_and_start_over(crowd):
    for n in range(1, 4):
        assert a_live(crowd, f"r{n}", ["Ann", "Bob"])["Ann"]["streak"] == n
    a_live(crowd, "r4", ["Bob"])                                             # Ann misses one
    got = a_live(crowd, "r5", ["Ann", "Bob"])
    assert got["Ann"]["streak"] == 4 and got["Ann"]["grew"] and got["Bob"]["streak"] == 5
    a_live(crowd, "r6", ["Bob"])                                             # and another, too soon
    assert a_live(crowd, "r7", ["Ann"])["Ann"]["streak"] == 1
    crowd.went_live("r8")
    assert crowd.seen(viewer("Bob"), grace=False)["streak"] == 1             # missed r7, with forgiving off


def test_a_short_test_live_breaks_nobodys_streak(crowd):
    a_live(crowd, "a", ["Ann"])
    a_live(crowd, "oops", [], hours=0.05)
    assert a_live(crowd, "b", ["Ann"])["Ann"]["streak"] == 2


def test_who_is_new(crowd):
    a_live(crowd, "a", ["Ann"])                                              # liked once, never chatted
    crowd.went_live("b")
    assert not crowd.seen(viewer("Ann"), chat=True)["new"]                   # been here before, so not a first-timer
    crowd.seen(viewer("Cy"))
    assert crowd.seen(viewer("Cy"), chat=True)["new"]
    assert not crowd.seen(viewer("Cy"), chat=True)["new"]


def test_it_learns_the_regulars_from_wrapped(srv, tmp_path):
    clock = Clock()
    srv.S.data["wrapped_on"] = True
    rec = srv.wrapped.Recorder(srv.S, tmp_path / "wrapped.db", set, clock=clock)
    rec.start()
    for room, people in (("1", ["Ann", "Bob"]), ("2", ["Ann", "Off"]), ("3", ["Ann", "Bob"])):
        rec.record("went_live", "tiktok", room)
        for p in people:
            rec.record("tiktok", "like", viewer(p), count=5)
        clock.now += 2 * HOUR
        rec.record("went_live", "tiktok", room)
        clock.now += DAY
    rec.record("tiktok", "chat", viewer("Off"), text="!wrapped off")
    rec.close()
    v = Viewers(tmp_path / "v.db", clock=clock)
    assert v.learn(tmp_path / "wrapped.db") == 2
    ann, bob = v.person("ann"), v.person("bob")
    assert (ann["visits"], ann["streak"], bob["visits"], bob["streak"]) == (3, 3, 2, 1) and v.person("off") is None
    v.went_live("4")
    assert v.lives_before() == 3 and v.seen(viewer("Ann"), chat=True)["streak"] == 4
    assert v.learn(tmp_path / "wrapped.db") == 0                             # only the first time
    v.close()


def test_a_broken_file_never_stops_anything(tmp_path):
    (tmp_path / "v.db").write_bytes(b"not a database at all, sorry" * 50)
    v = Viewers(tmp_path / "v.db")
    assert v.went_live("a") == 0 and v.seen(viewer("Ann")) is None and v.top() == [] and v.count() == 0


@pytest.mark.parametrize("secs,words", [(20, "less than a minute"), (60, "1 minute"), (3 * HOUR + 1200, "3 hours 20 minutes"),
                                        (DAY + HOUR, "1 day 1 hour"), (2 * DAY + 60, "2 days 1 minute")])
def test_watch_time_in_words(secs, words):
    assert duration(secs) == words


# ── the cards ──
async def test_first_timers_queue_up(client, live, ttoverlay):
    for n in ("Ann", "Bob", "Cy"):
        live.tiktok.chat(viewer(n), "hi")
    live.tiktok.chat(viewer("Ann"), "hi again")
    msg = await ttoverlay.next("viewer_welcome")
    assert msg["card"] == "new" and msg["title"] == "Welcome!" and msg["line"] == "First time here!" and msg["person"]["name"] == "Ann"
    assert [m["person"]["name"] for m in queued(live)] == ["Bob", "Cy"]


async def test_nobody_is_new_while_it_is_still_learning(client, live):
    live.S.data["tiktok_welcome_learn"] = 3.0
    live.tiktok.chat(viewer("Ann"), "hi")
    assert queued(live) == []


def come_back(srv, lives, days_away=1):
    """Ann came to this many lives; now she joins the next one."""
    for n in range(lives):
        a_live(srv.crowd, f"r{n}", ["Ann"])
    srv.crowd.t.now += (days_away - 1) * DAY
    srv.tiktok_stats.new_live("next")
    srv.tiktok.join(viewer("Ann"))


async def test_a_regular_gets_a_small_card_when_they_join(client, live, ttoverlay):
    live.S.data["tiktok_streaks_on"] = False
    come_back(live, 3)
    msg = await ttoverlay.next("viewer_card")
    assert msg["card"] == "back" and msg["title"] == "Welcome back, Ann!" and msg["place"] == "bottom"
    live.tiktok.join(viewer("Ann"))
    live.tiktok.like(viewer("Ann"), 5)                                       # once per live
    assert queued(live) == []


async def test_not_a_regular_yet(client, live):
    come_back(live, 2)
    assert queued(live) == [] and not live.CARDS["task"]


async def test_back_after_a_month_is_a_big_card(client, live, ttoverlay):
    come_back(live, 1, days_away=31)
    msg = await ttoverlay.next("viewer_welcome")
    assert msg["card"] == "away" and msg["title"] == "Welcome back!" and msg["person"]["name"] == "Ann"


async def test_a_streak_card_takes_the_place_of_the_welcome(client, live, ttoverlay):
    come_back(live, 4)
    live.tiktok.like(viewer("Ann"), 5)                                       # 5 in a row, before the welcome even showed
    msg = await ttoverlay.next("viewer_card")
    assert msg["card"] == "streak" and msg["count"] == 5 and queued(live) == []
    assert f"{msg['title']} {msg['line']}" == "Ann is on a 5 Stream streak!"


async def test_gifts_go_before_waiting_welcomes(client, live):
    for n in ("Ann", "Bob"):
        live.big_card("new", {"name": n}, "Welcome!", "First time here!")
    live.queue_moment({"type": "gift_fx"}, ["overlay"], 1)
    assert queued(live)[0]["type"] == "gift_fx"


async def test_watchtime_answers(client, live, ttoverlay):
    live.S.data.update(tiktok_welcome_new=False, tiktok_watch_hours=2.0)
    live.tiktok.chat(viewer("Ann", "https://p16.tiktokcdn.com/a.jpg"), "hello")
    live.crowd.t.now += 29 * 60
    assert live.tiktok.chat(viewer("Ann"), "!WatchTime please") is None
    msg = await ttoverlay.next("viewer_card")
    assert msg["card"] == "watch" and msg["line"] == "29 minutes" and msg["person"] == {"name": "Ann", "avatar": "https://p16.tiktokcdn.com/a.jpg"}
    assert msg["need"] == {"part": 0.242, "done": False, "text": "1 hour 31 minutes until you can play"}
    live.tiktok.chat(viewer("Ann"), "!watchtime")                            # not again right away
    assert queued(live) == []
    live.crowd.set_watched("ann", 3 * HOUR)
    live.CARDS["watch"].clear()
    live.tiktok.chat(viewer("Ann"), "!watchtime")
    assert (await ttoverlay.next("viewer_card", timeout=12))["need"]["text"] == "Ready to play!"


async def test_who_is_never_kept(client, live):
    live.S.data["credits_ignore"] = "somebot"
    live.S.data["wrapped_on"] = True
    live.rec.start()
    for n in ("me", "SomeBot", "Ann"):
        live.tiktok.chat(viewer(n), "hi")
    assert [p["key"] for p in live.crowd.top()] == ["ann"]
    live.tiktok.chat(viewer("Ann"), "!wrapped off")
    live.tiktok.chat(viewer("Ann"), "hi")
    assert live.crowd.top() == []


async def test_everything_off_keeps_nobody(client, srv):
    srv.tiktok.state = "live"
    srv.tiktok_stats.new_live("now")
    srv.tiktok.chat(viewer("Ann"), "hi")
    srv.tiktok.share(viewer("Ann"))
    assert srv.crowd.db is None and queued(srv) == [] and srv.tiktok_stats.data["shares"] == 1


async def test_the_viewer_list_api(client, live):
    live.tiktok.chat(viewer("Ann"), "hi")
    assert (await (await client.post("/api/tiktok/viewers", json={"key": "ann", "hours": 4.5})).json())["ok"]
    got = await (await client.get("/api/tiktok/viewers?q=AN")).json()
    assert got["people"][0]["time"] == "4 hours 30 minutes" and got["count"] == 1
    assert (await (await client.get("/api/tiktok/viewers?q=%25")).json())["people"] == []
    assert (await client.post("/api/tiktok/viewers", json={"key": "ann", "hours": "lots"})).status == 400
    await client.post("/api/tiktok/viewers", json={"key": "ann", "remove": True})
    assert (await (await client.get("/api/tiktok/viewers")).json())["people"] == []


# ── shares and goals ──
LADDER = {"likes": [{"at": 500, "do": "none", "text": "Big one"}, {"at": 100, "do": "confetti", "text": "Party"}],
          "shares": [{"at": 2, "do": "roulette", "prize": "Game key", "text": "Roulette!"}]}


async def test_shares_show_and_unlock_the_roulette(client, live, ttoverlay):
    live.S.data["roulette_on"] = True
    assert (await client.post("/api/settings", json={"tiktok_goals": LADDER})).status == 200
    live.tiktok.share(viewer("Ann"))
    msg = await ttoverlay.next("viewer_card")
    assert msg["line"] == "shared the LIVE!" and msg["goal"] == {"n": 1, "at": 2, "text": "Roulette!"}
    live.tiktok.share(viewer("Ann"))                                         # the same person again: once every few minutes
    assert live.game.phase == "idle"
    live.tiktok.share(viewer("Bob"))
    msg = await ttoverlay.next("goal")
    assert msg["kind"] == "shares" and msg["at"] == 2 and msg["next"] is None
    assert live.game.phase == "lobby" and live.game.prize == "Game key"


async def test_like_goals_move_on_and_play_once(client, live, ttoverlay):
    await client.post("/api/settings", json={"tiktok_goals": LADDER})
    live.tiktok.like(viewer("Ann"), 60)
    assert live.goals_now()["likes"] == {"at": 100, "text": "Party", "done": False}      # sorted, whatever order they were typed in
    live.tiktok.like(viewer("Ann"), 60)
    msg = await ttoverlay.next("goal")
    assert msg["at"] == 100 and msg["next"] == {"at": 500, "text": "Big one"}
    live.tiktok.like(viewer("Ann"), 60)
    assert queued(live) == [] and live.goals_now()["likes"]["at"] == 500
    live.tiktok.like(viewer("Ann"), 500)
    assert live.goals_now()["likes"]["done"]


async def test_coming_in_partway_does_not_replay_old_goals(client, live):
    await client.post("/api/settings", json={"tiktok_goals": LADDER})
    live.tiktok.like(viewer("Ann"), 15, total=40000)
    assert queued(live) == [] and not live.MOMENTS["task"]


async def test_goals_are_checked_and_can_be_tested(client, live, ttoverlay):
    for bad in ({"likes": [{"at": 5, "do": "explode"}]}, {"likes": [{"at": 5, "do": "video", "video": "no.mp4"}]},
                {"shares": [{"at": 5, "do": "command"}]}, {"likes": ["x"]}):
        assert (await client.post("/api/settings", json={"tiktok_goals": bad})).status == 400, bad
    await client.post("/api/settings", json={"tiktok_goals": LADDER})
    r = await (await client.post("/api/test/tiktok?kind=goal&of=shares&at=2")).json()
    assert r == {"ok": False, "result": "2 shares reached, but the roulette is off"}
    assert (await ttoverlay.next("goal"))["at"] == 2
    for kind in ("new", "away", "back", "streak", "watch", "share_card"):
        assert (await (await client.post(f"/api/test/tiktok?kind={kind}")).json())["ok"], kind
    assert live.crowd.count() == 0                                           # tests never touch the real list
    state = await (await client.get("/api/state")).json()
    assert state["viewers"]["on"] and state["goals"]["likes"][0]["at"] == 100


# ── /tiktok/overlay (3.3) ──
async def test_tiktok_cards_have_their_own_page(client, live, overlay, ttoverlay):
    page = await (await client.get("/tiktok/overlay")).text()
    assert page == await (await client.get("/overlay")).text()                   # one page, two addresses
    live.CARDS["queue"].clear()
    live.MOMENTS["queue"].clear()
    for kind, sent in (("streak", "viewer_card"), ("new", "viewer_welcome"), ("gift_fx", "gift_fx")):
        r = await (await client.post(f"/api/test/tiktok?kind={kind}")).json()
        assert r["ok"] and "isn't open" in r["result"]                           # only previews are open here
        assert await ttoverlay.next(sent)
    assert await overlay.next("viewer_card", "viewer_welcome", "gift_fx", timeout=0.3) is None      # the stream overlay stays clean
    await client.post("/api/test/tiktok?kind=follow")
    assert await overlay.next("follow") and await ttoverlay.next("follow", timeout=0.3) is None     # and alerts stay there


async def test_settings_show_the_tiktok_overlays_size(client, live):
    ws = await client.ws_connect("/ws?screen=tiktok_overlay&fresh=1&size=1080x1920")
    hello = await ws.receive_json()
    assert hello["tiktok_overlay"] == {"scale": 1.0, "opacity": 0.85, "tall_top": 10.0, "tall_bottom": 30.0}
    assert (await (await client.get("/api/state")).json())["status"]["tiktok_overlays"] == ["1080x1920"]
    assert "isn't open" not in (await (await client.post("/api/test/tiktok?kind=streak")).json())["result"]
    await ws.close()


async def test_a_corner_from_before_3_3_becomes_top_or_bottom(client, srv, tmp_path):
    old = tmp_path / "old.json"
    old.write_text('{"tiktok_cards_place": "top-left"}', "utf-8")
    assert srv.Settings(old)["tiktok_cards_place"] == "top"
    assert (await client.post("/api/settings", json={"tiktok_cards_place": "bottom-right"})).status == 200     # an old backup
    assert srv.S["tiktok_cards_place"] == "bottom"
    assert (await client.post("/api/settings", json={"tiktok_cards_place": "middle"})).status == 400


async def test_cards_come_in_changing_colors(client, live, ttoverlay):
    live.COLOR_BAG.update(left=[], last="")
    got = [live.card_color()["color"] for _ in range(80)]
    assert set(got[:8]) == set(live.CARD_COLORS)                                # every color gets its turn
    assert all(a != b for a, b in zip(got, got[1:]))
    await client.post("/api/test/tiktok?kind=streak")
    assert (await ttoverlay.next("viewer_card"))["color"] in live.CARD_COLORS
    await client.post("/api/test/tiktok?kind=new")
    assert (await ttoverlay.next("viewer_welcome"))["color"] in live.CARD_COLORS
    assert (await client.post("/api/settings", json={"tiktok_cards_colors": False})).status == 200
    assert live.card_color() == {}
