"""Star Jar: a star for every sub, the draw, emptying and undoing."""
import json
import random

import pytest

import starjar as J


@pytest.fixture
def jar(tmp_path):
    return J.StarJar(tmp_path / "starjar.json", random.Random(3), lambda: 1000)


def test_stars_add_up_and_survive_a_restart(jar):
    jar.add("Fan", "fan", "1", 1)
    jar.add("Gifter", "gifter", "2", 2, 5)
    again = J.StarJar(jar.path)
    assert len(again.stars) == 6 and [p["name"] for p in again.people()] == ["Gifter", "Fan"]
    assert again.people()[0]["tiers"] == [0, 5, 0]
    new = again.add("Fan", "fan", "1")
    assert new[0]["id"] == 7                                    # never a number that was used before


def test_every_sub_has_a_star_with_no_limit_in_sight(jar):
    for i in range(300):
        jar.add(f"viewer{i}", uid=str(i))
    assert len(jar.snapshot()) == 300


def test_a_name_change_keeps_their_stars(jar):
    jar.add("OldName", "oldname", "7", 1, 3)
    jar.add("NewName", "newname", "7")
    assert jar.people() == [{"name": "NewName", "login": "newname", "count": 4, "tiers": [4, 0, 0]}]


def test_stars_added_by_name_join_their_twitch_ones(jar):
    jar.add("fan", "fan", "", 1, 12)                            # brought over by hand: no id
    jar.add("Fan", "fan", "9")
    assert jar.count("fan", "9") == 13 and len(jar.people()) == 1
    jar.add("fan", "fan")                                       # and the other way round
    assert jar.stars[-1]["uid"] == "9"


def test_someone_elses_old_name_is_not_them(jar):
    jar.add("Fan", "fan", "1")
    jar.add("Fan", "fan", "2")                                  # the name changed hands
    assert jar.count("", "1") == 1 and jar.count("", "2") == 1


def test_remove(jar):
    jar.add("Fan", "fan", "1", 1, 3)
    assert jar.remove("FAN", 2) == 2 and jar.count("fan") == 1
    assert jar.remove("nobody") == 0 and jar.remove("fan", 0) == 0 and jar.remove("fan", 9) == 1


def test_draw_is_by_star_and_keeps_it(jar):
    jar.add("One", "one", "1", 1, 1)
    jar.add("Nine", "nine", "2", 1, 9)
    wins = [jar.draw()["login"] for _ in range(1000)]
    assert 850 < wins.count("nine") < 950
    assert len(jar.stars) == 10 and len(jar.winners) == J.WINNERS
    assert jar.winners[0]["of"] == 10


def test_anonymous_gifters_cant_win(jar):
    jar.add("Anonymous", "anonymous", "", 1, 50)
    assert jar.draw() is None
    jar.add("Fan", "fan", "1")
    assert jar.draw()["login"] == "fan"


def test_clear_and_undo(jar):
    jar.add("Fan", "fan", "1", 3, 2)
    assert jar.clear() == 2 and jar.stars == [] and jar.clear() == 0      # clearing an empty jar doesn't lose the copy
    jar.add("Late", "late", "2")
    jar = J.StarJar(jar.path)                                   # even after a restart
    assert len(jar.undo()) == 2 and [s["name"] for s in jar.stars] == ["Fan", "Fan", "Late"]
    assert jar.undo() == []


def test_an_older_jar_can_come_back(jar):
    t = [0]
    jar.clock = lambda: t[0]
    for i in range(8):
        t[0] = i
        jar.add(f"v{i}", uid=str(i))
        jar.clear()
    assert [c["at"] for c in jar.cleared] == [7, 6, 5, 4, 3, 2]
    assert jar.undo(4)[0]["name"] == "v4" and len(jar.cleared) == 5 and jar.undo(99) == []


def test_a_broken_file_is_kept_aside(tmp_path):
    f = tmp_path / "starjar.json"
    f.write_text("{nope", "utf-8")
    assert J.StarJar(f).stars == [] and f.with_suffix(".bad").exists()


def test_read_lines():
    good, bad = J.read_lines("NeonNova 12\n@Luna, 3 2\n\nSolo\nx y z\nBig 9999\nT 1 4")
    assert good == [("NeonNova", 12, 1), ("Luna", 3, 2), ("Solo", 1, 1)] and len(bad) == 3


def test_icons_by_date():
    plan = [{"set": "spooky", "from": "10-01", "to": "10-31"}, {"set": "winter", "from": "12-01", "to": "01-05"}]
    assert [J.active_set("stars", plan, d) for d in ("09-30", "10-31", "12-25", "01-05", "01-06")] == ["stars", "spooky", "winter", "winter", "stars"]


# ── on the server ──
def chat(text, login="fan", mod=False, **more):
    return "chat", {"user": {"login": login, "name": login.title(), "avatar": ""}, "text": text, "mod": mod, "user_id": "u" + login, **more}


