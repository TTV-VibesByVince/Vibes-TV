"""Roulette: a giveaway chat joins, decided by Vibe TV."""
import asyncio
import collections
import json
import random
from urllib.parse import unquote

import pytest

import roulette as R

SETTINGS = {"roulette_lobby": 60.0, "roulette_min": 1.0, "roulette_claim": 0.0, "roulette_skip": 1.0, "roulette_big": 25.0}


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def game(**over):
    clock, said = Clock(), []
    g = R.Roulette({**SETTINGS, **over}, lambda k, d: said.append((k, d)), clock, random.Random(4))
    g.t, g.said = clock, said
    return g


def person(n, platform="twitch"):
    return {"key": f"k{n}", "name": f"P{n}", "platform": platform, "avatar": ""}


def run(g, secs):
    for _ in range(int(secs * 4)):
        g.t.t += .25
        g.tick()


def events(g, kind):
    return [d for k, d in g.said if k == kind]


# ── the game ──

def test_start_line():
    assert R.parse_start("3 Steam keys") == (3, "3 Steam keys")
    assert R.parse_start("Steam key") == (1, "Steam key")
    assert R.parse_start("") == (1, "")
    assert R.parse_start("50 coins and a hug") == (10, "50 coins and a hug")     # at most 10 winners
    assert R.parse_start("2024") == (1, "2024")                                   # a number alone is the prize


def test_a_round():
    g = game()
    assert g.join(person(1)) == "no lobby"
    g.start("Steam key")
    for i in range(5):
        assert g.join(person(i)) is None
    assert g.join(person(1)) == "already in"
    assert g.snapshot()["count"] == 5 and g.snapshot()["phase"] == "lobby"
    run(g, 49)
    assert events(g, "announce") == []
    run(g, 2)
    assert events(g, "announce") == ["Ten seconds left to join!"]
    run(g, 10)
    s = g.snapshot()
    assert g.phase == "spin" and s["spin"]["reel"][s["spin"]["land"]]["name"] == s["spin"]["winner"]["name"]
    assert len(s["spin"]["reel"]) == R.REEL and not s["big"]
    run(g, R.SPIN + 1)
    assert g.phase == "won" and events(g, "win")[0]["prize"] == "Steam key"
    run(g, R.SHOW_WIN + .5)
    assert g.phase == "done" and len(events(g, "done")) == 1
    run(g, R.HOLD + .5)
    assert g.phase == "idle"


def test_not_enough_players():
    g = game(roulette_min=3.0)
    g.start()
    g.join(person(1))
    run(g, 61)
    assert g.phase == "failed" and g.snapshot()["note"] == "Not enough players" and not events(g, "win")
    run(g, R.NOT_ENOUGH + .5)
    assert g.phase == "idle"


def test_several_winners_are_different_people():
    g = game()
    g.start("3 Steam keys")
    for i in range(4):
        g.join(person(i))
    g.spin_now()
    run(g, 3 * (R.SPIN + R.SHOW_WIN + 1))
    wins = events(g, "win")
    assert [w["nth"] for w in wins] == [1, 2, 3] and len({w["person"]["key"] for w in wins}) == 3 and all(w["of"] == 3 for w in wins)
    assert g.phase == "done"


def test_more_winners_than_players_stops_short():
    g = game()
    g.start("5 hugs")
    g.join(person(1))
    g.join(person(2))
    g.spin_now()
    run(g, 40)
    assert len(events(g, "win")) == 2 and len(events(g, "done")) == 1


def test_winners_sit_out_the_next_round():
    g = game()
    g.start()
    g.join(person(1))
    g.spin_now()
    run(g, 20)
    g.start()
    assert g.join(person(1)) == "won recently" and g.join(person(2)) is None
    g.spin_now()
    run(g, 20)
    g.start()
    assert g.join(person(1)) is None                     # one round later they're back


def test_tests_dont_make_anyone_sit_out():
    g = game()
    g.start(test=True)
    g.join(person(1))
    g.spin_now()
    run(g, 20)
    g.start()
    assert g.join(person(1)) is None


