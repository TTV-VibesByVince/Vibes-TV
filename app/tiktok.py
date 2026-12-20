"""TikTok LIVE alerts for Vibe TV (optional, off by default).

Listens to your own TikTok LIVE with TikTokLive (https://github.com/isaackogan/TikTokLive),
an unofficial, open source Python library that reads the same live feed the
TikTok app shows. Follows, subscriptions and gifts become Vibe TV alerts and
go through the same queues and routing as the MixItUp ones. Follows, subs,
gifts and shares can also run a MixItUp command (mixitup.py).

TikTokLive isn't made or supported by TikTok, so it can break when TikTok
changes things. It's imported only when the feature is switched on, so the
rest of Vibe TV never depends on it.
"""
import asyncio
import collections
import logging
import statistics
import time

log = logging.getLogger("vibetv.tiktok")

RETRY_OFFLINE = 60          # seconds between "are you live yet?" checks
RETRY_ERROR = (15, 300)     # back-off after an error: first, longest
FOLLOW_MEMORY = 3600        # a re-follow within this many seconds isn't shown again
SHARE_MEMORY = 300          # one share per person in this many seconds runs a command


def first_url(image):
    """The first link of a TikTok image (avatar, gift picture), or ''."""
    urls = getattr(image, "url_list", None) or []
    return urls[0] if urls else ""


def person(user):
    """A TikTokLive user as the plain dict Vibe TV's alerts use."""
    handle = (getattr(user, "display_id", "") or getattr(user, "unique_id", "") or "").strip()
    name = (getattr(user, "nickname", "") or "").strip()
    return {"user": handle or name or "someone", "display": name or handle or "someone",
            "avatar": first_url(getattr(user, "avatar_thumb", None))}


