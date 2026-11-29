"""Wrapped: recording the year."""
import asyncio
import json
import sqlite3

import aiohttp
import pytest

import wrapped as W

T0 = 1796000000             # a fixed moment, so days don't change mid-test


class Clock:
    def __init__(self):
        self.t = T0

    def __call__(self):
        return self.t


@pytest.fixture
def rec(tmp_path):
    clock = Clock()
    r = W.Recorder({"wrapped_on": True}, tmp_path / "wrapped.db", lambda: {"nightbot"}, clock)
    r.t = clock
    r.start()
    yield r
    assert not r.trouble.get("record"), r.trouble
    r.close()


def n(rec, metric, person=None):
    """A total: the channel's, or one person's by key."""
    if person is None:
        return rec.db.execute("SELECT coalesce(sum(n), 0) FROM v_totals WHERE metric = ? AND person = 0", (metric,)).fetchone()[0]
    return rec.db.execute("SELECT coalesce(sum(t.n), 0) FROM v_totals t JOIN people p ON p.id = t.person WHERE t.metric = ? AND p.key = ?",
                          (metric, person)).fetchone()[0]


def counts(rec, kind, person=0):
    return dict(rec.db.execute("SELECT name, sum(n) FROM v_counts WHERE kind = ? AND person = ? GROUP BY name", (kind, person)))


def chat(text="hi", uid="1", login="pal", frags=None, badges=(), **more):
    return {"broadcaster_user_id": "100", "chatter_user_id": uid, "chatter_user_login": login, "chatter_user_name": login.title(),
            "message": {"text": text, "fragments": frags or [{"type": "text", "text": text}]},
            "badges": [{"set_id": b, "id": v} for b, v in badges], **more}


def say(rec, *a, **k):
    rec.record("twitch", "channel.chat.message", chat(*a, **k))


def notice(rec, kind, uid="1", login="pal", **obj):
    rec.record("twitch", "channel.chat.notification", {"chatter_user_id": uid, "chatter_user_login": login, "chatter_user_name": login.title(),
                                                       "notice_type": kind, **obj})


def emote(eid, name):
    return {"type": "emote", "text": name, "emote": {"id": eid, "emote_set_id": "0"}}


def everything(path):
    """Every byte of the database as text, to prove something isn't in it."""
    db = sqlite3.connect(path)
    out = "\n".join(str(r) for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall() for r in db.execute(f"SELECT * FROM {t}"))
    db.close()
    return out


# ── chat ──

def test_messages_emotes_and_commands(rec):
    rec.emotes = {"catJAM": ("7tv", "abc", "https://example.com/c.webp")}
    say(rec, "Kappa Kappa catJAM secretword", frags=[emote("25", "Kappa"), {"type": "text", "text": " "}, emote("25", "Kappa"),
                                                     {"type": "text", "text": " catJAM secretword"}])
    say(rec, "!Blue please", uid="2", login="other")
    say(rec, "catjam!blue", uid="2", login="other")                  # neither an emote nor a command
    assert n(rec, "messages") == 3 and n(rec, "messages", "2") == 2 and n(rec, "emotes") == 3 and n(rec, "commands") == 1
    assert counts(rec, "emote") == {"twitch:25": 2, "7tv:abc": 1} and counts(rec, "emote_messages")["twitch:25"] == 1
    assert counts(rec, "command") == {"blue": 1}
    rec.commit()
    assert "secretword" not in everything(rec.path) and "please" not in everything(rec.path)      # never what people say


def test_bots_shared_chat_and_renames(rec):
    say(rec, uid="9", login="nightbot")
    say(rec, source_broadcaster_user_id="999")
    assert n(rec, "messages") == 0
    say(rec, uid="1", login="oldname")
    say(rec, uid="1", login="newname")
    assert n(rec, "messages", "1") == 2
    assert rec.db.execute("SELECT login, name FROM people").fetchall() == [("newname", "Newname")]


