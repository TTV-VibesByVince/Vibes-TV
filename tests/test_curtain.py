"""3.6: TikTok pictures on the Govee curtain, sent by Vibe TV itself."""
import asyncio
from urllib.parse import unquote

import pytest

PIC = "https://p16-sign-va.tiktokcdn.com/a~c5.webp?x-expires=1&x-signature=a%2B"
ADDRESS = "http://pc:8765/gif/avatar?url={avatar}&seconds=0.05"


def fan(n=1, avatar=PIC):
    return {"user": f"fan{n}", "display": f"Fan {n}", "avatar": avatar}


@pytest.fixture
def sent(srv, monkeypatch):
    urls = []

    async def call_url(template, hex_color=""):
        urls.append(template)
        return "200 Profile picture (sending)"
    monkeypatch.setattr(srv.tv, "call_url", call_url)
    return urls


async def test_a_follow_shows_their_picture(client, srv, sent):
    srv.S.data["tiktok_curtain_url"] = ADDRESS
    srv.tiktok.follow(fan())
    await asyncio.sleep(0.02)
    assert not [u for u in sent if "/gif/" in u]                       # off until switched on
    srv.S.data["tiktok_curtain_follow"] = True
    srv.tiktok.follow(fan(2))
    srv.tiktok.follow(fan(3, ""))                                      # no picture: nothing to show
    await asyncio.sleep(0.02)
    pics = [u for u in sent if "/gif/" in u]
    assert len(pics) == 1 and pics[0].endswith("&seconds=0.05")
    assert unquote(pics[0].split("url=")[1].rsplit("&seconds=", 1)[0]) == PIC


async def test_the_roulettes_address_is_used_when_theres_no_other(client, srv, sent):
    srv.S.data.update(tiktok_curtain_follow=True, roulette_curtain_url="http://roulette:8765/gif/avatar?url={avatar}")
    srv.tiktok.follow(fan())
    await asyncio.sleep(0.02)
    assert [u for u in sent if u.startswith("http://roulette:8765/gif/avatar?url=https%3A")]


async def test_only_gifts_big_enough(client, srv, sent):
    srv.S.data.update(tiktok_curtain_gift=True, tiktok_curtain_url=ADDRESS, tiktok_min_coins=10)
    srv.tiktok.gift(fan(), "Rose", "", 1, 5)
    await asyncio.sleep(0.02)
    assert not [u for u in sent if "/gif/" in u]
    srv.tiktok.gift(fan(), "Rose", "", 1, 10)
    await asyncio.sleep(0.02)
    assert len([u for u in sent if "/gif/" in u]) == 1


async def test_they_take_turns_and_a_rush_is_kept_short(client, srv, sent):
    srv.S.data["tiktok_curtain_url"] = ADDRESS
    for n in range(8):
        srv.curtain_picture(f"https://p.tiktokcdn.com/{n}.webp")
    await asyncio.sleep(0.02)
    assert len(sent) == 1
    await asyncio.sleep(0.6)
    assert [unquote(u).split(".com/")[1][0] for u in sent] == ["3", "4", "5", "6", "7"]


async def test_the_address(client, srv):
    ok = await (await client.post("/api/settings", json={"tiktok_curtain_url": "http://pc:8765/gif/avatar?url=$tiktokavatar&seconds=10"})).json()
    assert ok["settings"]["tiktok_curtain_url"] == "http://pc:8765/gif/avatar?url={avatar}&seconds=10"
    await client.post("/api/settings", json={"tiktok_curtain_url": "http://pc:8765/gif/avatar"})
    assert "{avatar}" in srv.S["tiktok_curtain_url"]                   # refused


async def test_the_test_button(client, srv, sent, monkeypatch):
    async def press():
        return await (await client.post("/api/test/tiktok?kind=curtain")).json()
    assert "address first" in (await press())["result"]
    srv.S.data["tiktok_curtain_url"] = "http://localhost:8765/gif/avatar?url={avatar}"
    assert "connect Twitch" in (await press())["result"]
    srv.twitch_live.auth = {"user_id": "1", "login": "you", "scopes": []}

    async def get(path, params):
        return {"data": [{"profile_image_url": "https://static-cdn.jtvnw.net/me.png"}]}
    monkeypatch.setattr(srv.twitch_live, "get", get)
    assert (await press())["ok"] and "static-cdn.jtvnw.net" in sent[-1]

    async def nobody(template, hex_color=""):
        return "failed: ClientConnectorError"
    monkeypatch.setattr(srv.tv, "call_url", nobody)
    r = await press()
    assert not r["ok"] and "PC's own address" in r["result"]
    srv.twitch_live.auth = None
