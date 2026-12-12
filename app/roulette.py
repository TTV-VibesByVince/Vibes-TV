"""Roulette: a giveaway chat joins, decided by Vibe TV, shown on every screen.

A mod types !roulette [N] [prize], chat types !join while the timer runs, then
the reel spins and lands on a winner. Vibe TV picks the winner before the reel
moves and sends the same reel to every screen, so the stream overlay, a second
copy of it and the TV always agree, and a page that reloads mid-spin rejoins.

    idle -> lobby -> spin -> won -> (spin again for the next winner) -> done -> idle

This module is the game alone: who's in, who won, what each screen shows. The
server turns chat into calls here and does what a win sets off (MixItUp, the
voice, the lights, the curtain, the TV), through on_event.
"""
import random
import time

REEL = 64                   # pictures on the reel
LAND = 56                   # the one it stops on
SPIN = 7.0                  # seconds the reel turns
BIG_SPIN = 9.0              # ... for a big crowd
SHOW_WIN = 6.0              # seconds a winner is shown before the next spin
HOLD = 10.0                 # seconds the result stays up at the end
NOT_ENOUGH = 4.0            # seconds "not enough players" stays up
MAX_PLAYERS = 2000
MAX_WINNERS = 10
COLORS = ["#ff4d6d", "#4cc9f0", "#a855f7", "#f9c74f", "#43aa8b", "#f77f00", "#ff70a6", "#70d6ff", "#c77dff", "#90be6d"]


def color_for(name):
    return COLORS[sum(map(ord, name.lower())) % len(COLORS)]


def parse_start(rest):
    """'3 Steam keys' -> (3, '3 Steam keys'); 'Steam key' -> (1, 'Steam key'); '' -> (1, '')."""
    rest = " ".join((rest or "").split())[:80]
    first = rest.split(" ", 1)[0]
    n = int(first) if first.isdigit() and " " in rest else 1
    return max(1, min(MAX_WINNERS, n)), rest