def test_badges_someone_already_had_arent_earned(rec):
    say(rec, badges=[("subscriber", "3"), ("vip", "1")])
    say(rec, badges=[("subscriber", "6"), ("vip", "1")])
    say(rec, badges=[("subscriber", "6"), ("glhf-pledge", "1")])
    rows = dict(((b, v), had) for b, v, had in rec.db.execute("SELECT badge, version, had FROM badges"))
    assert rows == {("subscriber", "3"): 1, ("vip", "1"): 1, ("subscriber", "6"): 0, ("glhf-pledge", "1"): 0}


def test_first_message_of_each_stream(rec):
    say(rec)                                                         # not live: not a first
    rec.record("went_live", "twitch", "s1", T0)
    say(rec, uid="2", login="early")
    say(rec)
    assert n(rec, "first_messages") == 1 and n(rec, "first_messages", "2") == 1


# ── support ──

def test_subs_gifts_bits_raids_streaks(rec):
    notice(rec, "sub", sub={"is_prime": True})
    notice(rec, "resub", resub={"cumulative_months": 14})
    notice(rec, "community_sub_gift", uid="5", login="santa", community_sub_gift={"total": 10, "id": "g1"})
    for i in range(10):                                              # each gift of the bomb arrives too: not counted again
        notice(rec, "sub_gift", uid="5", login="santa", sub_gift={"community_gift_id": "g1", "recipient_user_id": f"r{i}", "recipient_user_login": f"kid{i}"})
    notice(rec, "sub_gift", uid="5", login="santa", sub_gift={"recipient_user_id": "r0", "recipient_user_login": "kid0"})
    notice(rec, "watch_streak", watch_streak={"streak_count": 7})
    notice(rec, "watch_streak", watch_streak={"streak_count": 5})
    notice(rec, "raid", raid={"user_id": "7", "user_login": "raider", "viewer_count": 40})
    notice(rec, "shared_chat_raid", raid={"user_id": "8", "user_login": "x", "viewer_count": 400})
    for bits in (100, 600):
        rec.record("twitch", "channel.bits.use", {"type": "cheer", "bits": bits, "user_id": "1", "user_login": "pal"})
    rec.record("twitch", "channel.bits.use", {"type": "power_up", "bits": 30, "user_id": "1", "user_login": "pal", "power_up": {"type": "gigantify_an_emote"}})
    rec.record("twitch", "channel.follow", {"user_id": "3", "user_login": "new"})
    rec.record("twitch", "channel.hype_train.end", {"level": 4})
    assert n(rec, "prime_subs") == 1 and n(rec, "resubs") == 1 and n(rec, "sub_months", "1") == 14
    assert n(rec, "gifts") == 11 and n(rec, "gifts", "5") == 11 and n(rec, "best_gift", "5") == 10 and n(rec, "gifts_received", "r0") == 2
    assert n(rec, "watch_streak", "1") == 7 and n(rec, "raids") == 1 and n(rec, "best_raid", "7") == 40
    assert n(rec, "bits") == 700 and n(rec, "best_cheer") == 600 and n(rec, "power_up_bits") == 30 and n(rec, "gigantified") == 1
    assert n(rec, "follows", "3") == 1 and n(rec, "best_hype_level") == 4
    kinds = [k for (k,) in rec.db.execute("SELECT kind FROM moments ORDER BY id")]
    assert kinds == ["gift_bomb", "watch_streak", "watch_streak", "raid", "cheer", "hype_train"]


def test_anonymous_gifts_count_for_the_channel_only(rec):
    notice(rec, "community_sub_gift", uid="", login="", chatter_is_anonymous=True, community_sub_gift={"total": 5})
    assert n(rec, "gifts") == 5 and rec.db.execute("SELECT count(*) FROM people").fetchone()[0] == 0


# ── channel points ──

CP = "channel.channel_points_"


def redeem(rec, rid, uid="1", login="pal", status="unfulfilled", reward="r1", title="Hydrate", cost=100):
    rec.record("twitch", CP + "custom_reward_redemption.add", {
        "id": rid, "user_id": uid, "user_login": login, "user_name": login.title(), "user_input": "myprivatewords", "status": status,
        "reward": {"id": reward, "title": title, "cost": cost, "prompt": "p"}, "redeemed_at": "2026-12-01T00:00:00Z"})


