"""Is Wrapped's data coming in? What can go wrong without anyone noticing, and how it's noticed:

    refused   Twitch won't send a kind of event, or stopped sending it
    changed   an event arrived without something we count (Twitch or TikTok changed their format)
    silent    something that comes in most streams hasn't for a while
    missing   Twitch's own follower list has someone we never heard about
    ours      not saving, no backup, the disk is nearly full

Only field names are ever kept about an event that looked wrong, never what was in it.
"""
import re

# What each kind of event must carry to be counted
NEEDS = {
    "stream.online": ["id", "started_at"],
    "channel.chat.message": ["chatter_user_id", "chatter_user_login", "message.text", "message.fragments", "badges"],
    "channel.chat.notification": ["notice_type"],
    "channel.follow": ["user_id", "user_login"],
    "channel.bits.use": ["user_id", "type", "bits"],
    "channel.hype_train.begin": ["level"],
    "channel.hype_train.end": ["level"],
    "channel.subscribe": ["user_id", "user_login", "is_gift"],
    "channel.subscription.end": ["user_id"],
    "channel.shoutout.create": ["to_broadcaster_user_login"],
    "channel.channel_points_custom_reward_redemption.add": ["id", "user_id", "status", "reward.id", "reward.title", "reward.cost"],
    "channel.channel_points_custom_reward_redemption.update": ["id", "status"],
    "channel.channel_points_automatic_reward_redemption.add": ["user_id", "reward.type"],
}
NOTICES = {"sub": ["sub.is_prime"], "resub": ["resub.cumulative_months", "resub.is_prime"], "sub_gift": ["sub_gift.recipient_user_id"],
           "community_sub_gift": ["community_sub_gift.total"], "raid": ["raid.user_id", "raid.viewer_count"],
           "watch_streak": ["watch_streak.streak_count"], "modiversary": ["modiversary.months"]}
# What the settings page calls them, and which events they come from
SIGNALS = {
    "streams": "Live, viewers and category", "chat": "Chat, emotes and badges", "chatters": "Who's in chat", "follows": "Follows", "subs": "Subs and resubs", "sublist": "Subscriber list",
    "gifts": "Gifted subs", "bits": "Bits", "rewards": "Channel point rewards", "raids": "Raids", "streaks": "Watch streaks", "hype": "Hype trains",
    "emotes": "7TV, BTTV and FFZ lists", "tt_chat": "TikTok chat", "tt_like": "TikTok likes", "tt_gift": "TikTok gifts", "tt_follow": "TikTok follows",
    "tt_sub": "TikTok subs", "tt_share": "TikTok shares",
}
FROM = {"stream.online": "streams", "channel.chat.message": "chat", "channel.follow": "follows", "channel.bits.use": "bits",
        "channel.subscribe": "subs", "channel.subscription.end": "subs"}
NOTICE_SIGNAL = {"sub": "subs", "resub": "subs", "sub_gift": "gifts", "community_sub_gift": "gifts", "raid": "raids", "watch_streak": "streaks"}
# Things worth noticing when they go quiet: metric -> (signal, name)
WATCHED = {"messages": "chat", "emotes": "chat", "commands": "chat", "watch_seconds": "chatters", "follows": "follows", "subs": "subs", "prime_subs": "subs", "resubs": "subs",
           "gifts": "gifts", "bits": "bits", "redemptions": "rewards", "raids": "raids", "watch_streak": "streaks", "peak_viewers": "streams", "sub_starts": "subs",
           "likes": "tt_like", "coins": "tt_gift", "shares": "tt_share"}
NAMES = {"messages": "chat messages", "emotes": "emotes", "commands": "chat commands", "watch_seconds": "who's in chat", "follows": "follows", "subs": "new subs",
         "prime_subs": "Prime subs", "resubs": "resubs", "gifts": "gifted subs", "bits": "bits", "redemptions": "channel point rewards", "raids": "raids", "sub_starts": "subscriptions starting",
         "watch_streak": "watch streaks", "peak_viewers": "viewer counts", "likes": "TikTok likes", "coins": "TikTok gifts", "shares": "TikTok shares"}
