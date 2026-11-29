"""TikTok events running MixItUp commands, against a pretend MixItUp."""
import asyncio

import pytest
from aiohttp import web

FOLLOW_ID = "11111111-1111-1111-1111-111111111111"
GIFT_ID = "22222222-2222-2222-2222-222222222222"
SHARE_ID = "33333333-3333-3333-3333-333333333333"
SUB_ID = "44444444-4444-4444-4444-444444444444"


@pytest.fixture
async def mixitup(aiohttp_server, srv):
    """A pretend MixItUp Developer API: 250 commands (so the list comes in pages); it records what it ran."""
    ran = []
    names = [{"ID": FOLLOW_ID, "Name": "TikTok follow", "Type": "Custom", "IsEnabled": True},
             {"ID": GIFT_ID, "Name": "TikTok gift", "Type": "Custom", "IsEnabled": True},
             {"ID": SHARE_ID, "Name": "Share shout", "Type": "Custom", "IsEnabled": False},
             {"ID": SUB_ID, "Name": "Sub hype", "Type": "Event", "IsEnabled": True}]
    names += [{"ID": f"00000000-0000-0000-0000-{i:012d}", "Name": f"cmd{i}", "Type": "Chat", "IsEnabled": True}
              for i in range(246)]

    async def listing(request):
        skip, size = int(request.query["skip"]), int(request.query["pageSize"])
        return web.json_response({"TotalCount": len(names), "Commands": names[skip:skip + size]})

    async def run(request):
        cid = request.match_info["id"]
        if cid not in {c["ID"] for c in names}:
            return web.json_response({"detail": f"Command with ID '{cid}' not found"}, status=404)
        ran.append((cid, await request.json()))
        return web.Response()

    app = web.Application()
    app.router.add_get("/api/v2/commands", listing)
    app.router.add_post("/api/v2/commands/{id}", run)
    server = await aiohttp_server(app)
    srv.S.data.update(mixitup_url=f"http://127.0.0.1:{server.port}",
                      tiktok_commands={"follow": FOLLOW_ID, "gift": GIFT_ID, "share": SHARE_ID, "sub": SUB_ID},
                      tiktok_command_gift_coins=100)
    server.ran = ran
    return server


async def settle(srv):
    await asyncio.sleep(0.05)
    if srv.mixit.tasks:
        await asyncio.gather(*srv.mixit.tasks)


async def test_follow_runs_its_command_once(client, srv, mixitup):
    who = {"user": "dancer", "display": "Dance Queen", "avatar": "https://example.com/a.jpg"}
    srv.tiktok.follow(who)
    srv.tiktok.follow(who)                      # follow / unfollow spam: no second command
    await settle(srv)
    assert len(mixitup.ran) == 1
    cid, body = mixitup.ran[0]
    assert cid == FOLLOW_ID and body["Arguments"] == "dancer"
    assert body["SpecialIdentifiers"] == {"tiktokevent": "follow", "tiktokuser": "dancer", "tiktokname": "Dance Queen",
                                          "tiktokavatar": "https://example.com/a.jpg"}
    assert srv.mixit.status()["last"]["ok"]


async def test_gifts_need_enough_coins_and_wait_for_the_combo(client, srv, mixitup):
    who = {"user": "fan", "display": "Fan", "avatar": ""}
    srv.tiktok.gift(who, "Rose", "", 1, count=5)                    # 5 coins: under the command's 100
    srv.tiktok.gift(who, "Doughnut", "", 30, count=2, streaking=True)  # mid-combo: wait for the end
    srv.tiktok.gift(who, "Doughnut", "", 30, count=4)               # the combo ends: 120 coins
    await settle(srv)
    assert len(mixitup.ran) == 1
    ids = mixitup.ran[0][1]["SpecialIdentifiers"]
    assert ids["tiktokgift"] == "Doughnut" and ids["tiktokgiftcount"] == "4" and ids["tiktokcoins"] == "120"


async def test_sub_and_share(client, srv, mixitup):
    who = {"user": "pal", "display": "Pal", "avatar": ""}
    srv.tiktok.subscribe(who, months=3)
    srv.tiktok.share(who)
    srv.tiktok.share(who)                       # once per person every few minutes
    await settle(srv)
    ran = dict(mixitup.ran)                     # they run side by side, in either order
    assert set(ran) == {SUB_ID, SHARE_ID} and ran[SUB_ID]["SpecialIdentifiers"]["tiktokmonths"] == "3"
    assert srv.tiktok.counts["share"] == 1