def settle_reward(rec, rid, status):
    rec.record("twitch", CP + "custom_reward_redemption.update", {"id": rid, "user_id": "1", "user_login": "pal", "status": status, "reward": {"id": "r1"}})


def test_rewards_and_refunds(rec):
    redeem(rec, "a")
    redeem(rec, "b")
    redeem(rec, "c", uid="2", login="other", status="fulfilled", cost=500, reward="r2", title="Light show")
    redeem(rec, "d", uid="9", login="nightbot")
    rec.record("twitch", CP + "automatic_reward_redemption.add", {"id": "e", "user_id": "1", "user_login": "pal", "message": {"text": "myprivatewords"},
                                                                  "reward": {"type": "send_highlighted_message", "channel_points": 50, "emote": None}})
    assert n(rec, "redemptions") == 4 and n(rec, "redemptions", "1") == 3 and n(rec, "points_spent") == 750
    settle_reward(rec, "a", "canceled")
    settle_reward(rec, "a", "canceled")                              # only once
    settle_reward(rec, "b", "fulfilled")
    settle_reward(rec, "b", "canceled")                              # already settled
    settle_reward(rec, "never-seen", "canceled")                     # redeemed before the count began
    assert n(rec, "redemptions", "1") == 2 and n(rec, "redemptions") == 3 and n(rec, "points_spent") == 650
    assert counts(rec, "reward") == {"r1": 1, "r2": 1, "twitch:send_highlighted_message": 1}
    redeem(rec, "f", title="Hydrate!!")                              # renamed: the same reward, with its new name
    s = rec.summary()
    assert s["rewards"][0] == {"name": "Hydrate!!", "url": "", "n": 2} and "Highlight my message" in [r["name"] for r in s["rewards"]]
    rec.commit()
    assert "myprivatewords" not in everything(rec.path)


def test_a_refund_after_opting_out(rec):
    redeem(rec, "a")
    say(rec, "!wrapped off")
    settle_reward(rec, "a", "canceled")
    assert n(rec, "redemptions") == 0 and n(rec, "redemptions", "1") == 0
    redeem(rec, "b")
    assert n(rec, "redemptions") == 1 and n(rec, "redemptions", "1") == 0


# ── streams ──

def test_streams_time_and_dropped_connections(rec):
    rec.record("twitch", "stream.online", {"id": "s1", "type": "live", "started_at": "2026-12-01T00:00:00Z"})
    started = W.stamp("2026-12-01T00:00:00Z")
    rec.t.t = started
    rec.record("check", "twitch", True, 10, "509658", "Just Chatting")
    for _ in range(3):
        rec.t.t += 60
        rec.record("went_live", "twitch", "s1")
        rec.record("check", "twitch", True, 25, "509658", "Just Chatting")
    assert n(rec, "live_seconds") == 180 and n(rec, "peak_viewers") == 25 and counts(rec, "game_seconds") == {"509658": 180}
    for _ in range(W.MISSES - 1):
        rec.record("check", "twitch", False)
    assert "twitch" in rec.live                                      # not yet: Twitch can be slow
    rec.record("check", "twitch", False)
    assert "twitch" not in rec.live
    rec.t.t += 600
    rec.record("went_live", "twitch", "s2", int(rec.t.t))            # back 10 minutes later: the same stream
    assert rec.db.execute("SELECT count(*) FROM streams").fetchone()[0] == 1
    rec.t.t += 86400
    rec.record("went_live", "twitch", "s3", int(rec.t.t))            # the next day: a new one
    assert rec.db.execute("SELECT count(*) FROM streams").fetchone()[0] == 2


def test_a_long_gap_between_checks_isnt_made_up(rec):
    rec.record("went_live", "twitch", "s1", T0)
    rec.record("check", "twitch", True, 1)
    rec.t.t += 5000
    rec.record("check", "twitch", True, 1)
    assert n(rec, "live_seconds") == W.MAX_GAP


