"""3.0: gift effects. Each TikTok gift sets off an effect on the overlay by its
combo's total coins (small, medium, big, legendary), or its own as a favourite."""
import asyncio

import pytest

ROSE = "https://p16.tiktokcdn.com/rose.png"
LION = "https://p16.tiktokcdn.com/lion.png"


def fan(name="Ann"):
    return {"user": name.lower(), "display": name, "avatar": ""}


@pytest.fixture
def fx(srv, monkeypatch):
    """Gift effects on, a (pretend) video in the media folder, and the lights caught."""
    (srv.MEDIA / "lion.mp4").write_bytes(b"\0" * 64)
    srv.S.data["tiktok_gift_fx_on"] = True
    monkeypatch.setattr(srv, "LIKE_GAP", 0.0)
    monkeypatch.setattr(srv.vibesmas, "video_seconds", lambda p: 0.05)
    lights = []

    async def govee(hex_color, **k):
        lights.append(hex_color)

    async def color(url):
        return "ffaa00"
    monkeypatch.setattr(srv.tv, "govee", govee)
    monkeypatch.setattr(srv.tv, "avatar_color", color)
    monkeypatch.setattr(srv, "GIFT_LIGHTS_SECONDS", 0.01)
    srv.S.data.update(govee_color_url="http://lights.example/color", tiktok_min_coins=10 ** 9)     # no alerts: just the effects
    srv.lights = lights
    return srv


def save_fx(srv, tiers=None, favs=None):
    val, err = srv.clean_gift_fx({"tiers": tiers or {}, "favs": favs or []})
    assert err is None, err
    srv.S.data["tiktok_gift_fx"] = val


def test_tiers_go_by_the_combos_total_coins(srv):
    assert [srv.gift_tier(c) for c in (0, 1, 99, 100, 999, 1000, 9999, 10000, 50000)] == \
        ["small", "small", "small", "medium", "medium", "big", "big", "legendary", "legendary"]
    assert srv.gift_effect("Rose", 1 * 150) == ("medium", srv.gift_fx_settings()["tiers"]["medium"])


async def test_out_of_the_box_small_gifts_send_hearts(client, fx, ttoverlay, tv):
    fx.tiktok.gift(fan(), "Rose", ROSE, 1, 5)
    msg = await ttoverlay.next("gift_fx")
    assert msg["fx"] == "hearts" and msg["gift"] == {"name": "Rose", "image": ROSE} and msg["count"] == 5
    assert await tv.next("gift_fx", timeout=0.2) is None                       # the TVs only when you say so
    fx.tiktok.gift(fan(), "Lion", LION, 29999, 1)                                # legendary: the gift rains down, with the lights
    assert (await ttoverlay.next("gift_fx"))["fx"] == "rain"
    await asyncio.sleep(0.1)
    assert fx.lights == ["ffaa00", None]


async def test_a_combo_plays_once_with_its_count(client, fx, ttoverlay):
    for n in range(1, 6):
        fx.tiktok.gift(fan(), "Rose", ROSE, 1, n, streaking=True)              # each tap while streaking: nothing yet
    assert await ttoverlay.next("gift_fx", timeout=0.2) is None
    fx.tiktok.gift(fan(), "Rose", ROSE, 1, 120)                                  # the end of the combo: 120 coins
    msg = await ttoverlay.next("gift_fx")
    assert msg["count"] == 120 and msg["fx"] == "confetti"                       # medium, by its total
    assert await ttoverlay.next("gift_fx", timeout=0.2) is None


async def test_switched_off_nothing_plays_but_gifts_are_remembered(client, fx, ttoverlay):
    fx.S.data["tiktok_gift_fx_on"] = False
    fx.tiktok.gift(fan(), "Rose", ROSE, 1, 1)
    assert await ttoverlay.next("gift_fx", timeout=0.2) is None
    assert fx.GIFTS_SEEN["Rose"] == {"image": ROSE, "coins": 1}
    assert '"Rose"' in fx.GIFTS_SEEN_FILE.read_text("utf-8")


