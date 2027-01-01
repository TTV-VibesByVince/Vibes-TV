"""Who came to your Twitch streams, talking or not (3.5), so you can visit the
ones who stream too. One small database in the config folder, only for you: it
never shows on stream and nothing is said in chat.

Once a minute while you're live, Twitch lists everyone connected to your chat.
That's not quite everyone watching: people who aren't logged in, or watch
without chat, aren't on it, and a short visit can fall between two looks.

Twitch doesn't say who's a streamer. Here that's someone who is an affiliate or
partner, or whose channel has ever had a category or a title.

Nor does it say who came with a raid. Whoever wasn't here before it and shows up
right after it probably did.
"""
import logging
import sqlite3
import time
from pathlib import Path

from wrapped import stamp

log = logging.getLogger("vibetv.guests")

SAME_STREAM = 30 * 60       # live again within this long: the same stream (a dropped connection)
MISSED = 150                # looks further apart than this (a restart): the time between doesn't count
LOOK_AGAIN = 24 * 3600      # how often a channel is looked up again
VIDEOS_AT_ONCE = 15         # saved streams are one request per person: a few each minute
KEEP = 90 * 24 * 3600       # streams older than this are forgotten, and people who came to no other
RAID_FOR = 4 * 60           # someone new within this long after a raid probably came with it
RAID_EARLY = 10             # ... or whose first message beat Twitch's word of the raid by a moment
LIVE_FOR = 60               # seconds an answer about who's live is kept