async def test_asking_twitch_counts_lurkers(rec):
    live = {"id": "s1", "type": "live", "started_at": "", "viewer_count": 5, "game_id": "1", "game_name": "Chess", "title": "hi"}

    async def get(path, params):
        if path == "streams":
            return {"data": [live]}
        if params.get("after"):
            return {"data": [{"user_id": "2", "user_login": "lurker2", "user_name": "L2"}], "pagination": {}}
        return {"data": [{"user_id": "1", "user_login": "lurker", "user_name": "L"}, {"user_id": "9", "user_login": "nightbot", "user_name": "N"}],
                "pagination": {"cursor": "x"}}
    await rec.poll_twitch(get, "100", True)
    rec.t.t += 60
    await rec.poll_twitch(get, "100", True)
    assert n(rec, "watch_seconds", "1") == 60 and n(rec, "watch_seconds", "2") == 60 and n(rec, "watch_seconds", "9") == 0
    rec.t.t += 60
    await rec.poll_twitch(get, "100", False)                         # without the permission: nothing about who's there
    assert n(rec, "watch_seconds", "1") == 60 and n(rec, "live_seconds") == 120


async def test_missed_streams_are_found(rec):
    rec.record("went_live", "twitch", "s1", T0)

    async def get(path, params):
        return {"data": [{"stream_id": "s1", "created_at": "2030-01-01T00:00:00Z"}, {"stream_id": "s2", "created_at": "2030-01-02T00:00:00Z"},
                         {"stream_id": "s0", "created_at": "2020-01-01T00:00:00Z"}]}
    await rec.find_missed(get, "100")
    assert rec.db.execute("SELECT key FROM missed").fetchall() == [("s2",)]


async def test_emote_lists(rec):
    answers = {"https://api.frankerfacez.com/v1/set/global": {"default_sets": [3], "sets": {"3": {"emoticons": [{"id": 9, "name": "Zrehp"}]}, "4": {"emoticons": [{"id": 1, "name": "Hidden"}]}}},
               "https://api.betterttv.net/3/cached/emotes/global": [{"id": "b1", "code": ":tf:"}],
               "https://7tv.io/v3/emote-sets/global": {"emotes": [{"id": "s1", "name": "RainTime"}]},
               "https://api.frankerfacez.com/v1/room/id/100": None,                # the channel isn't on FFZ
               "https://api.betterttv.net/3/cached/users/twitch/100": {"channelEmotes": [], "sharedEmotes": [{"id": "b2", "code": "peepoHey"}]},
               "https://7tv.io/v3/users/twitch/100": {"emote_set": {"emotes": [{"id": "s2", "name": "catJAM"}]}}}

    async def fetch(url):
        return answers[url]
    await rec.load_emotes(fetch, "100")
    assert set(rec.emotes) == {"Zrehp", ":tf:", "RainTime", "peepoHey", "catJAM"} and not rec.trouble

    async def down(url):
        raise OSError("down")
    await rec.load_emotes(down, "100")
    assert "catJAM" in rec.emotes and "7tv.io" in rec.trouble["emotes"]            # keeps the ones it knew


# ── TikTok and Vibe TV ──

def test_tiktok(rec):
    who = {"user": "Dancer", "display": "Dance Queen", "avatar": ""}
    for kind, d in (("like", {"count": 15}), ("like", {"count": 5}), ("follow", {}), ("share", {}), ("sub", {"months": 2}),
                    ("gift", {"gift": "Rose", "count": 5, "coins": 5}), ("chat", {"text": "!blue hi"})):
        rec.record("tiktok", kind, who, **d)
    rec.record("tiktok", "like", {"user": "tiktok_tester", "display": "T"}, count=999)
    assert n(rec, "likes", "dancer") == 20 and n(rec, "likes") == 20 and n(rec, "shares") == 1 and n(rec, "coins") == 5
    assert counts(rec, "gift") == {"Rose": 5} and counts(rec, "command") == {"blue": 1}
    say(rec, uid="1", login="dancer")                                # the same name on Twitch is someone else
    assert rec.db.execute("SELECT count(*) FROM people").fetchone()[0] == 2


