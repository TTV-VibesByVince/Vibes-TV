"""3.5: who came to each Twitch stream, lurkers too, and which of them stream."""
import pytest

T0 = 1_900_000_000


class Twitch:
    """A pretend Twitch: who's live, who's in chat, and their channels."""

    def __init__(self):
        self.on, self.chat, self.live, self.asked = "s1", ["1", "2", "3"], [], []

    async def get(self, path, params):
        self.asked.append(path)
        many = params if isinstance(params, list) else list(params.items())
        ids = [v for k, v in many if k in ("id", "user_id", "broadcaster_id")]
        if path == "streams" and ids == ["100"]:
            return {"data": [{"id": self.on, "title": "Hi", "started_at": ""}] if self.on else []}
        if path == "streams":
            return {"data": [{"user_id": i, "game_name": "Chess", "viewer_count": 7, "title": "x"} for i in ids if i in self.live]}
        if path == "chat/chatters":
            names = {"1": "Lurker", "2": "Streamer", "3": "Nightbot", "100": "You"}
            at = int(params.get("after") or 0)          # one person a page
            who = [*self.chat, "100"]
            return {"data": [{"user_id": who[at], "user_login": names[who[at]].lower(), "user_name": names[who[at]]}],
                    "pagination": {"cursor": str(at + 1)} if at + 1 < len(who) else {}}
        if path == "users":
            return {"data": [{"id": i, "profile_image_url": f"https://pics/{i}.png", "broadcaster_type": "affiliate" if i == "2" else ""} for i in ids]}
        if path == "channels":
            return {"data": [{"broadcaster_id": i, "game_name": "Fortnite" if i == "2" else "", "title": ""} for i in ids]}
        if path == "videos":
            return {"data": [{"created_at": "2030-03-01T00:00:00Z"}] if ids == ["2"] else []}
        raise AssertionError(path)


@pytest.fixture
def twitch():
    return Twitch()


@pytest.fixture
def guests(srv):
    g = srv.guests
    g.now = T0
    g.clock = lambda: g.now
    yield g
    g.close()


async def look(guests, twitch, after=0, chatters=True):
    guests.now += after
    await guests.look(twitch.get, "100", chatters)


async def test_lurkers_are_listed_with_their_time(guests, twitch):
    await look(guests, twitch)
    await look(guests, twitch, 60)
    guests.chatted("2", "streamer", "Streamer", "100")
    twitch.chat = ["2"]
    await look(guests, twitch, 60)
    twitch.chat = ["1", "2"]
    await look(guests, twitch, 60)                                          # back: the minute away isn't counted
    people = guests.people(guests.stream)
    assert [(p["name"], p["secs"], p["chatted"]) for p in people] == [("Streamer", 180, True), ("Lurker", 60, False)]     # no bot, not you
    assert people[0]["streams"] and people[0]["game"] == "Fortnite" and people[0]["avatar"] and people[0]["last_stream"]
    assert not people[1]["streams"]
    assert twitch.asked.count("users") == 1 and twitch.asked.count("videos") == 1       # looked up once, not every minute


async def test_a_restart_counts_no_time_and_a_dropped_stream_goes_on(guests, twitch):
    await look(guests, twitch)
    await look(guests, twitch, 600)
    assert {p["secs"] for p in guests.people(guests.stream)} == {0}
    twitch.on = None
    await look(guests, twitch, 60)
    assert guests.stream == 0
    twitch.on = "s2"
    await look(guests, twitch, 300)
    assert len(guests.streams()) == 1
    twitch.on = None
    await look(guests, twitch, 60)
    twitch.on = "s3"
    await look(guests, twitch, 86400)
    assert [s["people"] for s in guests.streams()] == [2, 2] and guests.people(guests.stream)[0]["times"] == 2


async def test_visited_lasts_until_they_come_again(guests, twitch):
    await look(guests, twitch)
    guests.now += 60
    assert guests.mark("2", "visited", True) and not guests.mark("nobody", "visited", True)
    assert guests.people(guests.stream)[0]["visited"]
    twitch.on = "s2"
    await look(guests, twitch, 86400)
    p = guests.people(guests.stream)[0]
    assert not p["visited"] and p["visited_at"]


async def test_old_streams_are_forgotten(guests, twitch):
    await look(guests, twitch)
    twitch.on, twitch.chat = "s2", ["2"]
    await look(guests, twitch, 91 * 86400)
    assert len(guests.streams()) == 1 and guests.db.execute("SELECT id FROM people").fetchall()[0][0] == "2"
    assert guests.db.execute("SELECT count(*) FROM people").fetchone()[0] == 1


async def test_someone_who_opted_out_is_never_kept(srv, guests, twitch):
    await look(guests, twitch)
    guests.opted_out = lambda: {"1"}
    await look(guests, twitch, 60)
    guests.chatted("1", "lurker", "Lurker", "100")
    assert [p["id"] for p in guests.people(guests.stream)] == ["2"]
    assert not guests.db.execute("SELECT 1 FROM people WHERE id = '1'").fetchone()