def who(login):
    return {"login": login, "name": login.title(), "avatar": ""}


@pytest.fixture
def on(srv):
    srv.S.data.update(starjar_on=True)
    return srv


async def test_twitch_subs_make_stars(on, overlay):
    assert (await overlay.next("starjar"))["stars"] == []
    await on.twitch_event("sub", {"user": who("fan"), "user_id": "1", "tier": "2000"})
    msg = await overlay.next("starjar_do")
    assert msg["do"] == "add" and msg["stars"][0][1:] == ["Fan", 2] and msg["why"] == "subscribed at Tier 2"
    await on.twitch_event("resub", {"user": who("fan"), "user_id": "1", "tier": "prime", "months": 5})
    await on.twitch_event("gift_bomb", {"user": who("santa"), "user_id": "2", "count": 5, "tier": "1000"})
    for _ in range(5):                                          # the same 5, one by one: already counted
        await on.twitch_event("gift", {"user": who("santa"), "user_id": "2", "bomb": True, "count": 1, "tier": "1000", "recipient": who("elf")})
    await on.twitch_event("gift", {"user": who("santa"), "user_id": "2", "bomb": False, "count": 1, "tier": "3000", "recipient": who("elf")})
    assert {p["login"]: p["count"] for p in on.jar.people()} == {"santa": 6, "fan": 2}
    assert on.jar.count("elf") == 0 and on.jar.stars[-1]["tier"] == 3


async def test_off_counts_nothing(srv, client):
    await srv.twitch_event("sub", {"user": who("fan"), "user_id": "1", "tier": "1000"})
    await srv.twitch_event(*chat("!addstar @fan 3", "modone", True))
    assert srv.jar.stars == []
    assert not (await (await client.post("/api/starjar/draw")).json())["ok"]


def test_a_gift_in_a_bomb_says_so():
    import twitch_live as tl
    ev = {"notice_type": "sub_gift", "chatter_user_id": "5", "chatter_user_login": "santa", "sub_gift": {"recipient_user_login": "elf", "community_gift_id": "99"}}
    got = tl.translate("channel.chat.notification", ev)[0][1]
    assert got["bomb"] and got["user_id"] == "5"


async def test_mod_commands(on, overlay):
    await overlay.next("starjar")
    for text in ("!addstar @luna 3", "!drawstar", "!clearstars", "!undostars"):
        await on.twitch_event(*chat(text))                      # not a mod
    await on.twitch_event(*chat("!addstar @luna 3", mod=True, shared="elsewhere"))
    assert on.jar.stars == [] and on.jar.winners == []
    await on.twitch_event(*chat("!addstar @Luna 3", mod=True))
    assert (await overlay.next("starjar_do"))["name"] == "Luna"
    await on.twitch_event(*chat("!addstar @luna -1", mod=True))
    assert on.jar.count("luna") == 2
    await on.twitch_event(*chat("!drawstar", mod=True))
    msg = await overlay.next("starjar_do")
    assert msg["do"] == "draw" and msg["name"] == "Luna" and msg["count"] == 2
    await on.twitch_event(*chat("!drawstar", "modtwo", mod=True))       # two mods at once: one draw
    assert len(on.jar.winners) == 1
    await on.twitch_event(*chat("!clearstars", mod=True))
    assert (await overlay.next("starjar_do"))["do"] == "clear" and on.jar.stars == []
    await on.twitch_event(*chat("!undostars", mod=True))
    msg = await overlay.next("starjar_do")
    assert msg["do"] == "back" and len(msg["stars"]) == 2 == on.jar.count("luna")


async def test_everyone_commands(on, overlay, monkeypatch):
    await overlay.next("starjar")
    on.jar.add("Fan", "fan", "ufan", 1, 2)
    await on.twitch_event(*chat("!starcount"))
    assert (await overlay.next("starjar_do"))["why"] == "has 2 stars"
    await on.twitch_event(*chat("!starlb", "other"))            # too soon after the last one
    assert await overlay.next("starjar_do", timeout=.3) is None
    on.JAR["asked"] = -99.0
    await on.twitch_event(*chat("!starlb", "other"))
    assert (await overlay.next("starjar_do"))["rows"] == [["Fan", 2]]


async def test_overlay_switch_and_own_page(on, client, overlay):
    assert (await overlay.next("starjar"))["on"]
    r = await client.post("/api/settings", json={"starjar_overlay": False})
    assert (await r.json())["ok"] and not (await overlay.next("starjar"))["on"]
    ws = await client.ws_connect("/ws?screen=starjar&preview=1")
    first = [await ws.receive_json() for _ in range(2)]
    assert any(m["type"] == "starjar" and m["on"] for m in first)
    on.starjar_add("Fan", "fan", "1", 1, 1, "subscribed")
    assert (await ws.receive_json())["type"] == "starjar_do"
    assert await overlay.next("starjar_do", timeout=.3) is None
    await ws.close()
    for page in ("/stars", "/starjar"):                         # /starjar: its address in 3.7
        assert "starjar.js" in await (await client.get(page)).text()