def test_claiming():
    g = game(roulette_claim=60.0)
    g.start()
    for i in range(3):
        g.join(person(i))
    g.spin_now()
    run(g, R.SPIN + 1)
    first = events(g, "win")[0]["person"]["key"]
    assert g.snapshot()["winners"][0]["claim_left"] == pytest.approx(60, abs=1)
    assert not g.claim("nobody") and g.claim(first) and not g.claim(first)
    assert g.snapshot()["winners"][0]["claimed"] and g.snapshot()["winners"][0]["claim_left"] is None
    run(g, R.SHOW_WIN + R.HOLD + 1)
    assert g.phase == "idle"


def test_no_claim_spins_again_without_them():
    g = game(roulette_claim=20.0)
    g.start()
    for i in range(3):
        g.join(person(i))
    g.spin_now()
    run(g, R.SPIN + 1)
    gone = events(g, "win")[0]["person"]["key"]
    run(g, 21)
    assert events(g, "unclaimed")[0]["person"]["key"] == gone
    run(g, R.SPIN + 1)
    again = events(g, "win")[1]["person"]["key"]
    assert again != gone and [w["name"] for w in g.snapshot()["winners"]] == [g.players[again]["name"]]


def test_a_test_round_doesnt_wait_for_claims():
    g = game(roulette_claim=20.0)
    g.start("3 prizes", test=True)
    for i in range(10):
        g.join(person(i))
    g.spin_now()
    run(g, 3 * (R.SPIN + R.SHOW_WIN + 1))
    assert g.phase == "done" and len(events(g, "win")) == 3 and not events(g, "unclaimed")
    run(g, R.HOLD + 1)
    assert g.phase == "idle"


def test_a_mod_rerolls():
    g = game()
    assert not g.reroll()
    g.start()
    for i in range(3):
        g.join(person(i))
    g.spin_now()
    run(g, R.SPIN + 1)
    first = events(g, "win")[0]["person"]["key"]
    assert g.reroll() and g.phase == "spin"
    run(g, R.SPIN + 1)
    assert events(g, "win")[1]["person"]["key"] != first


def test_mods_run_the_clock():
    g = game()
    assert not g.add_time(30) and not g.spin_now()
    g.start()
    g.join(person(1))
    run(g, 50)
    g.add_time(30)
    assert g.snapshot()["left"] == pytest.approx(40, abs=.3)
    assert g.spin_now() and g.phase == "spin"


def test_a_big_crowd_gets_the_gold_spin():
    g = game()
    g.start()
    for i in range(25):
        g.join(person(i))
    g.spin_now()
    s = g.snapshot()
    assert s["big"] and s["spin"]["seconds"] == R.BIG_SPIN
    assert not game(roulette_big=0.0).big()


def test_a_reloaded_page_catches_up():
    g = game()
    g.start()
    g.join(person(1))
    g.join(person(2))
    g.spin_now()
    run(g, 3)
    assert g.snapshot()["spin"]["elapsed"] == pytest.approx(3, abs=.3)
    assert g.snapshot()["joined"][0] == {"name": "P1", "avatar": "", "color": R.color_for("P1"), "platform": "twitch", "from": ""}


def test_it_is_fair():
    """Everyone has the same chance: 20 players, 4,000 rounds, nobody far off 200."""
    wins = collections.Counter()
    g = game(roulette_skip=0.0)
    for _ in range(4000):
        g.start()
        for i in range(20):
            g.join(person(i))
        g.spin_now()
        wins[g.spin["winner"]] += 1
    assert len(wins) == 20 and min(wins.values()) > 140 and max(wins.values()) < 260


# ── in Vibe TV ──

ME = {"broadcaster_user_id": "100", "broadcaster_user_login": "vibesbyvince"}


def chat(login, text, uid=None, mod=False, shared=None, color=""):
    ev = {**ME, "chatter_user_id": uid or f"id-{login}", "chatter_user_login": login, "chatter_user_name": login.title(),
          "badges": [{"set_id": "moderator", "id": "1"}] if mod else [], "message": {"text": text}, "color": color}
    if shared:
        ev.update(source_broadcaster_user_id="999", source_broadcaster_user_login=shared)
    return ev