async def test_nothing_chosen_nothing_runs(client, srv, mixitup):
    srv.S.data["tiktok_commands"] = {}
    srv.tiktok.follow({"user": "x", "display": "X", "avatar": ""})
    await settle(srv)
    assert mixitup.ran == []


async def test_a_missing_command_is_reported(client, srv, mixitup):
    srv.S.data["tiktok_commands"] = {"follow": "99999999-9999-9999-9999-999999999999"}
    srv.tiktok.follow({"user": "x", "display": "X", "avatar": ""})
    await settle(srv)
    last = srv.mixit.status()["last"]
    assert not last["ok"] and "404" in last["detail"]


async def test_mixitup_offline_doesnt_stop_the_alert(client, srv, tv):
    srv.S.data.update(mixitup_url="http://127.0.0.1:9", tiktok_commands={"follow": FOLLOW_ID})
    srv.tiktok.follow({"user": "x", "display": "X", "avatar": ""})
    assert (await tv.next("follow"))["user"]["platform"] == "tiktok"
    await settle(srv)
    assert "Couldn't reach MixItUp" in srv.mixit.status()["last"]["detail"]


async def test_command_list_for_the_settings_page(client, srv, mixitup):
    r = await (await client.get("/api/mixitup/commands")).json()
    assert r["ok"] and len(r["commands"]) == 250                    # all pages
    assert {"id": SHARE_ID, "name": "Share shout", "type": "Custom", "group": "", "enabled": False} in r["commands"]
    srv.S.data["mixitup_url"] = ""
    r = await (await client.get("/api/mixitup/commands?fresh=1")).json()
    assert not r["ok"] and "address" in r["error"]


async def test_test_buttons_run_the_commands(client, srv, tv, mixitup):
    await client.post("/api/test/tiktok?kind=follow")
    r = await (await client.post("/api/test/tiktok?kind=share")).json()
    assert r == {"ok": True, "command": True}
    await client.post("/api/test/tiktok?kind=gift&size=big")
    await settle(srv)
    assert sorted(c for c, _ in mixitup.ran) == sorted([FOLLOW_ID, SHARE_ID, GIFT_ID])


async def test_settings_checks(client, srv):
    bad = [{"mixitup_url": "localhost:8911/api"}, {"tiktok_commands": {"follow": "not-an-id"}},
           {"tiktok_commands": ["x"]}]
    for body in bad:
        assert not (await (await client.post("/api/settings", json=body)).json())["ok"], body
    r = await (await client.post("/api/settings", json={"mixitup_url": "http://192.168.1.50:8912",
                                                        "tiktok_commands": {"follow": FOLLOW_ID, "raid": FOLLOW_ID, "gift": ""}})).json()
    assert r["ok"] and r["settings"]["tiktok_commands"] == {"follow": FOLLOW_ID}
    state = await (await client.get("/api/state")).json()
    assert state["status"]["mixitup"] == {"url_set": True, "last": None}


BLUE_ID = "00000000-0000-0000-0000-000000000001"     # cmd1 in the pretend MixItUp
RED_ID = "00000000-0000-0000-0000-000000000002"


def chat_setup(srv, cooldown=10):
    srv.S.data["tiktok_chat_commands"] = [{"trigger": "blue", "id": BLUE_ID, "cooldown": cooldown},
                                          {"trigger": "red", "id": RED_ID, "cooldown": cooldown}]


async def test_chat_command_runs_with_the_rest_of_the_message(client, srv, mixitup):
    chat_setup(srv)
    who = {"user": "pal", "display": "Pal", "avatar": ""}
    srv.tiktok.chat(who, "hello there")                # not a command
    srv.tiktok.chat(who, "!green")                     # not one of yours
    srv.tiktok.chat(who, "  !BLUE  please  now ")      # any case, extra spaces
    await settle(srv)
    assert len(mixitup.ran) == 1
    cid, body = mixitup.ran[0]
    assert cid == BLUE_ID and body["Arguments"] == "please  now"
    ids = body["SpecialIdentifiers"]
    assert ids["tiktokcommand"] == "blue" and ids["tiktokmessage"] == "please  now" and ids["tiktokname"] == "Pal"
    assert ids["tiktokevent"] == "chat" and srv.mixit.status()["last"]["kind"] == "!blue"


