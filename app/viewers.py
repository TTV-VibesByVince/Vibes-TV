"""Who comes to your TikTok lives (3.1): for the welcome cards, the loyalty
streaks and !watchtime. One small database in the config folder.

What TikTok tells us, and what that means here:
- Someone joining, chatting, liking, sharing or gifting: yes, with their name.
- Someone leaving: never. So watch time is worked out from the signs we do get:
  the time between two signs counts (up to QUIET), because getting back in after
  leaving would have been a new "joined". After a "joined" they had left at some
  point, so only a little (REJOIN) of the time before it counts.
- Someone who only joins and scrolls on isn't kept. A like is enough to count.
"""
import logging
import sqlite3
import time
from pathlib import Path

log = logging.getLogger("vibetv.viewers")

SAME_LIVE = 45 * 60         # back live within this long: the same live (a dropped connection)
SHORT_LIVE = 10 * 60        # a live shorter than this (a test) never breaks a streak
QUIET = 30 * 60             # the longest quiet stretch that counts as watching
REJOIN = 5 * 60             # ... and before a fresh "joined"
SPARE_EVERY = 5             # a missed live is forgiven once, then again after this many more in a row
JOINED_MAX = 20000          # people who joined this live but did nothing yet (in memory only)
SAVE_EVERY = 5.0

SCHEMA = """
CREATE TABLE IF NOT EXISTS lives (id INTEGER PRIMARY KEY, room TEXT, started INTEGER, room_at INTEGER, seen INTEGER);
CREATE TABLE IF NOT EXISTS people (key TEXT PRIMARY KEY, name TEXT, avatar TEXT, first_seen INTEGER, first_live INTEGER,
    last_seen INTEGER, sign_live INTEGER DEFAULT 0, last_live INTEGER DEFAULT 0, visits INTEGER DEFAULT 0,
    streak INTEGER DEFAULT 0, best INTEGER DEFAULT 0, spared INTEGER DEFAULT 0, chatted INTEGER DEFAULT 0, watched INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS people_watched ON people (watched DESC);
"""


def key_of(who):
    return (who.get("user") or "").strip().lower()


