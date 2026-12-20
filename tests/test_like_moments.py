"""3.0: like moments. One TikTok viewer reaches so many likes in a live, and a
video (green screen taken out on the overlay) plays with their picture and name."""
import asyncio

import pytest


def viewer(name, avatar=""):
    return {"user": name.lower(), "display": name, "avatar": avatar}


@pytest.fixture
def moments(srv, monkeypatch):
    """Like moments on, with a (pretend) video in the media folder that lasts a moment."""
    (srv.MEDIA / "balloon.mp4").write_bytes(b"\0" * 64)
    srv.S.data.update(tiktok_like_moment_on=True, tiktok_like_moment_video="balloon.mp4", tiktok_like_moment_at=100.0)
    monkeypatch.setattr(srv, "LIKE_GAP", 0.0)
    monkeypatch.setattr(srv.vibesmas, "video_seconds", lambda p: 0.05)
    return srv


def test_the_counts_say_before_and_after(srv):
    assert srv.tiktok_stats.like(viewer("Ann"), 60) == (0, 60)
    assert srv.tiktok_stats.like(viewer("Ann"), 15) == (60, 75)
    assert srv.tiktok_stats.like(viewer("Bob"), 0) == (0, 0)


async def test_it_plays_once_when_a_viewer_crosses_the_line(client, moments, ttoverlay):
    srv = moments
    srv.tiktok.like(viewer("Ann", "https://p16.tiktokcdn.com/ann.jpg"), 60)
    assert await ttoverlay.next("like_moment", timeout=0.3) is None              # not there yet
    srv.tiktok.like(viewer("Ann"), 52)                                         # TikTok sends likes in bursts: 112
    msg = await ttoverlay.next("like_moment")
    assert msg["person"] == {"name": "Ann", "avatar": "https://p16.tiktokcdn.com/ann.jpg", "likes": 100, "test": False}
    assert msg["video"]["src"] == "/media/balloon.mp4" and msg["key"] is True and msg["place"] == "center" and msg["name"] is True
    for _ in range(5):
        srv.tiktok.like(viewer("Ann"), 40)                                     # past it: once per live
    srv.tiktok.like(viewer("Bob"), 100)                                        # someone else gets their own
    assert (await ttoverlay.next("like_moment"))["person"]["name"] == "Bob"
    assert await ttoverlay.next("like_moment", timeout=0.3) is None


async def test_a_new_live_starts_everyone_again(client, moments, ttoverlay):
    srv = moments
    srv.tiktok_stats.new_live("room1")
    srv.tiktok.like(viewer("Ann"), 150)
    assert await ttoverlay.next("like_moment")
    srv.tiktok_stats.new_live("room2")
    srv.tiktok.like(viewer("Ann"), 150)
    assert await ttoverlay.next("like_moment")


async def test_many_at_once_take_turns_and_too_many_are_skipped(client, moments, ttoverlay, monkeypatch):
    srv = moments
    monkeypatch.setattr(srv.vibesmas, "video_seconds", lambda p: 0.3)
    for i in range(9):
        srv.tiktok.like(viewer(f"Fan{i}"), 100)
    first = await ttoverlay.next("like_moment")
    assert await ttoverlay.next("like_moment", timeout=0.15) is None             # the next waits its turn
    got = [first["person"]["name"]]
    while (m := await ttoverlay.next("like_moment", timeout=1)):
        got.append(m["person"]["name"])
    assert got == [f"Fan{i}" for i in range(5)]                                 # five in line, the rest skipped


async def test_off_or_without_a_video_nothing_plays(client, moments, ttoverlay):
    srv = moments
    srv.S.data["tiktok_like_moment_on"] = False
    srv.tiktok.like(viewer("Ann"), 200)
    srv.S.data.update(tiktok_like_moment_on=True, tiktok_like_moment_video="")
    srv.tiktok.like(viewer("Bob"), 200)
    assert await ttoverlay.next("like_moment", timeout=0.3) is None
    assert srv.tiktok_stats.data["likes"] == 400                                # the counts still count


async def test_a_broken_moment_never_stops_the_counting(srv, monkeypatch):
    def boom(*a):
        raise RuntimeError("no")
    monkeypatch.setattr(srv.tiktok, "liked", boom)
    srv.tiktok.like(viewer("Ann"), 150)
    assert srv.tiktok_stats.data["likes"] == 150


async def test_the_test_button_and_settings(client, moments, ttoverlay):
    srv = moments
    r = await (await client.post("/api/test/tiktok?kind=like_moment")).json()
    assert r["ok"] and "reached 100 likes" in r["result"]
    msg = await ttoverlay.next("like_moment")
    assert msg["person"]["test"] is True
    srv.S.data["tiktok_like_moment_video"] = ""
    assert (await (await client.post("/api/test/tiktok?kind=like_moment")).json()) == {"ok": False, "result": "pick a video first"}
    bad = await client.post("/api/settings", json={"tiktok_like_moment_place": "top", "tiktok_like_moment_video": "nope.mp4", "tiktok_like_moment_at": 1})
    assert bad.status == 400
    text = await bad.text()
    assert "tiktok_like_moment_place" in text and "tiktok_like_moment_video" in text
    ok = await client.post("/api/settings", json={"tiktok_like_moment_place": "right", "tiktok_like_moment_video": "balloon.mp4", "tiktok_like_moment_at": 250})
    assert ok.status == 200 and srv.S["tiktok_like_moment_place"] == "right" and srv.S["tiktok_like_moment_at"] == 250


async def test_their_name_can_come_in_partway(client, moments, ttoverlay):
    """Like the balloon popping: their name shows at a set second, for so long, then fades.
    The moment lasts until the name's gone, even past a short video."""
    srv = moments
    msg = None
    srv.like_moment({"name": "Ann", "avatar": "", "likes": 100})
    msg = await ttoverlay.next("like_moment")
    assert "reveal" not in msg                                               # 0 = up the whole video, as before
    srv.S.data["tiktok_like_moment_reveal"] = 4.25                             # until the video ends (hold 0)
    assert srv.like_moment({"name": "Bob", "avatar": "", "likes": 100}) is None
    assert srv.MOMENTS["queue"][-1]["seconds"] == pytest.approx(4.25 + 1 + srv.LIKE_FADE)   # this test video is short
    msg = await ttoverlay.next("like_moment", timeout=10)
    assert msg["person"]["name"] == "Bob" and msg["reveal"] == 4.25 and msg["hold"] == 0
    srv.S.data["tiktok_like_moment_hold"] = 2.5                              # or a set time
    srv.like_moment({"name": "Di", "avatar": "", "likes": 100})
    assert srv.MOMENTS["queue"][-1]["seconds"] == pytest.approx(4.25 + 2.5 + srv.LIKE_FADE)
    srv.S.data["tiktok_like_moment_name"] = False                            # no name: nothing to reveal
    srv.MOMENTS["queue"].clear()
    srv.like_moment({"name": "Cy", "avatar": "", "likes": 100})
    assert "reveal" not in srv.MOMENTS["queue"][-1]["msg"]
    bad = await client.post("/api/settings", json={"tiktok_like_moment_reveal": -1, "tiktok_like_moment_hold": 99})
    assert bad.status == 400
    ok = await client.post("/api/settings", json={"tiktok_like_moment_reveal": 4.2, "tiktok_like_moment_hold": 0})
    assert ok.status == 200 and srv.S["tiktok_like_moment_reveal"] == 4.2