async def say(srv, *a, **k):
    await srv.twitch_live.handle("channel.chat.message", chat(*a, **k))
    for _ in range(5):
        await asyncio.sleep(0)


@pytest.fixture
def room(srv, monkeypatch):
    """The roulette switched on, with a clock we move, and what a win sets off caught."""
    srv.S.data.update(roulette_on=True, roulette_claim=0.0, roulette_lights=False)
    clock = Clock()
    srv.game.clock = clock
    srv.game.t = clock
    caught = {"said": [], "mixitup": [], "urls": []}
    monkeypatch.setattr(srv.speaker, "announce", lambda text, screen=None: caught["said"].append(text) or True)
    monkeypatch.setattr(srv.mixit, "start", lambda cmd, kind, ids, args: caught["mixitup"].append((cmd, ids, args)))

    async def call_url(url, hex_color=""):
        caught["urls"].append(url)
        return "200"
    monkeypatch.setattr(srv.tv, "call_url", call_url)

    async def avatar_color(url):
        return None                             # the pictures here are made up: never go online for one
    monkeypatch.setattr(srv.tv, "avatar_color", avatar_color)
    srv.caught = caught
    return srv


async def finish(srv, secs=R.SPIN + 1.5):
    for _ in range(int(secs * 4)):
        srv.game.t.t += .25
        srv.game.tick()
    for _ in range(20):
        await asyncio.sleep(0.01)


async def test_off_until_switched_on(client, srv):
    await say(srv, "vibesbyvince", "!roulette Steam key", mod=True)
    assert srv.game.phase == "idle"


async def test_chat_runs_a_round(client, room):
    srv = room
    await say(srv, "viewer", "!roulette Steam key")                    # not a mod
    assert srv.game.phase == "idle"
    await say(srv, "vibesbyvince", "!roulette 2 Steam keys", mod=True)
    assert srv.game.phase == "lobby" and srv.game.needed == 2 and srv.game.prize == "2 Steam keys"
    for n in ("ann", "bob", "nightbot", "ann"):
        await say(srv, n, "!join")
    await say(srv, "pal", "!join", shared="otherstreamer")               # someone in the shared chat's other channel
    assert sorted(p["name"] for p in srv.game.players.values()) == ["Ann", "Bob", "Pal"]   # no bot, no doubles
    assert srv.game.players["tw:id-pal"]["from"] == "otherstreamer"
    await say(srv, "theirmod", "!roulette now", mod=True, shared="otherstreamer")      # their mods aren't ours
    assert srv.game.phase == "lobby"
    await say(srv, "vibesbyvince", "!roulette +30", mod=True)
    assert srv.game.snapshot()["left"] == pytest.approx(90, abs=1)
    await say(srv, "vibesbyvince", "!roulette now", mod=True)
    assert srv.game.phase == "spin"


async def test_shared_chat_can_be_left_out(client, room):
    srv = room
    srv.S.data["roulette_shared"] = False
    await say(srv, "vibesbyvince", "!roulette", mod=True)
    await say(srv, "pal", "!join", shared="otherstreamer")
    await say(srv, "ann", "!join")
    assert [p["name"] for p in srv.game.players.values()] == ["Ann"]


async def test_tiktok_chat_joins(client, room):
    srv = room
    await say(srv, "vibesbyvince", "!roulette", mod=True)
    srv.tiktok.chat({"user": "dancer", "display": "Dance Queen", "avatar": "https://p16-sign-va.tiktokcdn.com/a.webp"}, "!join")
    srv.tiktok.chat({"user": "dancer", "display": "Dance Queen", "avatar": ""}, "!roulette now")    # TikTok can't run it
    for _ in range(5):
        await asyncio.sleep(0)
    p = srv.game.players["tt:dancer"]
    assert p["platform"] == "tiktok" and p["name"] == "Dance Queen" and srv.game.phase == "lobby"