# In almost everyone's chat, and nobody to visit (on top of the credits' never list)
LURKER_BOTS = {"soundalerts", "pretzelrocks", "blerp", "kofistreambot", "frostytoolsdotcom", "tangiabot", "botrixoficial", "own3d",
               "commanderroot", "anotherttvviewer", "lurxx", "streamstickers", "playwithviewersbot", "streamlabs", "streamelements",
               "nightbot", "moobot", "fossabot", "wizebot", "sery_bot"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS streams (id INTEGER PRIMARY KEY, key TEXT, title TEXT, started INTEGER, seen INTEGER);
CREATE TABLE IF NOT EXISTS people (id TEXT PRIMARY KEY, login TEXT, name TEXT, avatar TEXT DEFAULT '', kind TEXT DEFAULT '',
    game TEXT DEFAULT '', streams INTEGER DEFAULT 0, last_stream INTEGER DEFAULT 0, looked INTEGER DEFAULT 0, videos INTEGER DEFAULT 0,
    visited INTEGER DEFAULT 0, hidden INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS came (stream INTEGER, person TEXT, first INTEGER, last INTEGER, secs INTEGER DEFAULT 0, chatted INTEGER DEFAULT 0,
    PRIMARY KEY (stream, person)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS raids (stream INTEGER, at INTEGER, person TEXT, name TEXT, viewers INTEGER, sure INTEGER);
CREATE INDEX IF NOT EXISTS came_person ON came (person);
"""


def batches(items, n=100):
    items = list(items)
    return [items[i:i + n] for i in range(0, len(items), n)]


class Guests:
    """ignored(): logins never listed. opted_out(): Twitch ids that asked not to be kept (!wrapped off)."""

    def __init__(self, path, ignored=set, opted_out=set, clock=time.time):
        self.path, self.ignored, self.opted_out, self.clock = Path(path), ignored, opted_out, clock
        self.db = None
        self.stream = 0             # the stream that's on (0 = none)
        self.looked = 0             # when the chat list was last read
        self.trouble = ""
        self.live, self.live_at, self.live_for = {}, 0, set()

    def open(self):
        if not self.db:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(self.path)
            self.db.row_factory = sqlite3.Row
            self.db.executescript(SCHEMA)
        return self.db

    def close(self):
        if self.db:
            self.db.commit()
            self.db.close()
        self.db, self.stream, self.looked = None, 0, 0

    # ── once a minute ──
    async def look(self, get, me, chatters):
        """get(path, params) asks Twitch as you. chatters: may we read who's in chat?"""
        self.open()
        data = (await get("streams", {"user_id": me})).get("data") or []
        if not data:
            self.stream = 0
        else:
            self.went_live(str(data[0]["id"]), data[0].get("title") or "", stamp(data[0].get("started_at")))
            if chatters:
                self.present(await self.in_chat(get, me), me)
        await self.look_up(get)
        self.db.commit()

    async def in_chat(self, get, me):
        people, cursor = [], None
        for _ in range(20):
            page = await get("chat/chatters", {"broadcaster_id": me, "moderator_id": me, "first": 1000, **({"after": cursor} if cursor else {})})
            people += page.get("data") or []
            cursor = (page.get("pagination") or {}).get("cursor")
            if not cursor:
                break
        return [(str(p["user_id"]), p["user_login"], p["user_name"]) for p in people]

    def went_live(self, key, title, started):
        now = int(self.clock())
        last = self.db.execute("SELECT * FROM streams ORDER BY id DESC LIMIT 1").fetchone()
        if last and (last["key"] == key or now - last["seen"] <= SAME_STREAM):
            sid = last["id"]
            self.db.execute("UPDATE streams SET key = ?, title = ?, seen = ? WHERE id = ?", (key, title, now, sid))
        else:
            self.forget_old(now)
            sid = self.db.execute("INSERT INTO streams (key, title, started, seen) VALUES (?, ?, ?, ?)", (key, title, started or now, now)).lastrowid
        if sid != self.stream:
            self.stream, self.looked = sid, 0

    def skip(self, pid, login, me=None):
        login = (login or "").lower()
        return not pid or pid == me or login in LURKER_BOTS or login in self.ignored() or pid in self.opted_out()

    def present(self, people, me=None):
        """These people are in chat now. Whoever was also there the last time stayed in between."""
        now = int(self.clock())
        gap = now - self.looked if self.looked and now - self.looked <= MISSED else 0
        ignored, out = self.ignored(), self.opted_out()
        for pid in out:                         # they asked while they were on it
            self.db.execute("DELETE FROM came WHERE person = ?", (pid,))
            self.db.execute("DELETE FROM people WHERE id = ?", (pid,))
        for pid, login, name in people:
            if not pid or pid == me or login.lower() in LURKER_BOTS or login.lower() in ignored or pid in out:
                continue
            self.know(pid, login, name)
            self.db.execute("INSERT INTO came (stream, person, first, last) VALUES (?, ?, ?, ?) ON CONFLICT DO UPDATE SET "
                            "secs = secs + CASE WHEN last >= ? THEN ? ELSE 0 END, last = excluded.last",
                            (self.stream, pid, now, now, self.looked, gap))
        self.looked = now

    def know(self, pid, login, name):
        self.db.execute("INSERT INTO people (id, login, name) VALUES (?, ?, ?) ON CONFLICT DO UPDATE SET login = excluded.login, name = excluded.name",
                        (pid, login, name or login))

    def chatted(self, pid, login, name, me=None):
        """They typed something (never what)."""
        if not self.db or not self.stream or self.skip(pid, login, me):
            return
        now = int(self.clock())
        self.know(pid, login, name)
        # last = 0 when the list hasn't had them yet, so a message on its own adds no time
        self.db.execute("INSERT INTO came (stream, person, first, last, chatted) VALUES (?, ?, ?, 0, 1) ON CONFLICT DO UPDATE SET chatted = 1",
                        (self.stream, pid, now))

    def raided(self, pid, login, name, viewers, me=None):
        """A raid came in. sure: the list was read just before it, so whoever's new next wasn't simply here already."""
        if not self.db or not self.stream:
            return
        now = int(self.clock())
        if not self.skip(pid, login, me):
            self.know(pid, login, name)
            self.db.execute("INSERT INTO came (stream, person, first, last) VALUES (?, ?, ?, 0) ON CONFLICT DO NOTHING", (self.stream, pid, now))
        self.db.execute("INSERT INTO raids (stream, at, person, name, viewers, sure) VALUES (?, ?, ?, ?, ?, ?)",
                        (self.stream, now, pid, name or login, viewers, int(bool(self.looked) and now - self.looked <= MISSED)))
        self.db.commit()

    async def look_up(self, get):
        """Pictures, and who streams: new people first, everyone again once a day."""
        now = int(self.clock())
        due = [r["id"] for r in self.db.execute("SELECT id FROM people WHERE looked < ? AND hidden = 0 ORDER BY looked LIMIT 100", (now - LOOK_AGAIN,))]
        if due:
            users = {u["id"]: u for u in (await get("users", [("id", i) for i in due])).get("data") or []}
            channels = {c["broadcaster_id"]: c for c in (await get("channels", [("broadcaster_id", i) for i in due])).get("data") or []}
            for pid in due:
                u, c = users.get(pid, {}), channels.get(pid, {})
                kind = u.get("broadcaster_type") or ""
                self.db.execute("UPDATE people SET avatar = ?, kind = ?, game = ?, streams = max(?, last_stream > 0), looked = ? WHERE id = ?",
                                (u.get("profile_image_url") or "", kind, c.get("game_name") or "",
                                 int(bool(kind or c.get("game_name") or c.get("title"))), now, pid))
        for r in self.db.execute("SELECT id FROM people WHERE streams = 1 AND hidden = 0 AND videos < ? ORDER BY videos LIMIT ?",
                                 (now - LOOK_AGAIN, VIDEOS_AT_ONCE)).fetchall():
            vods = (await get("videos", {"user_id": r["id"], "type": "archive", "first": 1})).get("data") or []
            at = stamp(vods[0].get("created_at")) if vods else 0
            self.db.execute("UPDATE people SET videos = ?, last_stream = max(last_stream, ?) WHERE id = ?", (now, at or 0, r["id"]))

    def forget_old(self, now):
        self.db.execute("DELETE FROM streams WHERE seen < ?", (now - KEEP,))
        self.db.execute("DELETE FROM came WHERE stream NOT IN (SELECT id FROM streams)")
        self.db.execute("DELETE FROM raids WHERE stream NOT IN (SELECT id FROM streams)")
        self.db.execute("DELETE FROM people WHERE hidden = 0 AND id NOT IN (SELECT person FROM came)")

    # ── the page ──
    async def who_is_live(self, get, ids):
        """{id: {game, title, viewers}} for whoever of these is live now."""
        now, ids = self.clock(), set(ids)
        if now - self.live_at > LIVE_FOR or not ids <= self.live_for:
            live = {}
            for some in batches(sorted(ids)):
                for s in (await get("streams", [("user_id", i) for i in some] + [("first", 100)])).get("data") or []:
                    live[str(s["user_id"])] = {"game": s.get("game_name") or "", "title": s.get("title") or "", "viewers": s.get("viewer_count") or 0}
            self.live, self.live_at, self.live_for = live, now, ids
            for pid in live:
                self.db.execute("UPDATE people SET last_stream = ?, streams = 1 WHERE id = ?", (int(now), pid))
        return self.live

    def streams(self):
        return [dict(r) for r in self.open().execute(
            "SELECT s.id, s.title, s.started, s.seen - s.started AS secs, count(p.id) AS people, coalesce(sum(p.streams), 0) AS streamers "
            "FROM streams s LEFT JOIN came c ON c.stream = s.id LEFT JOIN people p ON p.id = c.person AND p.hidden = 0 "
            "GROUP BY s.id ORDER BY s.id DESC")]

    def raids(self, stream):
        """The raids of one stream, first to last. Someone who asked not to be kept is only "someone"."""
        out = self.opted_out()
        return [{"id": r["rowid"], "at": r["at"], "person": r["person"], "name": "Someone" if r["person"] in out else r["name"],
                 "viewers": r["viewers"], "sure": bool(r["sure"])}
                for r in self.open().execute("SELECT rowid, * FROM raids WHERE stream = ? ORDER BY at, rowid", (stream,))]

    def people(self, stream):
        """Everyone who came to one stream. visited: since that stream began."""
        ignored, out = self.ignored() | LURKER_BOTS, self.opted_out()
        raids = self.raids(stream)
        raiders = {r["person"]: r["id"] for r in raids}

        def came_with(r):                       # the latest raid they turned up just after
            return next((x["id"] for x in reversed(raids) if x["sure"] and r["id"] not in raiders
                         and x["at"] - RAID_EARLY <= r["first"] <= x["at"] + RAID_FOR), 0)
        rows = self.open().execute(
            "SELECT p.*, c.first, c.secs, c.chatted, s.started, (SELECT count(*) FROM came x WHERE x.person = p.id) AS times "
            "FROM came c JOIN people p ON p.id = c.person JOIN streams s ON s.id = c.stream WHERE c.stream = ? "
            "ORDER BY p.streams DESC, c.secs DESC, c.chatted DESC, p.login", (stream,)).fetchall()
        return [{"id": r["id"], "login": r["login"], "name": r["name"], "avatar": r["avatar"], "kind": r["kind"], "game": r["game"],
                 "streams": bool(r["streams"]), "last_stream": r["last_stream"], "secs": r["secs"], "chatted": bool(r["chatted"]), "times": r["times"],
                 "visited_at": r["visited"], "visited": r["visited"] >= r["started"], "hidden": bool(r["hidden"]),
                 "raided": raiders.get(r["id"], 0), "raid": came_with(r)}
                for r in rows if r["login"].lower() not in ignored and r["id"] not in out]

    def mark(self, pid, what, on):
        """what: visited or hidden."""
        value = int(self.clock()) if on and what == "visited" else int(on)
        done = self.open().execute(f"UPDATE people SET {'visited' if what == 'visited' else 'hidden'} = ? WHERE id = ?", (value, pid)).rowcount
        self.db.commit()
        return bool(done)

    def forget(self, pid):
        if self.db:
            self.db.execute("DELETE FROM came WHERE person = ?", (pid,))
            self.db.execute("DELETE FROM people WHERE id = ?", (pid,))
            self.db.execute("UPDATE raids SET person = '', name = 'Someone' WHERE person = ?", (pid,))
            self.db.commit()

    def erase(self):
        self.open().executescript("DELETE FROM came; DELETE FROM people; DELETE FROM streams; DELETE FROM raids;")
        self.db.commit()
        self.stream = self.looked = 0