async def test_settings_page_buttons(on, client):
    async def post(action, **body):
        return await (await client.post("/api/starjar/" + action, json=body)).json()
    assert "4 stars" in (await post("add", lines="Luna 3\nFan 1 3\nbad line here"))["result"]
    await post("more", login="fan")
    await post("remove", login="luna")
    got = await (await client.get("/api/starjar")).json()
    assert got["total"] == 4 and {p["login"]: p["count"] for p in got["people"]} == {"luna": 2, "fan": 2}
    assert (await post("clear"))["ok"] and not (await post("clear"))["ok"]
    at = (await (await client.get("/api/starjar")).json())["cleared"][0]["at"]
    assert (await post("undo", at=at))["ok"] and len(on.jar.stars) == 4
    assert (await client.post("/api/starjar/nope")).status == 404


async def test_made_up_stars_leave_the_real_ones_alone(on, client, overlay):
    await overlay.next("starjar")
    on.jar.add("Fan", "fan", "1")
    for what in ("add", "gift", "draw", "clear", "show"):
        assert (await (await client.post("/api/starjar/test", json={"what": what, "n": 150, "tier": 3})).json())["ok"]
        msg = await overlay.next("starjar_do")
        assert msg["do"] == "test" and len(msg["stars"]) == 150 and all(s[0] < 0 for s in msg["stars"])
    assert len(on.jar.stars) == 1 and not on.jar.winners and not on.jar.cleared


async def test_settings_are_checked(srv, client):
    async def save(**s):
        return (await client.post("/api/settings", json=s)).status
    assert await save(starjar_style="sparkly") == 400 and await save(starjar_icons="cats") == 400
    assert await save(starjar_schedule=[{"set": "hearts", "from": "2-1", "to": "02-28"}]) == 400
    assert await save(starjar_riser="nope.mp3") == 400
    (srv.MEDIA / "riser.mp3").write_bytes(b"x")
    (srv.MEDIA / "cat.png").write_bytes(b"x")
    assert await save(starjar_riser="riser.mp3", starjar_mine=["cat.png", "gone.png", "riser.mp3"], starjar_icons="mine", starjar_schedule=[]) == 200
    assert await save(logo="riser.mp3") == 400                  # a sound is no logo
    look = srv.starjar_look()
    assert look["riser"] == "/media/riser.mp3" and look["images"] == ["/media/cat.png"] and look["set"] == "mine"


async def test_a_win_runs_the_command_after_the_reveal(on, client, monkeypatch):
    ran = []
    monkeypatch.setattr(on, "JAR_REVEAL", 0)
    monkeypatch.setattr(on.mixit, "base", lambda: "http://x")
    monkeypatch.setattr(on.mixit, "start", lambda cmd, kind, ids, args: ran.append((cmd, ids)))
    on.S.data["starjar_command"] = "abc"
    on.jar.add("Fan", "fan", "1", 1, 2)
    await client.post("/api/starjar/draw")
    import asyncio
    await asyncio.sleep(.1)
    assert ran == [("abc", {"starwinner": "Fan", "starcount": "2", "startotal": "2"})]


async def test_tiktok_subscribers_when_switched_on(on, client):
    on.tiktok_command("sub", {"user": "Tok", "display": "Tok Fan", "avatar": ""})
    assert not on.jar.stars
    on.S.data["starjar_tiktok"] = True
    on.tiktok_command("sub", {"user": "Tok", "display": "Tok Fan", "avatar": ""})
    on.tiktok_command("sub", {"user": "tiktok_tester", "display": "TikTok Tester", "avatar": ""})
    assert [s["login"] for s in on.jar.stars] == ["tt:tok"]
    on.jar.add("Tok", "tok", "3")                               # the same name on Twitch is someone else
    assert len(on.jar.people()) == 2


def test_saved_file_is_plain(jar):
    jar.add("Fan", "fan", "1")
    assert set(json.loads(jar.path.read_text("utf-8"))) == {"stars", "cleared", "winners", "next"}


async def test_a_backup_without_its_sounds_still_restores(srv, client):
    r = await client.post("/api/restore", json={"vibe_tv_backup": 1, "settings": {"starjar_on": True, "starjar_riser": "gone.mp3"}})
    assert (await r.json())["ok"] and srv.S["starjar_on"] and srv.S["starjar_riser"] == ""


def test_the_two_date_lists_on_the_settings_page_stay_apart(srv):
    """3.7: both lists use .sched-row, and the themes' one picked up the stars' dates, so nothing could be saved."""
    page = (srv.STATIC / "admin.html").read_text("utf-8")
    assert 'document.querySelectorAll(".sched-row")' not in page
    assert '$("sched").querySelectorAll(".sched-row")' in page and '$("sjSched").querySelectorAll(".sched-row")' in page