# ── opting out ──

def test_opting_out_erases_everything_and_the_backups(rec):
    say(rec, "hello", uid="1", login="shyperson", badges=[("vip", "1")])
    say(rec, uid="2", login="other")
    rec.record("brb", {"away": 60, "guess": {"name": "Shyperson", "secs": 5}, "awards": []})
    rec.commit()
    rec.backup()
    assert "shyperson" in everything(rec.backup_files()[0])
    say(rec, "!wrapped off", uid="1", login="shyperson")
    say(rec, "hello again", uid="1", login="shyperson")
    rec.record("brb", {"away": 60, "guess": {"name": "Shyperson", "secs": 5}, "trivia": {"name": "Other", "n": 2},
                       "awards": [{"label": "Plinko", "text": "Shyperson · 500"}, {"label": "Boss", "text": "Other · 1"}]},
               {"cells": [], "painters": [{"name": "SHYPERSON", "n": 3}]})
    rec.commit()
    assert rec.to_purge
    rec.purge_backups(rec.opted_out())
    for f in [rec.path] + rec.backup_files():
        assert "shyperson" not in everything(f).lower(), f
    assert n(rec, "messages") == 3 and n(rec, "messages", "1") == 0     # the channel's own total stays
    note = json.loads(rec.db.execute("SELECT note FROM moments WHERE kind = 'brb' ORDER BY id DESC").fetchone()[0])
    assert note["guess"] is None and note["trivia"]["name"] == "Other" and note["awards"] == [{"label": "Boss", "text": "Other · 1"}]
    raw = rec.path.read_bytes()
    rec.close()
    assert b"shyperson" not in raw.lower() and b"shyperson" not in rec.path.read_bytes().lower()     # not even in deleted space
    rec.open()
    say(rec, "!wrapped on", uid="1", login="shyperson")
    say(rec, "back", uid="1", login="shyperson")
    assert n(rec, "messages", "1") == 1


def test_opting_out_before_ever_being_seen(rec):
    rec.record("tiktok", "chat", {"user": "quiet", "display": "Quiet"}, text="!wrapped off")
    rec.record("tiktok", "like", {"user": "quiet", "display": "Quiet"}, count=10)
    assert n(rec, "likes", "quiet") == 0 and n(rec, "likes") == 10 and n(rec, "messages") == 0


def test_erasing_someone_from_the_settings_page(rec):
    say(rec, uid="1", login="pal")
    rec.record("tiktok", "like", {"user": "pal", "display": "Pal"}, count=3)
    assert rec.remove("@PAL") == 2 and rec.remove("pal") == 0 and rec.remove("") == 0


# ── the file ──

def test_a_restart_keeps_everything(rec):
    rec.record("went_live", "twitch", "s1", T0)
    say(rec)
    rec.close()
    rec.open()
    rec.record("went_live", "twitch", "s1", T0)
    say(rec)
    assert n(rec, "messages", "1") == 2 and rec.db.execute("SELECT count(*) FROM streams").fetchone()[0] == 1


def test_a_damaged_file_is_never_replaced(tmp_path):
    p = tmp_path / "wrapped.db"
    p.write_bytes(b"SQLite format 3\x00" + b"garbage" * 500)
    before = p.read_bytes()
    r = W.Recorder({"wrapped_on": True}, p)
    r.start()
    r.record("twitch", "channel.follow", {"user_id": "1", "user_login": "a"})
    assert r.error and p.read_bytes() == before and r.summary()["error"]
    good = W.Recorder({"wrapped_on": True}, tmp_path / "good" / "wrapped.db")
    good.start()
    copy = good.backup()
    assert r.restore(copy) is None and not r.error                    # a backup brings it back...
    assert [f.read_bytes() for f in r.backups.glob("damaged-*")] == [before]     # ...and the damaged one is kept
    r.close()
    good.close()


