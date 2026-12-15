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


# ── subscribers ──

def sublist(*people, **page):
    async def get(path, params):
        assert path == "subscriptions" and params["broadcaster_id"] == "100"
        rows = [{"user_id": u, "user_login": f"user{u}", "user_name": f"User{u}", "tier": "1000", "is_gift": False} for u in people]
        half = len(rows) // 2
        if not params.get("after"):
            return {"data": rows[:half] or rows, "pagination": {"cursor": "x"} if half else {}, "points": 9, "total": len(rows)}
        return {"data": rows[half:], "pagination": {}, "points": 9, "total": len(rows)}
    return get


async def test_a_day_subscribed_counts_whether_or_not_it_was_announced(rec):
    for d in range(3):
        rec.t.t = T0 + d * 86400
        await rec.list_subscribers(sublist("100", "1", "2", *(["3"] if d < 2 else [])), "100")
        await rec.list_subscribers(sublist("1"), "100")              # again the same day: nothing changes
    assert [n(rec, "sub_days", u) for u in ("1", "2", "3", "100")] == [3, 3, 2, 0] and n(rec, "best_tier", "1") == 3
    s = rec.summary()
    assert s["subscribers"] == 2 and "sublist" in rec.heard


async def test_between_tiers_is_one_person_at_the_higher_one(rec):
    async def get(path, params):
        return {"data": [{"user_id": "1", "user_login": "a", "tier": t} for t in ("3000", "1000")], "pagination": {}}
    await rec.list_subscribers(get, "100")
    assert n(rec, "sub_days", "1") == 1 and n(rec, "best_tier", "1") == 3 and rec.summary()["subscribers"] == 1


def test_a_new_sub_isnt_counted_twice(rec):
    notice(rec, "sub", sub={"is_prime": False})
    rec.record("twitch", "channel.subscribe", {"user_id": "1", "user_login": "pal", "user_name": "Pal", "tier": "1000", "is_gift": False})
    rec.record("twitch", "channel.subscribe", {"user_id": "2", "user_login": "lucky", "user_name": "Lucky", "tier": "1000", "is_gift": True})
    rec.record("twitch", "channel.subscription.end", {"user_id": "1", "user_login": "pal", "user_name": "Pal", "tier": "1000", "is_gift": False})
    assert n(rec, "subs") == 1 and n(rec, "sub_starts") == 2 and n(rec, "gift_sub_starts") == 1 and n(rec, "sub_ends", "1") == 1
    assert issues(rec) == []


async def test_subscribers_twitch_knows_about_and_we_dont(rec):
    await rec.list_subscribers(sublist("1", "2"), "100")
    say(rec, "!wrapped off", uid="6", login="user6")
    rec.record("twitch", "channel.subscribe", {"user_id": "3", "user_login": "user3", "is_gift": False})
    notice(rec, "sub_gift", uid="1", login="user1", sub_gift={"recipient_user_id": "4", "recipient_user_login": "user4"})
    rec.t.t += 86400
    await rec.list_subscribers(sublist("1", "2", "3", "4", "6"), "100")
    assert issues(rec) == []                                          # each of them arrived (or opted out)
    rec.t.t += 86400
    await rec.list_subscribers(sublist("1", "2", "3", "4", "5"), "100")
    assert issues(rec) == ["1 subscriber on Twitch's list never reached Vibe TV as a sub"]
    rec.dismiss("sub:missing")
    rec.t.t += 5 * 86400                                              # off for days: nothing to compare with
    await rec.list_subscribers(sublist("1", "7", "8"), "100")
    rec.backup()
    assert issues(rec) == []


async def test_a_broken_subscriber_list_is_left_alone(rec):
    await rec.list_subscribers(sublist("1"), "100")
    rec.t.t += 86400

    async def changed(path, params):
        return {"subscribers": []}
    with pytest.raises(KeyError):
        await rec.list_subscribers(changed, "100")
    assert rec.meta("subs_day") != rec.day() and rec.summary()["subscribers"] == 1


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
        if "global" not in url:
            return None                                              # the channel has none
        return [{"id": "1", "code": "x"}] if "betterttv" in url else {"emotes": [{"id": "1", "name": "y"}], "default_sets": [1], "sets": {"1": {"emoticons": [{"id": 1, "name": "z"}]}}}
    monkeypatch.setattr(srv.twitch_live, "get", get)
    monkeypatch.setattr(srv, "fetch_json", fetch)
    srv.tiktok.state, srv.tiktok_stats.data["room"] = "live", "r1"
    await srv.wrapped_tick(1000, {})
    w = await (await client.get("/api/wrapped")).json()
    assert w["streams"] == {"twitch": 1, "tiktok": 1} and w["live"] == ["tiktok", "twitch"] and len(w["backups"]) == 1 and not w["trouble"]
    assert asked == ["streams", "channels/followers", "videos"]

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