class Viewers:
    def __init__(self, path, clock=time.time):
        self.path, self.clock = Path(path), clock
        self.db = None
        self.live = 0               # the id of the live that's on (0 = none)
        self.room_at = 0            # when its current room began
        self.joined = {}            # key -> when they joined, for people who did nothing yet
        self.saved_at = 0.0
        self.broken = False

    # ── the file ──
    def open(self):
        if self.db or self.broken:
            return self.db
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(self.path)
            self.db.row_factory = sqlite3.Row
            self.db.executescript(SCHEMA)
        except (sqlite3.Error, OSError) as e:       # never in the way of the live
            self.broken, self.db = True, None
            log.warning("the viewer list can't be opened: %s", e)
        return self.db

    def commit(self, force=False):
        now = time.monotonic()
        if self.db and (force or now - self.saved_at > SAVE_EVERY):
            self.saved_at = now
            self.db.commit()

    def close(self):
        if self.db:
            self.db.commit()
            self.db.close()
        self.db, self.live, self.joined = None, 0, {}

    # ── the live ──
    def went_live(self, room):
        """Connected to this room (safe to call again and again)."""
        if not self.open() or not room:
            return 0
        now, room = int(self.clock()), str(room)
        last = self.db.execute("SELECT * FROM lives ORDER BY id DESC LIMIT 1").fetchone()
        if last and (last["room"] == room or now - last["seen"] <= SAME_LIVE):
            new_room = last["room"] != room
            self.db.execute("UPDATE lives SET room = ?, seen = ?, room_at = ? WHERE id = ?",
                            (room, now, now if new_room else last["room_at"], last["id"]))
            if new_room or self.live != last["id"]:
                self.joined = {}
            self.live, self.room_at = last["id"], now if new_room else last["room_at"]
        else:
            self.live = self.db.execute("INSERT INTO lives (room, started, room_at, seen) VALUES (?, ?, ?, ?)", (room, now, now, now)).lastrowid
            self.room_at, self.joined = now, {}
        self.commit(force=True)
        return self.live

    def tick(self, live):
        """Now and then while connected (live) or not."""
        if not self.db:
            return
        if live and self.live:
            self.db.execute("UPDATE lives SET seen = ? WHERE id = ?", (int(self.clock()), self.live))
        elif not live:
            self.live, self.joined = 0, {}
        self.commit()

    def lives_before(self):
        """How many lives it knew before this one (learning who the regulars are)."""
        if not self.open():
            return 0
        return self.db.execute("SELECT count(*) FROM lives WHERE id != ?", (self.live,)).fetchone()[0]

    # ── people ──
    def person(self, key):
        return self.db.execute("SELECT * FROM people WHERE key = ?", (key,)).fetchone() if self.open() else None

    def seen(self, who, active=True, chat=False, grace=True):
        """A sign of someone. active: they did something (not just joined). Returns what's worth
        knowing about it, or None: {name, avatar, visits, streak, arrived (their first sign this live),
        away (seconds since the last sign before this live), before (lives they came to before),
        new (their first chat, in their first live ever), grew (their streak just went up)}."""
        key = key_of(who)
        if not self.live or not key or key == "someone" or not self.open():
            return None
        now, p = int(self.clock()), self.person(key)
        if p is None:
            if not active:
                if len(self.joined) < JOINED_MAX:
                    self.joined.setdefault(key, now)
                return None
            since = self.joined.pop(key, now)       # they've been watching since they joined
            self.db.execute("INSERT INTO people (key, name, avatar, first_seen, first_live, last_seen, sign_live) VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (key, who.get("display") or key, who.get("avatar") or "", since, self.live, since, self.live))
            p = self.person(key)
            arrived, away = True, 0
        else:
            arrived, away = p["sign_live"] != self.live, now - p["last_seen"]
        watched = p["watched"]
        if p["sign_live"] == self.live:
            gap = now - max(p["last_seen"], self.room_at)
            watched += max(0, min(gap, QUIET if active else REJOIN))
        before, visits, streak, spared = p["visits"], p["visits"], p["streak"], p["spared"]
        grew = False
        if active and p["last_live"] != self.live:
            visits += 1
            missed = self.db.execute("SELECT count(*) FROM lives WHERE id > ? AND id < ? AND seen - started >= ?",
                                     (p["last_live"], self.live, SHORT_LIVE)).fetchone()[0] if p["last_live"] else None
            if missed == 0:
                streak, grew = streak + 1, True
            elif missed == 1 and grace and (not spared or streak - spared >= SPARE_EVERY):
                streak, grew = streak + 1, True
                spared = streak
            else:
                streak, spared = 1, 0
        name, avatar = who.get("display") or p["name"], who.get("avatar") or p["avatar"]
        self.db.execute("UPDATE people SET name = ?, avatar = ?, last_seen = ?, sign_live = ?, last_live = ?, visits = ?, streak = ?, "
                        "best = max(best, ?), spared = ?, chatted = ?, watched = ? WHERE key = ?",
                        (name, avatar, now, self.live, self.live if active else p["last_live"], visits, streak, streak, spared,
                         p["chatted"] or (self.live if chat else 0), watched, key))
        self.commit()
        return {"key": key, "name": name, "avatar": avatar, "visits": visits, "streak": streak, "arrived": arrived,
                "away": away if arrived else 0, "before": before - (p["last_live"] == self.live), "grew": grew,
                "new": chat and not p["chatted"] and p["first_live"] == self.live}

    def forget(self, key):
        key = key.lower()
        self.joined.pop(key, None)
        if self.open():
            self.db.execute("DELETE FROM people WHERE key = ?", (key,))
            self.commit(force=True)

    def set_watched(self, key, seconds):
        """Correct someone's watch time (for what they watched before Vibe TV was counting)."""
        if not self.open():
            return False
        done = self.db.execute("UPDATE people SET watched = ? WHERE key = ?", (max(0, int(seconds)), key.lower())).rowcount
        self.commit(force=True)
        return bool(done)

    def top(self, q="", n=20):
        """The people who watched the most, or the ones whose name matches q."""
        if not self.open():
            return []
        like = "%" + q.strip().lstrip("@").lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        rows = self.db.execute("SELECT * FROM people WHERE key LIKE ? ESCAPE '\\' OR lower(name) LIKE ? ESCAPE '\\' "
                               "ORDER BY watched DESC, visits DESC, key LIMIT ?", (like, like, n)).fetchall()
        return [{k: r[k] for k in ("key", "name", "avatar", "watched", "visits", "streak", "best", "first_seen", "last_seen")} for r in rows]

    def count(self):
        return self.db.execute("SELECT count(*) FROM people").fetchone()[0] if self.open() else 0

    # ── a head start ──
    def learn(self, wrapped):
        """The first time: the regulars Wrapped already knows (visits and streaks; it never counted watch time)."""
        wrapped = Path(wrapped)
        if not wrapped.exists() or not self.open() or self.count() or self.db.execute("SELECT 1 FROM lives").fetchone():
            return 0
        src = None
        try:
            src = sqlite3.connect(f"{wrapped.resolve().as_uri()}?mode=ro", uri=True)
            streams = src.execute("SELECT id, started, coalesce(ended, seen) FROM streams WHERE platform = 'tiktok' ORDER BY started").fetchall()
            ids = {}
            for sid, started, ended in streams:
                ids[sid] = self.db.execute("INSERT INTO lives (room, started, room_at, seen) VALUES ('', ?, ?, ?)", (started, started, ended)).lastrowid
            came = {}
            for person, sid in src.execute("SELECT DISTINCT t.person, s.stream FROM totals t JOIN slots s ON s.id = t.slot WHERE s.platform = 'tiktok'"):
                if sid in ids:
                    came.setdefault(person, []).append(ids[sid])
            ended = {ids[sid]: end for sid, _, end in streams}
            n = 0
            for pid, key, name, avatar, first in src.execute("SELECT id, key, name, avatar, first_seen FROM people WHERE platform = 'tiktok' AND off = 0"):
                lives = sorted(came.get(pid, []))
                if not lives or not key:
                    continue
                streak = 1
                while streak < len(lives) and lives[-streak - 1] == lives[-streak] - 1:
                    streak += 1
                self.db.execute("INSERT OR IGNORE INTO people (key, name, avatar, first_seen, first_live, last_seen, sign_live, last_live, visits, streak, best, chatted) "
                                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                (key.lower(), name or key, avatar or "", first, lives[0], ended[lives[-1]], lives[-1], lives[-1], len(lives), streak, streak, lives[0]))
                n += 1
            self.commit(force=True)
            log.info("viewers: learned %d people from Wrapped", n)
            return n
        except sqlite3.Error as e:
            self.db.rollback()
            log.warning("viewers: couldn't read Wrapped's people: %s", e)
            return 0
        finally:
            if src:
                src.close()


def duration(seconds):
    """Watch time in words: 45 minutes · 3 hours 20 minutes · 2 days 5 hours."""
    m = int(seconds) // 60
    if m < 1:
        return "less than a minute"
    d, h, m = m // 1440, m % 1440 // 60, m % 60
    parts = [(d, "day"), (h, "hour"), (m, "minute")]
    return " ".join(f"{n} {w}{'' if n == 1 else 's'}" for n, w in parts if n)