def test_backups_are_thinned(rec):
    for i in range(80):
        rec.t.t = T0 + i * 86400
        rec.backup()
    names = [f.name for f in rec.backup_files()]
    months = {x[8:15] for x in names}
    assert len(names) <= W.KEEP_DAILY + len(months) and len(months) >= 3
    assert sum(f.startswith("wrapped-" + names[0][8:15]) for f in names) >= 1 and names[:W.KEEP_DAILY] == sorted(names[:W.KEEP_DAILY], reverse=True)
    assert names[0] == f"wrapped-{rec.day()}.db" and not list(rec.backups.glob("*.part"))


def test_restore_keeps_what_was_there_and_the_opt_outs(rec, tmp_path):
    say(rec, uid="1", login="leaver")
    rec.commit()
    old = rec.copy_to(tmp_path / "old.db")
    say(rec, uid="2", login="newer")
    say(rec, "!wrapped off", uid="1", login="leaver")
    assert rec.restore(old) is None
    assert n(rec, "messages", "2") == 0 and n(rec, "messages", "1") == 0      # the old one, but still without the person who left
    assert "leaver" not in everything(rec.path)
    assert any("before-restore" in f.name for f in rec.backup_files())
    bad = tmp_path / "x.db"
    bad.write_text("hello")
    assert rec.restore(bad) and n(rec, "messages") == 1                       # nothing changed
    other = tmp_path / "other.db"
    db = sqlite3.connect(other)
    db.execute("CREATE TABLE people (x)")
    db.commit()
    db.close()
    assert "isn't a Wrapped" in rec.restore(other)
    sneaky = rec.copy_to(tmp_path / "sneaky.db")
    db = sqlite3.connect(sneaky)
    db.execute("CREATE TRIGGER t AFTER INSERT ON people BEGIN DELETE FROM totals; END")
    db.commit()
    db.close()
    assert "isn't a Wrapped" in rec.restore(sneaky)
    assert rec.db.execute("PRAGMA secure_delete").fetchone()[0] == 1          # erased means erased


def test_it_never_raises(rec, monkeypatch):
    for junk in ({}, {"message": None}, {"message": {"fragments": [{"type": "emote"}]}, "chatter_user_id": "1"}, {"bits": None, "user_id": "1", "type": "cheer"}):
        for t in ("channel.chat.message", "channel.chat.notification", "channel.bits.use", "stream.online", "channel.hype_train.end", "what"):
            rec.record("twitch", t, junk)
    assert not rec.trouble
    monkeypatch.setattr(rec, "tally", lambda *a, **k: 1 / 0)
    assert rec.record("twitch", "channel.follow", {"user_id": "1", "user_login": "a"}) is None and "ZeroDivision" in rec.trouble.pop("record")


# ── in the server ──

async def test_off_by_default_then_on(client, srv):
    await srv.twitch_live.handle("channel.chat.message", chat())
    assert not srv.rec.path.exists() and not (await (await client.get("/api/wrapped")).json())["recorded"]
    assert (await client.get("/api/wrapped/download")).status == 404
    await client.post("/api/settings", json={"wrapped_on": True})
    await srv.twitch_live.handle("channel.chat.message", chat())
    srv.tiktok.like({"user": "fan", "display": "Fan", "avatar": ""}, 12)
    w = await (await client.get("/api/wrapped")).json()
    assert w["on"] and w["started"] and w["totals"]["messages"] == 1 and w["totals"]["likes"] == 12 and w["top"]["messages"][0]["name"] == "Pal"
    started = w["started"]
    await client.post("/api/settings", json={"wrapped_on": False})
    await srv.twitch_live.handle("channel.chat.message", chat())
    await client.post("/api/settings", json={"wrapped_on": True})
    w = await (await client.get("/api/wrapped")).json()
    assert w["totals"]["messages"] == 1 and w["started"] == started      # paused, and the year didn't start over


async def test_tests_arent_recorded(client, srv):
    await client.post("/api/settings", json={"wrapped_on": True, "vibesmas": "on"})
    await client.post("/api/test/tiktok?kind=follow")
    await client.post("/api/test/tiktok?kind=gift&size=big")
    await client.get("/follow/Tester?test=1")
    await asyncio.sleep(0.2)
    w = await (await client.get("/api/wrapped")).json()
    assert w["people"] == 0 and not any(w["totals"].values()) and counts(srv.rec, "train") == {}
    await client.get("/follow/RealPerson")
    await asyncio.sleep(0.3)
    assert counts(srv.rec, "train") == {"follow": 1}


