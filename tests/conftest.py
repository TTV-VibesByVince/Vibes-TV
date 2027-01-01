"""Shared fixtures. The server reads its folders from the environment when
it's imported, so point them at a throwaway directory first."""
import asyncio
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="vibetv-tests-"))
for _key in ("MEDIA_DIR", "CACHE_DIR", "CONFIG_DIR"):
    os.environ[_key] = str(_TMP / _key.lower())
os.environ.pop("ADMIN_PASSWORD", None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import pytest  # noqa: E402

import server  # noqa: E402

FAST = {  # keep cards short so the suite runs in seconds
    "card_seconds": 0.3, "raid_seconds": 0.3, "message_seconds": 0.3, "follow_seconds": 0.3,
    "gift_seconds": 0.3, "sub_seconds": 0.3, "bits_seconds": 0.3, "welcome_seconds": 0.3,
    "streak_seconds": 0.3, "modiversary_seconds": 0.3, "gigantify_seconds": 0.3, "overlay_seconds": 0.3,
    "vibesmas": "off",      # the holiday train is date-based; its own tests switch it on
}


SPOKEN = []   # what the fake voice was asked to say, newest last


async def fake_synth(text, voice, rate):
    """Stands in for Microsoft's voice: 0.3 s of "audio" (48 kbit/s = 6000 bytes a second)."""
    SPOKEN.append((text, voice, rate))
    return bytes(1800)


async def fake_voices():
    return [{"name": "en-US-EmmaMultilingualNeural", "locale": "en-US", "gender": "Female", "label": "Emma"},
            {"name": "en-GB-RyanNeural", "locale": "en-GB", "gender": "Male", "label": "Ryan"}]


@pytest.fixture
def srv(monkeypatch):
    """The server module with fresh settings and state for each test."""
    server.S.data = {k: (v.copy() if isinstance(v, (dict, list)) else v) for k, (_, v) in server.SCHEMA.items()}
    server.S.data.update(FAST)
    SPOKEN.clear()
    monkeypatch.setattr(server, "tv", server.TV())
    monkeypatch.setattr(server, "speaker", server.Speaker(
        server.S, server.tts_play, server.CACHE / "tts", synth=fake_synth, voices=fake_voices))
    for name in ("session.json", "tiktok_stats.json"):
        (server.CONFIG / name).unlink(missing_ok=True)
    monkeypatch.setattr(server, "session", server.Session(server.CONFIG / "session.json"))
    monkeypatch.setattr(server, "tiktok_stats", server.TikTokStats(server.CONFIG / "tiktok_stats.json"))
    monkeypatch.setattr(server, "PUSHING", {})
    (server.CONFIG / "twitch_login.json").unlink(missing_ok=True)
    monkeypatch.setattr(server, "twitch_live", server.TwitchLive(server.S, server.CONFIG / "twitch_login.json",
                                                                 lambda kind, d: server.twitch_event(kind, d),
                                                                 on_raw=lambda kind, ev: server.twitch_raw(kind, ev)))
    server.rec.close()
    for f in server.CONFIG.glob("wrapped*"):
        shutil.rmtree(f) if f.is_dir() else f.unlink()
    monkeypatch.setattr(server, "rec", server.wrapped.Recorder(server.S, server.CONFIG / "wrapped.db",
                                                               lambda: server.credits_ignored(server.S["credits_ignore"])))
    monkeypatch.setattr(server, "PROFILES", {})
    monkeypatch.setattr(server, "FOLLOWS", {})
    monkeypatch.setattr(server, "game", server.rl_game.Roulette(server.S, lambda kind, data: server.roulette_event(kind, data)))
    server.ROULETTE_WINNERS.clear()
    server.ROULETTE_LOG.unlink(missing_ok=True)
    (server.CONFIG / "starjar.json").unlink(missing_ok=True)
    monkeypatch.setattr(server, "jar", server.starjar.StarJar(server.CONFIG / "starjar.json"))
    server.JAR.update(busy=0.0, asked=-99.0)
    server.hook_up()
    monkeypatch.setattr(server, "mixit", server.mixitup.MixItUp(server.S, lambda: server.tv.session))
    monkeypatch.setattr(server, "tiktok", server.TikTokWatcher(
        server.S, lambda ev: server.tv.dispatch(ev, limit=True),
        chat=lambda who, text: server.tiktok_chat(who, text),
        stats=server.tiktok_stats, command=lambda *a, **k: server.tiktok_command(*a, **k),
        record=lambda *a, **k: server.rec.record("tiktok", *a, **k),
        liked=lambda who, before, after: server.liked(who, before, after),
        gifted=lambda *a: server.gifted(*a),
        streak=lambda *a, **k: server.gift_streak(*a, **k),
        seen=lambda *a: server.viewer_seen(*a), shared=lambda who: server.shared_live(who)))
    server.guests.close()
    (server.CONFIG / "viewers.db").unlink(missing_ok=True)
    monkeypatch.setattr(server, "guests", server.Guests(server.CONFIG / "viewers.db", lambda: server.credits_ignored(server.S["credits_ignore"]),
                                                        server.wrapped_off))
    server.crowd.close()
    (server.CONFIG / "tiktok_viewers.db").unlink(missing_ok=True)
    monkeypatch.setattr(server, "crowd", server.Viewers(server.CONFIG / "tiktok_viewers.db"))
    server.CARDS["queue"].clear()
    server.CURTAIN["queue"].clear()
    server.CURTAIN["task"] = None
    server.CARDS["watch"].clear()
    server.CARDS["task"] = None
    server.STREAKS.clear()
    server.ACTIVITY.clear()
    server.MOMENTS.update(task=None, lights_at=0.0)
    server.MOMENTS["queue"].clear()
    server.GIFTS_SEEN.clear()
    server.GIFTS_SEEN_FILE.unlink(missing_ok=True)
    server.mixit.on_run = lambda kind: server.rec.record("command_ran", kind)
    monkeypatch.setattr(server, "GIFT_WINDOW", 0.4)
    monkeypatch.setattr(server, "ADMIN_PASSWORD", "")
    for d in (server.MEDIA, server.CACHE, server.CONFIG):
        d.mkdir(parents=True, exist_ok=True)
    for f in server.MEDIA.iterdir():
        f.unlink()
    return server


@pytest.fixture
async def client(srv, aiohttp_client):
    return await aiohttp_client(srv.make_app())


class TVSocket:
    """A pretend TV: connects to /ws and waits for broadcast messages."""

    def __init__(self, ws):
        self.ws = ws

    async def next(self, *types, timeout=5.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                msg = await self.ws.receive_json(timeout=end - time.monotonic())
            except asyncio.TimeoutError:
                break
            if msg["type"] in types:
                return msg
        return None


@pytest.fixture
async def tv(client):
    ws = await client.ws_connect("/ws?preview=1")
    hello = await ws.receive_json()
    assert hello["type"] == "hello"
    sock = TVSocket(ws)
    sock.hello = hello
    yield sock
    await ws.close()


@pytest.fixture
async def overlay(client):
    """A pretend stream overlay (OBS Browser Source)."""
    ws = await client.ws_connect("/ws?screen=overlay&preview=1")
    hello = await ws.receive_json()
    assert hello["type"] == "hello" and hello["screen"] == "overlay"
    sock = TVSocket(ws)
    sock.hello = hello
    yield sock
    await ws.close()


@pytest.fixture
async def ttoverlay(client):
    """A pretend TikTok overlay: /tiktok/overlay in the preview."""
    ws = await client.ws_connect("/ws?screen=tiktok_overlay&preview=1")
    hello = await ws.receive_json()
    assert hello["type"] == "hello" and hello["screen"] == "tiktok_overlay"
    sock = TVSocket(ws)
    sock.hello = hello
    yield sock
    await ws.close()