async def test_followers_only(client, room, monkeypatch):
    srv = room
    import time as t
    srv.S.data.update(roulette_followers=True, roulette_follow_days=7.0)
    srv.twitch_live.auth = {"user_id": "100", "access_token": "x", "expires": 9e12}
    since = {"id-old": t.time() - 30 * 86400, "id-new": t.time() - 86400}
    asked = []

    async def get(path, params):
        asked.append(params["user_id"])
        at = since.get(params["user_id"])
        return {"data": [{"followed_at": t.strftime("%Y-%m-%dT%H:%M:%SZ", t.gmtime(at))}] if at else []}
    monkeypatch.setattr(srv.twitch_live, "get", get)
    await say(srv, "vibesbyvince", "!roulette", mod=True)
    for n in ("old", "new", "stranger"):
        await say(srv, n, "!join")
    srv.tiktok.chat({"user": "tiktoker", "display": "T", "avatar": ""}, "!join")
    await asyncio.sleep(0.02)
    assert sorted(srv.game.players) == ["tt:tiktoker", "tw:id-old"]       # a week's follow; TikTok can't be checked
    await say(srv, "old", "!join")
    assert asked.count("id-old") == 1                                     # asked once

    async def down(path, params):
        raise OSError("Twitch is down")
    monkeypatch.setattr(srv.twitch_live, "get", down)
    await say(srv, "someone", "!join")
    assert "tw:id-someone" in srv.game.players                            # unknown lets them in
    srv.twitch_live.auth = None


async def test_a_win_sets_everything_off(client, room, tv):
    srv = room
    srv.S.data.update(mixitup_url="http://127.0.0.1:9", roulette_command="11111111-1111-1111-1111-111111111111",
                      roulette_curtain_url="http://pc:8765/gif/avatar?url={avatar}&seconds=20")
    await say(srv, "vibesbyvince", "!roulette Steam key", mod=True)
    srv.tiktok.chat({"user": "dancer", "display": "Dance Queen", "avatar": "https://p16-sign-va.tiktokcdn.com/a~c5.webp?x-expires=1&x-signature=a%2B"}, "!join")
    await asyncio.sleep(0.01)
    await say(srv, "vibesbyvince", "!roulette now", mod=True)
    await finish(srv)
    cmd, ids, args = srv.caught["mixitup"][0]
    assert ids["roulettewinner"] == "Dance Queen" and ids["rouletteprize"] == "Steam key" and ids["rouletteplatform"] == "tiktok" and args == "dancer"
    assert srv.caught["said"][-1] == "And the winner is… Dance Queen!"
    assert unquote(srv.caught["urls"][0].split("url=")[1].rsplit("&seconds=", 1)[0]) == "https://p16-sign-va.tiktokcdn.com/a~c5.webp?x-expires=1&x-signature=a%2B"
    ev = await tv.next("roulette_win")
    assert ev["winner"]["name"] == "Dance Queen" and ev["prize"] == "Steam key"
    assert srv.ROULETTE_WINNERS[0]["name"] == "Dance Queen" and json.loads(srv.ROULETTE_LOG.read_text())[0]["prize"] == "Steam key"
    r = await (await client.get("/api/roulette")).json()
    assert r["winners"][0]["name"] == "Dance Queen"


async def test_a_test_round_stays_off_the_record(client, room):
    srv = room
    srv.S.data.update(mixitup_url="http://127.0.0.1:9", roulette_command="11111111-1111-1111-1111-111111111111",
                      roulette_curtain_url="http://pc:8765/gif/avatar?url={avatar}")
    await say(srv, "vibesbyvince", "!roulettetest", mod=True)
    assert srv.game.test and len(srv.game.players) == 20
    srv.game.spin_now()
    await finish(srv)
    assert srv.caught["said"] and not srv.caught["mixitup"] and not srv.caught["urls"] and not srv.ROULETTE_WINNERS