class Roulette:
    """settings: the Settings object (roulette_* keys). on_event(kind, data):
    'changed' (screens need the new state), 'win', 'done', 'announce' (say it out loud)."""

    def __init__(self, settings, on_event=lambda kind, data: None, clock=time.time, rng=None):
        self.S, self.on_event, self.clock = settings, on_event, clock
        self.rng = rng or random.SystemRandom()
        self.recent = []            # keys of the last rounds' winners, newest first: [[key, ...], ...]
        self.reset(quiet=True)

    # ── the round ──
    def reset(self, quiet=False):
        self.phase = "idle"
        self.players = {}           # key -> person
        self.order = []             # keys, in the order they joined
        self.prize, self.needed, self.test = "", 1, False
        self.winners = []           # [{person, claimed, out, at, deadline}]
        self.spin = None
        self.until = 0              # when the current phase moves on
        self.warned = False         # "ten seconds left" said
        self.note = ""              # a line for the screens: "Not enough players"
        if not quiet:
            self.changed()

    def changed(self):
        self.on_event("changed", None)

    def start(self, rest="", test=False):
        """A new lobby (whatever was running stops)."""
        self.reset(quiet=True)
        self.needed, self.prize = parse_start(rest)
        self.test = test
        self.phase = "lobby"
        self.until = self.clock() + float(self.S["roulette_lobby"])
        self.changed()
        return True

    def join(self, person):
        """person: {key, name, avatar, color, platform, from}. Returns None if they're in, or why not."""
        if self.phase != "lobby":
            return "no lobby"
        key = person["key"]
        if key in self.players:
            return "already in"
        if any(key in r for r in self.recent[:int(self.S["roulette_skip"])]):
            return "won recently"
        if len(self.players) >= MAX_PLAYERS:
            return "full"
        self.players[key] = {**person, "color": person.get("color") or color_for(person["name"])}
        self.order.append(key)
        self.changed()
        return None

    def add_time(self, secs):
        if self.phase != "lobby":
            return False
        self.until = min(self.until + secs, self.clock() + 600)
        self.warned = self.until - self.clock() <= 10
        self.changed()
        return True

    def spin_now(self):
        if self.phase != "lobby":
            return False
        self.until = self.clock()
        return self.tick()

    def active(self):
        return [w for w in self.winners if not w["out"]]

    def big(self):
        n = int(self.S["roulette_big"])
        return bool(n) and len(self.players) >= n

    def _spin(self):
        """Pick the next winner, then build the reel that lands on them."""
        taken = {w["person"]["key"] for w in self.winners}
        pool = [k for k in self.order if k not in taken]
        if not pool:
            return self._finish()
        winner = self.rng.choice(pool)
        fill = pool if len(pool) > 1 else self.order
        reel = [winner if i == LAND else self.rng.choice(fill) for i in range(REEL)]
        secs = BIG_SPIN if self.big() else SPIN
        self.spin = {"reel": reel, "land": LAND, "seconds": secs, "at": self.clock(), "winner": winner,
                     "nth": len(self.active()) + 1, "jitter": round(self.rng.uniform(-0.35, 0.35), 3)}
        self.phase = "spin"
        self.until = self.clock() + secs + 0.7
        self.changed()

    def _won(self):
        p = self.players[self.spin["winner"]]
        claim = 0 if self.test else float(self.S["roulette_claim"])     # made-up players can't !claim
        self.winners.append({"person": p, "claimed": False, "out": False, "at": self.clock(),
                             "deadline": self.clock() + claim if claim else None, "nth": self.spin["nth"]})
        self.phase = "won"
        self.until = self.clock() + SHOW_WIN
        self.on_event("win", {"person": p, "nth": self.spin["nth"], "of": self.needed, "prize": self.prize, "test": self.test})
        self.changed()

    def _finish(self):
        self.phase = "done"
        self.until = self.clock() + HOLD
        keys = [w["person"]["key"] for w in self.active()]
        if keys and not self.test:
            self.recent = ([keys] + self.recent)[:10]
        self.on_event("done", {"winners": [dict(w) for w in self.active()], "prize": self.prize, "test": self.test})
        self.changed()

    def reroll(self):
        """The newest winner is out (didn't claim, or a mod says so): spin again without them."""
        live = self.active()
        if self.phase not in ("won", "done") or not live:
            return False
        live[-1]["out"] = True
        self._spin()
        return True

    def claim(self, key):
        for w in self.active():
            if w["person"]["key"] == key and not w["claimed"]:
                w["claimed"] = True
                self.changed()
                return True
        return False

    def waiting_claims(self):
        return [w for w in self.active() if w["deadline"] and not w["claimed"]]

    # ── time passing ──
    def tick(self):
        """Called a few times a second. Moves the round on when it's time."""
        now = self.clock()
        if self.phase == "lobby":
            left = self.until - now
            if not self.warned and 0 < left <= 10 and float(self.S["roulette_lobby"]) >= 15:
                self.warned = True
                self.on_event("announce", "Ten seconds left to join!")
            if left > 0:
                return False
            if len(self.players) < max(1, int(self.S["roulette_min"])):
                self.phase, self.note, self.until = "failed", "Not enough players", now + NOT_ENOUGH
                self.changed()
                return True
            self._spin()
            return True
        if self.phase == "spin" and now >= self.until:
            self._won()
            return True
        if self.phase in ("won", "done"):
            for w in self.waiting_claims():
                if now >= w["deadline"]:          # didn't claim in time: spin again without them
                    w["out"] = True
                    self.on_event("unclaimed", {"person": w["person"], "test": self.test})
                    if self.phase == "done":
                        self._spin()
                        return True
            if self.phase == "won" and now >= self.until:
                if len(self.active()) < self.needed:
                    self._spin()
                else:
                    self._finish()
                return True
            if self.phase == "done" and now >= self.until and not self.waiting_claims():
                self.reset()
                return True
        if self.phase == "failed" and now >= self.until:
            self.reset()
            return True
        return False

    # ── what the screens get ──
    def view(self, p):
        return {"name": p["name"], "avatar": p.get("avatar") or "", "color": p["color"], "platform": p["platform"], "from": p.get("from") or ""}

    def snapshot(self):
        now = self.clock()
        out = {"phase": self.phase, "prize": self.prize, "needed": self.needed, "count": len(self.players), "note": self.note,
               "left": round(max(0.0, self.until - now), 2), "total": float(self.S["roulette_lobby"]), "big": self.big(),
               "joined": [self.view(self.players[k]) for k in self.order[-7:]], "test": self.test,
               "winners": [{**self.view(w["person"]), "nth": w["nth"], "claimed": w["claimed"],
                            "claim_left": round(max(0.0, w["deadline"] - now), 1) if w["deadline"] and not w["claimed"] else None}
                           for w in self.active()]}
        if self.spin and self.phase in ("spin", "won", "done"):
            s = self.spin
            out["spin"] = {"reel": [self.view(self.players[k]) for k in s["reel"]], "land": s["land"], "seconds": s["seconds"],
                           "elapsed": round(now - s["at"], 2), "nth": s["nth"], "jitter": s["jitter"],
                           "winner": self.view(self.players[s["winner"]])}
        return out