async def test_the_page(client, srv, guests, twitch, monkeypatch):
    r = await (await client.get("/api/viewers")).json()
    assert r["on"] is False and r["streams"] == [] and not guests.path.exists()       # off: nothing is kept
    await srv.guests_look()
    assert not guests.path.exists()
    srv.S.update({"viewers_on": True})
    srv.S.data["twitch_client_id"] = "app"
    srv.twitch_live.auth = {"user_id": "100", "login": "you", "scopes": ["moderator:read:chatters"]}
    monkeypatch.setattr(srv.twitch_live, "get", twitch.get)
    twitch.live = ["2"]
    await srv.guests_look()
    msg = {"chatter_user_id": "1", "chatter_user_login": "lurker", "chatter_user_name": "Lurker", "broadcaster_user_id": "100"}
    srv.twitch_raw("channel.chat.message", {**msg, "source_broadcaster_user_id": "555"})       # typed in another channel's chat
    r = await (await client.get("/api/viewers")).json()
    assert r["live"] and r["live_known"] and [p["chatted"] for p in r["people"]] == [False, False]
    assert r["people"][0]["live"] == {"game": "Chess", "title": "x", "viewers": 7} and r["people"][1].get("live") is None
    srv.twitch_raw("channel.chat.message", msg)
    assert (await (await client.post("/api/viewers", json={"id": "2", "hidden": True})).json())["ok"]
    r = await (await client.get("/api/viewers")).json()
    assert [(p["id"], p["hidden"], p["chatted"]) for p in r["people"]] == [("2", True, False), ("1", False, True)] and r["streams"][0]["people"] == 1
    assert (await client.post("/api/viewers", json=[])).status == 400
    await client.post("/api/viewers", json={"erase": True})
    assert (await (await client.get("/api/viewers")).json())["streams"] == []


async def test_trouble_with_twitch_is_shown(client, srv, guests):
    srv.S.update({"viewers_on": True})
    srv.S.data["twitch_client_id"] = "app"
    srv.twitch_live.auth = {"user_id": "100", "login": "you", "scopes": []}

    async def broken(path, params):
        raise ConnectionError("Twitch is down")
    srv.twitch_live.get = broken
    await srv.guests_look()
    r = await (await client.get("/api/viewers")).json()
    assert "Twitch is down" in r["trouble"] and r["chatters"] is False


# ── raids ──
NOTE = {"broadcaster_user_id": "100", "notice_type": "raid", "raid": {"user_id": "2", "user_login": "streamer", "user_name": "Streamer", "viewer_count": 12}}


async def by_name(guests):
    return {p["name"]: p for p in guests.people(guests.stream)}


async def test_who_came_with_a_raid(srv, guests, twitch):
    srv.S.data["viewers_on"] = True
    twitch.chat = ["1"]
    await look(guests, twitch)
    guests.now += 30
    srv.twitch_raw("channel.chat.notification", NOTE)
    guests.present([("1", "lurker", "Lurker"), ("2", "streamer", "Streamer"), ("5", "newbie", "Newbie")])
    guests.now += 300
    guests.present([("6", "later", "Later")])
    got, raid = await by_name(guests), guests.raids(guests.stream)[0]
    assert raid["name"] == "Streamer" and raid["viewers"] == 12 and raid["sure"]
    assert got["Streamer"]["raided"] == raid["id"] and not got["Streamer"]["raid"]
    assert got["Newbie"]["raid"] == raid["id"]
    assert not got["Lurker"]["raid"] and not got["Later"]["raid"]           # here before it, and long after it


async def test_two_raids_each_get_their_own(guests, twitch):
    twitch.chat = ["1"]
    await look(guests, twitch)
    guests.raided("7", "first", "First", 5)
    guests.now += 60
    guests.present([("5", "a", "A")])
    guests.now += 60
    guests.raided("8", "second", "Second", 5)
    guests.now += 30
    guests.present([("6", "b", "B")])
    one, two = guests.raids(guests.stream)
    got = await by_name(guests)
    assert got["A"]["raid"] == one["id"] and got["B"]["raid"] == two["id"]


async def test_no_guessing_right_after_a_start(guests, twitch):
    await look(guests, twitch)
    guests.looked = 0                                           # Vibe TV just restarted: nobody was seen just before the raid
    guests.raided("7", "first", "First", 5)
    guests.now += 30
    guests.present([("5", "a", "A")])
    assert not guests.raids(guests.stream)[0]["sure"] and not (await by_name(guests))["A"]["raid"]


async def test_raids_when_off_offline_or_someone_elses(srv, guests, twitch):
    guests.raided("7", "first", "First", 5)                     # not live: nothing to add it to
    await look(guests, twitch)
    srv.twitch_raw("channel.chat.notification", NOTE)           # the list is off
    srv.S.data["viewers_on"] = True
    srv.twitch_raw("channel.chat.notification", {**NOTE, "source_broadcaster_user_id": "555"})
    assert guests.raids(guests.stream) == []


async def test_a_raider_can_be_forgotten(guests, twitch):
    await look(guests, twitch)
    guests.raided("7", "first", "First", 5)
    out = {"7"}
    guests.opted_out = lambda: out
    assert guests.raids(guests.stream)[0]["name"] == "Someone" and "First" not in await by_name(guests)
    guests.opted_out = set
    guests.forget("7")
    assert guests.raids(guests.stream)[0]["name"] == "Someone"
    guests.erase()
    assert not guests.db.execute("SELECT 1 FROM raids").fetchone()