# ── noticing that data isn't coming in ──

GOOD = {"twitch": "live", "chatters": True, "rewards": True, "subscribers": True, "missing": {}, "revoked": {}, "tiktok_on": False}


def issues(rec, free=10**12, **ctx):
    rec.silent = W.health.quiet(rec.db)
    return [p["what"] for p in W.health.problems(rec, {**GOOD, **ctx}, rec.clock(), free)]


def stream(rec, i, platform="twitch", secs=3600, viewers=20, **metrics):
    """A whole stream, one a day, with these numbers in it."""
    rec.t.t = T0 + i * 86400
    sid = rec.record("went_live", platform, f"{platform}{i}", int(rec.t.t))
    for m, v in {"messages": 50, **metrics}.items():
        if v:
            (rec.add("totals", {7}, rec.thing("metric", m), rec.slot(platform), v) if m == "watch_seconds" else rec.tally(platform, 0, m, v))
    rec.tally(platform, 0, "peak_viewers", viewers)
    rec.db.execute("UPDATE streams SET ended = started + ? WHERE id = ?", (secs, sid))
    rec.live.clear()


def test_all_well_says_nothing(rec):
    assert issues(rec) == []
    for i in range(15):
        stream(rec, i, watch_seconds=500, follows=2, bits=100 * (i % 2), raids=int(i % 5 == 0))     # some things just vary
    rec.backup()
    assert issues(rec) == []
    real = [("channel.chat.message", chat("hi", badges=[("vip", "1")])), ("channel.chat.message", chat("", frags=[emote("25", "Kappa")])),
            ("channel.follow", {"user_id": "1", "user_login": "a"}), ("channel.bits.use", {"user_id": "1", "user_login": "a", "type": "cheer", "bits": 5}),
            ("channel.chat.notification", {"notice_type": "announcement"}), ("channel.chat.notification", {"notice_type": "shared_chat_sub"}),
            ("channel.chat.notification", {"notice_type": "community_sub_gift", "chatter_is_anonymous": True, "community_sub_gift": {"total": 5}}),
            ("stream.online", {"id": "z", "type": "live", "started_at": "2026-12-01T00:00:00Z"}), ("channel.hype_train.end", {"level": 1})]
    for t, ev in real:
        assert W.health.lacks(t, ev) == [], t
        rec.record("twitch", t, ev)
    redeem(rec, "a")
    assert issues(rec) == []


def test_refused_and_revoked(rec):
    got = issues(rec, missing={"channel.follow": "no longer supported"}, revoked={"channel.bits.use": "version_removed"})
    assert got == ["Twitch won't send channel.follow (no longer supported)", "Twitch stopped sending channel.bits.use (version_removed)"]
    assert "isn't connected" in issues(rec, twitch="error", twitch_detail="login expired")[0] and "login expired" in issues(rec, twitch="error", twitch_detail="login expired")[0]
    assert issues(rec, chatters=False) == ["Not counted yet: viewers who don't talk"]
    assert issues(rec, chatters=False, rewards=False, subscribers=False) == ["Not counted yet: viewers who don't talk, channel point rewards and your subscriber list"]
    assert "TikTok" in issues(rec, tiktok_on=True, tiktok="error", tiktok_detail="x")[0]


