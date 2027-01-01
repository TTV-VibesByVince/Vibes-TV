"""1.9: Connect Twitch. Events straight from Twitch (EventSub) fill the
credits: mods and VIPs who chat, a new list when you go live, and, when
chosen, everyone who followed, subbed, gifted, cheered, raided... A fake
Twitch (login, subscriptions and the websocket) stands in for the real one."""
import asyncio
import json

from aiohttp import web

import twitch_live as tl

ME = {"broadcaster_user_id": "100", "broadcaster_user_login": "vibesbyvince"}


def chat(login, *badges, **more):
    return {**ME, "chatter_user_id": "7", "chatter_user_login": login, "chatter_user_name": login.title(),
            "badges": [{"set_id": b, "id": "1", "info": ""} for b in badges], "message": {"text": "hi"}, **more}


def notice(kind, login="fan", **obj):
    return {**ME, "chatter_user_id": "8", "chatter_user_login": login, "chatter_user_name": login.title(),
            "chatter_is_anonymous": False, "notice_type": kind, **obj}


async def settle():
    for _ in range(10):
        await asyncio.sleep(0.02)


# ── reading Twitch's messages ────────────────────────────────────────────

def badges(ev):
    """What a chat message means for the credits (every message also goes to Be right back as "chat")."""
    return [e for e in tl.translate("channel.chat.message", ev) if e[0] != "chat"]


def test_chat_badges():
    assert badges(chat("modone", "moderator", "subscriber")) == \
        [("seen", {"user": {"login": "modone", "name": "Modone", "avatar": ""}, "role": "mod"})]
    assert badges(chat("buddy", "vip"))[0][1]["role"] == "vip"
    assert badges(chat("regular", "subscriber")) == []
    assert badges(chat("vibesbyvince", "broadcaster", "moderator")) == []   # not you
    shared = chat("othermod", "moderator", source_broadcaster_user_id="999")
    got = tl.translate("channel.chat.message", {**shared, "source_broadcaster_user_login": "pal"})
    assert [k for k, _ in got] == ["chat"]                                  # another channel's chat: only for the roulette's !join
    assert got[0][1]["shared"] == "pal" and got[0][1]["mod"] is False      # their mods aren't ours
    lead = badges(chat("headmod", "lead_moderator", "subscriber"))      # a lead mod's own badge
    assert lead == [("seen", {"user": {"login": "headmod", "name": "Headmod", "avatar": ""}, "role": "mod"})]


def test_chat_notifications():
    t = tl.translate
    assert t("channel.chat.notification", notice("sub", sub={"sub_tier": "2000", "is_prime": False}))[0] == \
        ("sub", {"user": {"login": "fan", "name": "Fan", "avatar": ""}, "user_id": "8", "tier": "2000"})
    assert t("channel.chat.notification", notice("sub", sub={"sub_tier": "1000", "is_prime": True}))[0][1]["tier"] == "prime"
    assert t("channel.chat.notification", notice("resub", resub={"cumulative_months": 14, "sub_tier": "1000"}))[0][1]["months"] == 14
    gift = t("channel.chat.notification", notice("sub_gift", "santa", sub_gift={"recipient_user_login": "elf", "recipient_user_name": "Elf"}))
    assert gift == [("gift", {"user": {"login": "santa", "name": "Santa", "avatar": ""}, "user_id": "8", "bomb": False,
                              "recipient": {"login": "elf", "name": "Elf", "avatar": ""}, "count": 1, "tier": None})]
    anon = notice("sub_gift", sub_gift={"recipient_user_login": "elf"}, chatter_is_anonymous=True)
    assert t("channel.chat.notification", anon)[0][1]["user"]["login"] == "anonymous"
    assert t("channel.chat.notification", notice("community_sub_gift", "santa", community_sub_gift={"total": 5, "sub_tier": "1000"})) ==         [("gift_bomb", {"user": {"login": "santa", "name": "Santa", "avatar": ""}, "user_id": "8", "count": 5, "tier": "1000"})]
    assert t("channel.chat.notification", notice("modiversary", "modone", modiversary={"months": 24}))[0] ==         ("modiversary", {"user": {"login": "modone", "name": "Modone", "avatar": ""}, "months": 24})
    resub = notice("resub", resub={"cumulative_months": 3, "sub_tier": "1000"}, message={"text": "love it"})
    assert t("channel.chat.notification", resub)[0][1]["message"] == "love it"
    raid = t("channel.chat.notification", notice("raid", raid={"user_login": "raider", "user_name": "Raider",
                                                               "viewer_count": 40, "profile_image_url": "https://example.com/r.png"}))
    assert raid == [("raid", {"user": {"login": "raider", "name": "Raider", "avatar": "https://example.com/r.png"}, "viewers": 40})]
    assert t("channel.chat.notification", notice("watch_streak", watch_streak={"streak_count": 9}))[0] == \
        ("streak", {"user": {"login": "fan", "name": "Fan", "avatar": ""}, "count": 9, "message": ""})
    assert t("channel.chat.notification", notice("shared_chat_resub")) == []