async def test_a_favourite_beats_its_tier_and_videos_take_turns(client, fx, ttoverlay, tv, monkeypatch):
    monkeypatch.setattr(fx.vibesmas, "video_seconds", lambda p: 0.3)
    save_fx(fx, favs=[{"gift": "Lion", "fx": "video", "video": "lion.mp4", "tv": True}])
    fx.tiktok.gift(fan(), "lion", LION, 29999, 1)                                # names match whatever the case
    fx.tiktok.gift(fan("Bob"), "Lion", LION, 29999, 1)
    first = await ttoverlay.next("gift_fx")
    assert first["fx"] == "video" and first["video"]["src"] == "/media/lion.mp4" and first["key"] is True
    assert (await tv.next("gift_fx"))["fx"] == "video"                           # and on the TVs
    assert await ttoverlay.next("gift_fx", timeout=0.1) is None                    # the second waits its turn
    assert (await ttoverlay.next("gift_fx", timeout=1))["fx"] == "video"


async def test_gift_videos_are_never_skipped_for_a_flood_of_likes(client, fx, ttoverlay, monkeypatch):
    srv = fx
    (srv.MEDIA / "balloon.mp4").write_bytes(b"\0" * 64)
    srv.S.data.update(tiktok_like_moment_on=True, tiktok_like_moment_video="balloon.mp4")
    save_fx(srv, tiers={"big": {"fx": "video", "video": "lion.mp4"}})
    for i in range(8):
        srv.tiktok.like(fan(f"Fan{i}"), 100)                                     # five wait, three are skipped
    ok, why = srv.gifted(fan(), "Lion", LION, 5000, 1)                           # the gift still gets in line
    assert ok and why == "big: video"
    got = []
    while (m := await ttoverlay.next("like_moment", "gift_fx", timeout=1)):
        got.append(m["type"])
    assert got == ["like_moment"] * 5 + ["gift_fx"]


async def test_the_lights_dont_flicker_through_a_flood(client, fx, ttoverlay):
    save_fx(fx, tiers={"small": {"fx": "hearts", "lights": True}})
    for _ in range(6):
        fx.tiktok.gift(fan(), "Rose", ROSE, 1, 1)
    await asyncio.sleep(0.1)
    assert fx.lights == ["ffaa00", None]


def test_settings_are_checked(srv):
    (srv.MEDIA / "lion.mp4").write_bytes(b"\0" * 64)
    val, err = srv.clean_gift_fx({"tiers": {"small": {"fx": "fireworks"}}})
    assert err and "small gifts" in err
    val, err = srv.clean_gift_fx({"tiers": {"big": {"fx": "video", "video": "nope.mp4"}}})
    assert err and "big gifts: pick a video" in err
    val, err = srv.clean_gift_fx({"favs": [{"gift": "  Galaxy ", "fx": "confetti"}, {"gift": "galaxy", "fx": "hearts"}, {"gift": "", "fx": "rain"},
                                           {"gift": "Lion", "fx": "video", "video": "lion.mp4", "key": False}]})
    assert err is None
    assert val["favs"] == [{"gift": "Galaxy", "fx": "confetti", "video": "", "key": True, "lights": False, "tv": False},
                           {"gift": "Lion", "fx": "video", "video": "lion.mp4", "key": False, "lights": False, "tv": False}]
    assert val["tiers"]["legendary"] == {"fx": "rain", "video": "", "key": True, "lights": True, "tv": False}     # the defaults


async def test_the_test_buttons_and_the_settings_page(client, fx, ttoverlay):
    fx.tiktok.gift(fan(), "Galaxy", "https://p16.tiktokcdn.com/galaxy.png", 1000, 1)
    await ttoverlay.next("gift_fx")
    r = await (await client.post("/api/test/tiktok?kind=gift_fx&tier=medium")).json()
    assert r["ok"] and r["result"].startswith("medium: confetti")
    assert (await ttoverlay.next("gift_fx"))["fx"] == "confetti"
    r = await client.post("/api/settings", json={"tiktok_gift_fx": {"favs": [{"gift": "Galaxy", "fx": "none"}]}})
    assert r.status == 200
    r = await (await client.post("/api/test/tiktok?kind=gift_fx&gift=Galaxy")).json()
    assert r == {"ok": False, "result": "Galaxy: no effect"}
    state = await (await client.get("/api/state")).json()
    assert state["gifts_seen"] == [{"name": "Galaxy", "image": "https://p16.tiktokcdn.com/galaxy.png", "coins": 1000}]
    assert [t["name"] for t in state["gift_tiers"]] == ["small", "medium", "big", "legendary"]
    assert state["gift_fx"]["favs"][0]["gift"] == "Galaxy" and state["gift_fx"]["tiers"]["small"]["fx"] == "hearts"
    assert "Test gift" not in state["gifts_seen"] and len(fx.GIFTS_SEEN) == 1