EVERY_STREAM = {"messages", "watch_seconds", "peak_viewers"}      # these never just have a slow day
SPARSE = {("messages", "tiktok")}       # ... except TikTok chat: a handful of messages a stream, so a silent one can be luck
BY_CHANCE = .00005         # a dry spell less likely than this isn't luck
LONG_ENOUGH = 20 * 60       # shorter streams say nothing about what's missing
KEEP_DAYS = 14              # how long something odd stays on the list after it last happened
LOW_DISK = 500 * 1024 * 1024


def signal_of(sub_type, ev):
    if sub_type == "channel.chat.notification":
        return NOTICE_SIGNAL.get(ev.get("notice_type"))
    if sub_type.startswith("channel.hype_train."):
        return "hype"
    if "channel_points" in sub_type:
        return "rewards"
    return FROM.get(sub_type)


def lacks(sub_type, ev):
    """The fields this event should have and doesn't."""
    need = list(NEEDS.get(sub_type, []))
    if sub_type == "channel.chat.notification" and not str(ev.get("notice_type")).startswith("shared_chat_"):
        need += NOTICES.get(ev.get("notice_type"), [])
        if ev.get("notice_type") in NOTICES and not ev.get("chatter_is_anonymous"):
            need.append("chatter_user_id")
    out = []
    for path in need:
        at = ev
        for part in path.split("."):
            at = at.get(part) if isinstance(at, dict) else None
        if at is None or (path.endswith("_id") and at == ""):
            out.append(path)
    if sub_type == "channel.chat.message" and not out:
        parts = ev["message"]["fragments"]
        if not isinstance(parts, list) or (ev["message"]["text"] and not parts):
            out.append("message.fragments")
        elif any(f.get("type") == "emote" and not (f.get("emote") or {}).get("id") for f in parts):
            out.append("message.fragments.emote.id")
    return out


def quiet(db):
    """What came in most streams and has stopped. [(metric, platform, how many streams ago it was last seen)]"""
    out = []
    for platform in ("twitch", "tiktok"):
        streams = [r[0] for r in db.execute("SELECT id FROM streams WHERE platform = ? AND ended IS NOT NULL AND ended - started >= ? ORDER BY started DESC LIMIT 60",
                                            (platform, LONG_ENOUGH))]
        if not streams:
            continue
        had = {}
        marks = ",".join("?" * len(streams))
        for stream, metric in db.execute(f"SELECT DISTINCT s.stream, m.name FROM totals t JOIN slots s ON s.id = t.slot JOIN things m ON m.id = t.metric "
                                         f"WHERE s.platform = ? AND s.stream IN ({marks}) AND t.n > 0", (platform, *streams)):
            had.setdefault(metric, set()).add(stream)
        for metric in WATCHED:
            seen = had.get(metric, set())
            dry = next((i for i, s in enumerate(streams) if s in seen), None)      # streams since it last came in
            if not dry:
                continue
            before = streams[dry:]
            usual = len(seen & set(before)) / (len(before) + 1)                    # how often it comes in, on the careful side
            if metric in EVERY_STREAM and (metric, platform) not in SPARSE:
                alarm = len(before) >= 3 and usual >= .7
            else:                         # how likely is a dry spell this long if nothing is wrong?
                alarm = dry >= 3 and len(before) >= 8 and (1 - usual) ** dry < BY_CHANCE
            if alarm:
                out.append((metric, platform, dry))
        if platform == "twitch" and ("messages", "twitch") not in [(m, p) for m, p, _ in out] and streams[0] not in had.get("messages", set()):
            peak = db.execute("SELECT max(n) FROM v_totals WHERE metric = 'peak_viewers' AND person = 0 AND stream = ?", (streams[0],)).fetchone()[0] or 0
            if peak >= 5:                                     # people were watching and not one message: no history needed
                out.append(("messages", "twitch", len(streams)))
    return out


def when(n, platform="twitch"):
    tt = "TikTok " if platform == "tiktok" else ""
    return f"the last {tt}stream" if n <= 1 else f"the last {n} {tt}streams"