def test_follows_bits_hype_online():
    t = tl.translate
    assert t("channel.follow", {**ME, "user_login": "newpal", "user_name": "NewPal"}) == \
        [("follow", {"user": {"login": "newpal", "name": "NewPal", "avatar": ""}})]
    cheer = {**ME, "user_login": "cheery", "user_name": "Cheery", "type": "cheer", "bits": 500}
    assert t("channel.bits.use", {**cheer, "message": {"text": "Cheer500 go!"}})[0] ==         ("bits", {"user": {"login": "cheery", "name": "Cheery", "avatar": ""}, "amount": 500, "message": "Cheer500 go!"})
    giga = {**ME, "user_login": "emotefan", "user_name": "EmoteFan", "type": "power_up", "bits": 100,
            "power_up": {"type": "gigantify_an_emote", "emote": {"id": "25", "name": "VibeHype"}}}
    assert t("channel.bits.use", giga)[0][1] == {"user": {"login": "emotefan", "name": "EmoteFan", "avatar": ""},
                                                 "emote_id": "25", "emote_name": "VibeHype"}
    effect = {**ME, "user_login": "x", "type": "power_up", "power_up": {"type": "message_effect"}}
    assert t("channel.bits.use", effect) == []
    assert t("channel.hype_train.progress", {**ME, "level": 3, "progress": 50, "goal": 100}) ==         [("hype", {"level": 3, "action": "progress", "progress": 50, "goal": 100})]
    assert t("channel.hype_train.begin", {**ME, "level": 1, "progress": 5, "goal": 100})[0][1]["action"] == "start"
    assert t("channel.hype_train.end", {**ME, "level": 4})[0][1]["action"] == "end"
    so = {**ME, "to_broadcaster_user_login": "coolstreamer", "to_broadcaster_user_name": "CoolStreamer", "viewer_count": 12}
    assert t("channel.shoutout.create", so) == [("shoutout", {"user": {"login": "coolstreamer", "name": "CoolStreamer", "avatar": ""}, "viewers": 12})]
    assert t("stream.online", {**ME, "type": "live"}) == [("online", {})]
    assert t("stream.online", {**ME, "type": "rerun"}) == []


# ── into the credits ─────────────────────────────────────────────────────

async def test_mods_and_vips_always_go_in(client, srv):
    await srv.twitch_live.handle("channel.chat.message", chat("modone", "moderator"))
    await srv.twitch_live.handle("channel.chat.message", chat("modone", "moderator"))
    await srv.twitch_live.handle("channel.chat.message", chat("buddy", "vip"))
    await asyncio.gather(*srv.TASKS)                                   # their Twitch lookups run in the background
    people = srv.session.data["people"]
    assert [p["login"] for p in people["mods"]] == ["modone"] and people["vips"][0]["name"] == "Buddy"