async def test_the_overlay_and_page_get_it(client, room, overlay):
    srv = room
    ev = await overlay.next("roulette")
    assert ev["phase"] == "idle"                                        # on connecting
    await say(srv, "vibesbyvince", "!roulette Hug", mod=True)
    await say(srv, "ann", "!join")
    for _ in range(5):
        ev = await overlay.next("roulette")
        if ev and ev["count"] == 1:
            break
    assert ev["phase"] == "lobby" and ev["prize"] == "Hug" and ev["joined"][0]["name"] == "Ann" and "sound" in ev
    ws = await client.ws_connect("/ws?screen=roulette&preview=1")
    assert (await ws.receive_json())["type"] == "hello"
    assert (await ws.receive_json())["count"] == 1
    await ws.close()
    assert (await client.get("/roulette")).status == 200


async def test_the_settings_page_buttons(client, room):
    srv = room
    r = await (await client.post("/api/roulette/start", json={"prize": "Steam key", "winners": 3})).json()
    assert r["ok"] and srv.game.needed == 3 and srv.game.prize == "Steam key"
    assert not (await (await client.post("/api/roulette/reroll")).json())["ok"]
    assert (await (await client.post("/api/roulette/more")).json())["ok"]
    assert (await (await client.post("/api/roulette/test")).json())["ok"] and srv.game.test
    assert (await (await client.post("/api/roulette/now")).json())["ok"] and srv.game.phase == "spin"
    assert (await (await client.post("/api/roulette/cancel")).json())["ok"] and srv.game.phase == "idle"
    assert (await client.post("/api/roulette/nope")).status == 404


async def test_settings_checks(client, srv):
    for bad in ({"roulette_join": "join"}, {"roulette_start": "!two words"}, {"roulette_command": "nope"},
                {"roulette_curtain_url": "http://pc:8765/gif/avatar"}, {"roulette_lobby": 5}, {"roulette_scale": 9}):
        assert not (await (await client.post("/api/settings", json=bad)).json())["ok"], bad
    r = await (await client.post("/api/settings", json={"roulette_join": "!Enter", "roulette_curtain_url": "http://pc:8765/gif/avatar?url={avatar}&seconds=20"})).json()
    assert r["ok"]


async def test_a_slow_twitch_doesnt_hold_up_joins(client, room, monkeypatch):
    srv = room
    stuck = asyncio.Event()                                            # Twitch never answers a lookup

    async def lookup(ev):
        await stuck.wait()
    monkeypatch.setattr(srv.tv, "build_profile", lookup)
    srv.PROFILES.clear()
    await say(srv, "vibesbyvince", "!roulette $15 Vbucks gift card", mod=True)
    for i in range(12):                                                # every one of them is new: a lookup each
        await asyncio.wait_for(say(srv, f"viewer{i}", "!join"), 1)
    assert srv.game.prize == "$15 Vbucks gift card" and len(srv.game.players) == 12
    stuck.set()


async def test_the_log_says_why_a_join_was_turned_away(client, room, caplog):
    srv = room
    caplog.set_level("INFO", logger=srv.log.name)
    await say(srv, "ann", "!join")
    await say(srv, "vibesbyvince", "!roulette $15 Vbucks gift card", mod=True)
    await say(srv, "ann", "!join")
    await say(srv, "ann", "!join")
    await say(srv, "nightbot", "!join")
    got = "\n".join(r.getMessage() for r in caplog.records if "roulette" in r.getMessage())
    assert "ann (twitch) can't join: no lobby open" in got
    assert "vibesbyvince opened a lobby ($15 Vbucks gift card, 1 winner)" in got
    assert "ann (twitch) can't join: already in" in got and "nightbot (twitch) can't join: a bot" in got
    assert got.count("can't join") == 3


def test_late_twitch_messages_are_logged(srv, caplog):
    tl = srv.twitch_live
    tl.late_said = 0
    t = 1797100000
    assert tl.check_lag("2026-12-12T18:26:40.123456789Z", now=t + 0.623457) == pytest.approx(0.5, abs=.01)
    assert tl.check_lag("2026-12-12T18:26:40Z", now=t + 12) == pytest.approx(12)
    assert tl.check_lag("not a time") is None and tl.check_lag(None) is None
    assert "arriving 12 seconds late" in caplog.text