async def test_chat_command_cooldowns(client, srv, mixitup):
    chat_setup(srv, cooldown=10)
    a, b = {"user": "a", "display": "A"}, {"user": "b", "display": "B"}
    assert srv.mixit.chat(a, "!blue", now=100)
    assert not srv.mixit.chat(b, "!blue", now=105)      # the command is cooling down for everyone
    assert not srv.mixit.chat(a, "!red", now=101)       # the same person, too soon after their last one
    assert srv.mixit.chat(b, "!red", now=101)           # someone else can use another command
    assert srv.mixit.chat(a, "!blue", now=110.5)        # cooled down
    await settle(srv)
    assert [c for c, _ in mixitup.ran].count(BLUE_ID) == 2


async def test_chat_commands_need_the_address(client, srv, mixitup):
    chat_setup(srv)
    srv.S.data["mixitup_url"] = ""
    assert srv.mixit.chat({"user": "a", "display": "A"}, "!blue") is None


async def test_chat_command_settings(client, srv):
    bad = [[{"trigger": "blue", "id": BLUE_ID}, {"trigger": "!Blue", "id": RED_ID}],     # twice
           [{"trigger": "two words", "id": BLUE_ID}], [{"trigger": "blue", "id": ""}],
           [{"trigger": "blue", "id": BLUE_ID, "cooldown": -1}], {"blue": BLUE_ID}]
    for val in bad:
        assert not (await (await client.post("/api/settings", json={"tiktok_chat_commands": val})).json())["ok"], val
    r = await (await client.post("/api/settings", json={"tiktok_chat_commands": [
        {"trigger": "!Blue", "id": BLUE_ID, "cooldown": "5"}, {"trigger": "", "id": ""}]})).json()
    assert r["ok"] and r["settings"]["tiktok_chat_commands"] == [
        {"trigger": "blue", "id": BLUE_ID, "cooldown": 5.0, "label": "", "show": True, "color": ""}]


async def test_pretend_chat_button(client, srv, mixitup):
    chat_setup(srv)
    r = await (await client.post("/api/test/tiktok?kind=chat&text=!blue%20hi")).json()
    assert r == {"ok": True, "command": True, "result": "Ran !blue"}
    r = await (await client.post("/api/test/tiktok?kind=chat&text=!blue")).json()
    assert not r["ok"] and "cooling down" in r["result"]
    r = await (await client.post("/api/test/tiktok?kind=chat&text=!purple")).json()
    assert not r["ok"] and "isn't one of your" in r["result"]
    await settle(srv)
    assert mixitup.ran[0][1]["Arguments"] == "hi"


# ── the commands overlay (/tiktok/commands) ──

async def test_commands_overlay(client, srv):
    page = await client.get("/tiktok/commands")
    assert page.status == 200 and "commands" in await page.text()
    ws = await client.ws_connect("/ws?screen=tiktok&preview=1")
    assert (await ws.receive_json())["commands"]["lines"] == []
    r = await (await client.post("/api/settings", json={
        "tiktok_cmds_lines": "Follow = Lightshow\n\nBe kind\n", "tiktok_chat_commands": [
            {"trigger": "blue", "id": BLUE_ID, "label": "  Blue   lights ", "color": "teal"},
            {"trigger": "secret", "id": RED_ID, "show": False},
            {"trigger": "odd", "id": RED_ID, "color": "url(x)"}]})).json()
    assert r["ok"]
    for _ in range(5):                                  # an open overlay updates by itself
        ev = await ws.receive_json(timeout=3)
        if ev["type"] == "logo_src":
            break
    info = ev["commands"]
    assert info["lines"] == [{"left": "Follow", "right": "Lightshow"}, {"left": "Be kind", "right": ""}]
    assert info["commands"] == [{"left": "!blue", "right": "Blue lights", "color": "teal"},
                                {"left": "!odd", "right": "", "color": ""}]     # only the known colors
    assert info["style"] == "panel" and info["lightning"] and info["lightning_seconds"] == 5
    assert BLUE_ID not in str(ev)                       # words only, no MixItUp ids
    await ws.close()


async def test_commands_saved_before_2_7_still_show(client, srv):
    chat_setup(srv)                                     # rows with no label or show
    assert srv.commands_info()["commands"] == [
        {"left": "!blue", "right": "", "color": ""}, {"left": "!red", "right": "", "color": ""}]


async def test_commands_overlay_settings(client, srv):
    for bad in ({"tiktok_cmds_per": 9}, {"tiktok_cmds_seconds": 0}, {"tiktok_cmds_opacity": 2},
                {"tiktok_cmds_name": "x" * 41}, {"tiktok_cmds_style": "reel"}, {"tiktok_cmds_lightning_seconds": 1}, {"tiktok_cmds_lines": "x" * 1001}):
        assert not (await (await client.post("/api/settings", json=bad)).json())["ok"], bad