async def test_twitch_events_fill_the_credits_when_chosen(client, srv, tv):
    live = srv.twitch_live
    await live.handle("channel.follow", {**ME, "user_login": "newpal", "user_name": "NewPal"})
    assert srv.session.data["people"]["follows"] == []                   # default: credits come from the alerts
    srv.S.update({"credits_source": "twitch"})
    await live.handle("channel.follow", {**ME, "user_login": "newpal", "user_name": "NewPal"})
    await live.handle("channel.chat.notification", notice("resub", "loyal", resub={"cumulative_months": 14, "sub_tier": "2000"}))
    await live.handle("channel.chat.notification", notice("sub_gift", "santa", sub_gift={"recipient_user_login": "elf1", "recipient_user_name": "Elf1"}))
    await live.handle("channel.chat.notification", notice("sub_gift", "santa", sub_gift={"recipient_user_login": "elf2", "recipient_user_name": "Elf2"}))
    await live.handle("channel.bits.use", {**ME, "user_login": "cheery", "user_name": "Cheery", "type": "cheer", "bits": 300})
    await live.handle("channel.chat.notification", notice("raid", raid={"user_login": "raider", "user_name": "Raider", "viewer_count": 40}))
    await live.handle("channel.chat.notification", notice("watch_streak", "watcher", watch_streak={"streak_count": 9}))
    await live.handle("channel.bits.use", {**ME, "user_login": "emotefan", "user_name": "EmoteFan", "type": "power_up",
                                           "power_up": {"type": "gigantify_an_emote", "emote": {"id": "25", "name": "Kappa"}}})
    await live.handle("channel.hype_train.end", {**ME, "level": 4})
    people = srv.session.data["people"]
    assert people["follows"][0]["name"] == "NewPal"
    assert people["resubs"][0]["months"] == 14 and people["resubs"][0]["tier"] == "Tier 2"
    assert people["gifts"][0]["count"] == 2 and [r["login"] for r in people["gifts"][0]["to"]] == ["elf1", "elf2"]
    assert people["cheers"][0]["amount"] == 300 and people["raiders"][0]["viewers"] == 40
    assert people["streaks"][0]["count"] == 9 and people["gigantify"][0]["emotes"][0].endswith("/25/default/dark/3.0")
    assert srv.session.data["hype_level"] == 4
    # the MixItUp alerts still play, but don't add the same people twice
    await client.get("/follow/AlsoFromMixItUp")
    await client.get("/welcome/Newbie")                                 # first-timers still come from MixItUp
    assert await tv.next("follow")
    await settle()
    assert [p["login"] for p in people["follows"]] == ["newpal"] and people["first_chatters"][0]["login"] == "newbie"


async def test_going_live_starts_a_new_list(client, srv):
    await client.get("/credits/seen/OldMod?role=mod")
    srv.S.update({"credits_auto_reset": False})
    await srv.twitch_live.handle("stream.online", {**ME, "type": "live"})
    assert srv.session.data["people"]["mods"]
    srv.S.update({"credits_auto_reset": True})
    await srv.twitch_live.handle("stream.online", {**ME, "type": "live"})
    assert srv.session.data["people"]["mods"] == []


async def test_settings(client, srv):
    assert (await client.post("/api/settings", json={"credits_source": "youtube"})).status == 400
    assert (await client.post("/api/settings", json={"credits_source": "twitch"})).status == 200
    state = await (await client.get("/api/state")).json()
    assert state["status"]["twitch_live"]["state"] == "off" and state["status"]["twitch_live"]["account"] is None
    r = await (await client.post("/api/twitch/connect")).json()
    assert r["ok"] is False and "Client ID" in r["result"]              # keys first


# ── the whole thing, against a fake Twitch ───────────────────────────────