@pytest.mark.parametrize("sub_type, ev, lost", [
    ("channel.chat.message", {**chat("secretword"), "chatter_user_id": None}, "chatter_user_id"),
    ("channel.chat.message", {**chat("secretword"), "message": {"text": "secretword"}}, "message.fragments"),
    ("channel.chat.message", {**chat("secretword"), "message": {"body": "secretword"}}, "message.text"),
    ("channel.chat.message", chat("secretword", frags=[{"type": "emote", "text": "secretword", "emote": {"emote_id": "1"}}]), "message.fragments.emote.id"),
    ("channel.chat.notification", {"notice_type": "watch_streak", "chatter_user_id": "1", "chatter_user_login": "a", "watch_streak": {"count": 5}}, "watch_streak.streak_count"),
    ("channel.follow", {"user": {"id": "1"}}, "user_id"),
    ("channel.bits.use", {"user_id": "1", "type": "cheer", "amount": 5}, "bits"),
    ("channel.channel_points_custom_reward_redemption.add", {"id": "1", "user_id": "1", "status": "fulfilled", "reward": {"reward_id": "x", "title": "t", "cost": 1}}, "reward.id"),
])
def test_a_changed_event_is_noticed(rec, sub_type, ev, lost):
    rec.record("twitch", sub_type, ev)
    rec.record("twitch", sub_type, ev)
    got = issues(rec)
    assert len(got) == 1 and sub_type in got[0] and lost in got[0] and "2 times" in got[0]
    rec.commit()
    assert "secretword" not in everything(rec.path)
    rec.dismiss(rec.db.execute("SELECT key FROM odd").fetchone()[0])
    assert issues(rec) == []


def test_new_kinds_and_nameless_tiktok_people(rec):
    notice(rec, "super_mega_gift")
    rec.record("tiktok", "like", {"user": "someone", "display": "someone"}, count=5)
    got = " | ".join(issues(rec))
    assert "super_mega_gift" in got and "TikTok like" in got and n(rec, "likes") == 0
    rec.t.t += (W.health.KEEP_DAYS + 1) * 86400                       # it stops being news
    rec.backup()
    assert issues(rec) == []


def test_silence_is_noticed(rec):
    for i in range(-40, 10):
        stream(rec, i, follows=2, redemptions=3, watch_seconds=500, bits=100 * (i % 2))      # bits: every other stream
    for i in range(10, 12):
        stream(rec, i, redemptions=3, watch_seconds=500)
    rec.backup()
    assert issues(rec) == []                                          # two quiet streams could be chance, and bits are often quiet
    stream(rec, 12, redemptions=3, watch_seconds=500)
    rec.backup()
    assert issues(rec) == ["No follows in the last 3 streams"]
    stream(rec, 13, follows=1, redemptions=3)                         # follows are back; now nobody's presence
    rec.backup()
    assert issues(rec) == ["No who's in chat in the last stream"]
    stream(rec, 14, follows=1, redemptions=3, watch_seconds=5, secs=300, messages=0)      # too short to say anything
    rec.backup()
    assert issues(rec) == ["No who's in chat in the last stream"]


def test_something_rarer_takes_longer_to_call_silent(rec):
    for i in range(30):
        stream(rec, i, bits=100 * (i % 2))
    for i in range(30, 45):
        stream(rec, i)
        rec.backup()
        if issues(rec):
            break
    assert issues(rec)[0].startswith("No bits") and 6 <= i - 29 <= 16


def test_a_silent_chat_with_people_watching_needs_no_history(rec):
    stream(rec, 0, messages=0, viewers=2)
    assert issues(rec) == []                                          # two viewers may just be quiet
    stream(rec, 1, messages=0, viewers=30)
    assert len(issues(rec)) == 1 and "chat messages" in issues(rec)[0]


def test_a_quiet_tiktok_chat_is_luck_and_says_tiktok(rec):
    for i, msgs in enumerate([5, 5, 21, 0]):                          # a real channel's TikTok streams: a handful of messages each
        stream(rec, i, platform="tiktok", messages=msgs, viewers=5)
    rec.backup()
    assert issues(rec) == []
    for i in range(4, 14):
        stream(rec, i, platform="tiktok", messages=8)
    for i in range(14, 20):
        stream(rec, i, platform="tiktok", messages=0, viewers=30)
    rec.backup()
    got = issues(rec)
    assert len(got) == 1 and got[0].startswith("No TikTok chat messages in the last") and "TikTok streams" in got[0]


async def test_follows_twitch_knows_about_and_we_dont(rec):
    def at(sec):
        import time as _t
        return _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(T0 + sec))
    followers = []

    async def get(path, params):
        assert path == "channels/followers"
        return {"data": followers}
    rec.record("twitch", "channel.follow", {"user_id": "1", "user_login": "heard"})
    rec.record("twitch", "channel.follow", {"user_id": "3", "user_login": "leaver"})
    say(rec, "!wrapped off", uid="3", login="leaver")
    followers += [{"user_id": "1", "user_login": "heard", "followed_at": at(60)}, {"user_id": "3", "user_login": "leaver", "followed_at": at(70)},
                  {"user_id": "8", "user_login": "old", "followed_at": at(-9999)}, {"user_id": "9", "user_login": "nightbot", "followed_at": at(80)}]
    rec.t.t = T0 + 900
    await rec.check_follows(get, "100")
    assert issues(rec) == []
    followers.insert(0, {"user_id": "2", "user_login": "lost", "followed_at": at(1000)})
    followers.insert(0, {"user_id": "4", "user_login": "brandnew", "followed_at": at(1790)})
    rec.t.t = T0 + 1800
    await rec.check_follows(get, "100")
    await rec.check_follows(get, "100")                               # not counted twice, and not the brand new one yet
    assert issues(rec) == ["1 follow on Twitch's list never reached Vibe TV"]


