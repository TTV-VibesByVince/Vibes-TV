"""Wrapped: a year of your channel, counted as it happens (optional, off by default).

Keeps totals per person, per stream and per day in a small SQLite file in the
config folder: how many messages, which emotes, minutes watched, streaks,
badges and so on. What people say is never saved. The show at the end of the
year is built from these numbers; this file only records.

    tally(...)   numbers: messages, minutes, bits...   (person 0 is the whole channel)
    count(...)   named things: emotes, commands, categories, hours of the day
    moment(...)  single events worth remembering: raids, hype trains, big gifts

Anyone can type !wrapped off in chat: everything about them is erased, here
and in the backups, and they aren't recorded again unless they type
!wrapped on. The channel's own totals stay, without their name.

Nothing here may ever get in the way of an alert: the server calls it through
record(), which catches everything.
"""
import hashlib
import json
import logging
import os
import re
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

import wrapped_health as health

log = logging.getLogger("vibetv.wrapped")

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS people (id INTEGER PRIMARY KEY, platform TEXT NOT NULL, key TEXT NOT NULL, login TEXT, name TEXT,
    avatar TEXT, first_seen INTEGER, off INTEGER DEFAULT 0, UNIQUE (platform, key));
CREATE TABLE IF NOT EXISTS streams (id INTEGER PRIMARY KEY, platform TEXT NOT NULL, started INTEGER, seen INTEGER, ended INTEGER, title TEXT);
CREATE TABLE IF NOT EXISTS stream_keys (platform TEXT, key TEXT, stream INTEGER, PRIMARY KEY (platform, key));
CREATE TABLE IF NOT EXISTS slots (id INTEGER PRIMARY KEY, day TEXT, stream INTEGER, platform TEXT, UNIQUE (day, stream, platform));
CREATE TABLE IF NOT EXISTS things (id INTEGER PRIMARY KEY, kind TEXT, name TEXT, label TEXT DEFAULT '', url TEXT DEFAULT '', UNIQUE (kind, name));
CREATE TABLE IF NOT EXISTS totals (person INTEGER, metric INTEGER, slot INTEGER, n, PRIMARY KEY (person, metric, slot)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS counts (person INTEGER, thing INTEGER, slot INTEGER, n, PRIMARY KEY (person, thing, slot)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS badges (person INTEGER, badge TEXT, version TEXT, first_seen INTEGER, had INTEGER,
    PRIMARY KEY (person, badge, version)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS moments (id INTEGER PRIMARY KEY, at INTEGER, stream INTEGER, platform TEXT, kind TEXT, person INTEGER, n REAL, note TEXT);
CREATE TABLE IF NOT EXISTS waiting (id TEXT PRIMARY KEY, at INTEGER, person INTEGER, thing TEXT, cost INTEGER);
CREATE TABLE IF NOT EXISTS odd (key TEXT PRIMARY KEY, first INTEGER, last INTEGER, n INTEGER, note TEXT);
CREATE TABLE IF NOT EXISTS heard (signal TEXT PRIMARY KEY, at INTEGER);
CREATE TABLE IF NOT EXISTS missed (key TEXT PRIMARY KEY, started INTEGER);
CREATE VIEW IF NOT EXISTS v_totals AS SELECT t.person, m.name AS metric, s.day, s.stream, s.platform, t.n
    FROM totals t JOIN things m ON m.id = t.metric JOIN slots s ON s.id = t.slot;
CREATE VIEW IF NOT EXISTS v_counts AS SELECT c.person, t.kind, t.name, t.label, t.url, s.day, s.stream, s.platform, c.n
    FROM counts c JOIN things t ON t.id = c.thing JOIN slots s ON s.id = c.slot;
"""
VERSION = "1"
TABLES = {"meta", "slots", "people", "streams", "stream_keys", "totals", "counts", "things", "badges", "moments", "missed", "waiting", "odd", "heard"}
SAME_STREAM = 45 * 60       # back live within this long: the same stream (a dropped connection), not a new one
MAX_GAP = 180               # the longest stretch one check can vouch for, in seconds
KEEP_DAILY = 7              # nightly backups kept; the first of each month is kept for a year
KEEP_MONTHLY = 12
BIG_CHEER, BIG_GIFT = 500, 5
WAIT_DAYS = 90              # how long a reward can wait in your queue and still be refunded here
# Twitch's built-in rewards
BUILT_IN = {"send_highlighted_message": "Highlight my message", "single_message_bypass_sub_mode": "Message in sub-only chat",
            "random_sub_emote_unlock": "Unlock a random emote", "chosen_sub_emote_unlock": "Choose an emote to unlock",
            "chosen_modified_sub_emote_unlock": "Modify an emote"}
KNOWN_NOTICES = re.compile(r"(shared_chat_.*|sub|resub|sub_gift|community_sub_gift|gift_paid_upgrade|prime_paid_upgrade|raid|unraid|"
                           r"pay_it_forward|announcement|bits_badge_tier|charity_donation|watch_streak|modiversary)$")
COMMAND_RE = re.compile(r"^!([a-z0-9_]{1,30})(?:\s|$)", re.I)
MISSES = 5                  # checks in a row that say 'not live' before a stream is over (Twitch is slow to notice a start)
TESTERS = {"tiktok_tester"}


def stamp(text):
    """Twitch's 2026-11-28T18:22:33.123Z as seconds, or None."""
    m = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)", str(text or ""))
    return int(datetime.strptime(m[1], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()) if m else None


def hashed(name):
    """How an opted-out name is remembered, so a recap can leave it out without storing it."""
    return "off:" + hashlib.sha256(("vibe-tv:" + name.strip().lower()).encode()).hexdigest()


def forget(db, pid, names=()):
    """Erase everything about one person in an open database (the channel's totals stay)."""
    for table in ("totals", "counts", "badges", "moments"):
        db.execute(f"DELETE FROM {table} WHERE person = ?", (pid,))
    db.execute("UPDATE waiting SET person = 0 WHERE person = ?", (pid,))          # a refund still comes off the channel's total
    for name in filter(None, names):                          # recaps with their name in them
        db.execute("DELETE FROM moments WHERE note IS NOT NULL AND instr(lower(note), ?) > 0", (json.dumps(name.lower())[1:-1],))
    db.execute("UPDATE people SET off = 1, login = NULL, name = NULL, avatar = NULL, first_seen = NULL WHERE id = ?", (pid,))


def check_file(path):
    """Is this a whole Wrapped database? Returns what's wrong, or None."""
    db = None
    try:
        with open(path, "rb") as f:
            if f.read(16) != b"SQLite format 3\x00":
                return "That isn't a Wrapped backup file"
        db = sqlite3.connect(path)
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            return "That backup is damaged"
        if not TABLES <= {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}:
            return "That isn't a Wrapped backup file"
        if (db.execute("SELECT v FROM meta WHERE k = 'version'").fetchone() or [""])[0] != VERSION:
            return "That backup is from a newer Vibe TV"
        own = sqlite3.connect(":memory:")
        own.executescript(SCHEMA)
        extra = "SELECT type, name, sql FROM sqlite_master WHERE type IN ('trigger', 'view') ORDER BY name"
        same = db.execute(extra).fetchall() == own.execute(extra).fetchall()       # only our own views, and no triggers
        own.close()
        if not same:
            return "That isn't a Wrapped backup file"
    except sqlite3.Error:
        return "That backup is damaged"
    except OSError as e:
        return str(e)
    finally:
        if db:
            db.close()
    return None


class Recorder:
    """settings: the Settings object (wrapped_on). path: the database file.
    ignored(): logins never recorded (bots)."""

    def __init__(self, settings, path, ignored=set, clock=time.time):
        self.S, self.path, self.ignored, self.clock = settings, Path(path), ignored, clock
        self.backups = self.path.parent / "wrapped-backups"
        self.db = None
        self.error = ""
        self.trouble = {}               # check -> what went wrong last time (chatters, emotes, backup...)
        self.ids = {}                   # (platform, key) -> (person id, off, login, name, avatar)
        self.slots, self.things = {}, {}        # (day, stream, platform) and (kind, name) -> their ids
        self.live = {}                  # platform -> stream id
        self.misses = {}                # platform -> checks in a row that said "not live"
        self.polled = {}                # platform -> when it was last checked while live
        self.emotes = {}                # word -> (source, id, url): 7TV, BTTV and FFZ
        self.last_event = None
        self.backed_up = ""             # the day of the last backup
        self.heard = {}                 # signal -> when it last came in
        self.silent = []                # what usually comes in and has stopped (wrapped_health.quiet)
        self.to_purge = False           # someone opted out: the backups need cleaning too

    # ── the file ──
    @property
    def on(self):
        return bool(self.S["wrapped_on"])

    def open(self):
        if self.db:
            return True
        if self.error:                  # a damaged file is left alone, never replaced by an empty one
            return False
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.path.exists() and self.path.stat().st_size:
                wrong = check_file(self.path)
                if wrong:
                    raise sqlite3.DatabaseError(wrong)
            db = sqlite3.connect(self.path, check_same_thread=False)
            db.execute("PRAGMA journal_mode = WAL")
            db.execute("PRAGMA synchronous = NORMAL")
            db.execute("PRAGMA secure_delete = ON")       # erased means erased
            db.executescript(SCHEMA)
            db.execute("INSERT OR IGNORE INTO meta VALUES ('version', ?)", (VERSION,))
            db.commit()
            self.db = db
            self.heard = dict(db.execute("SELECT signal, at FROM heard"))
        except (sqlite3.Error, OSError) as e:
            self.error = f"The Wrapped file can't be opened ({e}). Restore a backup below; nothing is being recorded."
            log.error("wrapped: %s", self.error)
            return False
        return True

    def start(self):
        """Called when it's switched on: the count starts now (the first time only)."""
        if self.open():
            self.db.execute("INSERT OR IGNORE INTO meta VALUES ('started', ?)", (str(int(self.clock())),))
            self.db.commit()

    def close(self):
        if self.db:
            self.db.commit()
            self.db.close()
        self.db = None
        self.ids, self.live, self.misses, self.polled, self.slots, self.things = {}, {}, {}, {}, {}, {}

    def hear(self, signal):
        if signal:
            self.heard[signal] = int(self.clock())

    def odd(self, key, note, n=1):
        """Something arrived that didn't look the way it should (only what was missing, never what was in it)."""
        now = int(self.clock())
        self.db.execute("INSERT INTO odd VALUES (?, ?, ?, ?, ?) ON CONFLICT DO UPDATE SET last = excluded.last, n = n + excluded.n, note = excluded.note",
                        (key, now, now, n, note))

    def dismiss(self, key):
        self.db.execute("DELETE FROM odd WHERE key = ?", (key,))
        self.db.commit()

    def commit(self):
        if self.db and (self.db.in_transaction or self.heard):
            try:
                self.db.executemany("INSERT INTO heard VALUES (?, ?) ON CONFLICT DO UPDATE SET at = excluded.at WHERE at != excluded.at", list(self.heard.items()))
                self.db.commit()
                self.trouble.pop("save", None)
            except sqlite3.Error as e:
                self.trouble["save"] = f"Couldn't save: {e}"
                log.error("wrapped: couldn't save: %s", e)

    def record(self, what, *args, **kw):
        """Run one of the recording methods; never raises."""
        if not self.on or not self.open():
            return None
        try:
            return getattr(self, what)(*args, **kw)
        except Exception as e:
            self.trouble["record"] = f"{what}: {type(e).__name__}: {e}"[:200]
            log.exception("wrapped: %s", what)
            return None

    # ── the pieces ──
    def meta(self, key):
        row = self.db.execute("SELECT v FROM meta WHERE k = ?", (key,)).fetchone()
        return row[0] if row else None

    def who(self, platform, key, login="", name="", avatar=""):
        """A person's id. 0 for someone who opted out (only the channel's total moves); None for bots and nobody."""
        key, login = str(key or "").strip(), (login or "").strip().lower()
        if not key or login in self.ignored() or key in TESTERS:
            return None
        got = self.ids.get((platform, key))
        if got is None:
            row = self.db.execute("SELECT id, off, login, name, avatar FROM people WHERE platform = ? AND key = ?", (platform, key)).fetchone()
            if row is None:
                cur = self.db.execute("INSERT INTO people (platform, key, login, name, avatar, first_seen) VALUES (?, ?, ?, ?, ?, ?)",
                                      (platform, key, login, name or login, avatar, int(self.clock())))
                row = (cur.lastrowid, 0, login, name or login, avatar)
            got = self.ids[(platform, key)] = tuple(row)
        pid, off, old_login, old_name, old_avatar = got
        if off:
            return 0
        new = (login or old_login, name or old_name, avatar or old_avatar)
        if new != (old_login, old_name, old_avatar):           # renamed: the same person, with their new name
            self.db.execute("UPDATE people SET login = ?, name = ?, avatar = ? WHERE id = ?", (*new, pid))
            self.ids[(platform, key)] = (pid, 0, *new)
        return pid

    def day(self):
        return self.day_of(self.clock())

    @staticmethod
    def day_of(t):
        return time.strftime("%Y-%m-%d", time.localtime(t))

    def slot(self, platform):
        """The id of now: today, this stream, this platform."""
        key = (self.day(), self.live.get(platform, 0), platform)
        if key not in self.slots:
            self.db.execute("INSERT OR IGNORE INTO slots (day, stream, platform) VALUES (?, ?, ?)", key)
            self.slots[key] = self.db.execute("SELECT id FROM slots WHERE day = ? AND stream = ? AND platform = ?", key).fetchone()[0]
        return self.slots[key]

    def thing(self, kind, name, label="", url=""):
        """The id of an emote, a command, a category, or a kind of number; remembers its latest label and picture."""
        got = self.things.get((kind, name))
        if got is None or ((label or url) and got[1:] != (label, url)):
            self.db.execute("INSERT INTO things (kind, name, label, url) VALUES (?, ?, ?, ?) ON CONFLICT DO UPDATE SET "
                            "label = CASE WHEN excluded.label != '' THEN excluded.label ELSE label END, url = CASE WHEN excluded.url != '' THEN excluded.url ELSE url END",
                            (kind, name, label, url))
            got = self.things[(kind, name)] = (self.db.execute("SELECT id FROM things WHERE kind = ? AND name = ?", (kind, name)).fetchone()[0], label, url)
        return got[0]

    def add(self, table, people, what, slot, n, how="n + excluded.n"):
        n = int(n) if float(n).is_integer() else round(n, 1)
        for p in people:
            self.db.execute(f"INSERT INTO {table} VALUES (?, ?, ?, ?) ON CONFLICT DO UPDATE SET n = {how}", (p, what, slot, n))

    def tally(self, platform, person, metric, n=1, best=False):
        """Add n to a number (or keep the highest, with best), for the person and the channel."""
        if person is None or not n:
            return
        self.add("totals", {0, person}, self.thing("metric", metric), self.slot(platform), n, "max(n, excluded.n)" if best else "n + excluded.n")

    def count(self, platform, person, kind, name, n=1, label="", url=""):
        if person is None or not name or not n:
            return
        self.add("counts", {0, person}, self.thing(kind, str(name)[:80], str(label)[:80], url), self.slot(platform), n)

    def moment(self, platform, kind, person=0, n=0, note=None):
        if person is not None:
            self.db.execute("INSERT INTO moments (at, stream, platform, kind, person, n, note) VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (int(self.clock()), self.live.get(platform, 0), platform, kind, person, n,
                             json.dumps(note, ensure_ascii=False) if note is not None else None))

    # ── streams ──
    def went_live(self, platform, key, started=None, title=""):
        """The stream with this id is live (safe to call again and again)."""
        now, key = int(self.clock()), str(key)
        row = self.db.execute("SELECT stream FROM stream_keys WHERE platform = ? AND key = ?", (platform, key)).fetchone()
        if row:
            sid = row[0]
        else:
            started = started or now
            last = self.db.execute("SELECT id, coalesce(ended, seen) FROM streams WHERE platform = ? ORDER BY started DESC LIMIT 1", (platform,)).fetchone()
            if last and -60 <= started - last[1] <= SAME_STREAM:
                sid = last[0]
            else:
                self.db.execute("UPDATE streams SET ended = seen WHERE platform = ? AND ended IS NULL", (platform,))
                sid = self.db.execute("INSERT INTO streams (platform, started, seen, title) VALUES (?, ?, ?, ?)",
                                      (platform, started, now, str(title)[:200])).lastrowid
            self.db.execute("INSERT INTO stream_keys VALUES (?, ?, ?)", (platform, key, sid))
            self.db.execute("DELETE FROM missed WHERE key = ?", (key,))
        self.db.execute("UPDATE streams SET seen = ?, ended = NULL, title = CASE WHEN ? != '' THEN ? ELSE title END WHERE id = ?",
                        (now, str(title)[:200], str(title)[:200], sid))
        self.live[platform] = sid
        self.misses[platform] = 0
        return sid

    def check(self, platform, live, viewers=None, game="", game_label=""):
        """Once a minute: still live? Counts the time since the last check."""
        now = self.clock()
        if not live:
            self.misses[platform] = self.misses.get(platform, 0) + 1
            if platform in self.live and self.misses[platform] >= MISSES:
                self.db.execute("UPDATE streams SET ended = seen WHERE id = ?", (self.live.pop(platform),))
                self.polled.pop(platform, None)
            return 0
        before = self.polled.get(platform)
        self.polled[platform] = now
        secs = min(MAX_GAP, max(0, now - before)) if before else 0
        self.tally(platform, 0, "live_seconds", secs)
        if viewers is not None:
            self.tally(platform, 0, "peak_viewers", viewers, best=True)
            self.tally(platform, 0, "viewer_checks", 1)
            self.tally(platform, 0, "viewer_sum", viewers)
        if game:
            self.count(platform, 0, "game_seconds", game, secs, label=game_label)
        return secs

    def present(self, platform, people, secs):
        """Who's in chat right now, talking or not: they get the time since the last check."""
        for key, login, name in people:
            pid = self.who(platform, key, login, name)
            if pid:
                self.add("totals", {pid}, self.thing("metric", "watch_seconds"), self.slot(platform), secs)      # the sum for the channel means nothing

    # ── chat, shared by both platforms ──
    def message(self, platform, pid, text, words, native=()):
        """One chat message. native: Twitch's own emotes as (id, name). words: the rest, to look for 7TV, BTTV and FFZ ones."""
        self.tally(platform, pid, "messages")
        self.count(platform, pid, "hour", time.strftime("%H", time.localtime(self.clock())))
        stream = self.live.get(platform, 0)
        if stream and not self.db.execute("SELECT 1 FROM moments WHERE stream = ? AND kind = 'first_message'", (stream,)).fetchone():
            self.moment(platform, "first_message", pid)
            self.tally(platform, pid, "first_messages")
        m = COMMAND_RE.match(text.strip())
        if m:
            self.tally(platform, pid, "commands")
            self.count(platform, pid, "command", m[1].lower())
        used = {}
        for eid, name in native:
            used.setdefault("twitch:" + eid, [0, name, f"https://static-cdn.jtvnw.net/emoticons/v2/{eid}/default/dark/3.0"])[0] += 1
        for w in words:
            if w in self.emotes:
                source, eid, url = self.emotes[w]
                used.setdefault(f"{source}:{eid}", [0, w, url])[0] += 1
        for name, (n, label, url) in used.items():
            self.tally(platform, pid, "emotes", n)
            self.count(platform, pid, "emote", name, n, label, url)
            self.count(platform, pid, "emote_messages", name)          # so one wall of emotes can't win the year

    def choice(self, platform, pid_key, login, name, text):
        """!wrapped off / !wrapped on. True if that's what it was."""
        m = re.match(r"^!wrapped\s+(off|on)\s*$", text.strip(), re.I)
        if not m:
            return False
        self.set_off(platform, pid_key, m[1].lower() == "off", login, name)
        return True

    def set_off(self, platform, key, off, login="", name=""):
        key = str(key)
        row = self.db.execute("SELECT id, login, name FROM people WHERE platform = ? AND key = ?", (platform, key)).fetchone()
        if row is None and off:
            row = (self.db.execute("INSERT INTO people (platform, key) VALUES (?, ?)", (platform, key)).lastrowid, None, None)
        if row is None:
            return
        names = {n for n in (row[1], row[2], login, name) if n}
        if off:
            forget(self.db, row[0], names)
            self.db.executemany("INSERT OR IGNORE INTO meta VALUES (?, '')", [(hashed(n),) for n in names])
        else:
            self.db.executemany("DELETE FROM meta WHERE k = ?", [(hashed(n),) for n in names])
            self.db.execute("UPDATE people SET off = 0, login = ?, name = ? WHERE id = ?", (login, name, row[0]))
        self.ids.pop((platform, key), None)
        self.db.commit()
        self.to_purge = self.to_purge or off

    def remove(self, name):
        """From the settings page: erase someone by name on either platform. How many were found."""
        name = name.strip().lstrip("@").lower()
        rows = self.db.execute("SELECT platform, key FROM people WHERE off = 0 AND (lower(login) = ? OR lower(name) = ? OR (platform = 'tiktok' AND key = ?))",
                               (name, name, name)).fetchall() if name else []
        for platform, key in rows:
            self.set_off(platform, key, True)
        return len(rows)

    def badge(self, pid, badges, new_person):
        """Badges beside a name. The ones someone already had the first time we saw them aren't 'earned'."""
        if not pid:
            return
        known = {(b, v) for b, v in self.db.execute("SELECT badge, version FROM badges WHERE person = ?", (pid,))}
        for b in badges:
            got = (str(b.get("set_id") or ""), str(b.get("id") or ""))
            if got[0] and got not in known:
                self.db.execute("INSERT OR IGNORE INTO badges VALUES (?, ?, ?, ?, ?)", (pid, *got, int(self.clock()), int(new_person)))

    # ── Twitch ──
    def twitch(self, sub_type, ev):
        """One event exactly as Twitch sent it."""
        self.last_event = int(self.clock())
        P = "twitch"
        self.hear(health.signal_of(sub_type, ev))
        lacks = health.lacks(sub_type, ev)
        if lacks:
            self.odd(sub_type + (f" ({ev['notice_type']})" if ev.get("notice_type") else ""), ", ".join(lacks))
        elif sub_type == "channel.chat.notification" and not re.match(KNOWN_NOTICES, str(ev["notice_type"])):
            kind = re.sub(r"[^a-z0-9_]", "", str(ev["notice_type"]).lower())[:40]
            self.odd("new:" + kind, kind)
        if sub_type == "stream.online":
            if ev.get("type", "live") == "live" and ev.get("id"):
                self.went_live(P, ev["id"], stamp(ev.get("started_at")))
        elif sub_type == "channel.chat.message":
            source = ev.get("source_broadcaster_user_id")
            if source and source != ev.get("broadcaster_user_id"):
                return                                         # shared chat: another channel's
            login, name, key = ev.get("chatter_user_login"), ev.get("chatter_user_name"), ev.get("chatter_user_id")
            msg = ev.get("message") or {}
            text = msg.get("text") or ""
            if self.choice(P, key, login, name, text):
                return
            new = not self.db.execute("SELECT 1 FROM people p JOIN totals t ON t.person = p.id AND t.metric = ? WHERE p.platform = ? AND p.key = ? LIMIT 1",
                                      (self.thing("metric", "messages"), P, str(key))).fetchone()
            pid = self.who(P, key, login, name)
            if pid is None:
                return
            frags = msg.get("fragments") or [{"type": "text", "text": text}]
            native = [((f.get("emote") or {}).get("id"), f.get("text") or "") for f in frags if f.get("type") == "emote" and (f.get("emote") or {}).get("id")]
            words = [w for f in frags if f.get("type") == "text" for w in (f.get("text") or "").split()]
            self.message(P, pid, text, words, native)
            if ev.get("reply"):
                self.tally(P, pid, "replies")
            self.badge(pid, ev.get("badges") or [], new)
        elif sub_type == "channel.chat.notification":
            self.notice(ev)
        elif sub_type == "channel.follow":
            self.tally(P, self.who(P, ev.get("user_id"), ev.get("user_login"), ev.get("user_name")), "follows")
        elif sub_type == "channel.subscribe":                  # on its own: the chat notices count subs, resubs and gifts
            pid = self.who(P, ev.get("user_id"), ev.get("user_login"), ev.get("user_name"))
            self.tally(P, pid, "sub_starts")
            if ev.get("is_gift"):
                self.tally(P, pid, "gift_sub_starts")
        elif sub_type == "channel.subscription.end":           # not the same as leaving: an upgrade ends the old one too
            self.tally(P, self.who(P, ev.get("user_id"), ev.get("user_login"), ev.get("user_name")), "sub_ends")
        elif sub_type == "channel.bits.use":
            pid, bits = self.who(P, ev.get("user_id"), ev.get("user_login"), ev.get("user_name")), int(ev.get("bits") or 0)
            if ev.get("type") == "cheer":
                self.tally(P, pid, "bits", bits)
                self.tally(P, pid, "best_cheer", bits, best=True)
                if bits >= BIG_CHEER:
                    self.moment(P, "cheer", pid, bits)
            else:
                self.tally(P, pid, "power_up_bits", bits)
                if (ev.get("power_up") or {}).get("type") == "gigantify_an_emote":
                    self.tally(P, pid, "gigantified")
        elif sub_type == "channel.hype_train.begin":
            self.tally(P, 0, "hype_trains")
        elif sub_type == "channel.hype_train.end":
            level = int(ev.get("level") or 0)
            self.tally(P, 0, "best_hype_level", level, best=True)
            self.moment(P, "hype_train", 0, level)
        elif sub_type == "channel.channel_points_custom_reward_redemption.add":
            self.redeemed(ev, (ev.get("reward") or {}).get("id"), (ev.get("reward") or {}).get("title"), (ev.get("reward") or {}).get("cost"),
                          waits=ev.get("status") == "unfulfilled")
        elif sub_type == "channel.channel_points_custom_reward_redemption.update":
            self.settled(ev)
        elif sub_type == "channel.channel_points_automatic_reward_redemption.add":
            kind = (ev.get("reward") or {}).get("type") or ""
            self.redeemed(ev, "twitch:" + kind if kind else "", BUILT_IN.get(kind, kind.replace("_", " ").capitalize()), (ev.get("reward") or {}).get("channel_points"))
        elif sub_type == "channel.shoutout.create":
            self.count(P, 0, "shoutout", (ev.get("to_broadcaster_user_login") or "").lower(), label=ev.get("to_broadcaster_user_name") or "")

    def redeemed(self, ev, reward, title, cost, waits=False):
        """A channel point reward. Never what they typed with it."""
        pid, cost = self.who("twitch", ev.get("user_id"), ev.get("user_login"), ev.get("user_name")), int(cost or 0)
        if pid is None or not reward:
            return
        self.tally("twitch", pid, "redemptions")
        self.tally("twitch", pid, "points_spent", cost)
        self.count("twitch", pid, "reward", reward, 1, title or "")
        if waits and ev.get("id"):                             # in your queue: it could still be refunded
            now = int(self.clock())
            self.db.execute("DELETE FROM waiting WHERE at < ?", (now - WAIT_DAYS * 86400,))
            self.db.execute("INSERT OR REPLACE INTO waiting VALUES (?, ?, ?, ?, ?)", (ev["id"], now, pid, reward, cost))

    def settled(self, ev):
        """You (or a mod) approved or rejected one in the queue: a rejected one is refunded, so it doesn't count."""
        row = self.db.execute("SELECT person, thing, cost FROM waiting WHERE id = ?", (ev.get("id"),)).fetchone()
        if not row or ev.get("status") not in ("fulfilled", "canceled"):
            return
        self.db.execute("DELETE FROM waiting WHERE id = ?", (ev["id"],))
        if ev["status"] == "canceled":
            pid, reward, cost = row
            self.tally("twitch", pid, "redemptions", -1)
            self.tally("twitch", pid, "points_spent", -cost)
            self.count("twitch", pid, "reward", reward, -1)

    def notice(self, ev):
        P, kind = "twitch", ev.get("notice_type")
        if not kind or kind.startswith("shared_chat_"):
            return
        pid = 0 if ev.get("chatter_is_anonymous") else self.who(P, ev.get("chatter_user_id"), ev.get("chatter_user_login"), ev.get("chatter_user_name"))
        if kind == "sub":
            self.tally(P, pid, "prime_subs" if (ev.get("sub") or {}).get("is_prime") else "subs")
        elif kind == "resub":
            r = ev.get("resub") or {}
            self.tally(P, pid, "resubs")
            self.tally(P, pid, "sub_months", r.get("cumulative_months") or 0, best=True)
        elif kind == "sub_gift":
            g = ev.get("sub_gift") or {}
            if not g.get("community_gift_id"):                  # part of a gift bomb: counted once, below
                self.tally(P, pid, "gifts")
                self.tally(P, pid, "best_gift", 1, best=True)
            got = self.who(P, g.get("recipient_user_id"), g.get("recipient_user_login"), g.get("recipient_user_name"))
            self.tally(P, got, "gifts_received")
        elif kind == "community_sub_gift":
            n = int((ev.get("community_sub_gift") or {}).get("total") or 1)
            self.tally(P, pid, "gifts", n)
            self.tally(P, pid, "best_gift", n, best=True)
            if n >= BIG_GIFT:
                self.moment(P, "gift_bomb", pid, n)
        elif kind == "raid":
            r = ev.get("raid") or {}
            pid = self.who(P, r.get("user_id"), r.get("user_login"), r.get("user_name"), r.get("profile_image_url") or "")
            n = int(r.get("viewer_count") or 0)
            self.tally(P, pid, "raids")
            self.tally(P, pid, "raid_viewers", n)
            self.tally(P, pid, "best_raid", n, best=True)
            self.moment(P, "raid", pid, n)
        elif kind == "watch_streak":
            n = int((ev.get("watch_streak") or {}).get("streak_count") or 0)
            self.tally(P, pid, "watch_streak", n, best=True)
            self.moment(P, "watch_streak", pid, n)
        elif kind == "modiversary":
            n = int((ev.get("modiversary") or {}).get("months") or 0)
            self.tally(P, pid, "mod_months", n, best=True)
            self.moment(P, "modiversary", pid, n)

    # ── TikTok ──
    def tiktok(self, kind, who, **d):
        self.last_event = int(self.clock())
        P, key = "tiktok", (who.get("user") or "").lower()
        if key in ("", "someone"):                             # what the watcher says when TikTok doesn't name them
            self.odd(f"TikTok {kind}", "the person's name")
            return
        if key not in TESTERS:
            self.hear("tt_" + kind)
        if kind == "chat" and self.choice(P, key, key, who.get("display"), d.get("text", "")):
            return
        pid = self.who(P, key, key, who.get("display"), who.get("avatar"))
        if kind == "chat":
            if pid is not None and d.get("text", "").strip():
                self.message(P, pid, d["text"], [])
        elif kind == "like":
            self.tally(P, pid, "likes", max(0, int(d.get("count") or 0)))
        elif kind == "follow":
            self.tally(P, pid, "follows")
        elif kind == "share":
            self.tally(P, pid, "shares")
        elif kind == "sub":
            self.tally(P, pid, "subs")
            self.tally(P, pid, "sub_months", d.get("months") or 1, best=True)
        elif kind == "gift":
            coins, n = int(d.get("coins") or 0), int(d.get("count") or 1)
            self.tally(P, pid, "tiktok_gifts", n)
            self.tally(P, pid, "coins", coins)
            self.tally(P, pid, "best_gift_coins", coins, best=True)
            self.count(P, pid, "gift", d.get("gift") or "Gift", n)

    # ── Vibe TV's own ──
    def without_off(self, o):
        """A recap without the people who opted out."""
        if isinstance(o, list):
            return [x for x in map(self.without_off, o) if x is not None]
        if not isinstance(o, dict):
            return o
        for name in (o.get("name"), str(o.get("text") or "").split(" · ")[0]):
            if name and self.meta(hashed(str(name))) is not None:
                return None
        return {k: self.without_off(v) for k, v in o.items()}

    def brb(self, recap, painting=None):
        recap = self.without_off({k: v for k, v in recap.items() if k != "painting"})
        painting = self.without_off(painting) if painting else None
        self.moment("vibetv", "brb", 0, recap.get("away") or 0, recap)
        self.tally("vibetv", 0, "brb_breaks")
        if painting:
            self.moment("vibetv", "painting", 0, 0, painting)

    def train(self, kind):
        self.count("vibetv", 0, "train", kind)

    def command_ran(self, kind):
        self.count("vibetv", 0, "mixitup", kind)

    # ── Twitch's lists (get(path, params) asks Twitch) ──
    async def poll_twitch(self, get, user_id, chatters):
        data = (await get("streams", {"user_id": user_id})).get("data") or []
        if not self.on or not self.open():
            return
        if not data or data[0].get("type") not in ("live", None):
            self.check("twitch", False)
            return
        s = data[0]
        lost = [f for f in ("id", "started_at", "viewer_count", "game_id") if s.get(f) is None]
        if lost:
            self.odd("Twitch's stream info", ", ".join(lost))
        self.hear("streams")
        self.went_live("twitch", s["id"], stamp(s.get("started_at")), s.get("title") or "")
        secs = self.check("twitch", True, int(s.get("viewer_count") or 0), s.get("game_id") or s.get("game_name"), s.get("game_name") or "")
        if chatters and secs:
            try:
                people, cursor = [], None
                for _ in range(20):
                    page = await get("chat/chatters", {"broadcaster_id": user_id, "moderator_id": user_id, "first": 1000,
                                                       **({"after": cursor} if cursor else {})})
                    people += [(c["user_id"], c["user_login"], c["user_name"]) for c in page.get("data") or []]
                    cursor = (page.get("pagination") or {}).get("cursor")
                    if not cursor:
                        break
                self.present("twitch", people, secs)
                self.hear("chatters")
                self.trouble.pop("chatters", None)
            except Exception as e:
                self.trouble["chatters"] = f"Couldn't read who's in chat ({type(e).__name__})"

    async def find_missed(self, get, user_id):
        """Recent streams (from your VODs) that were never recorded: the NAS was off, or Twitch was disconnected."""
        vods = (await get("videos", {"user_id": user_id, "type": "archive", "first": 30})).get("data") or []
        begun = int(self.meta("started") or self.clock())
        for v in vods:
            key, at = v.get("stream_id"), stamp(v.get("created_at"))
            if key and at and at >= begun and not self.db.execute("SELECT 1 FROM stream_keys WHERE platform = 'twitch' AND key = ?", (key,)).fetchone():
                self.db.execute("INSERT OR IGNORE INTO missed VALUES (?, ?)", (key, at))

    async def check_follows(self, get, user_id):
        """Twitch's own list of the newest followers: did we hear about every one of them?"""
        page = await get("channels/followers", {"broadcaster_id": user_id, "first": 50})
        now, begun = int(self.clock()), int(self.meta("started") or self.clock())
        since = max(begun, int(self.meta("follows_checked") or begun))
        until = now - 180                                      # the newest may still be on their way
        if until <= since:
            return
        lost = 0
        for f in page.get("data") or []:
            at = stamp(f.get("followed_at"))
            if at and since < at <= until and (f.get("user_login") or "").lower() not in self.ignored():
                row = self.db.execute("SELECT id, off FROM people WHERE platform = 'twitch' AND key = ?", (str(f.get("user_id")),)).fetchone()
                if row and row[1]:
                    continue                                   # opted out: we don't keep whether they followed
                if not row or not self.db.execute("SELECT 1 FROM totals WHERE person = ? AND metric = ?", (row[0], self.thing("metric", "follows"))).fetchone():
                    lost += 1
        if lost:
            self.odd("follow:missing", "", lost)
        self.db.execute("INSERT INTO meta VALUES ('follows_checked', ?) ON CONFLICT DO UPDATE SET v = excluded.v", (str(until),))

    async def list_subscribers(self, get, user_id):
        """Once a day: everyone who's subscribed, announced or not. Anyone new should have reached us as an event."""
        day = self.day()
        if self.meta("subs_day") == day:
            return
        subs, cursor, page = {}, None, {}
        for _ in range(500):
            page = await get("subscriptions", {"broadcaster_id": user_id, "first": 100, **({"after": cursor} if cursor else {})})
            for s in page["data"]:
                was = subs.get(str(s["user_id"]))
                if not was or str(s.get("tier")) > str(was.get("tier")):       # between tiers, someone can be listed twice
                    subs[str(s["user_id"])] = s
            cursor = (page.get("pagination") or {}).get("cursor")
            if not cursor or not page["data"]:
                break
        subs.pop(str(user_id), None)                           # you're on your own list
        yesterday = self.day_of(self.clock() - 86400)
        compare = self.meta("subs_day") == yesterday
        metrics = [self.thing("metric", m) for m in ("sub_starts", "subs", "prime_subs", "resubs", "gifts_received")]
        today, slot, lost = self.thing("metric", "sub_days"), self.slot("twitch"), 0
        for key, s in subs.items():
            pid = self.who("twitch", key, s.get("user_login"), s.get("user_name"))
            if not pid:
                continue
            if compare:
                new = not self.db.execute("SELECT 1 FROM totals t JOIN slots s ON s.id = t.slot WHERE t.person = ? AND t.metric = ? AND s.day = ?", (pid, today, yesterday)).fetchone()
                if new and not self.db.execute("SELECT 1 FROM totals t JOIN slots s ON s.id = t.slot WHERE t.person = ? AND s.day IN (?, ?) AND t.metric IN (?, ?, ?, ?, ?)",
                                               (pid, day, yesterday, *metrics)).fetchone():
                    lost += 1
            self.add("totals", {pid}, today, slot, 1, "1")     # a day subscribed
            tier = {"1000": "1", "2000": "2", "3000": "3"}.get(str(s.get("tier")), "")
            if tier:
                self.add("totals", {pid}, self.thing("metric", "best_tier"), slot, int(tier), "max(n, excluded.n)")
        if lost:
            self.odd("sub:missing", "", lost)
        self.tally("twitch", 0, "subscribers", len(subs), best=True)
        self.tally("twitch", 0, "sub_points", int(page.get("points") or 0), best=True)
        for k, v in (("subs_day", day), ("subscribers", str(len(subs)))):
            self.db.execute("INSERT INTO meta VALUES (?, ?) ON CONFLICT DO UPDATE SET v = excluded.v", (k, v))
        self.hear("sublist")

    async def load_emotes(self, fetch, user_id):
        """The channel's and everyone's 7TV, BTTV and FFZ emotes. fetch(url) -> JSON, or None if there's nothing there."""
        found, failed = {}, []
        seven = lambda s: {e["name"]: ("7tv", e["id"], f"https://cdn.7tv.app/emote/{e['id']}/3x.webp") for e in (s or {}).get("emotes") or []}    # noqa: E731
        bttv = lambda es: {e["code"]: ("bttv", e["id"], f"https://cdn.betterttv.net/emote/{e['id']}/3x") for e in es or []}    # noqa: E731
        ffz = lambda d: {e["name"]: ("ffz", str(e["id"]), f"https://cdn.frankerfacez.com/emote/{e['id']}/2")    # noqa: E731
                         for k, s in ((d or {}).get("sets") or {}).items() if not d.get("default_sets") or int(k) in d["default_sets"]
                         for e in s.get("emoticons") or []}
        for url, read in [
            ("https://api.frankerfacez.com/v1/set/global", ffz), ("https://api.betterttv.net/3/cached/emotes/global", bttv),
            ("https://7tv.io/v3/emote-sets/global", seven), (f"https://api.frankerfacez.com/v1/room/id/{user_id}", ffz),
            (f"https://api.betterttv.net/3/cached/users/twitch/{user_id}", lambda d: bttv(((d or {}).get("channelEmotes") or []) + ((d or {}).get("sharedEmotes") or []))),
            (f"https://7tv.io/v3/users/twitch/{user_id}", lambda d: seven((d or {}).get("emote_set"))),
        ]:
            try:
                got = read(await fetch(url))
                if not got and ("global" in url):              # everyone's list is never empty
                    raise ValueError("empty list")
                found.update(got)
            except Exception as e:
                failed.append(f"{url.split('/')[2]} ({type(e).__name__})")
        if failed:
            found = {**self.emotes, **found}                  # keep what we knew from the ones that didn't answer
            self.trouble["emotes"] = "Couldn't get emotes from " + ", ".join(dict.fromkeys(failed))
        else:
            self.trouble.pop("emotes", None)
            self.hear("emotes")
        self.emotes = found

    # ── backups ──
    def backup_files(self):
        return sorted(self.backups.glob("wrapped-*.db"), reverse=True) if self.backups.exists() else []

    def copy_to(self, dest):
        """A whole, consistent copy, made while recording goes on."""
        dest = Path(dest)
        tmp = dest.with_suffix(".part")
        tmp.unlink(missing_ok=True)
        src, out = sqlite3.connect(self.path), sqlite3.connect(tmp)
        try:
            src.backup(out)
            out.execute("PRAGMA journal_mode = DELETE")
        finally:
            out.close()
            src.close()
        wrong = check_file(tmp)
        if wrong:
            tmp.unlink(missing_ok=True)
            raise sqlite3.DatabaseError(wrong)
        os.replace(tmp, dest)
        return dest

    def backup(self, label=None):
        """Tonight's copy, then thin out the old ones."""
        self.backups.mkdir(parents=True, exist_ok=True)
        day = self.day()
        path = self.copy_to(self.backups / f"wrapped-{label or day}.db")
        daily = [f for f in self.backup_files() if re.match(r"wrapped-\d{4}-\d\d-\d\d\.db$", f.name)]
        months = {}
        for f in daily:
            months[f.name[8:15]] = f                          # newest first, so this ends on the month's earliest
        keep = set(daily[:KEEP_DAILY]) | set(list(months.values())[:KEEP_MONTHLY])
        for f in daily:
            if f not in keep:
                f.unlink(missing_ok=True)
        if not label:
            self.backed_up = day
        return path

    def opted_out(self):
        return self.db.execute("SELECT platform, key FROM people WHERE off = 1").fetchall()

    def purge_backups(self, gone):
        """People who opted out (gone) disappear from the backups too."""
        for f in self.backup_files():
            db = None
            try:
                db = sqlite3.connect(f)
                db.execute("PRAGMA secure_delete = ON")
                for platform, key in gone:
                    row = db.execute("SELECT id, login, name FROM people WHERE platform = ? AND key = ? AND off = 0", (platform, key)).fetchone()
                    if row:
                        forget(db, row[0], row[1:])
                db.commit()
            except sqlite3.Error as e:
                self.trouble["backup"] = f"Couldn't clean {f.name}: {e}"
                log.warning("wrapped: couldn't clean %s: %s", f.name, e)
            finally:
                if db:
                    db.close()

    def restore(self, path):
        """Swap in a backup. What's here now is kept as a backup first. Returns what's wrong, or None."""
        wrong = check_file(path)
        if wrong:
            return wrong
        gone, marks = [], []
        if self.path.exists():
            self.backups.mkdir(parents=True, exist_ok=True)
            mark = time.strftime("%Y-%m-%d-%H%M%S", time.localtime(self.clock()))
            if self.db:
                self.commit()
                gone = self.opted_out()
                marks = self.db.execute("SELECT k, v FROM meta WHERE k LIKE 'off:%'").fetchall()
                self.copy_to(self.backups / f"wrapped-before-restore-{mark}.db")
            else:                                             # damaged: keep it exactly as it is
                os.replace(self.path, self.backups / f"damaged-{mark}.db")
        self.close()
        for extra in ("-wal", "-shm"):
            Path(str(self.path) + extra).unlink(missing_ok=True)
        os.replace(path, self.path)
        self.error = ""
        if not self.open():
            return self.error
        for platform, key in gone:                            # opting out outlives an older backup
            self.set_off(platform, key, True)
        self.db.executemany("INSERT OR IGNORE INTO meta VALUES (?, ?)", marks)
        self.db.commit()
        return None

    # ── the settings page ──
    def summary(self):
        out = {"on": self.on, "error": self.error, "trouble": list(self.trouble.values()), "emotes_known": len(self.emotes),
               "last_event": self.last_event, "live": sorted(self.live), "recorded": self.path.exists(),
               "backups": [{"name": f.name, "size": f.stat().st_size} for f in self.backup_files()[:40]]}
        if not out["recorded"] or not self.open():
            return out
        q = lambda sql, *a: self.db.execute(sql, a).fetchall()    # noqa: E731
        total = lambda m: (q("SELECT sum(n) FROM v_totals WHERE metric = ? AND person = 0", m)[0][0] or 0)    # noqa: E731
        best = lambda m: (q("SELECT max(n) FROM v_totals WHERE metric = ? AND person = 0", m)[0][0] or 0)    # noqa: E731
        top = lambda m, how="sum": [{"name": n, "platform": p, "n": v} for n, p, v in q(    # noqa: E731
            f"SELECT p.name, p.platform, {how}(t.n) v FROM v_totals t JOIN people p ON p.id = t.person WHERE t.metric = ? AND p.off = 0 GROUP BY p.id ORDER BY v DESC LIMIT 5", m)]
        things = lambda kind: [{"name": label or n, "url": url or "", "n": v} for n, label, url, v in q(    # noqa: E731
            "SELECT name, label, url, sum(n) v FROM v_counts WHERE kind = ? AND person = 0 GROUP BY name ORDER BY v DESC LIMIT 5", kind)]
        last = q("SELECT platform, started, coalesce(ended, seen) FROM streams ORDER BY started DESC LIMIT 1")
        out.update({
            "started": int(self.meta("started") or 0), "size": self.path.stat().st_size,
            "streams": {p: n for p, n in q("SELECT platform, count(*) FROM streams GROUP BY platform")},
            "last_stream": {"platform": last[0][0], "started": last[0][1], "ended": last[0][2]} if last else None,
            "missed": [r[0] for r in q("SELECT started FROM missed ORDER BY started DESC LIMIT 20")],
            "people": q("SELECT count(*) FROM people WHERE off = 0")[0][0], "opted_out": q("SELECT count(*) FROM people WHERE off = 1")[0][0],
            "hours": round(total("live_seconds") / 3600, 1), "peak": best("peak_viewers"),
            "subscribers": int(self.meta("subscribers") or 0),
            "totals": {m: total(m) for m in ("messages", "emotes", "follows", "subs", "prime_subs", "resubs", "gifts", "bits", "raids", "likes", "coins", "shares", "commands",
                                             "redemptions", "points_spent", "sub_starts", "sub_ends")},
            "best": {m: best(m) for m in ("watch_streak", "best_hype_level", "best_raid", "best_cheer")},
            "badges": q("SELECT count(*) FROM badges WHERE had = 0")[0][0],
            "watching": bool(q("SELECT 1 FROM v_totals WHERE metric = 'watch_seconds' LIMIT 1")),
            "top": {"messages": top("messages"), "watch_streak": top("watch_streak", "max"), "watch_seconds": top("watch_seconds"),
                    "redemptions": top("redemptions")},
            "emotes": things("emote"), "commands": things("command"), "games": things("game_seconds"), "rewards": things("reward"),
        })
        return out
