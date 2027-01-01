"""Star Jar: one star on the stream for every sub.

A sub or a resub gives that person a star, a gifter gets one for each sub they
gift. The stars float on the stream overlay, a mod draws a winner with
!drawstar (more stars, better odds) and empties the jar with !clearstars.

This module is the jar alone: whose stars are in it, drawing, emptying, undoing,
and keeping it all in a file that survives a restart. The server turns Twitch
and chat into calls here, and tells the pages (static/starjar.js) what to play.
"""
import json
import logging
import os
import random
import time
from pathlib import Path

log = logging.getLogger("vibetv.starjar")

KEEP = 6                    # emptied jars kept, newest first, so one can be put back
WINNERS = 50                # past winners kept
MOST = 2000                 # stars one jar holds: far beyond any month, it only stops a typo
ONCE = 500                  # ... and the most added in one go
SETS = ("stars", "hearts", "clovers", "spooky", "winter", "mine")
ANONYMOUS = "anonymous"     # has a star like anyone's, but can't win


class StarJar:
    """path: the file. rng: anything with .choice (the tests pass their own)."""

    def __init__(self, path, rng=None, clock=time.time):
        self.path = Path(path)
        self.rng, self.clock = rng or random.SystemRandom(), clock
        self.stars, self.cleared, self.winners, self.next = [], [], [], 1
        self.load()

    # ── the file ─────────────────────────────────────────────────────
    def load(self):
        try:
            d = json.loads(self.path.read_text("utf-8"))
            self.stars, self.cleared = list(d["stars"]), list(d.get("cleared") or [])
            self.winners = list(d.get("winners") or [])
            every = self.stars + [s for jar in self.cleared for s in jar["stars"]]
            self.next = max([int(d.get("next") or 1)] + [s["id"] + 1 for s in every])
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            self.stars, self.cleared, self.winners, self.next = [], [], [], 1
            log.warning("the star jar's file can't be read (%s), starting an empty one", e)
            try:                                # keep the old one: someone may be able to fix it
                os.replace(self.path, self.path.with_suffix(".bad"))
            except OSError:
                pass

    def save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"stars": self.stars, "cleared": self.cleared, "winners": self.winners, "next": self.next}), "utf-8")
            os.replace(tmp, self.path)
        except OSError as e:
            log.warning("couldn't save the star jar: %s", e)

    # ── whose stars ──────────────────────────────────────────────────
    @staticmethod
    def same(star, uid, login):
        """Twitch's id says it's them even after a name change; a star added by name has no id yet."""
        if uid and star["uid"]:
            return star["uid"] == uid
        return bool(login) and star["login"] == login

    def add(self, name, login="", uid="", tier=1, n=1):
        """n stars for one person. Returns the new ones."""
        login = (login or name).strip().lower()
        name, uid = (name or login).strip()[:40], str(uid or "")
        n = max(0, min(int(n), ONCE, MOST - len(self.stars)))
        if not login or not n:
            return []
        for s in self.stars:                    # their older stars take their id and the name they have now
            if self.same(s, uid, login):
                uid = uid or s["uid"]
                s.update({"uid": uid, "login": login, "name": name})
        new = []
        for _ in range(n):
            new.append({"id": self.next, "uid": uid, "login": login, "name": name,
                        "tier": tier if tier in (1, 2, 3) else 1, "at": int(self.clock())})
            self.next += 1
        self.stars += new
        self.save()
        return new

    def remove(self, login, n=1):
        """Take away someone's newest n stars. Returns how many went."""
        login = login.strip().lower()
        gone = {s["id"] for s in [s for s in self.stars if s["login"] == login][-max(0, int(n)):]} if n > 0 else set()
        if gone:
            self.stars = [s for s in self.stars if s["id"] not in gone]
            self.save()
        return len(gone)

    def count(self, login, uid=""):
        return sum(self.same(s, str(uid or ""), login.strip().lower()) for s in self.stars)

    def people(self):
        """Everyone with a star, most first; on a tie, whoever got there first."""
        out = {}
        for s in self.stars:
            p = out.setdefault(s["uid"] or s["login"], {"name": s["name"], "login": s["login"], "count": 0, "tiers": [0, 0, 0]})
            p["count"] += 1
            p["tiers"][s["tier"] - 1] += 1
        return sorted(out.values(), key=lambda p: -p["count"])

    # ── draw, empty, undo ────────────────────────────────────────────
    def draw(self):
        """One star out of the jar, each as likely as the next. None: nobody can win. The star stays in."""
        can = [s for s in self.stars if s["login"] != ANONYMOUS]
        if not can:
            return None
        star = self.rng.choice(can)
        win = {"star": star["id"], "name": star["name"], "login": star["login"], "count": self.count(star["login"], star["uid"]),
               "of": len(can), "at": int(self.clock())}
        self.winners = [win, *self.winners][:WINNERS]
        self.save()
        return win

    def clear(self):
        """Empty the jar, keeping a copy. Returns how many stars were in it."""
        n = len(self.stars)
        if n:
            self.cleared = [{"at": int(self.clock()), "stars": self.stars}, *self.cleared][:KEEP]
            self.stars = []
            self.save()
        return n

    def undo(self, at=None):
        """Put an emptied jar back (the last one, or the one emptied at `at`), with anything added since."""
        i = next((i for i, jar in enumerate(self.cleared) if at is None or jar["at"] == at), None)
        if i is None:
            return []
        back = self.cleared.pop(i)["stars"]
        self.stars = back + self.stars
        self.save()
        return back

    def snapshot(self):
        """What a page needs to show the jar: [id, name, tier] for each star."""
        return [[s["id"], s["name"], s["tier"]] for s in self.stars]


def read_lines(text):
    """The "add stars" box: a person a line, "Name 12" or "Name 12 3" (tier 3).
    Returns (list of (name, count, tier), list of lines it couldn't read)."""
    good, bad = [], []
    for line in str(text).splitlines():
        parts = line.replace(",", " ").replace(":", " ").replace("\t", " ").split()
        if not parts:
            continue
        name, nums = parts[0].lstrip("@"), parts[1:]
        ok = name.replace("_", "").isalnum() and len(name) <= 30 and len(nums) <= 2 and all(x.isdigit() for x in nums)
        n, tier = int(nums[0]) if ok and nums else 1, int(nums[1]) if ok and len(nums) > 1 else 1
        if ok and 1 <= n <= ONCE and tier in (1, 2, 3):
            good.append((name, n, tier))
        else:
            bad.append(line.strip()[:60])
    return good, bad


def active_set(base, schedule, md):
    """The icons for a day ("MM-DD"): the first dates that match, else the usual ones. Dates may wrap the new year."""
    for e in schedule:
        a, b = e["from"], e["to"]
        if (a <= md <= b) if a <= b else (md >= a or md <= b):
            return e["set"]
    return base