def test_our_own_trouble(rec):
    rec.trouble["backup"] = "backup: OSError: disk full"
    assert "disk full" in issues(rec)[0]
    rec.trouble.clear()
    assert "MB left" in issues(rec, free=100 * 1024 * 1024)[0]
    rec.t.t += 4 * 86400
    assert issues(rec) == ["No backup in the last two days"]
    rec.backup()
    assert issues(rec) == []


async def test_an_emptied_emote_list_is_trouble(rec):
    async def fetch(url):
        return {"emotes": [], "sets": {}} if "bttv" not in url and "betterttv" not in url else []
    await rec.load_emotes(fetch, "100")
    assert "7tv.io" in rec.trouble.pop("emotes")


def test_whats_coming_in_survives_a_restart(rec):
    say(rec)
    rec.commit()
    rec.close()
    rec.heard = {}
    rec.open()
    assert rec.heard == {"chat": T0}


async def test_the_tab_and_its_mark(client, srv):
    mark = lambda: client.get("/api/state")    # noqa: E731
    assert (await (await mark()).json())["status"]["wrapped"] == ""                  # off: nothing to say
    await client.post("/api/settings", json={"wrapped_on": True})
    assert (await (await mark()).json())["status"]["wrapped"] == "bad"               # Twitch isn't connected
    srv.twitch_live.state = "live"
    srv.twitch_live.auth = {"scopes": ["moderator:read:chatters", "channel:read:redemptions", "channel:read:subscriptions"]}
    assert (await (await mark()).json())["status"]["wrapped"] == ""
    await srv.twitch_live.handle("channel.chat.notification", {"notice_type": "brand_new", "chatter_user_id": "1"})
    assert (await (await mark()).json())["status"]["wrapped"] == "warn"
    w = await (await client.get("/api/wrapped")).json()
    assert w["problems"][0]["key"] == "new:brand_new" and {s["name"] for s in w["signals"]} >= {"Follows", "TikTok likes"}
    await client.post("/api/wrapped/dismiss", json={"key": "new:brand_new"})
    assert (await (await client.get("/api/wrapped")).json())["problems"] == []
    srv.twitch_live.missing = {"channel.follow": "gone"}
    assert (await (await mark()).json())["status"]["wrapped"] == "bad"
    srv.twitch_live.auth = None


async def test_twitch_refusing_and_revoking_is_remembered(srv, monkeypatch):
    import twitch_live as tl
    live = tl.TwitchLive({"twitch_client_id": "x", "twitch_client_secret": ""}, srv.CONFIG / "none.json", lambda k, d: None)
    live.auth = {"user_id": "1", "access_token": "t", "expires": 9e12, "scopes": tl.SCOPES}

    class Resp:
        def __init__(self, bad):
            self.status = 400 if bad else 202

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            pass

        async def json(self, content_type=None):
            return {"message": "subscription type removed"}

    class Http:
        closed = False

        def post(self, url, json, headers):
            return Resp(json["type"] == "channel.follow")

        def ws_connect(self, *a, **k):
            return WS()

    class WS:
        close_code = 1000
        msgs = [{"metadata": {"message_type": "revocation", "subscription_type": "channel.bits.use"}, "payload": {"subscription": {"status": "version_removed"}}}]

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            pass

        async def receive(self, timeout):
            return aiohttp.WSMessage(aiohttp.WSMsgType.TEXT, json.dumps(self.msgs.pop(0)), None) if self.msgs else aiohttp.WSMessage(aiohttp.WSMsgType.CLOSED, None, None)
    live.http = Http()
    await live.subscribe("s")
    assert live.missing == {"channel.follow": "subscription type removed"}
    with pytest.raises(ConnectionError):
        await live.session("wss://x")
    assert live.revoked == {"channel.bits.use": "version_removed"}