class TikTokWatcher:
    """Keeps one connection to the streamer's TikTok LIVE while it's switched on.

    settings: the Settings object (reads tiktok_* keys).
    alert(ev): queues an alert dict; returns the screens it went to.
    chat(who, text): optional, called with each chat message (text to speech).
    stats: optional TikTokStats, for the like and gifter widgets.
    command(kind, who, **details): optional, called for follows, subs, gifts,
        shares and chat (it runs the MixItUp command chosen for them).
    seen, shared: optional, see below.
    """

    def __init__(self, settings, alert, chat=None, stats=None, command=None, record=None, liked=None, gifted=None, streak=None, seen=None, shared=None):
        self.seen = seen                # seen(kind, who): any sign of someone, joining included (welcomes, streaks, watch time)
        self.on_share = shared          # shared(who): someone shared the live (share moments)
        self.liked = liked
        self.streak = streak            # streak(who, name, image, coins_each, count, done=False): a combo, tap by tap
        self.gifted = gifted            # gifted(who, name, image, coins_each, count): a whole combo, once (gift effects)              # liked(who, before, after): one viewer's likes this live went from before to after
        self.record = record            # record(kind, who, **details): everything that happens (Wrapped)
        self.S = settings
        self.alert = alert
        self.chat_to = chat
        self.stats = stats
        self.command = command
        self.task = None
        self.config = None
        self.state, self.detail, self.since = "off", "", time.time()
        self.followed = {}
        self.shared = {}
        self.counts = {"follow": 0, "sub": 0, "gift": 0, "share": 0, "chat": 0}
        self.late = collections.deque(maxlen=9)     # seconds TikTok took with the last chat messages

    # ── what the settings page shows ──
    def set_state(self, state, detail=""):
        if (state, detail) != (self.state, self.detail):
            log.info("tiktok: %s%s", state, f" ({detail})" if detail else "")
        self.state, self.detail, self.since = state, detail, time.time()
        if self.stats:
            self.stats.set_live(state == "live")

    def status(self):
        return {"state": self.state, "detail": self.detail, "username": self.S["tiktok_username"],
                "since": int(self.since), "counts": dict(self.counts),
                "late": round(statistics.median(self.late), 1) if self.late else None}

    # ── start / stop when the settings change ──
    def reconfigure(self):
        cfg = (bool(self.S["tiktok_enabled"]), self.S["tiktok_username"].lower(), self.S["tiktok_sign_key"])
        running = self.task is not None and not self.task.done()
        if cfg == self.config and (running or not cfg[0]):
            return
        self.config = cfg
        if running:
            self.task.cancel()
        self.task = None
        enabled, username, key = cfg
        if not enabled:
            self.set_state("off")
        elif not username:
            self.set_state("error", "Enter your TikTok username")
        else:
            self.task = asyncio.create_task(self.run(username, key))

    async def stop(self):
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except BaseException:
                pass
        self.task = None

    # ── the connection loop ──
    async def run(self, username, key):
        try:
            from TikTokLive import TikTokLiveClient
            from TikTokLive.client.errors import UserOfflineError
            from TikTokLive.client.web.web_settings import WebDefaults
            from TikTokLive.events import (CommentEvent, FollowEvent, GiftEvent, LikeEvent, RoomUserSeqEvent,
                                           SubNotifyEvent)
        except ImportError:
            self.set_state("error", "The TikTokLive library isn't installed in this image")
            return
        # an optional key for the signing service TikTokLive uses (eulerstream.com)
        WebDefaults.tiktok_sign_api_key = key or None
        wait = RETRY_ERROR[0]
        while True:
            client = TikTokLiveClient(unique_id=username)

            @client.on(FollowEvent)
            async def _follow(e):
                self.follow(person(e.user))

            @client.on(CommentEvent)
            async def _chat(e):
                self.time_chat(getattr(getattr(e, "common", None), "create_time", 0))
                self.chat(person(e.user), getattr(e, "comment", "") or getattr(e, "content", "") or "")

            @client.on(SubNotifyEvent)
            async def _sub(e):
                self.subscribe(person(e.user), getattr(e, "sub_month", 0) or 0)

            @client.on(GiftEvent)
            async def _gift(e):
                g = e.gift
                streakable = bool(g and getattr(g, "type", 0) == 1)
                self.gift(person(e.user), getattr(g, "name", "") or "Gift", first_url(getattr(g, "image", None)),
                          getattr(g, "diamond_count", 0) or 0, getattr(e, "repeat_count", 1) or 1,
                          streaking=streakable and not getattr(e, "repeat_end", 0))

            @client.on(LikeEvent)
            async def _like(e):
                self.like(person(e.user), getattr(e, "like_count", 0) or getattr(e, "count", 0),
                          getattr(e, "total_like_count", 0) or getattr(e, "total", 0))

            try:                                    # shares: only for commands, they have no alert
                from TikTokLive.events import ShareEvent

                @client.on(ShareEvent)
                async def _share(e):
                    self.share(person(e.user))
            except ImportError:
                pass

            try:                                    # who comes in (TikTok never says who leaves)
                from TikTokLive.events import JoinEvent

                @client.on(JoinEvent)
                async def _join(e):
                    if int(getattr(e, "action", 1) or 1) == 1:
                        self.join(person(e.user))
            except ImportError:
                pass

            @client.on(RoomUserSeqEvent)
            async def _viewers(e):
                if self.stats:
                    self.stats.viewers(getattr(e, "viewer_count", 0) or getattr(e, "total_user", 0))

            try:
                self.set_state("connecting", "@" + username)
                loop = await client.start(fetch_live_check=True)
                if self.stats:
                    self.stats.new_live(getattr(client, "room_id", None))
                self.set_state("live", "@" + username)
                wait = RETRY_ERROR[0]
                await loop
                self.set_state("waiting", "Stream ended. Checking again every minute")
                await asyncio.sleep(RETRY_OFFLINE)
            except asyncio.CancelledError:
                raise
            except UserOfflineError:
                self.set_state("waiting", f"@{username} isn't live. Checking every minute")
                await asyncio.sleep(RETRY_OFFLINE)
            except Exception as e:
                self.set_state("error", f"{type(e).__name__}: {e}"[:200] + f" · retrying in {wait}s")
                await asyncio.sleep(wait)
                wait = min(wait * 2, RETRY_ERROR[1])
            finally:
                try:
                    await client.disconnect()
                except Exception:
                    pass

    # ── events, as plain values (the tests call these directly) ──
    def follow(self, who):
        now = time.monotonic()
        key = who["user"].lower()
        if now - self.followed.get(key, -FOLLOW_MEMORY) < FOLLOW_MEMORY:
            return None                     # follow / unfollow / follow spam
        self.followed = {k: t for k, t in self.followed.items() if now - t < FOLLOW_MEMORY}
        self.followed[key] = now
        self.counts["follow"] += 1
        self.note("follow", who)
        self.run_command("follow", who)
        return self.alert({"type": "follow", "platform": "tiktok", **who, "clip": False})

    def like(self, who, count, total=None):
        self.note("like", who, count=count)
        if self.stats:
            before, after = self.stats.like(who, count, total)
            if self.liked and after > before:
                try:
                    self.liked(who, before, after)
                except Exception as e:                  # a like moment must never stop the likes counting
                    log.warning("tiktok: like moment failed: %s", e)

    def time_chat(self, sent):
        """How long TikTok took to hand over the latest chat messages (their own
        timestamp, in milliseconds), so a slow TikTok shows in Settings."""
        late = time.time() - (sent or 0) / 1000
        if sent and -60 < late < 600:           # no time, or one that makes no sense
            self.late.append(max(0.0, late))

    def chat(self, who, text):
        self.counts["chat"] += 1
        self.note("chat", who, text=text)
        self.run_command("chat", who, text=text)      # !blue and the like (text to speech skips them)
        if self.chat_to and text.strip():
            return self.chat_to(who, text)
        return None

    def subscribe(self, who, months=0):
        self.counts["sub"] += 1
        self.note("sub", who, months=months or 1)
        self.run_command("sub", who, months=months or 1)
        kind = "resub" if months and months > 1 else "sub"
        return self.alert({"type": kind, "platform": "tiktok", **who, "clip": False,
                           "tier": None, "months": months if kind == "resub" else None, "message": ""})

    def gift(self, who, name, image, coins_each, count=1, streaking=False):
        """A combo (tapping the same gift again and again) arrives as one
        event per tap while streaking; only the last one is shown, with the total."""
        if streaking:
            self.tell_streak(who, name, image, coins_each, count)
            return None
        self.tell_streak(who, name, image, coins_each, count, done=True)
        coins = max(0, int(coins_each)) * max(1, int(count))
        if self.stats:
            self.stats.gift(who, coins)     # every gift counts for top gifters, even small ones
        self.note("gift", who, gift=str(name)[:40], count=max(1, int(count)), coins=coins)
        self.run_command("gift", who, gift=str(name)[:40], count=max(1, int(count)), coins=coins)
        if self.gifted:
            try:
                self.gifted(who, str(name)[:40], image, coins_each, max(1, int(count)))
            except Exception as e:                  # an effect must never stop the alert
                log.warning("tiktok: gift effect failed: %s", e)
        if coins < self.S["tiktok_min_coins"]:
            return None
        self.counts["gift"] += 1
        return self.alert({"type": "tiktok_gift", "platform": "tiktok", **who, "clip": False,
                           "gift": {"name": str(name)[:40], "image": image}, "count": max(1, int(count)),
                           "coins": coins})

    def tell_streak(self, who, name, image, coins_each, count, done=False):
        if self.streak:
            try:
                self.streak(who, str(name)[:40], image, coins_each, max(1, int(count)), done=done)
            except Exception as e:                  # a counter must never stop the alert
                log.warning("tiktok: streak counter failed: %s", e)

    def share(self, who):
        """Someone shared the live. No alert; it can run a MixItUp command (once per person every few minutes)."""
        now = time.monotonic()
        key = who["user"].lower()
        if now - self.shared.get(key, -SHARE_MEMORY) < SHARE_MEMORY:
            return None
        self.shared = {k: t for k, t in self.shared.items() if now - t < SHARE_MEMORY}
        self.shared[key] = now
        self.counts["share"] += 1
        self.note("share", who)
        if self.on_share:
            try:
                self.on_share(who)
            except Exception as e:                  # a share moment must never stop the command
                log.warning("tiktok: share moment failed: %s", e)
        return self.run_command("share", who)

    def join(self, who):
        self.tell_seen("join", who)

    def note(self, kind, who, **details):
        if self.record:
            self.record(kind, who, **details)
        self.tell_seen(kind, who)

    def tell_seen(self, kind, who):
        if self.seen:
            try:
                self.seen(kind, who)
            except Exception as e:                  # a welcome must never stop an alert
                log.warning("tiktok: viewer: %s", e)

    def run_command(self, kind, who, **details):
        if self.command:
            try:
                return self.command(kind, who, **details)
            except Exception:                 # a command must never stop the alert
                log.exception("tiktok: %s command", kind)
        return None