async def test_download_and_restore(client, srv):
    await client.post("/api/settings", json={"wrapped_on": True})
    await srv.twitch_live.handle("channel.chat.message", chat())
    r = await client.get("/api/wrapped/download")
    data = await r.read()
    assert r.status == 200 and data.startswith(b"SQLite format 3") and "wrapped-" in r.headers["Content-Disposition"]
    await srv.twitch_live.handle("channel.chat.message", chat())
    form = aiohttp.FormData()
    form.add_field("file", data, filename="w.db")
    assert (await (await client.post("/api/wrapped/restore", data=form)).json())["ok"]
    assert (await (await client.get("/api/wrapped")).json())["totals"]["messages"] == 1
    name = (await (await client.get("/api/wrapped")).json())["backups"][0]["name"]
    assert (await client.get(f"/api/wrapped/download?name={name}")).status == 200
    for bad in ("../settings.json", "nope.db"):
        assert (await client.get("/api/wrapped/download", params={"name": bad})).status == 404
        assert not (await (await client.post("/api/wrapped/restore", params={"name": bad})).json())["ok"]
    r = await (await client.post("/api/wrapped/forget", json={"name": "pal"})).json()
    assert r["ok"]


async def test_the_ticker_saves_checks_and_backs_up(client, srv, monkeypatch):
    await client.post("/api/settings", json={"wrapped_on": True, "twitch_client_id": "x"})
    srv.twitch_live.auth = {"user_id": "100", "scopes": ["moderator:read:chatters"], "access_token": "t", "expires": 9e12}
    asked = []

    async def get(path, params):
        asked.append(path)
        return {"data": [{"id": "s1", "type": "live", "started_at": "", "viewer_count": 3, "game_id": "1", "game_name": "Chess"}] if path == "streams" else []}

    async def fetch(url):
        return None
    monkeypatch.setattr(srv.twitch_live, "get", get)
    monkeypatch.setattr(srv, "fetch_json", fetch)
    srv.tiktok.state, srv.tiktok_stats.data["room"] = "live", "r1"
    await srv.wrapped_tick(1000, {})
    w = await (await client.get("/api/wrapped")).json()
    assert w["streams"] == {"twitch": 1, "tiktok": 1} and w["live"] == ["tiktok", "twitch"] and len(w["backups"]) == 1 and not w["trouble"]
    assert asked == ["streams", "videos"]

    async def broken(path, params):
        raise OSError("no internet")
    monkeypatch.setattr(srv.twitch_live, "get", broken)
    await srv.wrapped_tick(2000, {})
    assert any("no internet" in t for t in (await (await client.get("/api/wrapped")).json())["trouble"])
    srv.twitch_live.auth = None


async def test_twitch_sending_something_twice_counts_once(srv):
    import twitch_live as tl
    seen = []
    live = tl.TwitchLive({"twitch_client_id": "x"}, srv.CONFIG / "none.json", lambda k, d: None, on_raw=lambda k, e: seen.append(k))
    note = {"metadata": {"message_type": "notification", "message_id": "m1", "subscription_type": "channel.follow"}, "payload": {"event": {}}}

    class WS:
        msgs = [note, note, {**note, "metadata": {**note["metadata"], "message_id": "m2"}}]

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            pass

        async def receive(self, timeout):
            if not self.msgs:
                return aiohttp.WSMessage(aiohttp.WSMsgType.CLOSED, None, None)
            return aiohttp.WSMessage(aiohttp.WSMsgType.TEXT, json.dumps(self.msgs.pop(0)), None)
        close_code = 1000

    class Http:
        closed = False

        def ws_connect(self, *a, **k):
            return WS()
    live.http = Http()
    with pytest.raises(ConnectionError):
        await live.session("wss://reconnect")
    assert seen == ["channel.follow", "channel.follow"]