async def test_lights_leave_an_alert_alone(client, fx, monkeypatch):
    save_fx(fx, tiers={"small": {"fx": "hearts", "lights": True}})
    monkeypatch.setattr(fx.tv.screens["tv"], "current", {"type": "tiktok_gift"})   # an alert showing on the TVs
    fx.tiktok.gift(fan(), "Rose", ROSE, 1, 1)
    await asyncio.sleep(0.05)
    assert fx.lights == []


async def test_a_broken_effect_never_stops_the_alert(client, fx, tv, monkeypatch):
    fx.S.data["tiktok_min_coins"] = 1
    def boom(*a):
        raise RuntimeError("no")
    monkeypatch.setattr(fx.tiktok, "gifted", boom)
    fx.tiktok.gift(fan(), "Lion", LION, 29999, 1)
    assert (await tv.next("tiktok_gift"))["gift"]["name"] == "Lion"


async def test_a_combo_counts_up_on_the_overlay(client, fx, ttoverlay, monkeypatch):
    monkeypatch.setattr(fx, "STREAK_GAP", 0.0)
    for n in (1, 2, 3):
        fx.tiktok.gift(fan(), "Rose", ROSE, 1, n, streaking=True)
    counts = [(await ttoverlay.next("gift_streak"))["count"] for _ in range(3)]
    assert counts == [1, 2, 3]
    fx.tiktok.gift(fan(), "Rose", ROSE, 1, 4)                                    # the combo ends
    end = await ttoverlay.next("gift_streak")
    assert end["done"] and end["count"] == 4 and end["coins"] == 4 and end["key"] == "ann|rose"
    assert end["person"]["name"] == "Ann" and end["gift"] == {"name": "Rose", "image": ROSE} and end["place"] == "left"
    assert (await ttoverlay.next("gift_fx"))["count"] == 4                          # then its effect
    fx.tiktok.gift(fan(), "Rose", ROSE, 1, 1)                                    # a single gift: no counter
    assert await ttoverlay.next("gift_streak", timeout=0.2) is None


async def test_a_fast_combo_doesnt_flood_the_overlay(client, fx, ttoverlay):
    for n in range(1, 40):
        fx.tiktok.gift(fan(), "Rose", ROSE, 1, n, streaking=True)
    assert (await ttoverlay.next("gift_streak"))["count"] == 1
    assert await ttoverlay.next("gift_streak", timeout=0.1) is None                # the rest of the burst: too soon
    fx.tiktok.gift(fan(), "Rose", ROSE, 1, 40)
    assert (await ttoverlay.next("gift_streak"))["count"] == 40                    # the end always gets through


async def test_the_counter_can_be_switched_off(client, fx, ttoverlay):
    fx.S.data["tiktok_gift_streak_on"] = False
    fx.tiktok.gift(fan(), "Rose", ROSE, 1, 2, streaking=True)
    fx.tiktok.gift(fan(), "Rose", ROSE, 1, 3)
    assert (await ttoverlay.next("gift_streak", "gift_fx"))["type"] == "gift_fx"


async def test_the_combo_test_button(client, fx, ttoverlay, monkeypatch):
    real = fx.test_streak
    monkeypatch.setattr(fx, "test_streak", lambda: real(taps=3, every=0.2))
    fx.S.data["tiktok_gift_fx_on"] = False                                        # tests play anyway
    r = await (await client.post("/api/test/tiktok?kind=gift_streak")).json()
    assert r["ok"]
    got = []
    while (m := await ttoverlay.next("gift_streak", "gift_fx", timeout=1)):
        got.append((m["type"], m.get("count"), m.get("done")))
    assert got == [("gift_streak", 1, False), ("gift_streak", 2, False), ("gift_streak", 3, False),
                   ("gift_streak", 3, True), ("gift_fx", 3, None)]