async def test_connect_and_listen(client, srv, aiohttp_server, monkeypatch):
    seen = {"token_calls": 0, "subs": [], "ws": None}

    async def device(request):
        form = await request.post()
        assert form["client_id"] == "cid" and "user:read:chat" in form["scopes"]
        return web.json_response({"device_code": "dev123", "user_code": "ABCD-EFGH", "verification_uri": "https://www.twitch.tv/activate?device-code=ABCD-EFGH",
                                  "expires_in": 60, "interval": 0})

    async def token(request):
        form = await request.post()
        seen["token_calls"] += 1
        assert form["client_secret"] == "sec"
        if form["grant_type"].endswith("device_code"):
            if seen["token_calls"] == 1:
                return web.json_response({"status": 400, "message": "authorization_pending"}, status=400)
            return web.json_response({"access_token": "user-token", "refresh_token": "r1", "expires_in": 14400})
        return web.json_response({"access_token": "new-token", "refresh_token": "r2", "expires_in": 14400})

    async def validate(request):
        assert request.headers["Authorization"].startswith("OAuth ")
        return web.json_response({"login": "vibesbyvince", "user_id": "100", "scopes": tl.SCOPES, "expires_in": 14000})

    async def subscribe(request):
        body = await request.json()
        assert request.headers["Authorization"] == "Bearer user-token" and body["transport"]["session_id"] == "sess-1"
        if body["type"].startswith("channel.hype_train") and body["version"] == "2":
            return web.json_response({"message": "version not supported"}, status=400)   # falls back to version 1
        seen["subs"].append((body["type"], body["version"]))
        return web.json_response({"data": [{}]}, status=202)

    async def websocket(request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        seen["ws"] = ws
        await ws.send_json({"metadata": {"message_type": "session_welcome"},
                            "payload": {"session": {"id": "sess-1", "keepalive_timeout_seconds": 10}}})
        async for _ in ws:
            pass
        return ws

    fake = web.Application()
    fake.router.add_post("/oauth2/device", device)
    fake.router.add_post("/oauth2/token", token)
    fake.router.add_get("/oauth2/validate", validate)
    fake.router.add_post("/helix/eventsub/subscriptions", subscribe)
    fake.router.add_get("/ws", websocket)
    twitch = await aiohttp_server(fake)
    base = f"http://127.0.0.1:{twitch.port}"
    monkeypatch.setattr(tl, "AUTH_URL", base + "/oauth2")
    monkeypatch.setattr(tl, "HELIX_URL", base + "/helix")
    monkeypatch.setattr(tl, "EVENTSUB_URL", f"ws://127.0.0.1:{twitch.port}/ws")
    srv.S.update({"twitch_client_id": "cid", "twitch_client_secret": "sec"})

    async def no_lookup(login):          # the picture lookup (app keys) stays offline too
        return None

    monkeypatch.setattr(srv.tv.twitch, "user", no_lookup)
    r = await (await client.post("/api/twitch/connect")).json()
    assert r["ok"] and r["code"] == "ABCD-EFGH"
    for _ in range(100):                                                # you approve at twitch.tv/activate...
        if srv.twitch_live.state == "live":
            break
        await asyncio.sleep(0.05)
    status = srv.twitch_live.status()
    assert status["state"] == "live" and status["account"] == "vibesbyvince" and status["login"] is None
    assert ("channel.chat.message", "1") in seen["subs"] and ("channel.hype_train.begin", "1") in seen["subs"]
    assert len(seen["subs"]) == 14 and ("channel.shoutout.create", "1") in seen["subs"]
    saved = json.loads((srv.CONFIG / "twitch_login.json").read_text("utf-8"))
    assert saved["user_id"] == "100" and saved["refresh_token"] == "r1"
    assert "twitch_login" not in json.dumps(await (await client.get("/api/backup")).json())   # never in backups

    # a mod chats: into the credits
    await seen["ws"].send_json({"metadata": {"message_type": "notification", "subscription_type": "channel.chat.message"},
                                "payload": {"event": chat("modone", "moderator")}})
    for _ in range(50):
        if srv.session.data["people"]["mods"]:
            break
        await asyncio.sleep(0.05)
    assert srv.session.data["people"]["mods"][0]["login"] == "modone"

    # a login from before 2.8 isn't asked about rewards, and still gets everything else
    newer, seen["subs"] = srv.twitch_live.auth["scopes"], []
    srv.twitch_live.auth["scopes"] = [s for s in newer if s not in ("channel:read:redemptions", "channel:read:subscriptions")]
    await srv.twitch_live.subscribe("sess-1")
    assert len(seen["subs"]) == 9 and not any("channel_points" in t or "channel.subscri" in t for t, _ in seen["subs"])
    seen["subs"] = []
    srv.twitch_live.auth["scopes"] = [s for s in newer if s != "channel:read:redemptions"]
    await srv.twitch_live.subscribe("sess-1")                 # one without the other
    assert len(seen["subs"]) == 11
    seen["subs"] = []
    del srv.twitch_live.auth["scopes"]
    await srv.twitch_live.subscribe("sess-1")
    assert len(seen["subs"]) == 9
    srv.twitch_live.auth["scopes"] = newer

    # an old login is renewed with the refresh token
    srv.twitch_live.auth["expires"] = 0
    assert await srv.twitch_live.token() == "new-token"

    await client.post("/api/twitch/disconnect")
    assert not (srv.CONFIG / "twitch_login.json").exists() and srv.twitch_live.status()["account"] is None


# ── alerts straight from Twitch ──────────────────────────────────────────

def from_twitch(srv, *kinds):
    srv.S.update({"alert_sources": {k: "twitch" for k in kinds}})


async def test_alerts_play_from_twitch(client, srv, tv):
    live = srv.twitch_live
    await live.handle("channel.follow", {**ME, "user_login": "newpal", "user_name": "NewPal"})
    assert await tv.next("follow", timeout=1) is None                   # default: alerts come from MixItUp
    from_twitch(srv, "follow", "sub", "bits", "streak", "modiversary", "gigantify", "raid")
    await live.handle("channel.follow", {**ME, "user_login": "newpal", "user_name": "NewPal"})
    assert (await tv.next("follow"))["user"]["display_name"] == "NewPal"
    await live.handle("channel.chat.notification", notice("sub", "goldsub", sub={"sub_tier": "3000"}))
    assert (await tv.next("sub"))["tier_level"] == 3
    await live.handle("channel.chat.notification", notice("resub", "loyal", resub={"cumulative_months": 14, "sub_tier": "1000"},
                                                          message={"text": "love this stream"}))
    resub = await tv.next("resub")
    assert resub["months"] == 14 and resub["text"]["message"] == "love this stream"
    await live.handle("channel.bits.use", {**ME, "user_login": "cheery", "user_name": "Cheery", "type": "cheer", "bits": 1500,
                                           "message": {"text": "Cheer1500 go"}})
    assert (await tv.next("bits"))["amount"] == 1500
    await live.handle("channel.chat.notification", notice("watch_streak", "watcher", watch_streak={"streak_count": 12}))
    assert (await tv.next("streak"))["count"] == 12
    await live.handle("channel.chat.notification", notice("modiversary", "modone", modiversary={"months": 24}))
    assert (await tv.next("modiversary"))["text"]["title"].startswith("2 YEARS")
    await live.handle("channel.bits.use", {**ME, "user_login": "emotefan", "user_name": "EmoteFan", "type": "power_up",
                                           "power_up": {"type": "gigantify_an_emote", "emote": {"id": "25", "name": "VibeHype"}}})
    assert (await tv.next("gigantify"))["emote"]["url"].endswith("/25/default/dark/3.0")
    await live.handle("channel.chat.notification", notice("raid", raid={"user_login": "raider", "user_name": "Raider",
                                                                         "viewer_count": 40, "profile_image_url": "https://example.com/r.png"}))
    raid = await tv.next("raid")
    assert raid["viewers"] == 40 and raid["user"]["avatar"] == "https://example.com/r.png"


async def test_gift_bombs_are_one_screen(client, srv, tv):
    from_twitch(srv, "gift")
    live = srv.twitch_live
    await live.handle("channel.chat.notification", notice("community_sub_gift", "santa", community_sub_gift={"total": 3}))
    for elf in ("elf1", "elf2", "elf3"):
        await live.handle("channel.chat.notification", notice("sub_gift", "santa", sub_gift={"recipient_user_login": elf, "recipient_user_name": elf.title()}))
    gift = await tv.next("gift", timeout=3)
    assert gift["count"] == 3 and [r["login"] for r in gift["recipients"]] == ["elf1", "elf2", "elf3"]
    assert await tv.next("gift", timeout=1) is None


async def test_hype_train_and_shoutouts_from_twitch(client, srv, tv):
    from_twitch(srv, "hype", "shoutout")
    live = srv.twitch_live
    await live.handle("channel.hype_train.begin", {**ME, "level": 1, "progress": 20, "goal": 100})
    hype = await tv.next("hype")
    assert hype["state"]["level"] == 1 and hype["state"]["percent"] == 20.0 and hype["banner"]["kind"] == "start"
    await live.handle("channel.hype_train.progress", {**ME, "level": 2, "progress": 10, "goal": 100})
    assert (await tv.next("hype"))["banner"]["kind"] == "levelup"
    await live.handle("channel.hype_train.end", {**ME, "level": 2})
    assert (await tv.next("hype"))["state"] is None
    assert srv.session.data["hype_level"] == 2                            # and the credits know
    await live.handle("channel.shoutout.create", {**ME, "to_broadcaster_user_login": "coolstreamer", "to_broadcaster_user_name": "CoolStreamer"})
    assert (await tv.next("shoutout"))["user"]["display_name"] == "CoolStreamer"


async def test_mixitup_is_ignored_only_while_connected(client, srv, tv):
    from_twitch(srv, "follow", "sub")
    await client.get("/follow/WhileOffline")                            # not connected: MixItUp still plays it
    assert await tv.next("follow")
    srv.twitch_live.state = "live"
    r = await (await client.get("/follow/FromMixItUp")).json()
    assert r["skipped"] and await tv.next("follow", timeout=1) is None
    assert "plays straight from Twitch" in srv.tv.requests[0]["note"]
    await client.get("/resub/Loyal?months=3")                           # resubs follow subs
    assert await tv.next("resub", timeout=1) is None
    await client.get("/follow/TestButton?test=1")                       # test buttons always play
    assert await tv.next("follow")
    await client.get("/bits/Cheery?amount=100")                         # still from MixItUp
    assert await tv.next("bits")


async def test_credits_count_everyone_once(client, srv, tv):
    from_twitch(srv, "follow")
    srv.twitch_live.state = "live"
    for source in ("alerts", "twitch"):
        srv.session.reset()
        srv.S.update({"credits_source": source})
        await srv.twitch_live.handle("channel.follow", {**ME, "user_login": "newpal", "user_name": "NewPal"})
        await client.get("/follow/NewPal")                              # MixItUp too: ignored
        await asyncio.sleep(0.3)
        assert [p["login"] for p in srv.session.data["people"]["follows"]] == ["newpal"], source


async def test_alert_sources_setting(client, srv):
    assert (await client.post("/api/settings", json={"alert_sources": {"follow": "youtube"}})).status == 400
    r = await client.post("/api/settings", json={"alert_sources": {"follow": "twitch", "sub": "mixitup", "welcome": "twitch"}})
    assert r.status == 200 and srv.S["alert_sources"] == {"follow": "twitch"}       # first-time chatters can't
    state = await (await client.get("/api/state")).json()
    assert "welcome" not in state["source_events"] and "hype" in state["source_events"]