def problems(rec, ctx, now, free=None):
    """Everything worth telling the streamer about: [{level, what, do, key}]. ctx: how the connections are doing."""
    out = []

    def add(level, what, do="", key=""):
        out.append({"level": level, "what": what, "do": do, "key": key})

    if rec.error:
        add("bad", rec.error)
        return out
    if not rec.on:
        return out
    if rec.trouble.get("save"):
        add("bad", rec.trouble["save"], "Check that the NAS isn't full and the config folder can be written to.")
    if rec.trouble.get("record"):
        add("bad", "Something came in that couldn't be recorded: " + rec.trouble["record"], "Report it: this is a bug in Vibe TV.")
    if free is not None and free < LOW_DISK:
        add("bad", f"Only {free // (1024 * 1024)} MB left on the disk", "Make some room on the NAS, or recording will stop.")
    twitch = ctx.get("twitch")
    if twitch != "live":
        if twitch in ("connecting", "starting"):
            add("warn", "Twitch is connecting")
        else:
            add("bad", "Twitch isn't connected, so Twitch isn't being counted" + (f" ({ctx['twitch_detail']})" if ctx.get("twitch_detail") else ""), "Connect it on the Setup tab.")
    else:
        lacking = [w for ok, w in ((ctx.get("chatters"), "viewers who don't talk"), (ctx.get("rewards"), "channel point rewards"), (ctx.get("subscribers"), "your subscriber list")) if not ok]
        if lacking:
            add("warn", "Not counted yet: " + " and ".join([", ".join(lacking[:-1]), lacking[-1]] if lacking[1:] else lacking), "On the Setup tab, disconnect Twitch and connect it again: it asks for the permission.")
        for sub_type, why in sorted((ctx.get("missing") or {}).items()):
            add("bad", f"Twitch won't send {sub_type} ({why})", "Update Vibe TV, or disconnect and connect Twitch again. If it stays, Twitch changed something: report it.")
        for sub_type, why in sorted((ctx.get("revoked") or {}).items()):
            add("bad", f"Twitch stopped sending {sub_type} ({why})", "Disconnect and connect Twitch again on the Setup tab.")
    if ctx.get("tiktok_on") and ctx.get("tiktok") == "error":
        add("bad", "TikTok LIVE has a problem: " + (ctx.get("tiktok_detail") or "?"), "If it stays, TikTok may have changed something. Re-pull Vibe TV to get the latest TikTok library.")
    for key, n, last, note in rec.db.execute("SELECT key, n, last, note FROM odd WHERE last > ? ORDER BY last DESC", (int(now) - KEEP_DAYS * 86400,)) if rec.db else []:
        if key.startswith("new:"):
            add("warn", f"Twitch sent a kind of notice Vibe TV doesn't know: {note}", "It isn't counted. Report it if it's something you'd want in your Wrapped.", key)
        elif key.startswith("sub:"):
            add("warn", f"{n} subscriber{'' if n == 1 else 's'} on Twitch's list never reached Vibe TV as a sub", "Expected if Vibe TV was off at the time, or if someone came back without announcing it.", key)
        elif key.startswith("follow:"):
            add("bad", f"{n} follow{'' if n == 1 else 's'} on Twitch's list never reached Vibe TV", "Expected if Vibe TV was off or restarting at the time, an update included. If it wasn't, report it.", key)
        else:
            add("bad", f"{key} arrived without {note} ({n} time{'' if n == 1 else 's'})", "Twitch or TikTok may have changed something. Update Vibe TV, and report it if it keeps happening.", key)
    for metric, platform, n in rec.silent:
        name = NAMES[metric] if platform != "tiktok" or "TikTok" in NAMES[metric] else "TikTok " + NAMES[metric]
        add("bad" if metric in EVERY_STREAM and (metric, platform) not in SPARSE else "warn", f"No {name} in {when(n, platform)}",
            "That's unusual for your channel. If you know there were some, report it." if metric != "watch_seconds" else "Disconnect and connect Twitch again on the Setup tab.")
    for what, why in rec.trouble.items():
        if what not in ("save", "record"):
            add("warn", why, "It's tried again by itself. Report it if it stays for a day.")
    stamps = [m[1] for f in rec.backup_files() for m in [re.match(r"wrapped-(\d{4}-\d\d-\d\d)\.db$", f.name)] if m]
    begun = int(rec.meta("started") or now) if rec.db else now
    if now - begun > 3 * 86400 and (not stamps or stamps[0] < rec.day_of(now - 2 * 86400)):
        add("bad", "No backup in the last two days", "Check that the NAS isn't full and the config folder can be written to.")
    return out
