"""Vibe TV - plays a looping logo on a TV and shows shoutout / raid cards and
Twitch clips when MixItUp sends web requests.

MixItUp URLs (unchanged since 1.0):
  /shoutout/<user>   ?avatar= &display= &game= &clip=0|1 &sound=0|1
  /raid/<user>       same, plus &viewers=N
  /message?text=...  &from=
  /logo              clear the queue and go back to the logo
  /reload            reload every TV page
  /status            JSON status
Added in 1.2:
  /follow/<user>             ?avatar= &display=      "Thanks for the follow"
  /gift/<gifter>?to=<user>   one gifted sub; gifts from the same person that
                             arrive close together are shown as one screen
  /giftbomb/<gifter>?count=N a mass gift (recipients from /gift calls join it)
Added in 1.3:
  /sub/<user>                ?tier=1|2|3|prime       new subscriber card
  /resub/<user>?months=N     &tier= &message=        resub card with the month count
  /bits/<user>?amount=N      &message=               cheer card, gems rain down
  /welcome/<user>            first-time chatter: a small corner pop-up (not queued)
  /hypetrain/start|progress|end  ?level= &progress= &goal= (or &percent=)
                             a progress bar along the bottom of the TV
Added in 1.4:
  /sub/<user>?tier=2 (or /sub/<user>/tier2), same for /resub: tier 2 and 3
                             get bigger animations
  /streak/<user>?count=N     watch streak    &message=
  /modiversary/<user>?years=N (or &months=N) mod anniversary, with swords
  /gigantify/<user>?emote=<emote ID, name or image link>[&name=]   a giant emote
TV page: /  or  /tv  (?mode=lite or ?mode=full to override)   Settings: /admin
"""

import asyncio
import base64
import collections
import hmac
import io
import json
import logging
import os
import random
import re
import shutil
import sqlite3
import time
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

import aiohttp
from aiohttp import web
from PIL import Image

from brb import BRB, GAMES as BRB_GAMES, MODES as BRB_MODES
from brb_banks import DEFAULT_POLLS, DEFAULT_TRIVIA, DEFAULT_TYPING
import vibesmas
import mixitup
import wrapped
import roulette as rl_game
import starjar
from tiktok import TikTokWatcher
from guests import Guests
from session import SECTIONS as CREDIT_SECTIONS, Session
from tiktok_stats import TikTokStats
from viewers import Viewers, duration, key_of
from twitch_live import TwitchLive
from tts import VOICE_RE, Speaker

VERSION = "3.7.2"

BASE = Path(__file__).parent
STATIC = BASE / "static"
MEDIA = Path(os.getenv("MEDIA_DIR", "/media"))
CACHE = Path(os.getenv("CACHE_DIR", "/cache"))
CONFIG = Path(os.getenv("CONFIG_DIR", "/config"))
PORT = int(os.getenv("PORT", "8777"))
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")

USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{1,25}$")
EMOTE_ID_RE = re.compile(r"^(emotesv2_[0-9a-f]{8,}|\d{1,12})$")
# "default" = animated when the emote is animated, otherwise the still image
EMOTE_CDN = "https://static-cdn.jtvnw.net/emoticons/v2/{id}/default/dark/3.0"
# a Twitch emote image link (any size or theme): its ID, to use the biggest size
EMOTE_LINK_RE = re.compile(r"^https://static-cdn\.jtvnw\.net/emoticons/v[12]/([A-Za-z0-9_]+)/")
# a URL value MixItUp didn't fill in: "<emote ID or name>" or "$emoteurl" left as text
PLACEHOLDER_RE = re.compile(r"^\s*(<[^<>]*>|\$[a-z]+)\s*$")
HEX_RE = re.compile(r"^[0-9a-fA-F]{6}$")
VIDEO_EXT = {".mp4", ".webm", ".mov", ".m4v"}
LIKE_PLACES = ("left", "center", "right")
LIKE_QUEUE_MAX = 5           # like moments waiting their turn; more than that at once are skipped
CARDS_MAX = 12              # small cards waiting (welcome backs and shares beyond this are skipped)
WELCOMES_MAX = 60           # big welcomes waiting
CARD_SECONDS = {"back": 4.0, "share": 4.0, "streak": 5.0, "watch": 7.0}
WATCH_AGAIN = 20            # seconds before the same person's !watchtime answers again
LOYAL = (3, 5, 10, 15, 25, 50, 75, 100)     # lives in a row that get a card, then every 50
GOALS_MAX = 12
GOAL_DOES = ("none", "confetti", "lights", "video", "roulette", "command")
LIKE_FADE = 0.7            # seconds the like card takes to fade out
LIKE_GAP = 0.6               # seconds between two moments (like moments, gift videos)
GIFT_TIERS = (("small", 1), ("medium", 100), ("big", 1000), ("legendary", 10000))     # by the combo's total coins
GIFT_FX = ("none", "hearts", "confetti", "rain", "video")
GIFT_FX_DEFAULT = {"small": {"fx": "hearts"}, "medium": {"fx": "confetti"}, "big": {"fx": "rain"},
                   "legendary": {"fx": "rain", "lights": True}}
GIFT_FAVS_MAX = 40
GIFT_VIDEOS_MAX = 30        # gift videos waiting (never skipped below this: someone paid for them)
GIFT_LIGHTS_GAP = 4.0       # seconds: the lights don't flicker through a flood of gifts
GIFT_LIGHTS_SECONDS = 3.0
GOAL_LIGHTS_SECONDS = 1.4
STREAK_GAP = 0.15           # seconds: a fast combo updates the counter at most this often
STREAKS = {}                # (user, gift) -> when its counter last went out
GIFTS_SEEN_MAX = 400
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
AUDIO_EXT = {".mp3", ".ogg", ".wav", ".m4a"}        # your own sounds for the stars
MAX_UPLOAD = 1024 * 1024 * 1024  # 1 GB

log = logging.getLogger("vibe-tv")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def _env_num(name, default):
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return float(default)


# ── Settings ─────────────────────────────────────────────────────────────
# Environment variables give the starting values (so an existing compose file
# keeps working); anything saved on the /admin page wins after that.

# chat bots that have a mod badge but aren't mods: left out of the credits
# unless taken off the list in Settings > Credits
KNOWN_BOTS = ["streamelements", "nightbot", "streamlabs", "moobot", "fossabot", "wizebot", "sery_bot"]


def credits_ignored(raw):
    """The names in Settings > Credits > Never put these in the credits."""
    return {w.lstrip("@").lower() for w in re.split(r"[,\s]+", raw or "") if w.lstrip("@")}


SCHEMA = {
    # key: (type, default)
    "logo":                 (str,   ""),          # file in media/, "" = logo.mp4/.webm/.mov
    "logo_fit":             (str,   "cover"),     # cover | contain
    "card_seconds":         (float, _env_num("CARD_SECONDS", 8)),
    "raid_seconds":         (float, _env_num("RAID_SECONDS", 12)),
    "message_seconds":      (float, _env_num("MESSAGE_SECONDS", 10)),
    "follow_seconds":       (float, _env_num("FOLLOW_SECONDS", 6)),
    "gift_seconds":         (float, _env_num("GIFT_SECONDS", 10)),
    "sub_seconds":          (float, _env_num("SUB_SECONDS", 8)),      # subs and resubs
    "bits_seconds":         (float, _env_num("BITS_SECONDS", 8)),
    "welcome_seconds":      (float, _env_num("WELCOME_SECONDS", 7)),
    "streak_seconds":       (float, _env_num("STREAK_SECONDS", 8)),
    "modiversary_seconds":  (float, _env_num("MODIVERSARY_SECONDS", 9)),
    "gigantify_seconds":    (float, _env_num("GIGANTIFY_SECONDS", 7)),
    "texts":                (dict,  {}),          # event text overrides, see TEXT_DEFAULTS
    "colors":               (dict,  {}),          # event -> "auto" | "theme" | "#rrggbb"
    "theme":                (str,   "default"),   # see THEMES
    "theme_schedule":       (list,  []),          # [{"theme", "from": "MM-DD", "to": "MM-DD"}]
    "tv_mode":              (str,   os.getenv("TV_MODE", "auto")),   # auto | full | lite
    "max_clip_seconds":     (float, _env_num("MAX_CLIP_SECONDS", 30)),
    "clips":                (bool,  os.getenv("CLIPS", "1") == "1"),
    "clip_sound":           (bool,  os.getenv("CLIP_SOUND", "0") == "1"),
    "twitch_client_id":     (str,   os.getenv("TWITCH_CLIENT_ID", "")),
    "twitch_client_secret": (str,   os.getenv("TWITCH_CLIENT_SECRET", "")),
    "twitch_channel":       (str,   os.getenv("TWITCH_CHANNEL", "")),   # your channel: finds its emotes by name
    "govee_color_url":      (str,   os.getenv("GOVEE_COLOR_URL", "")),
    "govee_raid_url":       (str,   os.getenv("GOVEE_RAID_URL", "")),
    "govee_tier2_url":      (str,   os.getenv("GOVEE_TIER2_URL", "")),  # blank = card colour URL
    "govee_tier3_url":      (str,   os.getenv("GOVEE_TIER3_URL", "")),
    "govee_reset_url":      (str,   os.getenv("GOVEE_RESET_URL", "")),
    "lights_overlay":       (bool,  True),        # alerts that only play on the stream overlay set the lights too
    # Stream overlay (/overlay): where each alert plays, and how the overlay looks
    "routes":               (dict,  {}),          # event -> "tv" | "overlay" | "both", see ROUTE_DEFAULTS
    "overlay_position":     (str,   "bottom-left"),
    "overlay_scale":        (float, 1.0),
    "overlay_opacity":      (float, 0.85),        # the alert panel's background
    "overlay_seconds":      (float, 6.0),         # how long each overlay alert stays up
    "overlay_clips":        (bool,  False),       # clips also play on the overlay (off: no double audio)
    "overlay_sizes":        (dict,  {}),          # event -> "compact" | "centre" | "full", see SIZE_DEFAULTS
    "overlay_tall_top":     (float, 10.0),        # a vertical canvas: % kept clear at the top (TikTok's name bar)
    "overlay_tall_bottom":  (float, 30.0),        # ... and at the bottom (TikTok's chat and buttons)
    "overlay_darken":       (float, 0.5),         # how dark the stream gets behind full-screen alerts (0 = not at all)
    # TikTok LIVE (optional): follows, subs and gifts from your own live, via TikTokLive
    "tiktok_enabled":       (bool,  os.getenv("TIKTOK_ENABLED", "0") == "1"),
    "tiktok_username":      (str,   os.getenv("TIKTOK_USERNAME", "")),
    "tiktok_sign_key":      (str,   os.getenv("TIKTOK_SIGN_KEY", "")),   # optional eulerstream.com key
    "tiktok_min_coins":     (float, 1.0),         # smaller gifts (in coins, combo total) aren't shown
    # MixItUp commands for TikTok events (mixitup.py)
    "mixitup_url":          (str,   ""),          # MixItUp's Developer API as the NAS sees it, e.g. http://<PC>:8912
    "tiktok_commands":      (dict,  {}),          # follow / sub / gift / share -> MixItUp command id
    "tiktok_command_gift_coins": (float, 1.0),    # smaller gifts (coins, combo total) don't run the gift command
    "tiktok_chat_commands": (list,  []),          # [{"trigger": "blue", "id": command id, "cooldown": seconds, "label", "show"}]
    # the commands overlay (/tiktok/commands)
    "tiktok_cmds_style":    (str,   "panel"),     # panel | ribbon
    "tiktok_cmds_name":     (str,   ""),          # the Twitch name on it ("" = none)
    "tiktok_cmds_lines":    (str,   ""),          # your own lines, "Follow = Lightshow", one a line
    "tiktok_cmds_per":      (float, 3.0),         # how many at a time (panel)
    "tiktok_cmds_seconds":  (float, 3.0),         # each command's turn
    "tiktok_cmds_lightning": (bool, True),        # lightning around the first of your own lines
    "tiktok_cmds_lightning_seconds": (float, 5.0),
    "tiktok_cmds_rainbow":  (bool,  False),
    "tiktok_cmds_scale":    (float, 1.0),
    "tiktok_cmds_opacity":  (float, 0.58),
    "tiktok_cmds_hide_offline": (bool, False),
    # Text to speech (optional): TikTok chat and /tts read aloud with Edge voices
    "tts_enabled":          (bool,  False),
    "tts_tiktok_chat":      (bool,  True),        # read TikTok LIVE chat (when TikTok is on too)
    "tts_voice":            (str,   "en-US-EmmaMultilingualNeural"),
    "tts_rate":             (float, 0.0),         # speed, percent faster (+) or slower (-)
    "tts_volume":           (float, 1.0),         # 0 to 1, on the overlay / TV
    "tts_format":           (str,   "{name} says {message}"),
    "tts_max_chars":        (float, 150.0),       # longer messages are cut
    "tts_cooldown":         (float, 15.0),        # seconds before the same person is read again
    "tts_max_age":          (float, 20.0),        # seconds a chat message may wait to be read; then it's skipped
    "tts_blocked":          (str,   ""),          # words (comma or line separated): messages with them aren't read
    "tts_show_text":        (bool,  True),        # show what's being read on the overlay
    # TikTok widgets (/tiktok/likes, /likers, /gifters, /combined)
    "tiktok_widget_count":  (float, 5.0),         # people on the top likers / top gifters lists
    "tiktok_widget_layout": (str,   "column"),    # column | row
    "tiktok_widget_scale":  (float, 1.0),
    "tiktok_widget_opacity": (float, 0.85),
    "tiktok_like_goal":     (float, 0.0),         # 0 = no goal bar
    "tiktok_widget_hide_offline": (bool, True),   # hide the widgets while you're not live on TikTok
    # Like moments (3.0): one TikTok viewer reaches so many likes in a live
    "tiktok_like_moment_on": (bool, False),
    "tiktok_like_moment_at": (float, 100.0),      # likes from one viewer, once per live
    "tiktok_like_moment_video": (str, ""),        # a video in media/
    "tiktok_like_moment_key": (bool, True),       # take out the green screen
    "tiktok_like_moment_volume": (float, 0.6),
    "tiktok_like_moment_place": (str, "center"),  # left | center | right
    "tiktok_like_moment_name": (bool, True),      # their picture and name on top
    "tiktok_like_moment_reveal": (float, 0.0),    # seconds into the video their name shows (0 = all the way through)
    "tiktok_like_moment_hold": (float, 0.0),      # ... and for how long (0 = until the video ends)
    # Gift effects (3.0): what each TikTok gift sets off, by coins, with favourites on top
    "tiktok_gift_fx_on":    (bool,  False),
    "tiktok_gift_fx":       (dict,  {}),          # {"tiers": {small|medium|big|legendary: effect}, "favs": [{"gift", ...effect}]}
    "tiktok_gift_fx_volume": (float, 0.6),
    "tiktok_gift_fx_place": (str,   "center"),    # where videos play: left | center | right
    "tiktok_gift_streak_on": (bool, True),        # a live ×count while someone's tapping a combo
    # goals, shares, welcomes, loyalty streaks and !watchtime (3.1)
    "tiktok_goals":         (dict,  {}),          # {"likes": [{"at", "do", "text", "video", "key", "prize", "command"}], "shares": [...]}
    "tiktok_goal_volume":   (float, 0.6),         # a goal's video
    "tiktok_share_on":      (bool,  False),       # a card when someone shares the live
    "viewers_on":           (bool,  False),       # keep a list of who came to each Twitch stream (only for you)
    "tiktok_curtain_follow": (bool, False),       # TikTok follows: their picture on the Govee curtain
    "tiktok_curtain_sub":   (bool,  False),
    "tiktok_curtain_gift":  (bool,  False),       # gifts big enough for an alert (tiktok_min_coins)
    "tiktok_curtain_url":   (str,   ""),          # like roulette_curtain_url; empty = the same address
    "tiktok_cards_place":   (str,   "bottom"),    # the small cards: shares, welcome back, streaks, watch time
    "tiktok_cards_colors":  (bool,  True),        # a different colour for each card (off: one per kind)
    "tiktok_overlay_scale": (float, 1.0),         # /tiktok/overlay, the TikTok cards' own page
    "tiktok_overlay_top":   (float, 10.0),        # % kept clear at the top (TikTok's name bar)
    "tiktok_overlay_bottom": (float, 30.0),       # ... and at the bottom (TikTok's chat and buttons)
    "tiktok_welcome_new":   (bool,  False),       # a big card the first time ever someone chats
    "tiktok_welcome_back":  (bool,  False),       # a small one when a regular comes in
    "tiktok_welcome_away":  (bool,  False),       # a big one for someone who's been away
    "tiktok_welcome_lives": (float, 3.0),         # a regular: came to at least this many lives before
    "tiktok_welcome_days":  (float, 30.0),        # been away: at least this many days
    "tiktok_welcome_learn": (float, 3.0),         # lives it learns from before anyone's called new
    "tiktok_streaks_on":    (bool,  False),       # a card at 3, 5, 10, 25... lives in a row
    "tiktok_streak_grace":  (bool,  True),        # one missed live is forgiven
    "tiktok_watch_on":      (bool,  False),       # !watchtime
    "tiktok_watch_command": (str,   "!watchtime"),
    "tiktok_watch_hours":   (float, 0.0),         # hours needed to play with you, shown on the card (0 = not shown)
    "tiktok_gift_streak_place": (str, "left"),    # left | right: the side the counters stack on
    # End credits (/credits)
    "credits_title":        (str,   "Thanks for watching!"),
    "credits_end":          (str,   "See you next stream!"),
    "credits_sections":     (dict,  {}),          # section -> false to leave it out (all on by default)
    "credits_speed":        (float, 1.0),
    "credits_show_logo":    (bool,  True),        # your logo on the end card
    "credits_background":   (str,   "dark"),      # see CREDITS_BACKGROUNDS
    "credits_start":        (str,   "open"),      # open: when the source appears | play: only on /credits/play
    "credits_finish":       (str,   "fade"),      # fade: fade away (see-through) | hold: stay on the end card | loop
    "credits_effects":      (dict,  {}),          # section -> false to turn its animation off (all on by default)
    "credits_source":       (str,   "alerts"),    # alerts: from the alerts MixItUp sends | twitch: straight from Twitch (needs Connect Twitch)
    "credits_auto_reset":   (bool,  True),        # with Twitch connected: a new list when you go live
    "credits_ignore":       (str,   ", ".join(KNOWN_BOTS)),   # never in the credits (bots); comma or line separated
    "alert_sources":        (dict,  {}),          # alert -> "twitch" to play it straight from Twitch (default: MixItUp)
    # Be right back: games for chat while you're away (see brb.py)
    "brb_name":             (str,   ""),          # how the screen says your name ("" = your Twitch name)
    "brb_minutes":          (int,   10),          # "Back in 10:00", unless /brb/start?minutes= says otherwise
    "brb_games":            (dict,  {}),          # game -> false to leave it out (all on by default)
    "brb_mode":             (str,   "vote"),      # vote: chat picks each game | turns: one after another | one: the first game only
    "brb_paint_minutes":    (int,   3),
    "brb_arcade_minutes":   (int,   3),           # Plinko, coin pusher, boss fight, piñata, sumo, tower stack
    "brb_poll_seconds":     (int,   35),
    "brb_recap_seconds":    (int,   45),          # how long "Welcome back" stays up
    "brb_tv":               (bool,  True),        # also on the TV (it's always at /brb for OBS)
    "brb_trivia":           (str,   DEFAULT_TRIVIA),
    "brb_polls":            (str,   DEFAULT_POLLS),
    "brb_typing":           (str,   DEFAULT_TYPING),
    # Vibesmas: alerts as a holiday train, and a video on the TV when a hype train starts (see vibesmas.py)
    "vibesmas":             (str,   "auto"),      # auto: between the dates below | on | off
    "vibesmas_from":        (str,   "11-25"),     # MM-DD
    "vibesmas_to":          (str,   "12-31"),
    "vibesmas_tv":          (bool,  True),        # the train on the TV
    "vibesmas_overlay":     (bool,  True),        # and on the OBS overlay
    "vibesmas_direction":   (str,   "ltr"),       # ltr: left to right | rtl
    "vibesmas_sound":       (bool,  True),        # whistle, bell and chuffs
    "vibesmas_hype_video":  (str,   ""),          # a video in media/ for the TV when a hype train starts ("" = none)
    "vibesmas_hype_overlay_video": (str, ""),     # a see-through video (keyed .webm) for the stream overlay ("" = none)
    "vibesmas_hype_volume": (float, 0.5),
    "wrapped_on":           (bool,  False),       # record the year for Wrapped (wrapped.py)
    # Roulette: a giveaway chat joins (roulette.py), on the stream overlay
    "roulette_on":          (bool,  False),       # listen for the commands
    "roulette_start":       (str,   "!roulette"), # mods: !roulette [N] [prize], !roulette now, !roulette +30
    "roulette_join":        (str,   "!join"),
    "roulette_lobby":       (float, 60.0),        # seconds to join
    "roulette_min":         (float, 1.0),         # fewer players than this: no spin
    "roulette_claim":       (float, 60.0),        # seconds a winner has to type !claim (0 = no claiming)
    "roulette_skip":        (float, 1.0),         # rounds a winner sits out after winning
    "roulette_followers":   (bool,  False),       # Twitch: only followers can join
    "roulette_follow_days": (float, 0.0),         # ... who've followed at least this many days
    "roulette_shared":      (bool,  True),        # people in a shared chat's other channel can join
    "roulette_voice":       (bool,  True),        # "Ten seconds left", "And the winner is…" (Vibe TV's voice)
    "roulette_sound":       (bool,  True),        # ticks and a chime, on the overlay
    "roulette_big":         (float, 25.0),        # this many players or more: the gold spin (0 = never)
    "roulette_tv":          (bool,  True),        # the winner on the TV
    "roulette_lights":      (bool,  True),        # the lights flash the winner's colour
    "roulette_curtain_url": (str,   ""),          # Govee curtain picture, e.g. http://<pc>:8765/gif/avatar?url={avatar}&seconds=20
    "roulette_command":     (str,   ""),          # a MixItUp command to run on each win
    "roulette_scale":       (float, 1.0),
    # Stars: one for every sub (starjar.py), on the stream overlay
    "starjar_on":           (bool,  False),       # count the subs and listen for the commands
    "starjar_overlay":      (bool,  True),        # on the stream overlay (off: only on /stars, its own source)
    "starjar_tiktok":       (bool,  False),       # TikTok subscribers get a star too
    "starjar_secs":         (float, 6.0),         # how long the stars stay up after a sub or !showstars
    "starjar_always":       (bool,  False),       # ... or never leave
    "starjar_style":        (str,   "full"),      # full | both (dark inside, bright edge) | hollow
    "starjar_aura":         (float, 1.0),         # the ribbons around a Tier 3 star (0 = none)
    "starjar_names":        (bool,  True),
    "starjar_icons":        (str,   "stars"),     # starjar.SETS, when no dates below match
    "starjar_schedule":     (list,  [{"set": "hearts", "from": "02-01", "to": "02-29"}, {"set": "clovers", "from": "03-01", "to": "03-31"},
                                     {"set": "spooky", "from": "10-01", "to": "10-31"}, {"set": "winter", "from": "12-01", "to": "12-31"}]),
    "starjar_mine":         (list,  []),          # your own icons: pictures in the media folder
    "starjar_sound":        (bool,  True),
    "starjar_volume":       (float, 60.0),
    "starjar_riser":        (str,   ""),          # your own sounds, in the media folder (empty = Vibe TV's)
    "starjar_fanfare":      (str,   ""),
    "starjar_command":      (str,   ""),          # a MixItUp command to run on each win
}
SECRET_KEYS = {"twitch_client_secret", "tiktok_sign_key"}
TIKTOK_USER_RE = re.compile(r"^[A-Za-z0-9._]{2,24}$")
LIMITS = {"card_seconds": (2, 60), "raid_seconds": (4, 60),
          "message_seconds": (2, 60), "max_clip_seconds": (5, 60),
          "follow_seconds": (2, 60), "gift_seconds": (4, 60),
          "sub_seconds": (3, 60), "bits_seconds": (3, 60), "welcome_seconds": (2, 30),
          "streak_seconds": (3, 60), "modiversary_seconds": (4, 60), "gigantify_seconds": (3, 60),
          "overlay_scale": (0.5, 2), "overlay_opacity": (0.2, 1), "overlay_seconds": (2, 30), "overlay_darken": (0, 0.9),
          "overlay_tall_top": (0, 30), "overlay_tall_bottom": (0, 50),
          "tiktok_overlay_scale": (0.5, 2), "tiktok_overlay_top": (0, 30), "tiktok_overlay_bottom": (0, 50),
          "tiktok_cmds_per": (1, 8), "tiktok_cmds_seconds": (1.5, 60), "tiktok_cmds_lightning_seconds": (2, 120), "tiktok_cmds_scale": (0.5, 3),
          "tiktok_cmds_opacity": (0, 1),
          "roulette_lobby": (10, 600), "roulette_min": (1, 100), "roulette_claim": (0, 600), "roulette_skip": (0, 10),
          "roulette_follow_days": (0, 365), "roulette_big": (0, 1000), "roulette_scale": (0.4, 2.5),
          "starjar_secs": (3, 60), "starjar_aura": (0, 2), "starjar_volume": (0, 100),
          "tiktok_min_coins": (0, 1000000), "tiktok_command_gift_coins": (0, 1000000),
          "tts_rate": (-50, 100), "tts_volume": (0, 1), "tts_max_chars": (20, 300), "tts_cooldown": (0, 600), "tts_max_age": (5, 120),
          "tiktok_widget_count": (1, 10), "tiktok_widget_scale": (0.5, 2), "tiktok_widget_opacity": (0.2, 1),
          "tiktok_like_goal": (0, 1000000000), "credits_speed": (0.3, 3),
          "tiktok_goal_volume": (0, 1), "tiktok_welcome_lives": (1, 50), "tiktok_welcome_days": (1, 365), "tiktok_welcome_learn": (0, 20),
          "tiktok_watch_hours": (0, 1000),
          "tiktok_like_moment_at": (10, 1000000), "tiktok_like_moment_volume": (0, 1),
          "tiktok_like_moment_reveal": (0, 60), "tiktok_like_moment_hold": (0, 15), "tiktok_gift_fx_volume": (0, 1),
          "brb_minutes": (1, 120), "brb_paint_minutes": (1, 10), "brb_arcade_minutes": (1, 10), "brb_poll_seconds": (15, 60), "brb_recap_seconds": (10, 300),
          "vibesmas_hype_volume": (0, 1)}
TIER_EXTRA_SECONDS = {2: 2.0, 3: 4.0}   # bigger subs stay up a little longer
REQUEST_LOG_SIZE = 30
GIFT_WINDOW = 3.0       # seconds of quiet before a batch of gifts is shown
GIFT_MAX_WAIT = 12.0    # never hold a batch longer than this
MAX_QUEUE = 25          # follows are dropped beyond this (follow-bot floods)
HYPE_TIMEOUT = 360      # hide the hype bar if no update arrives for this long

# ── Words on screen ──────────────────────────────────────────────────────
# Every line can be changed on the settings page. {placeholders} are filled
# in; text in [square brackets] only shows when its placeholders have values.
TEXT_DEFAULTS = {
    "shoutout.kicker":  "GO FOLLOW",
    "shoutout.sub":     "[Last seen playing {game}]",
    "raid.title":       "RAID!",
    "raid.sub":         "is raiding[ from {game}] with",
    "raid.label":       "RAIDERS",
    "follow.title":     "THANKS FOR THE FOLLOW!",
    "gift.title":       "GIFTED {count} SUBS",
    "gift.title_one":   "GIFTED A SUB",
    "gift.to":          "to",
    "sub.title":        "THANKS FOR SUBSCRIBING!",
    "sub.sub":          "[{tier} sub]",
    "resub.title":      "{months} MONTHS!",
    "resub.sub":        "Thanks for resubscribing[ · {tier}]",
    "sub.tier2_banner": "TIER 2",
    "sub.tier3_banner": "TIER 3",
    "bits.title":       "{amount} BITS!",
    "bits.sub":         "Thanks for the cheer",
    "welcome.title":    "Welcome!",
    "welcome.sub":      "First time in chat",
    "hype.title":       "HYPE TRAIN",
    "hype.start":       "HYPE TRAIN!",
    "hype.levelup":     "LEVEL {level}!",
    "hype.end":         "HYPE TRAIN COMPLETE · LEVEL {level}",
    "streak.title":     "{count}-STREAM STREAK!",
    "streak.sub":       "Thanks for being here, stream after stream",
    "modiversary.title": "{duration} OF MODDING",
    "modiversary.sub":  "Thank you for keeping the peace",
    "gigantify.caption": "{name} gigantified[ {emote}]",
    "tiktok_gift.title": "[{count}× ]{gift}!",
    "tiktok_gift.sub":  "Thanks for the gift[ · {coins} coins]",
}
COLOR_EVENTS = ["shoutout", "raid", "follow", "gift", "sub", "resub", "bits", "streak", "modiversary",
                "gigantify", "welcome", "hype", "message", "tiktok_gift"]
COLOR_DEFAULTS = {e: "auto" for e in COLOR_EVENTS} | {"hype": "theme", "message": "theme",
                                                      "modiversary": "#00ad03"}   # Twitch's mod green

# ── Themes ───────────────────────────────────────────────────────────────
# accent: used when an event's colour is "theme" (and when an avatar has no
# usable colour). confetti / warp: particle colours. float: the shape that
# drifts up on follow and sub screens.
THEMES = {
    "default":   {"name": "Vibe (default)", "accent": "#9146ff", "float": "heart",
                  "float_colors": ["#ff2a6d", "#ff6fa8", "#ffffff"],
                  "confetti": ["#ff3b3b", "#ff9f1c", "#ffe14d", "#3ddc84", "#3ba7ff", "#9146ff"],
                  "warp": ["#ffffff", "#ff2a6d", "#05d9e8"]},
    "halloween": {"name": "Halloween", "accent": "#ff7a00", "float": "bat",
                  "float_colors": ["#8e44ff", "#ff7a00", "#b28dff"],
                  "confetti": ["#ff7a00", "#ffb000", "#8e44ff", "#39ff14", "#ffffff"],
                  "warp": ["#ff7a00", "#8e44ff", "#39ff14"]},
    "holidays":  {"name": "Winter holidays", "accent": "#e3263c", "float": "snow",
                  "float_colors": ["#ffffff", "#cfe9ff", "#a8d8ff"],
                  "confetti": ["#e3263c", "#1fa64a", "#ffffff", "#ffd34d", "#9fd8ff"],
                  "warp": ["#ffffff", "#e3263c", "#1fa64a"]},
    "valentine": {"name": "Valentine's", "accent": "#ff2a6d", "float": "heart",
                  "float_colors": ["#ff2a6d", "#ff8fb1", "#ffffff"],
                  "confetti": ["#ff2a6d", "#ff8fb1", "#ffffff", "#c9184a", "#ffd6e0"],
                  "warp": ["#ffffff", "#ff8fb1", "#ff2a6d"]},
    "stpatricks": {"name": "St Patrick's", "accent": "#20c05c", "float": "clover",
                   "float_colors": ["#20c05c", "#7cf29c", "#ffd34d"],
                   "confetti": ["#20c05c", "#7cf29c", "#ffd34d", "#ffffff", "#0b8a3a"],
                   "warp": ["#ffffff", "#7cf29c", "#ffd34d"]},
}
# ── Screens: the TV and the stream overlay each have their own queue ─────
CREDITS_BACKGROUNDS = ("dark", "starfield", "neon", "aurora", "logo", "clear")
# sections with an animation of their own (swords for the mods, gems for cheers...)
CREDIT_EFFECTS = ["mods", "vips", "raiders", "subs", "resubs", "gifts", "cheers", "streaks", "follows",
                  "first_chatters", "hype", "stats"]
# the alerts that come straight from Twitch when the credits are filled from Twitch
# (first-time chatters still come from MixItUp: Twitch doesn't say who's new)
TWITCH_CREDIT_KINDS = {"follow", "sub", "resub", "gift", "bits", "raid", "streak", "gigantify"}
# alerts that can play straight from Twitch instead of from MixItUp's requests
SOURCE_EVENTS = ["shoutout", "raid", "follow", "sub", "gift", "bits", "streak", "modiversary", "gigantify", "hype"]
SOURCE_KEY = {"resub": "sub", "gift_bomb": "gift", "gift": "gift"}
# the MixItUp URLs behind each of them
SOURCE_PATHS = {"/shoutout/": "shoutout", "/raid/": "raid", "/follow/": "follow", "/sub/": "sub", "/resub/": "sub",
                "/gift/": "gift", "/giftbomb/": "gift", "/bits/": "bits", "/streak/": "streak",
                "/modiversary/": "modiversary", "/gigantify/": "gigantify", "/hypetrain": "hype"}


def from_twitch(kind):
    """Does this alert play straight from Twitch?"""
    return S["alert_sources"].get(SOURCE_KEY.get(kind, kind)) == "twitch"
SCREENS = ("tv", "overlay")
TIKTOK_OVERLAY = "tiktok_overlay"           # /tiktok/overlay: everything that's only for a TikTok LIVE (3.3)
WIDGET_SCREENS = ("tiktok", TIKTOK_OVERLAY, "credits", "brb", "roulette", "starjar")      # pages that listen but have no alert queue
# Where each kind of alert plays. Subs and resubs share "sub".
ROUTE_EVENTS = ["shoutout", "raid", "follow", "sub", "bits", "gift", "streak", "modiversary",
                "gigantify", "message", "welcome", "hype", "tiktok_gift", "tts"]
ROUTE_DEFAULTS = {e: "both" for e in ROUTE_EVENTS} | {"gigantify": "tv", "tts": "overlay"}
ROUTE_CHOICES = ("tv", "overlay", "both")
# How big each alert is on the stream overlay: a small card in the corner, a
# bigger card in the middle, or the TV's full-screen animation over the game.
SIZE_EVENTS = ["shoutout", "raid", "follow", "sub", "bits", "gift", "streak", "modiversary",
               "gigantify", "message", "tiktok_gift"]
SIZE_DEFAULTS = {e: "compact" for e in SIZE_EVENTS} | {"raid": "full"}
SIZE_CHOICES = ("compact", "centre", "full")
OVERLAY_POSITIONS = ("top-left", "top-right", "bottom-left", "bottom-right", "bottom-center")


def route_key(kind):
    return "sub" if kind == "resub" else kind


def overlay_size(kind):
    """compact, centre or full: how an alert looks on the stream overlay."""
    k = route_key(kind)
    return S["overlay_sizes"].get(k, SIZE_DEFAULTS.get(k, "compact"))


def destinations(kind, override=None):
    """The screens an alert goes to: the URL's ?screen= if given, otherwise
    the setting for that kind of alert."""
    choice = override if override in ROUTE_CHOICES else \
        S["routes"].get(route_key(kind), ROUTE_DEFAULTS.get(route_key(kind), "both"))
    return list(SCREENS) if choice == "both" else [choice]


MMDD_RE = re.compile(r"^(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def _check_dict(key, val):
    """Validate the dict / list settings; returns (clean value, error)."""
    if key == "texts":
        if not isinstance(val, dict):
            return None, "texts: must be an object"
        out = {}
        for k, v in val.items():
            if k not in TEXT_DEFAULTS:
                continue
            v = str(v).strip()[:120]
            if v and v != TEXT_DEFAULTS[k]:
                out[k] = v                      # blank = back to the default
        return out, None
    if key == "colors":
        if not isinstance(val, dict):
            return None, "colors: must be an object"
        out = {}
        for k, v in val.items():
            v = str(v).strip().lower()
            if k not in COLOR_EVENTS:
                continue
            if v not in ("auto", "theme") and not COLOR_RE.match(v):
                return None, f"colors.{k}: auto, theme or a #rrggbb colour"
            if v != COLOR_DEFAULTS[k]:
                out[k] = v
        return out, None
    if key == "routes":
        if not isinstance(val, dict):
            return None, "routes: must be an object"
        out = {}
        for k, v in val.items():
            v = str(v).strip().lower()
            if k not in ROUTE_EVENTS:
                continue
            if v not in ROUTE_CHOICES:
                return None, f"routes.{k}: tv, overlay or both"
            if v != ROUTE_DEFAULTS[k]:
                out[k] = v
        return out, None
    if key == "alert_sources":
        if not isinstance(val, dict):
            return None, "alert_sources: must be an object"
        bad = [k for k, v in val.items() if k in SOURCE_EVENTS and v not in ("twitch", "mixitup")]
        if bad:
            return None, f"alert_sources.{bad[0]}: twitch or mixitup"
        return {k: "twitch" for k, v in val.items() if k in SOURCE_EVENTS and v == "twitch"}, None
    if key == "tiktok_chat_commands":
        return mixitup.check_chat_commands(val)
    if key == "tiktok_commands":
        if not isinstance(val, dict):
            return None, "tiktok_commands: must be an object"
        for k, v in val.items():
            if k in mixitup.KINDS and v and not (isinstance(v, str) and mixitup.ID_RE.match(v)):
                return None, f"tiktok_commands.{k}: a MixItUp command id"
        return {k: v for k, v in val.items() if k in mixitup.KINDS and v}, None
    if key == "tiktok_goals":
        return clean_goals(val)
    if key == "tiktok_gift_fx":
        return clean_gift_fx(val)
    if key == "brb_games":
        if not isinstance(val, dict):
            return None, "brb_games: must be an object"
        return {k: False for k, v in val.items() if k in ["guess"] + BRB_GAMES and v is False}, None
    if key in ("credits_sections", "credits_effects"):
        if not isinstance(val, dict):
            return None, f"{key}: must be an object"
        known = CREDIT_SECTIONS if key == "credits_sections" else CREDIT_EFFECTS
        return {k: False for k, v in val.items() if k in known and v is False}, None
    if key == "overlay_sizes":
        if not isinstance(val, dict):
            return None, "overlay_sizes: must be an object"
        out = {}
        for k, v in val.items():
            v = str(v).strip().lower().replace("center", "centre")
            if k not in SIZE_EVENTS:
                continue
            if v not in SIZE_CHOICES:
                return None, f"overlay_sizes.{k}: compact, centre or full"
            if v != SIZE_DEFAULTS[k]:
                out[k] = v
        return out, None
    if key == "theme_schedule":
        if not isinstance(val, list) or len(val) > 24:
            return None, "theme_schedule: a list of up to 24 entries"
        out = []
        for i, e in enumerate(val, 1):
            if not isinstance(e, dict):
                return None, f"theme_schedule #{i}: bad entry"
            t, a, b = e.get("theme"), str(e.get("from", "")), str(e.get("to", ""))
            if t not in THEMES or not MMDD_RE.match(a) or not MMDD_RE.match(b):
                return None, f"theme_schedule #{i}: needs a theme and dates as MM-DD"
            out.append({"theme": t, "from": a, "to": b})
        return out, None
    if key == "starjar_schedule":
        if not isinstance(val, list) or len(val) > 24:
            return None, "starjar_schedule: a list of up to 24 entries"
        out = []
        for i, e in enumerate(val, 1):
            e = e if isinstance(e, dict) else {}
            icons, a, b = e.get("set"), str(e.get("from", "")), str(e.get("to", ""))
            if icons not in starjar.SETS or not MMDD_RE.match(a) or not MMDD_RE.match(b):
                return None, f"starjar_schedule #{i}: needs icons and dates as MM-DD"
            out.append({"set": icons, "from": a, "to": b})
        return out, None
    if key == "starjar_mine":
        if not isinstance(val, list) or len(val) > 8:
            return None, "starjar_mine: up to 8 pictures"
        return [str(v) for v in val if media_path(str(v)) and Path(str(v)).suffix.lower() in IMAGE_EXT], None     # a deleted one just goes
    return None, f"{key}: unsupported"


class Settings:
    def __init__(self, path):
        self.path = path
        self.data = {k: d for k, (_, d) in SCHEMA.items()}
        try:
            saved = json.loads(path.read_text("utf-8"))
            self.data.update({k: v for k, v in saved.items() if k in SCHEMA})
            self.data["tiktok_cards_place"] = str(self.data["tiktok_cards_place"]).split("-")[0]     # a corner, before 3.3
        except FileNotFoundError:
            pass
        except Exception as e:
            log.warning("settings file unreadable, using defaults: %s", e)

    def __getitem__(self, key):
        return self.data[key]

    def public(self):
        out = {k: v for k, v in self.data.items() if k not in SECRET_KEYS}
        out["twitch_client_secret_set"] = bool(self.data["twitch_client_secret"])
        out["tiktok_sign_key_set"] = bool(self.data["tiktok_sign_key"])
        return out

    def update(self, changes):
        """Validate and apply; returns a list of problems (empty = saved)."""
        clean, errors = {}, []
        for key, val in changes.items():
            if key not in SCHEMA:
                continue
            kind = SCHEMA[key][0]
            if key in SECRET_KEYS and val in (None, ""):
                continue                        # blank = keep the saved secret
            if kind in (dict, list):
                val, err = _check_dict(key, val)
                if err:
                    errors.append(err)
                else:
                    clean[key] = val
                continue
            try:
                if kind is bool:
                    val = val if isinstance(val, bool) else str(val).lower() in ("1", "true", "yes", "on")
                elif kind in (float, int):
                    val = kind(float(val))
                    lo, hi = LIMITS.get(key, (0, 3600))
                    if not lo <= val <= hi:
                        raise ValueError(f"must be between {lo} and {hi}")
                else:
                    val = str(val).strip()
            except (TypeError, ValueError) as e:
                errors.append(f"{key}: {e}")
                continue
            if key == "logo_fit" and val not in ("cover", "contain"):
                errors.append("logo_fit: cover or contain")
                continue
            if key == "tv_mode" and val not in ("auto", "full", "lite"):
                errors.append("tv_mode: auto, full or lite")
                continue
            if key == "overlay_position" and val not in OVERLAY_POSITIONS:
                errors.append(f"{key}: " + ", ".join(OVERLAY_POSITIONS))
                continue
            if key == "tiktok_cards_place":
                if val not in ("top", "bottom") + tuple(OVERLAY_POSITIONS):
                    errors.append("tiktok_cards_place: top or bottom")
                    continue
                val = clean[key] = val.split("-")[0]        # a corner, in a backup from before 3.3
            if key == "theme" and val not in THEMES:
                errors.append("theme: unknown theme")
                continue
            if key == "logo" and val and not (media_path(val) and Path(val).suffix.lower() not in AUDIO_EXT):
                errors.append("logo: no such file in the media folder")
                continue
            if key.startswith("govee_") and val and not val.startswith(("http://", "https://")):
                errors.append(f"{key}: must start with http://")
                continue
            if key == "tiktok_widget_layout" and val not in ("column", "row"):
                errors.append("tiktok_widget_layout: column or row")
                continue
            if key == "credits_background" and val not in CREDITS_BACKGROUNDS:
                errors.append("credits_background: " + ", ".join(CREDITS_BACKGROUNDS))
                continue
            if key == "credits_source" and val not in ("alerts", "twitch"):
                errors.append("credits_source: alerts or twitch")
                continue
            if key == "credits_start" and val not in ("open", "play"):
                errors.append("credits_start: open or play")
                continue
            if key == "credits_finish" and val not in ("fade", "hold", "loop"):
                errors.append("credits_finish: fade, hold or loop")
                continue
            if key == "credits_ignore" and len(val) > 4000:
                errors.append("credits_ignore: too long")
                continue
            if key == "vibesmas" and val not in ("auto", "on", "off"):
                errors.append("vibesmas: auto, on or off")
                continue
            if key in ("vibesmas_from", "vibesmas_to") and not vibesmas.DATE_RE.match(val):
                errors.append(f"{key}: a date as MM-DD, like 12-01")
                continue
            if key == "vibesmas_direction" and val not in ("ltr", "rtl"):
                errors.append("vibesmas_direction: ltr or rtl")
                continue
            if key == "tiktok_gift_streak_place" and val not in ("left", "right"):
                errors.append("tiktok_gift_streak_place: left or right")
            if key in ("tiktok_like_moment_place", "tiktok_gift_fx_place") and val not in LIKE_PLACES:
                errors.append(f"{key}: left, center or right")
                continue
            if key in ("vibesmas_hype_video", "vibesmas_hype_overlay_video", "tiktok_like_moment_video") and val and                     not (media_path(val) and Path(val).suffix.lower() in VIDEO_EXT):
                errors.append(f"{key}: pick a video from the media folder")
                continue
            if key == "brb_mode" and val not in BRB_MODES:
                errors.append("brb_mode: vote, turns or one")
                continue
            if key in ("brb_trivia", "brb_polls", "brb_typing") and len(val) > 30000:
                errors.append(f"{key}: too long")
                continue
            if key == "brb_name" and len(val) > 40:
                errors.append("brb_name: 40 characters at most")
                continue
            if key in ("credits_title", "credits_end") and len(val) > 80:
                errors.append(f"{key}: 80 characters at most")
                continue
            if key == "tts_voice" and not val:
                continue                        # voices not loaded on the page yet: keep the saved one
            if key == "tts_voice" and not VOICE_RE.match(val):
                errors.append("tts_voice: pick a voice from the list")
                continue
            if key == "tts_format" and ("{message}" not in val or len(val) > 120):
                errors.append("tts_format: must include {message} (120 characters at most)")
                continue
            if key == "tts_blocked" and len(val) > 4000:
                errors.append("tts_blocked: too long")
                continue
            if key == "tiktok_cmds_style" and val not in ("panel", "ribbon"):
                errors.append("tiktok_cmds_style: panel or ribbon")
                continue
            if (key == "tiktok_cmds_name" and len(val) > 40) or (key == "tiktok_cmds_lines" and len(val) > 1000):
                errors.append(f"{key}: too long")
                continue
            if key in ("roulette_start", "roulette_join", "tiktok_watch_command") and not re.fullmatch(r"![a-z0-9_]{1,30}", val.lower()):
                errors.append(f"{key}: a word starting with !, like !join")
                continue
            if key == "starjar_style" and val not in ("full", "both", "hollow"):
                errors.append("starjar_style: full, both or hollow")
                continue
            if key == "starjar_icons" and val not in starjar.SETS:
                errors.append("starjar_icons: " + ", ".join(starjar.SETS))
                continue
            if key in ("starjar_riser", "starjar_fanfare") and val and not (media_path(val) and Path(val).suffix.lower() in AUDIO_EXT):
                errors.append(f"{key}: pick a sound you uploaded")
                continue
            if key == "starjar_command" and val and not mixitup.ID_RE.match(val):
                errors.append("starjar_command: pick a MixItUp command")
                continue
            if key == "roulette_command" and val and not mixitup.ID_RE.match(val):
                errors.append("roulette_command: pick a MixItUp command")
                continue
            if key in ("roulette_curtain_url", "tiktok_curtain_url"):
                val = val.strip().replace("$tiktokavatar", "{avatar}")          # MixItUp's name for it
            if key in ("roulette_curtain_url", "tiktok_curtain_url") and val and not (re.match(r"https?://[^\s]+$", val) and "{avatar}" in val):
                errors.append(f"{key}: an address with {{avatar}} in it")
                continue
            if key == "mixitup_url" and val and not mixitup.URL_RE.match(val.strip()):
                errors.append("mixitup_url: an address like http://192.168.1.20:8912")
                continue
            if key == "tiktok_username":
                val = val.lstrip("@").strip()
                if val and not TIKTOK_USER_RE.match(val):
                    errors.append("tiktok_username: letters, numbers, . and _ only")
                    continue
            if key in SECRET_KEYS and val == "-":
                val = ""                        # "-" clears it
            clean[key] = val
        if errors:
            return errors
        self.data.update(clean)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2), "utf-8")
        os.replace(tmp, self.path)
        return []


S = Settings(CONFIG / "settings.json")


def media_path(name):
    """A file directly inside the media folder, or None. Blocks ../ tricks."""
    if not name or "/" in name or "\\" in name or name.startswith("."):
        return None
    p = MEDIA / name
    if p.suffix.lower() not in VIDEO_EXT | IMAGE_EXT | AUDIO_EXT or not p.is_file():
        return None
    return p


def logo_info():
    name = S["logo"] if media_path(S["logo"]) else ""
    if not name:
        for cand in ("logo.mp4", "logo.webm", "logo.mov"):
            if (MEDIA / cand).exists():
                name = cand
                break
    common = {"logo_fit": S["logo_fit"], "tv_mode": S["tv_mode"], "theme": theme_info()}
    if not name:
        return {"logo": "", "logo_kind": "", **common}
    kind = "image" if Path(name).suffix.lower() in IMAGE_EXT else "video"
    return {"logo": f"/media/{name}", "logo_kind": kind, **common}


def logo_url():
    return logo_info()["logo"]


def overlay_info():
    return {"position": S["overlay_position"], "scale": S["overlay_scale"],
            "opacity": S["overlay_opacity"], "seconds": S["overlay_seconds"], "darken": S["overlay_darken"],
            "tall_top": S["overlay_tall_top"], "tall_bottom": S["overlay_tall_bottom"]}


def tiktok_overlay_info():
    return {"scale": S["tiktok_overlay_scale"], "opacity": S["overlay_opacity"],
            "tall_top": S["tiktok_overlay_top"], "tall_bottom": S["tiktok_overlay_bottom"]}


def screen_info():
    """Sent to every screen on connect and whenever these settings change.
    The TV uses the logo part; the overlay uses the overlay part."""
    return {**logo_info(), "overlay": overlay_info(), "tiktok_overlay": tiktok_overlay_info(), "widgets": widget_info(), "commands": commands_info(),
            "credits": credits_info(),
            "vibesmas": vibesmas_info()}


def vibesmas_on():
    return vibesmas.active(S)


def vibesmas_info():
    return {"on": vibesmas_on(), "tv": S["vibesmas_tv"], "overlay": S["vibesmas_overlay"],
            "dir": S["vibesmas_direction"], "sound": S["vibesmas_sound"]}


def hype_video(screen="tv"):
    """The hype train video for a screen, if one is chosen and on disk: its address and length."""
    p = media_path(S["vibesmas_hype_video" if screen == "tv" else "vibesmas_hype_overlay_video"])
    if not p or p.suffix.lower() not in VIDEO_EXT:
        return None
    secs = vibesmas.video_seconds(p) or 9
    return {"src": f"/media/{p.name}", "seconds": min(30.0, secs), "volume": S["vibesmas_hype_volume"]}


def commands_info():
    """What the /tiktok/commands overlay shows (words only, no MixItUp ids)."""
    return {"style": S["tiktok_cmds_style"], "name": S["tiktok_cmds_name"], "lines": mixitup.overlay_lines(S["tiktok_cmds_lines"]),
            "lightning": S["tiktok_cmds_lightning"], "lightning_seconds": S["tiktok_cmds_lightning_seconds"],
            "rainbow": S["tiktok_cmds_rainbow"], "per": int(S["tiktok_cmds_per"]), "seconds": S["tiktok_cmds_seconds"],
            "scale": S["tiktok_cmds_scale"], "opacity": S["tiktok_cmds_opacity"],
            "hide_offline": S["tiktok_cmds_hide_offline"],
            "commands": [{"left": "!" + r["trigger"], "right": r.get("label", ""), "color": r.get("color", "")}
                         for r in S["tiktok_chat_commands"] if r.get("show", True)]}


def widget_info():
    return {"count": int(S["tiktok_widget_count"]), "layout": S["tiktok_widget_layout"],
            "scale": S["tiktok_widget_scale"], "opacity": S["tiktok_widget_opacity"],
            "goal": int(S["tiktok_like_goal"]), "hide_offline": S["tiktok_widget_hide_offline"]}


def credits_info():
    return {"title": S["credits_title"], "end": S["credits_end"], "speed": S["credits_speed"], "logo": S["credits_show_logo"],
            "background": S["credits_background"], "start": S["credits_start"], "finish": S["credits_finish"],
            "sections": [k for k in CREDIT_SECTIONS if S["credits_sections"].get(k, True)],
            "effects": [k for k in CREDIT_EFFECTS if S["credits_effects"].get(k, True)]}


def active_theme_id(today=None):
    """The scheduled theme for today (first match wins), else the chosen one.
    Ranges may wrap the new year, e.g. 12-15 to 01-05."""
    md = time.strftime("%m-%d", today or time.localtime())
    for e in S["theme_schedule"]:
        a, b = e["from"], e["to"]
        if (a <= md <= b) if a <= b else (md >= a or md <= b):
            return e["theme"]
    return S["theme"] if S["theme"] in THEMES else "default"


def theme_info():
    tid = active_theme_id()
    return {"id": tid, **THEMES[tid]}


def text_for(key, **values):
    """Fill one on-screen line: {placeholders}, and [optional parts] that only
    show when every placeholder inside them has a value."""
    tpl = S["texts"].get(key) or TEXT_DEFAULTS[key]
    vals = {k: ("" if v is None else str(v)) for k, v in values.items()}

    def fill(s):
        return re.sub(r"\{(\w+)\}", lambda m: vals.get(m.group(1), ""), s)

    def optional(m):
        part = m.group(1)
        names = re.findall(r"\{(\w+)\}", part)
        return fill(part) if all(vals.get(n) for n in names) else ""

    return re.sub(r"\s{2,}", " ", fill(re.sub(r"\[([^\[\]]*)\]", optional, tpl))).strip()


def event_color(kind, avatar_hex):
    """6-digit hex (no #) for an event: the avatar's colour, the theme's, or
    a fixed one, as set on the settings page."""
    mode = S["colors"].get(kind, COLOR_DEFAULTS.get(kind, "auto"))
    theme_hex = theme_info()["accent"].lstrip("#")
    if mode == "theme":
        return theme_hex
    if mode.startswith("#"):
        return mode.lstrip("#")
    return avatar_hex or theme_hex


TIERS = {"1": "Tier 1", "1000": "Tier 1", "2": "Tier 2", "2000": "Tier 2",
         "3": "Tier 3", "3000": "Tier 3", "prime": "Prime"}
TIER_LEVEL = {"Tier 1": 1, "Prime": 1, "Tier 2": 2, "Tier 3": 3}


def duration_text(years=None, months=None):
    """2 YEARS, 1 YEAR, 18 MONTHS, 1 MONTH."""
    if years:
        return f"{years} YEAR" + ("S" if years != 1 else "")
    if months:
        if months % 12 == 0:
            return duration_text(years=months // 12)
        return f"{months} MONTH" + ("S" if months != 1 else "")
    return ""


# ── Twitch ───────────────────────────────────────────────────────────────

class Twitch:
    def __init__(self, session):
        self.session = session
        self.token = None
        self.token_expires = 0
        self.token_for = None

    @property
    def enabled(self):
        return bool(S["twitch_client_id"] and S["twitch_client_secret"])

    async def _token(self):
        creds = (S["twitch_client_id"], S["twitch_client_secret"])
        if self.token and self.token_for == creds and time.time() < self.token_expires - 60:
            return self.token
        async with self.session.post(
            "https://id.twitch.tv/oauth2/token",
            params={"client_id": creds[0], "client_secret": creds[1],
                    "grant_type": "client_credentials"},
            timeout=aiohttp.ClientTimeout(total=8),
        ) as r:
            r.raise_for_status()
            data = await r.json()
        self.token, self.token_for = data["access_token"], creds
        self.token_expires = time.time() + data.get("expires_in", 3600)
        return self.token

    async def _get(self, path, params):
        token = await self._token()
        headers = {"Client-Id": S["twitch_client_id"], "Authorization": f"Bearer {token}"}
        async with self.session.get(f"https://api.twitch.tv/helix/{path}", params=params,
                                    headers=headers, timeout=aiohttp.ClientTimeout(total=8)) as r:
            if r.status == 401:
                self.token = None
            r.raise_for_status()
            return (await r.json()).get("data", [])

    async def user(self, login):
        users = await self._get("users", {"login": login})
        if not users:
            return None
        u = users[0]
        info = {"id": u["id"], "login": u["login"], "display_name": u["display_name"],
                "avatar": u["profile_image_url"], "game": ""}
        channels = await self._get("channels", {"broadcaster_id": u["id"]})
        if channels:
            info["game"] = channels[0].get("game_name", "")
        return info

    async def users(self, logins):
        """{login: {display_name, avatar}} for up to 100 logins in one call."""
        out = {}
        for i in range(0, len(logins), 100):
            batch = [("login", l) for l in logins[i:i + 100]]
            for u in await self._get("users", batch):
                out[u["login"]] = {"display_name": u["display_name"], "avatar": u["profile_image_url"]}
        return out

    async def emotes(self, broadcaster_id=None):
        """{name: id} for Twitch's global emotes, or one channel's emotes."""
        if broadcaster_id:
            data = await self._get("chat/emotes", {"broadcaster_id": broadcaster_id})
        else:
            data = await self._get("chat/emotes/global", {})
        return {e["name"]: e["id"] for e in data}

    async def pick_clip(self, broadcaster_id):
        clips = await self._get("clips", {"broadcaster_id": broadcaster_id, "first": 20})
        limit = S["max_clip_seconds"]
        clips = [c for c in clips if c.get("duration", 0) <= limit] or clips
        if not clips:
            return None
        top = sorted(clips, key=lambda c: c.get("view_count", 0), reverse=True)[:8]
        return random.choice(top)


def download_clip(clip_id, url):
    import yt_dlp

    out = CACHE / f"{clip_id}.mp4"
    if out.exists() and out.stat().st_size > 0:
        out.touch()
        return out
    opts = {"outtmpl": str(out), "format": "best[ext=mp4]/best", "quiet": True,
            "noprogress": True, "overwrites": True, "socket_timeout": 15}
    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([url])
    return out if out.exists() else None


def prune_cache(keep=40):
    files = sorted(CACHE.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
    for f in files[keep:]:
        try:
            f.unlink()
        except OSError:
            pass


def dominant_hex(image_bytes):
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    img.thumbnail((64, 64))
    pal = img.quantize(colors=8, method=Image.Quantize.MEDIANCUT)
    palette = pal.getpalette()
    best, best_score = (145, 70, 255), -1
    for count, idx in pal.getcolors():
        r, g, b = palette[idx * 3: idx * 3 + 3]
        mx, mn = max(r, g, b), min(r, g, b)
        sat = (mx - mn) / mx if mx else 0
        bright = mx / 255
        if bright < 0.15:
            continue
        score = count * (0.25 + sat) * (0.5 + bright)
        if score > best_score:
            best, best_score = (r, g, b), score
    return "{:02x}{:02x}{:02x}".format(*best)


# ── The show ─────────────────────────────────────────────────────────────

class Screen:
    """One destination (the TV or the overlay): its own queue of alerts, the
    one playing now, and a worker that plays them one after another."""

    def __init__(self, name, tv):
        self.name, self.tv = name, tv
        self.queue = asyncio.Queue()
        self.current = None
        self.running = None

    def clear(self):
        while not self.queue.empty():
            self.queue.get_nowait()
            self.queue.task_done()
        if self.running and not self.running.done():
            self.running.cancel()
        self.current = None

    async def worker(self):
        while True:
            ev, prep = await self.queue.get()
            try:
                self.running = asyncio.create_task(self.tv.play(self, ev, prep))
                await self.running
            except asyncio.CancelledError:
                if asyncio.current_task().cancelling():
                    raise
                self.current = None
            except Exception as e:
                log.exception("%s: event failed: %s", self.name, e)
                self.current = None
                await self.tv.broadcast({"type": "logo"}, self.name)
            finally:
                self.running = None
                self.queue.task_done()


class TV:
    def __init__(self):
        self.clients = {}          # ws -> {"screen": "tv" | "overlay", "preview": bool}
        self.screens = {name: Screen(name, self) for name in SCREENS}
        self.session = None
        self.twitch = None
        self.last_govee = ""
        self.lights_failed = None       # the last light call's problem, if it had one (Home: Needs a look)
        self.gifts = {}            # gifter login -> batch being collected
        self.hype = None           # running hype train, or None
        self.requests = collections.deque(maxlen=REQUEST_LOG_SIZE)   # what MixItUp sent
        self.emote_names = {}      # emote name -> id (global + your channel)
        self.emote_names_at = 0
        self.hype_expiry = None

    # the TV screen, under the names the rest of the code has always used
    @property
    def queue(self):
        return self.screens["tv"].queue

    @property
    def current(self):
        return self.screens["tv"].current

    def count(self, screen):
        """Connected screens of one kind, not counting settings-page previews."""
        return sum(1 for c in self.clients.values() if c["screen"] == screen and not c["preview"])

    def sizes(self, screen):
        """How big each open page of one kind is ("1080x1920"), so Settings can show it."""
        return [c.get("size", "") for c in self.clients.values() if c["screen"] == screen and not c["preview"]]

    @property
    def tv_count(self):
        return self.count("tv")

    async def broadcast(self, payload, screen=None):
        """Send to every client of one screen, or to all of them (screen=None)."""
        msg = json.dumps(payload)
        for ws, info in list(self.clients.items()):
            if screen and info["screen"] != screen:
                continue
            try:
                await ws.send_str(msg)
            except Exception:
                self.clients.pop(ws, None)

    def dispatch(self, ev, limit=False):
        """Send an alert to its screens. The person is looked up once (shared
        by both screens), then each screen plays it in its own queue, on its
        own timing. With limit=True, a screen whose queue is full is skipped.
        Returns the screens it was queued on."""
        dests = destinations(ev["type"], ev.get("screen"))
        if limit:
            dests = [d for d in dests if self.screens[d].queue.qsize() < MAX_QUEUE]
        if not dests:
            self.credit(ev)
            return []
        prep = asyncio.create_task(self.prepare(ev, dests))
        for d in dests:
            self.screens[d].queue.put_nowait((ev, prep))
        self.credit(ev, prep)
        return dests

    def credit(self, ev, prep=None):
        """Remember an alert for the end credits (not tests, not TikTok)."""
        if ev.get("test") or ev.get("platform") or not ev.get("user"):
            return
        if S["credits_source"] == "twitch" and ev["type"] in TWITCH_CREDIT_KINDS:
            return                       # Twitch sends these to the credits itself

        async def later():
            try:
                payload = (await asyncio.shield(prep))["payload"] if prep else None
            except Exception:
                payload = None
            if payload is None:          # not shown (a full queue): remember them anyway
                payload = {**ev, "user": {"login": ev["user"].lower(), "display_name": ev.get("display") or ev["user"],
                                          "avatar": ev.get("avatar") or ""},
                           "recipients": [{"login": r.lower(), "display_name": r} for r in ev.get("recipients") or []]}
            session.record(ev["type"], payload)
            note_activity(ev["type"], payload)
        asyncio.create_task(later())

    async def call_url(self, template, hex_color=""):
        if not template:
            return "not set"
        url = template.replace("{hex}", hex_color or "")
        ok = False
        try:
            async with self.session.get(url, timeout=aiohttp.ClientTimeout(total=3)) as r:
                body = (await r.text())[:120]
                result = f"{r.status} {body}".strip()
                ok = r.status < 400
        except Exception as e:
            result = f"failed: {e.__class__.__name__} {e}".strip()
        if ok:
            log.info("lights: %s -> %s", url, result[:60])
        else:
            log.warning("lights: %s didn't work: %s", url, result)
        self.last_govee = f"{time.strftime('%H:%M:%S')} · {url} · {result}"
        self.lights_failed = None if ok else result
        return result

    async def govee(self, hex_color, raid=False, tier=1):
        if not hex_color:
            await self.call_url(S["govee_reset_url"])
        elif raid and S["govee_raid_url"]:
            await self.call_url(S["govee_raid_url"], hex_color)
        elif tier >= 2 and S[f"govee_tier{tier}_url"]:      # optional bigger effect for big subs
            await self.call_url(S[f"govee_tier{tier}_url"], hex_color)
        else:
            await self.call_url(S["govee_color_url"], hex_color)

    async def avatar_color(self, url):
        if not url:
            return None
        try:
            async with self.session.get(url, timeout=aiohttp.ClientTimeout(total=5)) as r:
                r.raise_for_status()
                data = await r.content.read(5 * 1024 * 1024)
            return await asyncio.get_running_loop().run_in_executor(None, dominant_hex, data)
        except Exception as e:
            log.warning("avatar color failed: %s", e)
            return None

    async def build_profile(self, ev):
        login = ev["user"]
        info = {"login": login.lower(), "display_name": ev.get("display") or login,
                "avatar": ev.get("avatar") or "", "game": ev.get("game") or "", "id": None}
        if ev.get("platform"):
            info["platform"] = ev["platform"]
            return info                         # TikTok people aren't on Twitch
        if self.twitch.enabled:
            try:
                api = await self.twitch.user(login.lower())
                if api:
                    info.update({k: v for k, v in api.items() if v})
                    if ev.get("avatar"):
                        info["avatar"] = ev["avatar"]
                    if ev.get("display"):
                        info["display_name"] = ev["display"]
            except Exception as e:
                log.warning("twitch lookup failed for %s: %s", login, e)
        return info

    async def recipient_profiles(self, logins):
        people = [{"login": l.lower(), "display_name": l, "avatar": ""} for l in logins]
        if people and self.twitch.enabled:
            try:
                found = await self.twitch.users([p["login"] for p in people])
                for p in people:
                    p.update(found.get(p["login"], {}))
            except Exception as e:
                log.warning("twitch lookup failed for gift recipients: %s", e)
        return people

    # ── gifted subs arrive one request per recipient; batch them ──
    async def add_gift(self, gifter, recipient=None, count=None, avatar=None, display=None, screen=None, test=False):
        key = gifter.lower()
        now = time.monotonic()
        b = self.gifts.get(key)
        if b is None:
            b = self.gifts[key] = {"user": gifter, "recipients": [], "count": None,
                                   "avatar": None, "display": None, "first": now, "task": None}
        if recipient and recipient.lower() not in {r.lower() for r in b["recipients"]}:
            b["recipients"].append(recipient)
        if count:
            b["count"] = max(b["count"] or 0, count)
        b["avatar"] = avatar or b["avatar"]
        b["display"] = display or b["display"]
        b["screen"] = screen or b.get("screen")
        b["test"] = test or b.get("test", False)
        if b["task"]:
            b["task"].cancel()
        complete = b["count"] and len(b["recipients"]) >= b["count"]
        wait = 0.3 if complete else min(GIFT_WINDOW, max(GIFT_MAX_WAIT - (now - b["first"]), 0))
        b["task"] = asyncio.create_task(self._flush_gift(key, wait))
        return len(b["recipients"])

    async def _flush_gift(self, key, wait):
        await asyncio.sleep(wait)
        b = self.gifts.pop(key, None)
        if b:
            self.dispatch({"type": "gift", "user": b["user"], "avatar": b["avatar"],
                           "display": b["display"], "recipients": b["recipients"],
                           "count": b["count"] or len(b["recipients"]), "clip": False,
                           "screen": b.get("screen"), "test": b.get("test", False)})

    # ── gigantified emotes: an ID or link works as is, a name is looked up ──
    async def resolve_emote(self, value, name=""):
        """value: an emote ID, an image link or a name. name: the emote's name,
        when MixItUp sends it alongside the link (shown in the caption)."""
        value, name = value.strip(), name.strip()[:60]
        twitch_link = EMOTE_LINK_RE.match(value)
        if twitch_link:                         # a Twitch emote link: the biggest, animated size
            return {"id": twitch_link.group(1), "url": EMOTE_CDN.format(id=twitch_link.group(1)), "name": name}
        if value.startswith(("https://", "http://")):
            return {"url": value, "name": name}
        if EMOTE_ID_RE.match(value):
            return {"id": value, "url": EMOTE_CDN.format(id=value), "name": name}
        name = value[:60]
        if name and self.twitch.enabled:
            try:
                emote_id = await self.emote_by_name(name)
                if emote_id:
                    return {"id": emote_id, "url": EMOTE_CDN.format(id=emote_id), "name": name}
            except Exception as e:
                log.warning("emote lookup failed for %s: %s", name, e)
        return {"url": "", "name": name}      # the TV shows the name itself, big

    async def emote_by_name(self, name):
        stale = time.time() - self.emote_names_at
        # refresh hourly, or sooner (at most once a minute) for a name we don't know yet
        if stale > 3600 or (name not in self.emote_names and stale > 60):
            names = await self.twitch.emotes()
            channel = S["twitch_channel"].strip().lower()
            if channel:
                user = await self.twitch.user(channel)
                if user:
                    names.update(await self.twitch.emotes(user["id"]))
            self.emote_names, self.emote_names_at = names, time.time()
        return self.emote_names.get(name)

    # ── first-time chatter: a corner pop-up, shown at once, never queued ──
    async def welcome(self, ev):
        try:
            profile = await self.build_profile(ev)
            color = event_color("welcome", await self.avatar_color(profile["avatar"]))
            ctx = {"name": profile["display_name"]}
            if not ev.get("test"):
                session.record("welcome", {"user": profile})
            msg = {"type": "welcome", "user": profile, "color": color, "seconds": S["welcome_seconds"],
                   "text": {"title": text_for("welcome.title", **ctx), "sub": text_for("welcome.sub", **ctx)}}
            for screen in destinations("welcome", ev.get("screen")):
                await self.broadcast(msg, screen)
        except Exception as e:
            log.warning("welcome failed: %s", e)

    # ── hype train: a bar along the bottom that lives alongside everything ──
    def hype_message(self, banner=None):
        h = self.hype
        state = None
        if h:
            state = {"level": h["level"], "percent": h["percent"], "progress": h["progress"],
                     "goal": h["goal"], "title": text_for("hype.title", level=h["level"])}
        return {"type": "hype", "state": state, "banner": banner, "color": event_color("hype", None)}

    async def hype_broadcast(self, msg, override=None):
        for screen in destinations("hype", override):
            await self.broadcast(msg, screen)

    async def hype_update(self, action, level=None, progress=None, goal=None, percent=None, screen=None, test=False):
        if not test and S["credits_source"] != "twitch":
            session.hype(level)
        prev = self.hype
        if action == "end":
            lvl = level or (prev["level"] if prev else 1)
            self.hype = None
            if self.hype_expiry:
                self.hype_expiry.cancel()
            await self.hype_broadcast(self.hype_message({"kind": "end", "text": text_for("hype.end", level=lvl)}), screen)
            return
        lvl = level or (prev["level"] if prev else 1)
        if percent is None and progress is not None and goal:
            percent = progress / goal * 100
        if percent is None and prev and prev["level"] == lvl:
            percent = prev["percent"]
        banner = None
        if action == "start" or prev is None:
            banner = {"kind": "start", "text": text_for("hype.start", level=lvl)}
            self.hype_intro(screen)
        elif lvl > prev["level"]:
            banner = {"kind": "levelup", "text": text_for("hype.levelup", level=lvl)}
        self.hype = {"level": lvl, "percent": None if percent is None else max(0.0, min(100.0, percent)),
                     "progress": progress, "goal": goal}
        await self.hype_broadcast(self.hype_message(banner), screen)
        if self.hype_expiry:
            self.hype_expiry.cancel()
        self.hype_expiry = asyncio.create_task(self._hype_timeout())

    def hype_intro(self, override=None):
        """When a hype train starts in Vibesmas: the hype video with its gold title,
        full screen on the TV and see-through on the overlay (each screen has its
        own video). It goes in the screen's queue, so alerts that come in
        meanwhile wait for it."""
        if not vibesmas_on():
            return
        for name in destinations("hype", override):
            video = hype_video(name)
            if not (video and S["vibesmas_" + name]):
                continue
            payload = {"type": "hype_video", "video": video, "title": "HYPE TRAIN", "title2": "STARTED!!",
                       "sub": "All aboard the Vibesmas Express", "color": None}
            prep = asyncio.get_running_loop().create_future()
            prep.set_result({"payload": payload, "secs": video["seconds"], "color": None, "tier": 1, "raid": False,
                             "clip_task": None, "clip_for": []})
            self.screens[name].queue.put_nowait(({"type": "hype_video"}, prep))

    async def _hype_timeout(self):
        await asyncio.sleep(HYPE_TIMEOUT)
        self.hype = None
        await self.broadcast(self.hype_message())

    async def theme_watch(self):
        """Switch the TVs over when a scheduled theme's dates begin or end."""
        current = (active_theme_id(), vibesmas_on())
        while True:
            await asyncio.sleep(60)
            now = (active_theme_id(), vibesmas_on())
            if now != current:
                current = now
                log.info("theme is now %s, vibesmas %s", *now)
                await self.broadcast({"type": "logo_src", **screen_info()})

    async def fetch_clip(self, broadcaster_id):
        if not (self.twitch.enabled and broadcaster_id):
            return None
        try:
            clip = await self.twitch.pick_clip(broadcaster_id)
            if not clip:
                return None
            path = await asyncio.get_running_loop().run_in_executor(None, download_clip, clip["id"], clip["url"])
            prune_cache()
            if not path:
                return None
            return {"src": f"/cache/{path.name}", "title": clip.get("title", ""),
                    "duration": min(float(clip.get("duration", 20)), S["max_clip_seconds"])}
        except Exception as e:
            log.warning("clip fetch failed: %s", e)
            return None

    async def prepare(self, ev, dests):
        """Everything both screens share: who it is, their colour, the words,
        and (for shoutouts and raids) the clip, which starts downloading now.
        Done once per alert, however many screens it goes to."""
        kind = ev["type"]
        if kind == "message":
            return {"payload": {"type": "message", "text": ev["text"][:140], "from": ev.get("from", ""),
                                "seconds": S["message_seconds"], "color": event_color("message", None)}}
        profile = await self.build_profile(ev)
        color = event_color(kind, await self.avatar_color(profile["avatar"]))
        payload = {"type": kind, "user": profile, "color": color}
        out = {"payload": payload, "color": color, "tier": 1, "raid": kind == "raid", "clip_task": None, "clip_for": [],
               "lights_on": "tv" if "tv" in dests else dests[0] if S["lights_overlay"] else None}     # once, wherever it plays
        ctx = {"name": profile["display_name"], "tier": ev.get("tier"),
               "months": ev.get("months"), "amount": ev.get("amount")}
        if kind in ("shoutout", "raid"):
            ctx.update({"game": profile.get("game"), "viewers": ev.get("viewers")})
            if kind == "raid":
                text = {"title": text_for("raid.title", **ctx), "sub": text_for("raid.sub", **ctx),
                        "label": text_for("raid.label", **ctx)}
            else:
                text = {"kicker": text_for("shoutout.kicker", **ctx), "sub": text_for("shoutout.sub", **ctx)}
            # Each screen has its own clip switch. A URL's &clip=0 skips clips
            # everywhere; &clip=1 forces one on the TV (the overlay keeps its own
            # switch, so a clip's sound never plays twice by surprise).
            override = ev.get("clip")
            wants = {"tv": S["clips"] if override is None else override,
                     "overlay": S["overlay_clips"] and override is not False}
            out["clip_for"] = [d for d in dests if wants.get(d)]
            if out["clip_for"] and self.twitch.enabled and profile.get("id"):
                out["clip_task"] = asyncio.create_task(self.fetch_clip(profile["id"]))
            secs = S["raid_seconds"] if kind == "raid" else S["card_seconds"]
            out["sound"] = ev["sound"] if ev.get("sound") is not None else S["clip_sound"]
            payload.update({"viewers": ev.get("viewers"), "sound": out["sound"]})
        elif kind == "follow":
            secs = S["follow_seconds"]
            text = {"title": text_for("follow.title", **ctx)}
        elif kind == "gift":
            recipients = await self.recipient_profiles(ev.get("recipients", []))
            count = max(ev.get("count") or 0, len(recipients))
            ctx["count"] = f"{count:,}"
            # big gift bombs get a little longer so the names can be read
            secs = S["gift_seconds"] + min(max(len(recipients) - 8, 0) * 0.25, 8)
            payload.update({"recipients": recipients, "count": count})
            text = {"title": text_for("gift.title_one" if count == 1 else "gift.title", **ctx),
                    "to": text_for("gift.to", **ctx)}
        elif kind == "streak":
            secs = S["streak_seconds"]
            ctx["count"] = ev.get("count")
            text = {"title": text_for("streak.title", **ctx), "sub": text_for("streak.sub", **ctx),
                    "message": (ev.get("message") or "")[:140]}
            payload["count"] = ev.get("count")
        elif kind == "modiversary":
            secs = S["modiversary_seconds"]
            ctx.update({"years": ev.get("years"), "duration": duration_text(ev.get("years"), ev.get("months"))})
            text = {"title": text_for("modiversary.title", **ctx), "sub": text_for("modiversary.sub", **ctx)}
        elif kind == "tiktok_gift":
            secs = S["bits_seconds"]
            count, coins = ev.get("count") or 1, ev.get("coins") or 0
            ctx.update({"gift": ev["gift"]["name"], "count": count if count > 1 else None,
                        "coins": f"{coins:,}" if coins else None})
            text = {"title": text_for("tiktok_gift.title", **ctx), "sub": text_for("tiktok_gift.sub", **ctx)}
            payload.update({"gift": ev["gift"], "count": count, "coins": coins, "amount": coins})
        elif kind == "gigantify":
            secs = S["gigantify_seconds"]
            emote = await self.resolve_emote(ev.get("emote") or "", ev.get("emote_name") or "")
            ctx["emote"] = emote.get("name") or ""
            text = {"caption": text_for("gigantify.caption", **ctx)}
            payload["emote"] = emote
        else:                                   # sub, resub, bits
            secs = S["bits_seconds"] if kind == "bits" else S["sub_seconds"]
            if ctx["amount"] is not None:
                ctx["amount"] = f"{ctx['amount']:,}"
            text = {"title": text_for(f"{kind}.title", **ctx), "sub": text_for(f"{kind}.sub", **ctx),
                    "message": (ev.get("message") or "")[:140]}
            tier = 1
            if kind in ("sub", "resub"):
                tier = TIER_LEVEL.get(ev.get("tier"), 1)
                secs += TIER_EXTRA_SECONDS.get(tier, 0)
                if tier >= 2:
                    text["banner"] = text_for(f"sub.tier{tier}_banner", **ctx)
            out["tier"] = tier
            payload.update({"months": ev.get("months"), "amount": ev.get("amount"),
                            "tier": ev.get("tier"), "tier_level": tier})
        payload["text"] = text
        out["secs"] = secs
        if kind in vibesmas.TRAIN_KINDS:
            out["train"] = vibesmas.train_for(kind, payload)
            if vibesmas_on() and not ev.get("test") and ev.get("user") != "tiktok_tester":
                rec.record("train", kind)
        return out

    async def play(self, screen, ev, prep):
        """Play one alert on one screen. The TV keeps its full timing, its clips
        and the room lights; the overlay shows a short card and moves on."""
        data = await asyncio.shield(prep)
        payload = dict(data["payload"])
        on_tv = screen.name == "tv"
        lights = screen.name == data.get("lights_on", "tv")      # an overlay-only alert still sets the lights
        try:
            own = payload["type"] == "hype_video"  # it brings its own length and look
            size = None if on_tv or own else overlay_size(payload["type"])
            big = on_tv or own or size == "full"    # full-screen on the overlay keeps the TV's timing
            if size:
                payload["size"] = size
            if payload["type"] == "message":
                secs = S["message_seconds"] if big else S["overlay_seconds"]
                payload["seconds"] = secs
                screen.current = payload
                await self.broadcast(payload, screen.name)
                await asyncio.sleep(secs + (1 if big else 0.4))
                return
            secs = data["secs"] if big else S["overlay_seconds"]
            if data.get("train") and vibesmas_on() and S["vibesmas_" + screen.name]:
                payload["train"] = data["train"]       # the Vibesmas Express instead of a card
                payload.pop("size", None)
                secs = data["train"]["seconds"]
            clip_task = data["clip_task"] if screen.name in data.get("clip_for", []) else None
            payload["card_seconds"] = secs
            if payload["type"] in ("shoutout", "raid"):
                payload["clip_pending"] = bool(clip_task)
            screen.current = payload
            await self.broadcast(payload, screen.name)
            if lights and data["color"]:
                later(self.govee(data["color"], raid=data["raid"], tier=data["tier"]))
            preload = None
            if clip_task:
                # As soon as the clip is on disk, let the screen start buffering
                # it, so it is ready the moment the card ends.
                async def announce():
                    c = await asyncio.shield(clip_task)
                    if c:
                        await self.broadcast({"type": "clip_preload", "src": c["src"]}, screen.name)
                preload = asyncio.create_task(announce())
            try:
                # (shoutouts and raids hand straight over to their clip or the logo)
                tail = 0 if payload["type"] in ("shoutout", "raid") else (0.6 if big else 0.4)
                await asyncio.sleep(secs + tail)
                clip = None
                if clip_task:
                    try:     # a little grace if the download is nearly done
                        clip = await asyncio.wait_for(asyncio.shield(clip_task), 0.1 if clip_task.done() else 4)
                    except asyncio.TimeoutError:
                        log.info("clip not ready in time, skipping it")
                if clip:
                    screen.current = {"type": "clip", "clip": clip, "user": payload["user"],
                                      "color": data["color"], "sound": data.get("sound")}
                    await self.broadcast(screen.current, screen.name)
                    await asyncio.sleep(clip["duration"] + 1.5)
            finally:
                if preload:
                    preload.cancel()
        finally:
            screen.current = None
            await self.broadcast({"type": "logo"}, screen.name)
            if lights:
                await self.govee(None)

tv = TV()


async def tts_play(msg, override=None):
    """Send a text-to-speech message to the screens TTS is routed to."""
    for screen in destinations("tts", override):
        await tv.broadcast(msg, screen)


speaker = Speaker(S, lambda msg, override: tts_play(msg, override), CACHE / "tts")
session = Session(CONFIG / "session.json")
tiktok_stats = TikTokStats(CONFIG / "tiktok_stats.json")
crowd = Viewers(CONFIG / "tiktok_viewers.db")


def stats_message(n=10):
    return {"type": "tiktok_stats", **tiktok_stats.snapshot(n), "goals": goals_now()}


def later_push(key, make):
    """Send a fresh copy to the widget pages at most every 0.4 s: likes can
    arrive many times a second, and the pages only need the latest numbers."""
    if PUSHING.get(key):
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    PUSHING[key] = True

    async def push():
        await asyncio.sleep(0.4)
        PUSHING[key] = False
        await tv.broadcast(make(), key)
    loop.create_task(push())


PUSHING = {}


PROFILES = {}       # login -> (time, profile): Twitch lookups for chat events, kept an hour


async def profile_for(who):
    """Name, picture and login for someone from a Twitch event."""
    login = who.get("login") or ""
    if login == "anonymous":
        return {"login": "anonymous", "display_name": who.get("name") or "Anonymous", "avatar": ""}
    hit = PROFILES.get(login)
    if hit and time.time() - hit[0] < 3600:
        profile = dict(hit[1])
    else:
        profile = await tv.build_profile({"user": login, "display": who.get("name"), "avatar": who.get("avatar")})
        PROFILES[login] = (time.time(), dict(profile))
        if len(PROFILES) > 5000:
            PROFILES.clear()
    if who.get("avatar"):
        profile["avatar"] = who["avatar"]
    return profile


async def twitch_alert(kind, d):
    """Play an alert straight from Twitch (instead of from MixItUp's request)."""
    who = d.get("user") or {}
    ev = {"user": who.get("login") or "someone", "display": who.get("name"), "avatar": who.get("avatar") or None,
          "clip": False, "sound": None, "screen": None}
    if kind == "hype":
        # credits filled from Twitch get the level in twitch_event; from the alerts, hype_update records it
        await tv.hype_update(d.get("action", "progress"), level=d.get("level"), progress=d.get("progress"),
                             goal=d.get("goal"), test=S["credits_source"] == "twitch")
        return
    if kind in ("gift", "gift_bomb"):
        recipient = (d.get("recipient") or {}).get("login") if kind == "gift" else None
        await tv.add_gift(ev["user"], recipient, d.get("count") if kind == "gift_bomb" else None,
                          ev["avatar"], ev["display"])
        return
    tier = TIERS.get(str(d.get("tier") or "").lower().replace("tier", "").replace(" ", ""))
    if kind in ("shoutout", "raid"):
        ev.update({"type": kind, "clip": None, "viewers": d.get("viewers") if kind == "raid" else None})
        tv.dispatch(ev)
        return
    if kind == "follow":
        ev["type"] = "follow"
    elif kind in ("sub", "resub"):
        ev.update({"type": kind, "tier": tier, "months": d.get("months"), "message": d.get("message") or ""})
    elif kind == "bits":
        ev.update({"type": "bits", "amount": d.get("amount"), "message": d.get("message") or ""})
    elif kind == "streak":
        ev.update({"type": "streak", "count": d.get("count"), "message": d.get("message") or ""})
    elif kind == "modiversary":
        ev.update({"type": "modiversary", "months": d.get("months") or None, "years": None})
    elif kind == "gigantify":
        ev.update({"type": "gigantify", "emote": d.get("emote_id") or d.get("emote_name") or "", "emote_name": d.get("emote_name", "")})
    else:
        return
    tv.dispatch(ev, limit=True)


TASKS = set()


def later(coro):
    """Run it in the background (kept until it ends, so it can't be lost); errors are logged."""
    async def run():
        try:
            await coro
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("background: %s", e)
    task = asyncio.get_running_loop().create_task(run())
    TASKS.add(task)
    task.add_done_callback(TASKS.discard)
    return task


async def seen_later(d):
    session.seen(await profile_for(d["user"]), d["role"])


async def twitch_event(kind, d):
    """An event straight from Twitch (Connect Twitch): the alert (when it's
    set to come from Twitch), and the credits."""
    if from_twitch(kind) and kind in ("shoutout", "raid", "follow", "sub", "resub", "gift", "gift_bomb", "bits",
                                      "streak", "modiversary", "gigantify", "hype"):
        await twitch_alert(kind, d)
    starjar_sub(kind, d)
    if kind == "chat":
        await roulette_chat("twitch", d)
        starjar_chat(d)
        if not d.get("shared"):
            await brb_chat(d)
        return
    if kind == "online":
        if S["credits_auto_reset"]:
            session.reset()
        return
    if kind == "seen":
        later(seen_later(d))                    # a lookup at Twitch: never hold up the chat behind it
        return
    if kind == "hype":
        if S["credits_source"] == "twitch":
            session.hype(d["level"])
        return
    if S["credits_source"] != "twitch" or kind not in TWITCH_CREDIT_KINDS:
        return
    payload = {"user": await profile_for(d["user"])}
    if kind in ("sub", "resub"):
        payload["tier"] = TIERS.get(str(d.get("tier") or "").lower().replace("tier", "").replace(" ", ""))
        payload["months"] = d.get("months")
    elif kind == "gift":
        payload.update({"recipients": [await profile_for(d["recipient"])], "count": d.get("count", 1)})
    elif kind == "bits":
        payload["amount"] = d.get("amount")
    elif kind == "raid":
        payload["viewers"] = d.get("viewers")
    elif kind == "streak":
        payload["count"] = d.get("count")
    elif kind == "gigantify":
        payload["emote"] = {"url": EMOTE_CDN.format(id=d["emote_id"]) if d.get("emote_id") else "", "name": d.get("emote_name", "")}
    session.record(kind, payload)
    note_activity(kind, payload)


rec = wrapped.Recorder(S, CONFIG / "wrapped.db", lambda: credits_ignored(S["credits_ignore"]))
twitch_live = TwitchLive(S, CONFIG / "twitch_login.json", lambda kind, d: twitch_event(kind, d),
                         on_raw=lambda kind, ev: twitch_raw(kind, ev))


def twitch_raw(kind, ev):
    """Every event as Twitch sent it: for Wrapped, and who chatted or raided for the viewer list."""
    rec.record("twitch", kind, ev)
    here = ev.get("source_broadcaster_user_id") in (None, "", ev.get("broadcaster_user_id"))     # not a shared chat's other channel
    raid = (ev.get("raid") or {}) if kind == "channel.chat.notification" and ev.get("notice_type") == "raid" else None
    if here and S["viewers_on"] and (raid is not None or kind == "channel.chat.message"):
        me = str(ev.get("broadcaster_user_id") or "")
        try:
            if raid is not None:
                guests.raided(str(raid.get("user_id") or ""), raid.get("user_login") or "", raid.get("user_name") or "", int(raid.get("viewer_count") or 0), me)
            else:
                guests.chatted(str(ev.get("chatter_user_id") or ""), ev.get("chatter_user_login") or "", ev.get("chatter_user_name") or "", me)
        except sqlite3.Error as e:                  # never in the way of the alerts
            log.warning("viewer list: %s", e)


def wrapped_off():
    """The Twitch ids of people who typed !wrapped off: they aren't on the viewer list either."""
    path = CONFIG / "wrapped.db"
    if not path.exists():
        return set()
    try:
        db = rec.db or sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            return {str(k) for k, in db.execute("SELECT key FROM people WHERE platform = 'twitch' AND off = 1")}
        finally:
            if db is not rec.db:
                db.close()
    except sqlite3.Error:
        return set()


guests = Guests(CONFIG / "viewers.db", lambda: credits_ignored(S["credits_ignore"]), wrapped_off)


async def guests_ticker():
    """Once a minute: who's in Twitch chat."""
    while True:
        await guests_look()
        await asyncio.sleep(60)


async def guests_look():
    auth = twitch_live.auth
    if not (S["viewers_on"] and auth and S["twitch_client_id"]):
        guests.stream = 0
        return
    try:
        await guests.look(twitch_live.get, str(auth["user_id"]), twitch_live.status()["chatters"])
        guests.trouble = ""
    except Exception as e:
        guests.trouble = f"{type(e).__name__}: {e}"[:200]
        log.warning("viewer list: %s", guests.trouble)
brb = BRB(S)
TIKTOK_SLACK = 4            # seconds more on timed BRB rounds while TikTok LIVE is on: its chat comes a few seconds late
BRB_SHOWN = {"tv": False}


def brb_name():
    return S["brb_name"].strip() or ((twitch_live.auth or {}).get("login") or "").capitalize() or "the streamer"


def brb_snapshot():
    return brb.snapshot(twitch_live=twitch_live.state == "live")


def brb_changed():
    """Refresh the BRB pages, and show or hide it on the TV."""
    later_push("brb", lambda: {"type": "brb", "data": brb_snapshot()})
    on_tv = brb.phase != "idle" and S["brb_tv"]
    if on_tv != BRB_SHOWN["tv"]:
        BRB_SHOWN["tv"] = on_tv
        try:
            asyncio.get_running_loop().create_task(tv.broadcast({"type": "brb_show", "on": on_tv}, "tv"))
        except RuntimeError:
            pass


async def brb_chat(d):
    """A Twitch chat message: !brb / !back from you or a mod, or a move in a game."""
    text = d.get("text") or ""
    if brb.command(text, d.get("mod")):
        return
    if brb.phase != "away":
        return
    who = await profile_for(d["user"])
    brb.chat({"login": who.get("login"), "name": who.get("display_name") or d["user"].get("name"),
              "avatar": who.get("avatar") or ""}, text)


async def brb_ticker():
    while True:
        await asyncio.sleep(1)
        try:
            brb.tick()
        except Exception as e:
            log.warning("brb: %s", e)


async def brb_physics():
    """The coin pusher and sumo arena move: step them 20 times a second and
    send the positions to the BRB pages 10 times a second. Idle otherwise."""
    n = 0
    while True:
        await asyncio.sleep(0.05)
        try:
            if not brb.physics():
                continue
            brb.step(0.05)
            n += 1
            if n % 2 == 0:
                await tv.broadcast({"type": "brb_frame", "data": brb.frame()}, "brb")
        except Exception as e:
            log.warning("brb physics: %s", e)
            await asyncio.sleep(1)


def hook_up():
    """Push changes to the open credits and TikTok widget pages."""
    session.on_change = lambda: later_push("credits", lambda: {"type": "credits_data", "data": session.snapshot()})
    session.ignored = lambda: credits_ignored(S["credits_ignore"])
    tiktok_stats.on_change = lambda: later_push("tiktok", stats_message)
    tiktok_stats.on_count = lambda *a: check_goals(*a)
    brb.on_change = brb_changed
    brb.on_painting = session.painting
    brb.name = brb_name
    brb.slack = lambda: TIKTOK_SLACK if tiktok.state == "live" else 0
    brb.on_recap = lambda recap, painting: rec.record("brb", recap, painting)


CURTAIN = {"queue": collections.deque(maxlen=5), "task": None}      # pictures waiting for the curtain; in a rush the oldest are dropped
CURTAIN_SECONDS = 8                                     # how long the controller shows one, unless the address says


def curtain_address():
    return S["tiktok_curtain_url"] or S["roulette_curtain_url"]


def curtain_url(template, avatar):
    return template.replace("{avatar}", quote(avatar, safe=""))


def curtain_picture(avatar):
    """Someone's picture on the Govee curtain, in turn: each gets its time."""
    if not curtain_address() or not (avatar or "").startswith("http"):
        return False
    CURTAIN["queue"].append(avatar)
    if not CURTAIN["task"] or CURTAIN["task"].done():
        CURTAIN["task"] = asyncio.get_running_loop().create_task(curtain_worker())
    return True


async def curtain_worker():
    while CURTAIN["queue"]:
        template = curtain_address()
        await tv.call_url(curtain_url(template, CURTAIN["queue"].popleft()))
        secs = re.search(r"[?&]seconds=(\d+(?:\.\d+)?)", template)
        await asyncio.sleep(min(60.0, float(secs[1])) if secs else CURTAIN_SECONDS)


def tiktok_command(kind, who, **details):
    """Something happened on TikTok: their picture on the curtain, and the MixItUp command."""
    if kind in ("follow", "sub", "gift") and S["tiktok_curtain_" + kind] and (kind != "gift" or details.get("coins", 0) >= S["tiktok_min_coins"]):
        curtain_picture(who.get("avatar"))
    if kind == "sub" and S["starjar_tiktok"] and who.get("user") and who["user"] != "tiktok_tester":
        starjar_add(who.get("display") or who["user"], "tt:" + who["user"], "tt:" + who["user"].lower(), 1, 1, "subscribed on TikTok")
    return mixit.trigger(kind, who, **details)


async def test_curtain():
    """Your own Twitch picture on the curtain. (worked, what to say)"""
    template = curtain_address()
    if not template:
        return False, "Enter the curtain's address first, then save"
    if not twitch_live.auth:
        return False, "The test shows your Twitch picture, so connect Twitch first"
    try:
        me = (await twitch_live.get("users", {"id": twitch_live.auth["user_id"]}))["data"][0]["profile_image_url"]
    except Exception as e:
        return False, f"Couldn't get your Twitch picture: {e.__class__.__name__}"
    result = await tv.call_url(curtain_url(template, me))
    if result.startswith("failed"):
        host = urlsplit(template).hostname
        return False, (f"Nothing answered at that address. localhost means the machine Vibe TV runs on: use your PC's own address if that's another one"
                       if host in ("localhost", "127.0.0.1") else
                       "Nothing answered. Is Govee Light Controller open, with Accept requests from my network on?")
    code, _, said = result.partition(" ")
    if int(code) >= 400:
        return False, f"The controller said no: {said or code}"
    return True, "Sent your Twitch picture. It takes a few seconds to show"


hook_up()
mixit = mixitup.MixItUp(S, lambda: tv.session)
tiktok = TikTokWatcher(S, lambda ev: tv.dispatch(ev, limit=True),
                       chat=lambda who, text: tiktok_chat(who, text),
                       stats=tiktok_stats, command=lambda *a, **k: tiktok_command(*a, **k),
                       record=lambda *a, **k: rec.record("tiktok", *a, **k),
                       liked=lambda who, before, after: liked(who, before, after),
                       gifted=lambda *a: gifted(*a),
                       streak=lambda *a, **k: gift_streak(*a, **k),
                       seen=lambda *a: viewer_seen(*a), shared=lambda who: shared_live(who))
mixit.on_run = lambda kind: rec.record("command_ran", kind)


# ── Roulette ─────────────────────────────────────────────────────────────

ROULETTE_LOG = CONFIG / "roulette_winners.json"
FOLLOWS = {}                # Twitch user id -> (checked at, followed at or None)


def load_winners():
    try:
        got = json.loads(ROULETTE_LOG.read_text("utf-8"))
        return got if isinstance(got, list) else []
    except (OSError, ValueError):
        return []


ROULETTE_WINNERS = load_winners()


def save_winners():
    try:
        tmp = ROULETTE_LOG.with_suffix(".tmp")
        tmp.write_text(json.dumps(ROULETTE_WINNERS[:50]), "utf-8")
        os.replace(tmp, ROULETTE_LOG)
    except OSError as e:
        log.warning("couldn't save the roulette winners: %s", e)


def roulette_message():
    return {"type": "roulette", **game.snapshot(), "sound": S["roulette_sound"], "scale": S["roulette_scale"]}


def roulette_event(kind, data):
    if kind == "changed":
        if PUSHING.get("roulette"):
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        PUSHING["roulette"] = True

        async def push():
            await asyncio.sleep(0.05)       # many joins at once go out as one update
            PUSHING["roulette"] = False
            msg = roulette_message()
            for screen in ("overlay", "roulette"):
                await tv.broadcast(msg, screen)
        loop.create_task(push())
    elif kind == "announce" and S["roulette_voice"]:
        speaker.announce(data)
    elif kind == "win":
        asyncio.get_running_loop().create_task(roulette_won(data))
    elif kind == "unclaimed" and S["roulette_voice"]:
        speaker.announce(f"{data['person']['name']} didn't claim it. Spinning again!")


game = rl_game.Roulette(S, lambda kind, data: roulette_event(kind, data))

# ── stars: one for every sub (starjar.py) ──
jar = starjar.StarJar(CONFIG / "starjar.json")
JAR = {"busy": 0.0, "asked": -99.0}       # when the draw on screen ends; when chat last used a command
JAR_DRAW, JAR_REVEAL = 14.5, 5.5        # seconds: a whole draw, and until the winner's name is up
JAR_COOLDOWN = 8                        # seconds between the commands anyone can use


def starjar_look():
    icons = starjar.active_set(S["starjar_icons"], S["starjar_schedule"], time.strftime("%m-%d"))
    sound = lambda key: f"/media/{quote(S[key])}" if media_path(S[key]) else ""
    return {"set": icons, "images": [f"/media/{quote(f)}" for f in S["starjar_mine"] if media_path(f)], "style": S["starjar_style"],
            "aura": S["starjar_aura"], "names": S["starjar_names"], "secs": S["starjar_secs"], "always": S["starjar_always"],
            "sound": S["starjar_sound"], "volume": S["starjar_volume"] / 100, "riser": sound("starjar_riser"), "fanfare": sound("starjar_fanfare")}


def starjar_message(screen):
    """Everything a page needs when it opens, or after the settings change."""
    on = S["starjar_on"] and (screen == "starjar" or S["starjar_overlay"])
    return {"type": "starjar", "on": on, "look": starjar_look(), "stars": jar.snapshot() if on else []}


def starjar_push(do=None, **details):
    """Tell the pages to play something (do), or just how things are now."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    msgs = [(screen, {"type": "starjar_do", "do": do, "look": starjar_look(), **details} if do else starjar_message(screen))
            for screen in ("starjar", "overlay") if not do or screen == "starjar" or S["starjar_overlay"]]

    async def push():
        for screen, msg in msgs:
            await tv.broadcast(msg, screen)
    task = loop.create_task(push())
    TASKS.add(task)
    task.add_done_callback(TASKS.discard)


def starjar_add(name, login, uid, tier, n, why):
    if not S["starjar_on"]:
        return 0
    new = jar.add(name, login, uid, tier, n)
    if new:
        starjar_push("add", stars=[[s["id"], s["name"], s["tier"]] for s in new], name=new[0]["name"], why=why)
    return len(new)


def starjar_sub(kind, d):
    """A sub, resub or gift straight from Twitch. Gift bombs count once, from their total."""
    if kind not in ("sub", "resub", "gift", "gift_bomb") or (kind == "gift" and d.get("bomb")):
        return
    who = d.get("user") or {}
    login = who.get("login") or ""
    name = "Anonymous" if login == starjar.ANONYMOUS else who.get("name") or login
    tier = {"2": 2, "3": 3}.get(str(d.get("tier") or "")[:1], 1)       # "1000", "2000", "3000", or "prime" (a Tier 1)
    n = int(d.get("count") or 1) if kind == "gift_bomb" else 1
    why = {"sub": f"subscribed at Tier {tier}", "resub": f"resubscribed at Tier {tier}",
           }.get(kind, f"gifted {n} sub{'' if n == 1 else 's'}")
    starjar_add(name, login, d.get("user_id") or "", tier, n, why)


def starjar_draw():
    """(worked, what to say)"""
    now = time.monotonic()
    if now < JAR["busy"]:
        return False, "A draw is already running"
    win = jar.draw()
    if not win:
        starjar_push("say", name="", why="There are no stars to draw from yet")
        return False, "There are no stars to draw from yet"
    JAR["busy"] = now + JAR_DRAW
    starjar_push("draw", winner=win["star"], name=win["name"], count=win["count"])
    later(starjar_won(win))
    return True, f"{win['name']} wins"


async def starjar_won(win):
    await asyncio.sleep(JAR_REVEAL)             # not before the overlay has shown who
    note_activity("starjar", {"user": {"display_name": win["name"]}, "platform": "tiktok" if win["login"].startswith("tt:") else "twitch",
                              "count": win["count"], "of": win["of"]})
    if S["starjar_command"] and mixit.base():
        mixit.start(S["starjar_command"], "starjar", {"starwinner": win["name"], "starcount": str(win["count"]), "startotal": str(win["of"])}, win["name"])


def starjar_clear():
    n = jar.clear()
    if n:
        starjar_push("clear")
    return n


def starjar_undo(at=None):
    back = jar.undo(at)
    if back:
        starjar_push("back", ids=[s["id"] for s in back], stars=jar.snapshot())
    return len(back)


def stars_word(n):
    return f"{n:,} star{'' if n == 1 else 's'}"


def starjar_chat(d):
    """A Twitch chat message that might be for the jar. d: {user, text, mod, user_id, shared}."""
    text = (d.get("text") or "").strip()
    if not S["starjar_on"] or not text.startswith("!") or d.get("shared"):
        return
    word, *rest = text.lower().split()
    who, mod = d["user"], bool(d.get("mod"))
    if word in ("!drawstar", "!clearstars", "!undostars", "!addstar", "!hidestars"):
        if not mod and word != "!hidestars":
            return
        if word == "!drawstar":
            starjar_draw()
        elif word == "!clearstars":
            starjar_clear()
        elif word == "!undostars":
            if not starjar_undo():
                starjar_push("say", name="", why="Nothing to bring back")
        elif word == "!hidestars":
            starjar_push("hide")
        elif rest and USERNAME_RE.match(rest[0].lstrip("@")):       # !addstar @name [n], or -n to take some away
            name = text.split()[1].lstrip("@")
            n = int(rest[1]) if len(rest) > 1 and re.fullmatch(r"-?\d{1,3}", rest[1]) else 1
            if n > 0:
                known = next((s["name"] for s in jar.stars if s["login"] == name.lower()), name)
                starjar_add(known, name, "", 1, n, "")
            elif n and jar.remove(name, -n):
                starjar_push()
        return
    if word not in ("!showstars", "!starcount", "!starlb"):
        return
    now = time.monotonic()
    if not mod and now < JAR["asked"] + JAR_COOLDOWN:
        return
    JAR["asked"] = now
    if word == "!showstars":
        starjar_push("show")
    elif word == "!starlb":
        starjar_push("board", rows=[[p["name"], p["count"]] for p in jar.people()[:10]], total=len(jar.stars))
    else:
        other = rest[0].lstrip("@") if rest else ""
        n = jar.count(other) if other else jar.count(who.get("login") or "", d.get("user_id") or "")
        name = next((s["name"] for s in jar.stars if s["login"] == other), other) if other else who.get("name") or who.get("login")
        starjar_push("say", name=name, why="has " + (stars_word(n) if n else "no stars yet"))


def starjar_test(what, n=30, tier=1):
    """Made-up stars, which never touch the real ones."""
    a, b = ("Neon", "Pixel", "Lucky", "Cozy", "Retro", "Minty", "Turbo", "Cosmic"), ("Nova", "Panda", "Luna", "Owl", "Queen", "Fox", "Ray", "Rose")
    people = [x + y for x in a for y in b]
    stars = [[-i - 1, random.choice(people), random.choices((1, 2, 3), (80, 12, 8))[0]] for i in range(max(1, min(300, n)))]
    more = {}
    if what == "draw":
        w = random.choice(stars)
        more = {"winner": w[0], "name": w[1], "count": sum(x[1] == w[1] for x in stars)}
    elif what in ("add", "gift"):
        new = 5 if what == "gift" else 1
        more = {"add": [[-1000 - i, "TestViewer", tier] for i in range(new)], "name": "TestViewer",
                "why": "gifted 5 subs" if what == "gift" else f"subscribed at Tier {tier}"}
    elif what not in ("show", "clear"):
        return False
    starjar_push("test", what=what, stars=stars, **more)
    return True


# ── recent activity, for the Settings home page (since Vibe TV started) ──
ACTIVITY = collections.deque(maxlen=20)


def note_activity(kind, payload):
    """An alert that played (or a roulette win): who, what, and a short detail."""
    try:
        user = payload.get("user") or {}
        n = lambda v: f"{int(v or 0):,}"
        detail = {"sub": lambda: f"Tier {payload.get('tier') or 1}",
                  "resub": lambda: f"{payload.get('months') or 1} months",
                  "gift": lambda: f"{n(payload.get('count') or 1)} gifted subs",
                  "bits": lambda: f"{n(payload.get('amount'))} bits",
                  "raid": lambda: f"{n(payload.get('viewers'))} raiders",
                  "streak": lambda: f"{payload.get('count') or ''} streams in a row",
                  "tiktok_gift": lambda: f"{(payload.get('gift') or {}).get('name', 'a gift')} ×{payload.get('count') or 1}",
                  "roulette": lambda: payload.get("prize") or "",
                  "starjar": lambda: f"{n(payload.get('count') or 1)} of {n(payload.get('of') or 1)} stars",
                  }.get(kind, lambda: "")()
        ACTIVITY.appendleft({"kind": kind, "name": user.get("display_name") or user.get("login") or user.get("name") or "Someone",
                             "avatar": user.get("avatar") or "", "platform": payload.get("platform") or "twitch",
                             "detail": detail, "at": int(time.time())})
    except Exception as e:                      # never in the way of an alert
        log.warning("activity: %s", e)


async def roulette_won(data):
    """What a win sets off: their colour, the voice, the lights, the curtain, the TV, MixItUp."""
    p, nth, of, test = data["person"], data["nth"], data["of"], data["test"]
    if p.get("avatar"):
        hexed = await tv.avatar_color(p["avatar"])
        if hexed:
            p["color"] = "#" + hexed.lstrip("#")
            roulette_event("changed", None)
    if S["roulette_voice"]:
        speaker.announce(f"And the winner is… {p['name']}!" if nth == 1 else f"Winner number {nth}… {p['name']}!")
    if S["roulette_tv"]:
        payload = {"type": "roulette_win", "winner": game.view(p), "prize": data["prize"], "nth": nth, "of": of, "color": None}
        prep = asyncio.get_running_loop().create_future()
        prep.set_result({"payload": payload, "secs": 8.0, "color": None, "tier": 1, "raid": False, "clip_task": None, "clip_for": []})
        tv.screens["tv"].queue.put_nowait(({"type": "roulette_win"}, prep))
    if test:
        return
    ROULETTE_WINNERS.insert(0, {"name": p["name"], "login": p.get("login") or "", "platform": p["platform"], "from": p.get("from") or "",
                                "avatar": p.get("avatar") or "", "prize": data["prize"], "at": int(time.time())})
    save_winners()
    note_activity("roulette", {"user": {"display_name": p["name"], "avatar": p.get("avatar") or ""}, "platform": p["platform"], "prize": data["prize"]})
    cmd = S["roulette_command"]
    if cmd and mixit.base():
        mixit.start(cmd, "roulette", {"roulettewinner": p["name"], "roulettewinnerlogin": p.get("login") or p["name"],
                                      "rouletteprize": data["prize"], "rouletteplatform": p["platform"],
                                      "roulettenumber": str(nth), "roulettewinners": str(of)}, p.get("login") or p["name"])
    jobs = []
    if S["roulette_lights"] and S["govee_color_url"]:
        jobs.append(roulette_lights(p["color"]))
    if S["roulette_curtain_url"] and p.get("avatar", "").startswith("http"):
        jobs.append(tv.call_url(curtain_url(S["roulette_curtain_url"], p["avatar"])))
    await asyncio.gather(*jobs, return_exceptions=True)


async def roulette_lights(color):
    await tv.govee(color.lstrip("#"))
    await asyncio.sleep(8)
    await tv.govee(None)


async def follows_enough(user_id):
    """Twitch: does this person follow, for long enough? Unknown (no login, Twitch down) lets them in."""
    if not (twitch_live.auth and user_id):
        return True
    at, since = FOLLOWS.get(user_id, (0, None))
    if time.time() - at > 600:
        try:
            got = await twitch_live.get("channels/followers", {"broadcaster_id": twitch_live.auth["user_id"], "user_id": user_id})
            rows = got.get("data") or []
            since = wrapped.stamp(rows[0].get("followed_at")) if rows else None
            FOLLOWS[user_id] = (time.time(), since)
        except Exception as e:
            log.warning("roulette: couldn't check a follow (%s), letting them in", e)
            return True
    if not since:
        return False
    return time.time() - since >= float(S["roulette_follow_days"]) * 86400


async def roulette_chat(platform, d):
    """A chat message that might be for the roulette. d: {user, text, mod, user_id, color, shared}."""
    if not S["roulette_on"]:
        return
    text = (d.get("text") or "").strip()
    if not text.startswith("!"):
        return
    word, _, rest = text.partition(" ")
    word, start = word.lower(), S["roulette_start"].lower()
    shared = d.get("shared") or ""
    if shared and not S["roulette_shared"]:
        return
    mod = bool(d.get("mod")) and not shared and platform == "twitch"
    who = d["user"]
    login = (who.get("login") or who.get("user") or "").lower()
    key = ("tw:" + (d.get("user_id") or login)) if platform == "twitch" else "tt:" + login
    if word in (start, start + "test", "!roulettereset", "!reroll"):
        if not mod:
            return
        r = rest.strip().lower()
        if word == "!roulettereset":
            game.reset()
        elif word == "!reroll":
            game.reroll()
        elif word == start + "test":
            roulette_test(rest)
        elif r == "now":
            game.spin_now()
        elif re.fullmatch(r"\+\d{1,3}", r):
            game.add_time(int(r[1:]))
        else:
            game.start(rest)
            log.info("roulette: %s opened a lobby (%s, %d winner%s)", login, game.prize or "no prize", game.needed, "" if game.needed == 1 else "s")
        return
    if word == "!claim":
        if game.claim(key):
            speaker.announce(f"{who.get('name') or who.get('display') or login} claimed it!") if S["roulette_voice"] else None
        return
    if word != S["roulette_join"].lower() or not login:
        return
    why = ("no lobby open" + (f", the round is at '{game.phase}'" if game.phase != "idle" else "") if game.phase != "lobby"
           else "already in" if key in game.players
           else "a bot (the Credits tab's never list)" if login in credits_ignored(S["credits_ignore"])
           else "")
    if not why and platform == "twitch" and S["roulette_followers"] and not await follows_enough(d.get("user_id")):
        why = "not following (followers only)"
    name = who.get("name") or who.get("display") or login
    person = {"key": key, "name": name, "login": login, "avatar": who.get("avatar") or "", "platform": platform,
              "from": shared, "color": d.get("color") or ""}
    why = why or game.join(person)
    if why:
        log.info("roulette: %s (%s) can't join: %s", login, platform, why)
    elif platform == "twitch" and not person["avatar"]:
        later(roulette_avatar(who, key))        # their picture arrives a moment later; the join already counted


async def roulette_avatar(who, key):
    profile = await profile_for(who)
    if profile.get("avatar") and key in game.players:
        game.players[key]["avatar"] = profile["avatar"]
        roulette_event("changed", None)


def tiktok_chat(who, text):
    """TikTok LIVE chat: !watchtime, the roulette, the BRB games, then text to speech."""
    if S["tiktok_watch_on"] and text.strip().lower().split(" ")[0] == S["tiktok_watch_command"].lower():
        watch_time(who)
        return None
    if S["roulette_on"] and text.strip().startswith("!"):
        try:
            asyncio.get_running_loop().create_task(roulette_chat("tiktok", {"user": who, "text": text, "mod": False}))
        except RuntimeError:
            pass
    if brb.phase == "away" and who.get("user"):
        played = brb.chat({"login": "tt:" + who["user"].lower(), "name": who.get("display") or who["user"],
                           "avatar": who.get("avatar") or "", "platform": "tiktok"}, text)
        if played or text.strip().isdigit():
            return None                         # a move in a game ("2", "!push"), or a refused one: not one to read out
    return speaker.say(text, who["display"], source="tiktok")


# ── like moments and gift effects (3.0): videos and bursts over the stream ──
MOMENTS = {"queue": collections.deque(), "task": None, "lights_at": 0.0}
GIFTS_SEEN_FILE = CONFIG / "tiktok_gifts.json"


def media_video(name, longest=20.0):
    """A video in media/ by name, if it's there: its address and length."""
    p = media_path(name)
    if not p or p.suffix.lower() not in VIDEO_EXT:
        return None
    return {"src": f"/media/{p.name}", "seconds": min(longest, vibesmas.video_seconds(p) or 8.0)}


def like_video():
    return media_video(S["tiktok_like_moment_video"])


def liked(who, before, after):
    """One viewer's likes this live went from before to after (TikTok sends them in bursts)."""
    at = int(S["tiktok_like_moment_at"])
    if S["tiktok_like_moment_on"] and before < at <= after:
        known = tiktok_stats.data["likers"].get((who.get("user") or who.get("display") or "").lower(), {})     # an earlier burst may have had their picture
        like_moment({"name": who.get("display") or who.get("user") or "Someone", "avatar": who.get("avatar") or known.get("avatar") or "", "likes": at})


def like_moment(person, test=False):
    """Queue the moment for the TikTok overlay. Returns why not, or None."""
    video = like_video()
    if not video:
        return "pick a video first"
    waiting = sum(1 for m in MOMENTS["queue"] if m["skippable"])
    if waiting >= LIKE_QUEUE_MAX:
        log.info("tiktok: like moment for %s skipped, %d already waiting", person["name"], waiting)
        return "too many waiting"
    msg = {"type": "like_moment", "video": {**video, "volume": S["tiktok_like_moment_volume"]},
           "key": S["tiktok_like_moment_key"], "place": S["tiktok_like_moment_place"],
           "name": S["tiktok_like_moment_name"], "person": {**person, "test": test}}
    seconds = video["seconds"]
    if S["tiktok_like_moment_name"] and S["tiktok_like_moment_reveal"] > 0:     # their name at the pop, then a fade
        msg.update(reveal=S["tiktok_like_moment_reveal"], hold=S["tiktok_like_moment_hold"])
        seconds = max(seconds, msg["reveal"] + (msg["hold"] or 1) + LIKE_FADE)   # never cut short by a short video
    return queue_moment(msg, [TIKTOK_OVERLAY], seconds, skippable=True)


def queue_moment(msg, screens, seconds, skippable=False, welcome=False):
    """Videos and big cards take turns (they'd cover each other). Big welcomes wait behind
    everything else: a flood of new people never holds up a gift. Returns why not, or None."""
    q = MOMENTS["queue"]
    if not skippable and sum(1 for m in q if not m["skippable"] and m["welcome"] == welcome) >= (WELCOMES_MAX if welcome else GIFT_VIDEOS_MAX):
        log.warning("tiktok: too many %s already waiting, skipping one", "welcomes" if welcome else "gift videos")
        return "too many waiting"
    item = {"msg": msg, "screens": screens, "seconds": seconds, "skippable": skippable, "welcome": welcome}
    at = len(q) if welcome else next((i for i, m in enumerate(q) if m["welcome"]), len(q))
    q.insert(at, item)
    if not MOMENTS["task"] or MOMENTS["task"].done():
        MOMENTS["task"] = later(play_moments())
    return None


async def play_moments():
    """One at a time. They don't wait for alerts, and alerts don't wait for them."""
    q = MOMENTS["queue"]
    while q:
        m = q.popleft()
        for screen in m["screens"]:
            await tv.broadcast(m["msg"], screen)
        await asyncio.sleep(m["seconds"] + LIKE_GAP)


# ── goals, shares, welcomes, streaks and !watchtime (3.1) ──
CARDS = {"queue": collections.deque(), "task": None, "watch": {}}
TT_TESTER = {"user": "tiktok_tester", "display": "TikTok Tester", "avatar": ""}


# bright enough to read on a dark card, and easy to tell apart
CARD_COLORS = ["#25f4ee", "#ff5c8a", "#ffc34d", "#b483ff", "#3ddc84", "#ff8a3d", "#5aa9ff", "#ff6bf0"]
COLOR_BAG = {"left": [], "last": ""}


def card_color():
    """The next card's colour: all of them in a shuffled order, then again, never the same twice in a row."""
    if not S["tiktok_cards_colors"]:
        return {}
    if not COLOR_BAG["left"]:
        bag = random.sample(CARD_COLORS, len(CARD_COLORS))
        if bag[-1] == COLOR_BAG["last"]:
            bag.reverse()
        COLOR_BAG["left"] = bag
    COLOR_BAG["last"] = COLOR_BAG["left"].pop()
    return {"color": COLOR_BAG["last"]}


def small_card(card, person, title, line, extra=None, first=False):
    """A small card on the TikTok overlay, one at a time. first: someone asked for it. Returns why not, or None."""
    q = CARDS["queue"]
    if card in ("back", "share") and len(q) >= CARDS_MAX:
        return "too many waiting"
    msg = {"type": "viewer_card", "card": card, "place": S["tiktok_cards_place"], "seconds": CARD_SECONDS[card],
           "person": {"name": person.get("name") or "Someone", "avatar": person.get("avatar") or ""}, "title": title, "line": line, **card_color(), **(extra or {})}
    if first:
        q.insert(next((i for i, m in enumerate(q) if m["card"] != card), len(q)), msg)
    else:
        q.append(msg)
    if not CARDS["task"] or CARDS["task"].done():
        CARDS["task"] = later(play_cards())
    return None


async def play_cards():
    q = CARDS["queue"]
    while q:
        msg = q.popleft()
        await tv.broadcast(msg, TIKTOK_OVERLAY)
        await asyncio.sleep(msg["seconds"] + LIKE_GAP)


def big_card(card, person, title, line):
    """A big welcome in the middle. They queue, and go a little quicker when many wait."""
    waiting = sum(1 for m in MOMENTS["queue"] if m["welcome"])
    secs = 6.0 if waiting < 4 else 4.0
    return queue_moment({"type": "viewer_welcome", **card_color(), "card": card, "seconds": secs, "title": title, "line": line,
                         "person": {"name": person.get("name") or "Someone", "avatar": person.get("avatar") or ""}}, [TIKTOK_OVERLAY], secs, welcome=True)


def crowd_on():
    """The viewer list is only kept while something uses it."""
    return any(S[k] for k in ("tiktok_welcome_new", "tiktok_welcome_back", "tiktok_welcome_away", "tiktok_streaks_on", "tiktok_watch_on"))


def crowd_live():
    """Make sure the viewer list knows which live is on."""
    room = tiktok_stats.data.get("room")
    if tiktok.state == "live" and room:
        crowd.learn(CONFIG / "wrapped.db")
        crowd.went_live(room)


def crowd_tick():
    """Every 10 seconds."""
    if crowd_on() and tiktok.state == "live":
        if not crowd.live:
            crowd_live()
        crowd.tick(True)
    elif crowd.db and not S["tiktok_enabled"]:
        crowd.tick(False)
    else:
        crowd.commit()


def left_wrapped(key):
    """They typed !wrapped off: nothing is kept about them here either."""
    return bool(rec.db) and rec.db.execute("SELECT 1 FROM people WHERE platform = 'tiktok' AND key = ? AND off = 1", (key,)).fetchone() is not None


def viewer_seen(kind, who):
    """Any sign of someone on the TikTok live (TikTok says who joins, never who leaves)."""
    key = key_of(who)
    if not crowd_on() or not key or key in (S["tiktok_username"].lower(), "tiktok_tester") or key in credits_ignored(S["credits_ignore"]):
        return
    if left_wrapped(key):
        crowd.forget(key)
        return
    if tiktok.state == "live" and crowd_room() != str(tiktok_stats.data.get("room")):
        crowd_live()
    seen = crowd.seen(who, active=kind != "join", chat=kind == "chat", grace=S["tiktok_streak_grace"])
    if seen:
        greet(seen)


def crowd_room():
    if not crowd.live:
        return None
    row = crowd.db.execute("SELECT room FROM lives WHERE id = ?", (crowd.live,)).fetchone()
    return row["room"] if row else None


def loyal(n):
    return n in LOYAL or (n > 100 and n % 50 == 0)


def greet(v):
    """Which card, if any, this sign of someone is worth."""
    if v["new"]:
        if S["tiktok_welcome_new"] and crowd.lives_before() >= int(S["tiktok_welcome_learn"]):
            big_card("new", v, "Welcome!", "First time here!")
        return
    if v["arrived"] and v["before"] and S["tiktok_welcome_away"] and v["away"] >= S["tiktok_welcome_days"] * 86400:
        big_card("away", v, "Welcome back!", "We missed you!")
    elif v["arrived"] and S["tiktok_welcome_back"] and v["before"] >= S["tiktok_welcome_lives"] and not (v["grew"] and S["tiktok_streaks_on"] and loyal(v["streak"])):
        small_card("back", v, f"Welcome back, {v['name']}!", f"On a {v['streak']} Stream streak!" if v["streak"] > 1 and v["grew"] else "Good to see you",
                   {"count": v["streak"]} if v["streak"] > 1 and v["grew"] else None)
    if v["grew"] and S["tiktok_streaks_on"] and loyal(v["streak"]):
        q = CARDS["queue"]                          # their "welcome back" still waiting: this one says it better
        for m in [m for m in q if m["card"] == "back" and m["person"]["name"] == v["name"]]:
            q.remove(m)
        small_card("streak", v, v["name"], f"is on a {v['streak']} Stream streak!", {"count": v["streak"]})


def watch_card(person, watched, visits, streak):
    """The !watchtime card. Returns its message's words."""
    extra, need = {"visits": visits, "streak": streak}, S["tiktok_watch_hours"] * 3600
    if need:
        extra["need"] = {"part": round(min(1.0, watched / need), 3), "done": watched >= need,
                         "text": "Ready to play!" if watched >= need else f"{duration(max(60, need - watched))} until you can play"}
    line = duration(watched)
    small_card("watch", person, person["name"], line, extra, first=True)
    return line


def watch_time(who):
    """Someone typed !watchtime (their message already counted as a sign of them)."""
    key, now = key_of(who), time.monotonic()
    if now - CARDS["watch"].get(key, -WATCH_AGAIN) < WATCH_AGAIN:
        return None
    p = crowd.person(key)
    if not p:
        return None
    if len(CARDS["watch"]) > 500:
        CARDS["watch"].clear()
    CARDS["watch"][key] = now
    return watch_card({"name": p["name"], "avatar": p["avatar"]}, p["watched"], p["visits"], p["streak"])


def shared_live(who):
    """Someone shared the live: a card, and one closer to the share goal."""
    tiktok_stats.share()
    if S["tiktok_share_on"]:
        share_card({"name": who.get("display") or who.get("user"), "avatar": who.get("avatar")}, tiktok_stats.data["shares"])


def share_card(person, n):
    goal = goals_now().get("shares")
    extra = {"goal": {"n": min(n, goal["at"]), "at": goal["at"], "text": goal["text"]}} if goal else {}
    return small_card("share", person, person["name"] or "Someone", "shared the LIVE!", extra)


# goals: likes and shares, each a ladder of steps that unlock something
def clean_goals(val):
    if not isinstance(val, dict):
        return None, "tiktok_goals: must be an object"
    out = {}
    for kind in ("likes", "shares"):
        steps = {}
        for g in (val.get(kind) or []) if isinstance(val.get(kind) or [], list) else []:
            try:
                at = int(float(g.get("at") or 0))
            except (AttributeError, TypeError, ValueError):
                return None, f"tiktok_goals: {kind}: each goal needs a number"
            if at <= 0:
                continue
            do = str(g.get("do") or "confetti")
            if do not in GOAL_DOES:
                return None, f"tiktok_goals: {at:,} {kind}: must be one of " + ", ".join(GOAL_DOES)
            video, command = str(g.get("video") or "").strip(), str(g.get("command") or "").strip()
            if do == "video" and not media_video(video):
                return None, f"The goal at {at:,} {kind}: pick a video from the media folder"
            if do == "command" and not mixitup.ID_RE.match(command):
                return None, f"The goal at {at:,} {kind}: pick a MixItUp command"
            steps[at] = {"at": min(at, 1000000000), "do": do, "text": " ".join(str(g.get("text") or "").split())[:40],
                         "video": video if do == "video" else "", "key": g.get("key") is not False,
                         "prize": " ".join(str(g.get("prize") or "").split())[:60] if do == "roulette" else "",
                         "command": command if do == "command" else ""}
        out[kind] = [steps[at] for at in sorted(steps)][:GOALS_MAX]
    return out, None


def goals_now():
    """The goal each count is going for now (the last one, done, once they're all reached)."""
    out = {}
    for kind, steps in (S["tiktok_goals"] or {}).items():
        if steps:
            n = tiktok_stats.data.get(kind, 0)
            g = next((g for g in steps if g["at"] > n), steps[-1])
            out[kind] = {"at": g["at"], "text": g["text"], "done": n >= g["at"]}
    return out


def check_goals(kind, before, after, burst):
    """The live's likes or shares went up. Passing several at once (after a break in the connection) plays only the biggest."""
    reached = [g for g in (S["tiktok_goals"] or {}).get(kind) or [] if before < g["at"] <= after]
    if not before and after > burst:                # Vibe TV came in partway: what was passed before that is old news
        reached = [g for g in reached if g["at"] > after - burst]
    if reached:
        tiktok_stats.changed(force_save=True)       # so a restart can't play it again
        goal_reached(kind, reached[-1])


def goal_reached(kind, g):
    """Show it, then set off what it unlocks. Returns what that was, or why not."""
    steps = (S["tiktok_goals"] or {}).get(kind) or []
    after = next((s for s in steps if s["at"] > g["at"]), None)
    queue_moment({"type": "goal", **card_color(), "kind": kind, "at": g["at"], "text": g["text"], "seconds": 6.0, "confetti": g["do"] != "none",
                  "next": {"at": after["at"], "text": after["text"]} if after else None}, [TIKTOK_OVERLAY], 4.0 if g["do"] == "video" else 6.0)
    log.info("tiktok: goal of %d %s reached (%s)", g["at"], kind, g["do"])
    if g["do"] == "lights":
        if not S["govee_color_url"]:
            return "no lights set up"
        later(goal_lights())
    elif g["do"] == "video":
        video = media_video(g["video"])
        if not video:
            return "its video is missing"
        queue_moment({"type": "gift_fx", "fx": "video", "video": {**video, "volume": S["tiktok_goal_volume"]}, "key": g["key"], "place": "center"},
                     [TIKTOK_OVERLAY], video["seconds"])
    elif g["do"] == "roulette":
        if not S["roulette_on"]:
            return "the roulette is off"
        if game.phase != "idle":
            return "a roulette is already running"
        game.start(g["prize"])
    elif g["do"] == "command":
        if not mixit.base():
            return "MixItUp isn't set up"
        mixit.start(g["command"], "goal", {"tiktokgoal": str(g["at"]), "tiktokgoalkind": kind, "tiktokgoaltext": g["text"]}, str(g["at"]))
    return g["do"]


async def goal_lights():
    """A few seconds of colours (an alert on the TVs has the lights while it shows)."""
    for color in ("fe2c55", "25f4ee", "ffc34d", "b483ff", "3ddc84", "fe2c55"):
        if tv.current:
            return
        await tv.govee(color)
        await asyncio.sleep(GOAL_LIGHTS_SECONDS)
    if not tv.current:
        await tv.govee(None)


# gift effects
def clean_effect(e, where):
    """One effect from the settings page. Returns (effect, error)."""
    if not isinstance(e, dict):
        return None, f"{where}: must be an object"
    fx = str(e.get("fx") or "none")
    if fx not in GIFT_FX:
        return None, f"{where}: effect must be one of " + ", ".join(GIFT_FX)
    video = str(e.get("video") or "").strip()
    if fx == "video" and not media_video(video):
        return None, f"{where}: pick a video from the media folder"
    return {"fx": fx, "video": video if fx == "video" else "", "key": e.get("key") is not False,
            "lights": e.get("lights") is True, "tv": e.get("tv") is True}, None


def clean_gift_fx(val):
    if not isinstance(val, dict):
        return None, "tiktok_gift_fx: must be an object"
    tiers, favs = {}, []
    for name, _ in GIFT_TIERS:
        e, err = clean_effect((val.get("tiers") or {}).get(name, GIFT_FX_DEFAULT[name]), f"tiktok_gift_fx: {name} gifts")
        if err:
            return None, err
        tiers[name] = e
    seen = set()
    for f in (val.get("favs") or [])[:GIFT_FAVS_MAX]:
        gift = " ".join(str((f or {}).get("gift") or "").split())[:40] if isinstance(f, dict) else ""
        if not gift or gift.lower() in seen:
            continue
        e, err = clean_effect(f, f"tiktok_gift_fx: {gift}")
        if err:
            return None, err
        seen.add(gift.lower())
        favs.append({"gift": gift, **e})
    return {"tiers": tiers, "favs": favs}, None


def gift_fx_settings():
    """The saved tiers and favourites, with the defaults for anything never saved."""
    saved = S["tiktok_gift_fx"] or {}
    tiers = {name: {"fx": "none", "video": "", "key": True, "lights": False, "tv": False,
                    **GIFT_FX_DEFAULT[name], **(saved.get("tiers") or {}).get(name, {})} for name, _ in GIFT_TIERS}
    return {"tiers": tiers, "favs": saved.get("favs") or []}


def gift_tier(coins):
    return next(name for name, low in reversed(GIFT_TIERS) if coins >= low or name == "small")


def gift_effect(name, coins):
    """(where it came from, effect) for a gift: its favourite, else its tier."""
    fx = gift_fx_settings()
    fav = next((f for f in fx["favs"] if f["gift"].lower() == str(name).lower()), None)
    return (fav["gift"], fav) if fav else (gift_tier(coins), fx["tiers"][gift_tier(coins)])


def load_gifts_seen():
    try:
        return json.loads(GIFTS_SEEN_FILE.read_text("utf-8"))
    except (OSError, ValueError):
        return {}


GIFTS_SEEN = load_gifts_seen()


def remember_gift(name, image, coins_each):
    """Every gift your viewers send, for the favourites list (its picture and coins)."""
    name = str(name or "")[:40]
    if not name or name == "Gift":
        return
    was = GIFTS_SEEN.get(name)
    now = {"image": image or (was or {}).get("image", ""), "coins": int(coins_each or 0)}
    if was == now or (not was and len(GIFTS_SEEN) >= GIFTS_SEEN_MAX):
        return
    GIFTS_SEEN[name] = now
    try:
        tmp = GIFTS_SEEN_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(GIFTS_SEEN), "utf-8")
        os.replace(tmp, GIFTS_SEEN_FILE)
    except OSError as e:
        log.warning("couldn't save the TikTok gift list: %s", e)


def gifted(who, name, image, coins_each, count, test=False):
    """A TikTok gift (a combo arrives once, with its count). Returns (ok, what it set off or why not)."""
    if not test:
        remember_gift(name, image, coins_each)
    if not S["tiktok_gift_fx_on"] and not test:
        return False, "gift effects are off"
    coins = max(0, int(coins_each or 0)) * max(1, int(count or 1))
    source, e = gift_effect(name, coins)
    if e["fx"] == "none" and not e["lights"]:
        return False, f"{source}: no effect"
    screens = [TIKTOK_OVERLAY] + (["tv"] if e["tv"] else [])
    if e["lights"]:
        later(gift_lights(image))
    if e["fx"] == "video":
        video = media_video(e["video"])
        if not video:
            return False, f"{source}: its video is missing"
        msg = {"type": "gift_fx", "fx": "video", "video": {**video, "volume": S["tiktok_gift_fx_volume"]},
               "key": e["key"], "place": S["tiktok_gift_fx_place"], "gift": {"name": name, "image": image}, "count": count}
        why = queue_moment(msg, screens, video["seconds"])
        return (False, why) if why else (True, f"{source}: video")
    if e["fx"] != "none":
        msg = {"type": "gift_fx", "fx": e["fx"], "gift": {"name": name, "image": image}, "count": count, "coins": coins}
        for screen in screens:
            later(tv.broadcast(msg, screen))
    return True, f"{source}: {e['fx']}" + (" + lights" if e["lights"] else "")


def gift_streak(who, name, image, coins_each, count, done=False, test=False):
    """A combo, tap by tap: the overlay's live counter. done: the combo ended (the effect plays)."""
    if not test and not (S["tiktok_gift_fx_on"] and S["tiktok_gift_streak_on"]):
        return None
    key = f"{(who.get('user') or '').lower()}|{str(name).lower()}"
    now = time.monotonic()
    if not done and now - STREAKS.get(key, -1) < STREAK_GAP:
        return None
    if done:
        if STREAKS.pop(key, None) is None:
            return None                         # never counted: a single gift, nothing to wrap up
    else:
        if len(STREAKS) > 200:
            STREAKS.clear()
        STREAKS[key] = now
    msg = {"type": "gift_streak", "key": key, "done": done, "place": S["tiktok_gift_streak_place"],
           "person": {"name": who.get("display") or who.get("user") or "Someone", "avatar": who.get("avatar") or ""},
           "gift": {"name": name, "image": image}, "count": max(1, int(count or 1)),
           "coins": max(0, int(coins_each or 0)) * max(1, int(count or 1))}
    later(tv.broadcast(msg, TIKTOK_OVERLAY))
    return msg


async def test_streak(taps=25, every=0.12):
    """A pretend Rose combo on the overlay, then its effect."""
    who = {"user": "tiktok_tester", "display": "TikTok Tester", "avatar": ""}
    image = GIFTS_SEEN.get("Rose", {}).get("image", "")
    for n in range(1, taps + 1):
        gift_streak(who, "Rose", image, 1, n, test=True)
        await asyncio.sleep(every)
    gift_streak(who, "Rose", image, 1, taps, done=True, test=True)
    gifted(who, "Rose", image, 1, taps, test=True)


async def gift_lights(image):
    """The lights in the gift's colour for a few seconds (not more often than every few seconds).
    An alert on the TVs has the lights while it shows: this never cuts in or resets them."""
    if not S["govee_color_url"] or tv.current or time.monotonic() - MOMENTS["lights_at"] < GIFT_LIGHTS_GAP:
        return
    MOMENTS["lights_at"] = time.monotonic()
    color = await tv.avatar_color(image) or "fe2c55"
    if tv.current:
        return
    await tv.govee(color)
    await asyncio.sleep(GIFT_LIGHTS_SECONDS)
    if not tv.current:
        await tv.govee(None)


TEST_NAMES = ["PixelPanda", "DanceQueen", "NightOwlTV", "LuckyLuna", "SunnyVibes", "TacoTues", "MoonWalker", "CoolCat", "StarDust",
              "GamerGrl22", "Rainbowz", "LoFiLarry", "SirSnacks", "Bloop", "Kittenzz", "MangoMood", "VelvetVox", "Zuzu", "JellyJam", "CrispyKale",
              "Waffles", "Glimmer", "OrbitOtter", "Tofu", "Breezy", "FizzPop", "Jumbo", "Lilac", "Marbles", "Nimbus"]


def roulette_test(rest="", players=20):
    """A round with made-up players: everything plays, but no MixItUp, no winners list, no curtain."""
    game.start(rest or "Test prize", test=True)
    for i in range(players):
        n = TEST_NAMES[i % len(TEST_NAMES)] + (str(i // len(TEST_NAMES) + 1) if i >= len(TEST_NAMES) else "")
        game.join({"key": f"test:{n}", "name": n, "login": n.lower(), "avatar": "", "platform": "tiktok" if i % 3 == 1 else "twitch", "from": ""})
    return True


async def roulette_ticker():
    while True:
        await asyncio.sleep(0.25)
        try:
            game.tick()
        except Exception as e:
            log.warning("roulette: %s", e)


# ── Wrapped: recording the year ──────────────────────────────────────────

async def fetch_json(url):
    async with tv.session.get(url, timeout=aiohttp.ClientTimeout(total=20)) as r:
        if r.status == 404:
            return None
        r.raise_for_status()
        return await r.json(content_type=None)


async def wrapped_tick(now, due):
    """Every 10 seconds: save, and whatever is due (due: task -> when next)."""
    def is_due(what, every):
        if now < due.get(what, 0):
            return False
        due[what] = now + every
        return True

    async def attempt(what, coro):
        try:
            await coro
            rec.trouble.pop(what, None)
        except Exception as e:
            rec.trouble[what] = f"{what}: {type(e).__name__}: {e}"[:200]
            log.warning("wrapped: %s", rec.trouble[what])

    if is_due("check", 60):
        auth = twitch_live.auth
        if auth and S["twitch_client_id"]:
            if is_due("emotes", 3600):
                await attempt("emote lists", rec.load_emotes(fetch_json, auth["user_id"]))
            await attempt("live check", rec.poll_twitch(twitch_live.get, auth["user_id"], "moderator:read:chatters" in (auth.get("scopes") or [])))
            if is_due("follows", 900) and rec.on and rec.open():
                await attempt("follower check", rec.check_follows(twitch_live.get, auth["user_id"]))
            if "channel:read:subscriptions" in (auth.get("scopes") or []) and is_due("subscribers", 3600) and rec.on and rec.open():
                await attempt("subscriber list", rec.list_subscribers(twitch_live.get, auth["user_id"]))
            if is_due("missed", 6 * 3600):
                await attempt("missed streams", rec.find_missed(twitch_live.get, auth["user_id"]))
        room = tiktok_stats.data.get("room")
        if tiktok.state == "live" and room:
            rec.record("went_live", "tiktok", room)
            rec.record("check", "tiktok", True, int(tiktok_stats.data.get("viewers") or 0))
        else:
            rec.record("check", "tiktok", False)
    if rec.db and is_due("quiet", 900):
        rec.silent = wrapped.health.quiet(rec.db)
    rec.commit()
    if rec.db and rec.to_purge:
        rec.to_purge = False
        await asyncio.to_thread(rec.purge_backups, rec.opted_out())
    hour = time.localtime().tm_hour
    if rec.db and rec.backed_up != rec.day() and (hour >= 5 or not rec.backup_files()):
        if (rec.backups / f"wrapped-{rec.day()}.db").exists():
            rec.backed_up = rec.day()
        elif is_due("backup", 900):
            await attempt("backup", asyncio.to_thread(rec.backup))


async def wrapped_ticker():
    due = {}
    while True:
        try:
            crowd_tick()
        except Exception as e:
            log.warning("viewers: %s", e)
        try:
            if rec.on and rec.open():
                await wrapped_tick(time.time(), due)
        except Exception as e:
            log.warning("wrapped: %s", e)
        await asyncio.sleep(10)


def wrapped_sync():
    """After the settings change: the first time it's on, the count starts."""
    if rec.on:
        rec.start()
    else:
        rec.commit()


# ── helpers ──────────────────────────────────────────────────────────────

def clean_user(raw):
    """Keeps the capitals as typed, so the card reads 'CoolStreamer' even
    without Twitch API keys."""
    user = (raw or "").strip().lstrip("@")
    if not USERNAME_RE.match(user):
        raise web.HTTPBadRequest(text="bad username")
    return user


def flag(request, name, default=None):
    val = request.query.get(name)
    if val is None:
        return default
    return val.lower() in ("1", "true", "yes", "on")


def queued(dests=None):
    body = {"ok": True, "queued": tv.screens["tv"].queue.qsize(),
            "queued_overlay": tv.screens["overlay"].queue.qsize()}
    if dests is not None:
        body["screens"] = dests
    return web.json_response(body)


def screen_param(request):
    """?screen=tv|overlay|both on any alert URL: overrides where it plays."""
    v = (request.query.get("screen") or "").strip().lower()
    if v and v not in ROUTE_CHOICES:
        raise web.HTTPBadRequest(text="screen must be tv, overlay or both")
    return v or None


# ── MixItUp endpoints (behaviour unchanged) ──────────────────────────────

async def index(request):
    return web.FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


async def credits_page(request):
    """End credits for an "Ending" scene in OBS."""
    return web.FileResponse(STATIC / "credits.html", headers={"Cache-Control": "no-cache"})


async def tiktok_widget(request):
    """/tiktok/overlay, /tiktok/likes, /tiktok/likers, /tiktok/gifters, /tiktok/combined, /tiktok/commands"""
    if request.match_info["kind"] == "overlay":         # the stream overlay's page, with only the TikTok part
        return web.FileResponse(STATIC / "overlay.html", headers={"Cache-Control": "no-cache"})
    if request.match_info["kind"] == "commands":
        return web.FileResponse(STATIC / "commands.html", headers={"Cache-Control": "no-cache"})
    if request.match_info["kind"] not in ("likes", "likers", "gifters", "combined"):
        raise web.HTTPNotFound(text="use /tiktok/overlay, /tiktok/likes, /tiktok/likers, /tiktok/gifters, /tiktok/combined or /tiktok/commands")
    return web.FileResponse(STATIC / "tiktok.html", headers={"Cache-Control": "no-cache"})


async def credits_seen(request):
    """/credits/seen/<user>?role=mod|vip[&avatar=]: thank them in the credits.
    From MixItUp: an Entrance Command for each mod (or VIP)."""
    role = (request.query.get("role") or "mod").strip().lower()
    if role not in ("mod", "vip"):
        raise web.HTTPBadRequest(text="role must be mod or vip")
    user = clean_user(request.match_info["user"])
    profile = await tv.build_profile({"user": user, "avatar": request.query.get("avatar"),
                                      "display": request.query.get("display")})
    session.seen(profile, role)
    return web.json_response({"ok": True, "role": role, "count": len(session.data["people"][role + "s"])})


async def credits_reset(request):
    """A new stream: MixItUp's Stream Start event calls this."""
    session.reset()
    return web.json_response({"ok": True})


async def credits_play(request):
    """Start the credits again on every open credits page (e.g. a Stream Deck button)."""
    await tv.broadcast({"type": "credits_play", "data": session.snapshot()}, "credits")
    return web.json_response({"ok": True, "pages": tv.count("credits")})


async def tiktok_reset(request):
    tiktok_stats.reset(tiktok_stats.data.get("room"))
    return web.json_response({"ok": True})


async def brb_page(request):
    """The Be right back screen: an OBS Browser Source, and the TV while you're away."""
    return web.FileResponse(STATIC / "brb.html", headers={"Cache-Control": "no-cache"})


async def brb_start(request):
    """/brb/start[?minutes=5]: you're stepping away (a Stream Deck button, MixItUp, Settings)."""
    raw = request.query.get("minutes")
    if raw is not None and not raw.isdigit():
        raise web.HTTPBadRequest(text="minutes must be a number")
    brb.start(int(raw) if raw else None)
    return web.json_response({"ok": True, "minutes": brb.st["minutes"], "pages": tv.count("brb")})


async def brb_back(request):
    """/brb/back: you're back. Shows what chat got up to, then goes away."""
    return web.json_response({"ok": True, "was_away": brb.back()})


async def brb_stop(request):
    """/brb/stop: hide the BRB screen straight away (skips the recap)."""
    brb.stop()
    return web.json_response({"ok": True})


async def roulette_page(request):
    """/roulette: the roulette on its own, for a separate source (a vertical TikTok scene)."""
    return web.FileResponse(STATIC / "roulette.html", headers={"Cache-Control": "no-cache"})


async def api_roulette(request):
    """The settings page's buttons: start, test, now, more, reroll, cancel."""
    action = request.match_info["action"]
    body = await request.json() if request.can_read_body else {}
    if action == "start":
        n = max(1, min(rl_game.MAX_WINNERS, int(body.get("winners") or 1)))
        ok = game.start(" ".join(str(body.get("prize") or "").split())[:80])
        game.needed = n                     # from the settings page the number is its own box
        roulette_event("changed", None)
    elif action == "test":
        n = max(1, min(rl_game.MAX_WINNERS, int(body.get("winners") or 1)))
        ok = roulette_test(f"{n} test prizes" if n > 1 else "", players=max(2, min(60, int(body.get("players") or 20))))
    elif action == "now":
        ok = game.spin_now()
    elif action == "more":
        ok = game.add_time(30)
    elif action == "reroll":
        ok = game.reroll()
    elif action == "cancel":
        game.reset()
        ok = True
    else:
        raise web.HTTPNotFound(text="start, test, now, more, reroll or cancel")
    return web.json_response({"ok": bool(ok), "phase": game.phase})


async def api_roulette_state(request):
    return web.json_response({"phase": game.phase, "count": len(game.players), "test": game.test, "winners": ROULETTE_WINNERS[:15]})


async def starjar_page(request):
    """/stars: the stars on their own, for a separate source. (/starjar was its address in 3.7.)"""
    return web.FileResponse(STATIC / "starjar.html", headers={"Cache-Control": "no-cache"})


async def api_starjar_state(request):
    return web.json_response({"total": len(jar.stars), "people": jar.people(), "winners": jar.winners[:15], "twitch": bool(twitch_live.auth),
                              "cleared": [{"at": c["at"], "count": len(c["stars"])} for c in jar.cleared]})


async def api_starjar(request):
    """The settings page's buttons."""
    action = request.match_info["action"]
    body = await request.json() if request.can_read_body else {}
    if action == "test":
        try:
            ok = starjar_test(str(body.get("what")), int(body.get("n") or 30), {2: 2, 3: 3}.get(int(body.get("tier") or 1), 1))
        except (TypeError, ValueError):
            ok = False
        return web.json_response({"ok": ok, "result": "Playing with made-up stars" if ok else "Unknown test"})
    if not S["starjar_on"]:
        return web.json_response({"ok": False, "result": "Switch the stars on and save first"})
    if action == "draw":
        ok, said = starjar_draw()
    elif action == "clear":
        n = starjar_clear()
        ok, said = bool(n), f"Cleared {stars_word(n)}. A copy is kept, so you can undo it" if n else "There are no stars to clear"
    elif action == "undo":
        n = starjar_undo(body.get("at"))
        ok, said = bool(n), f"Brought back {stars_word(n)}" if n else "Nothing to bring back"
    elif action in ("show", "hide"):
        starjar_push(action)
        ok, said = True, "Showing the stars" if action == "show" else "Hidden"
    elif action == "add":                       # people who already have stars, or one more from the list
        good, bad = starjar.read_lines(body.get("lines") or "")
        names = {s["login"]: s["name"] for s in jar.stars}
        n = sum(len(jar.add(names.get(name.lower(), name), name, "", tier, k)) for name, k, tier in good)
        starjar_push()
        ok, said = bool(n), f"Added {stars_word(n)}" if n else "No stars added"
        if bad:
            said += f". Couldn't read: {', '.join(bad[:3])}"
    elif action == "more":                      # the + beside someone
        star = next((s for s in jar.stars if s["login"] == str(body.get("login") or "")), None)
        ok, said = bool(star and jar.add(star["name"], star["login"], star["uid"])), "Added 1 star"
        starjar_push()
    elif action == "remove":
        n = jar.remove(str(body.get("login") or ""), 1)
        starjar_push()
        ok, said = bool(n), "Took away 1 star" if n else "They have no stars"
    else:
        raise web.HTTPNotFound(text="draw, clear, undo, show, hide, add, more, remove or test")
    return web.json_response({"ok": ok, "result": said})


async def overlay_page(request):
    """The transparent stream overlay, for an OBS Browser Source."""
    return web.FileResponse(STATIC / "overlay.html", headers={"Cache-Control": "no-cache"})


async def favicon(request):
    return web.FileResponse(STATIC / "icon" / "favicon.ico", headers={"Cache-Control": "max-age=86400"})


RELOADED = set()        # old pages told to load themselves again


async def ws_handler(request):
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(request)
    preview = request.query.get("preview") == "1"
    asked = request.query.get("screen")
    screen = asked if asked in SCREENS + WIDGET_SCREENS else "tv"
    size = request.query.get("size", "")
    tv.clients[ws] = {"screen": screen, "preview": preview, "size": size if re.fullmatch(r"\d{1,5}x\d{1,5}", size) else ""}
    who = f"{screen}{' preview' if preview else ''}"
    log.info("%s connected (%d tv, %d overlay)", who, tv.count("tv"), tv.count("overlay"))
    await ws.send_str(json.dumps({"type": "hello", "version": VERSION, "screen": screen, **screen_info()}))
    old = (request.remote, screen)
    if not preview and not request.query.get("fresh") and old not in RELOADED:
        RELOADED.add(old)                       # a page from before 3.2.1, left open through the update: once, so it can't loop
        await ws.send_str(json.dumps({"type": "reload"}))
    if screen == "tiktok":
        await ws.send_str(json.dumps(stats_message()))
    elif screen == "credits":
        await ws.send_str(json.dumps({"type": "credits_data", "data": session.snapshot()}))
    elif screen == "brb":
        await ws.send_str(json.dumps({"type": "brb", "data": brb_snapshot()}))
    if screen in ("overlay", "roulette"):
        await ws.send_str(json.dumps(roulette_message()))
    if screen in ("overlay", "starjar"):
        await ws.send_str(json.dumps(starjar_message(screen)))
    if screen == "tv" and BRB_SHOWN["tv"]:
        await ws.send_str(json.dumps({"type": "brb_show", "on": True}))
    if tv.hype and screen in destinations("hype"):     # a screen that (re)connects mid hype train
        await ws.send_str(json.dumps(tv.hype_message()))
    try:
        async for _ in ws:
            pass
    finally:
        tv.clients.pop(ws, None)
        log.info("%s disconnected (%d tv, %d overlay)", who, tv.count("tv"), tv.count("overlay"))
    return ws


def _card_event(request, kind):
    ev = {"type": kind, "user": clean_user(request.match_info["user"]),
          "avatar": request.query.get("avatar"), "display": request.query.get("display"),
          "game": request.query.get("game"), "clip": flag(request, "clip"),
          "sound": flag(request, "sound"), "screen": screen_param(request), "test": bool(flag(request, "test"))}
    if kind == "raid":
        viewers = request.query.get("viewers", "").strip()
        ev["viewers"] = int(viewers) if viewers.isdigit() else None
    return ev


async def shoutout(request):
    return queued(tv.dispatch(_card_event(request, "shoutout")))


async def raid(request):
    return queued(tv.dispatch(_card_event(request, "raid")))


async def follow(request):
    ev = _card_event(request, "follow")
    ev["clip"] = False
    return _queue_or_skip(ev)


def _count(request):
    raw = (request.query.get("count") or "").strip()
    return min(int(raw), 1000) if raw.isdigit() else None


async def gift(request):
    """One gifted sub: /gift/<gifter>?to=<recipient>. Several from the same
    gifter within a few seconds become one screen."""
    gifter = clean_user(request.match_info["user"])
    to = request.query.get("to") or request.query.get("recipient") or ""
    recipients = [clean_user(r) for r in to.replace(";", ",").split(",") if r.strip()]
    n = 0
    for r in recipients or [None]:
        n = await tv.add_gift(gifter, r, _count(request), request.query.get("avatar"),
                              request.query.get("display"), screen_param(request), bool(flag(request, "test")))
    return web.json_response({"ok": True, "collected": n})


async def giftbomb(request):
    """A mass gift: /giftbomb/<gifter>?count=N. Recipients sent with /gift
    in the next few seconds are shown with it."""
    gifter = clean_user(request.match_info["user"])
    n = await tv.add_gift(gifter, None, _count(request) or 1, request.query.get("avatar"),
                          request.query.get("display"), screen_param(request), bool(flag(request, "test")))
    return web.json_response({"ok": True, "collected": n})


def _int(request, name, lo=0, hi=10**7):
    raw = (request.query.get(name) or "").strip().replace(",", "")
    try:
        return max(lo, min(hi, int(float(raw))))
    except ValueError:
        return None


def _tier(request):
    """Tier from ?tier= / ?plan= or the URL (/sub/<user>/tier3). Accepts 1, 1000,
    Tier 1, tier1, prime."""
    raw = request.match_info.get("tier") or request.query.get("tier") or request.query.get("plan") or ""
    return TIERS.get(raw.strip().lower().replace("tier", "").replace(" ", ""))


def _queue_or_skip(ev):
    """Queue an alert, skipping any screen whose queue is already full
    (a follow-bot flood can't pile up forever)."""
    dests = tv.dispatch(ev, limit=True)
    if not dests:
        return web.json_response({"ok": False, "skipped": "queue full"})
    return queued(dests)


async def sub(request):
    """New subscriber: /sub/<user>?tier=1|2|3|prime"""
    ev = _card_event(request, "sub")
    ev.update({"clip": False, "tier": _tier(request)})
    return _queue_or_skip(ev)


async def resub(request):
    """Resub: /resub/<user>?months=N&tier=&message="""
    ev = _card_event(request, "resub")
    months = _int(request, "months", 1, 1000) or _int(request, "cumulative", 1, 1000)
    ev.update({"clip": False, "tier": _tier(request), "months": months,
               "message": (request.query.get("message") or "").strip()})
    return _queue_or_skip(ev)


async def streak(request):
    """Watch streak shared in chat: /streak/<user>?count=N&message="""
    ev = _card_event(request, "streak")
    ev.update({"clip": False, "count": _int(request, "count", 1, 10000) or _int(request, "streak", 1, 10000),
               "message": (request.query.get("message") or "").strip()})
    return _queue_or_skip(ev)


async def modiversary(request):
    """Mod anniversary: /modiversary/<user>?years=N (or ?months=N)"""
    ev = _card_event(request, "modiversary")
    ev.update({"clip": False, "years": _int(request, "years", 1, 100), "months": _int(request, "months", 1, 1200)})
    return _queue_or_skip(ev)


async def gigantify(request):
    """Gigantified emote: /gigantify/<user>?emote=<emote ID, name or image link>[&name=<emote name>]
    From MixItUp: /gigantify/$username?emote=$emoteurl&name=$emotename"""
    emote = next((request.query.get(k) for k in ("emote", "emote_id", "id", "url") if request.query.get(k)), "")
    name = request.query.get("name") or request.query.get("emote_name") or ""
    if not emote.strip():
        emote, name = name, ""                  # ?name=LUL on its own: look the name up
    if not emote.strip():
        raise web.HTTPBadRequest(text="emote missing: in MixItUp use ?emote=$emoteurl (or an emote ID or name)")
    ev = _card_event(request, "gigantify")
    ev.update({"clip": False, "emote": emote, "emote_name": name})
    return _queue_or_skip(ev)


async def bits(request):
    """Cheer: /bits/<user>?amount=N&message="""
    amount = _int(request, "amount", 1) or _int(request, "bits", 1)
    if not amount:
        raise web.HTTPBadRequest(text="amount required, e.g. /bits/name?amount=100")
    ev = _card_event(request, "bits")
    ev.update({"clip": False, "amount": amount,
               "message": (request.query.get("message") or "").strip()})
    return _queue_or_skip(ev)


async def welcome(request):
    """First-time chatter: a corner pop-up that shows right away."""
    ev = _card_event(request, "welcome")
    asyncio.create_task(tv.welcome(ev))
    return web.json_response({"ok": True})


async def hypetrain(request):
    """/hypetrain/start, /hypetrain/progress (or /hypetrain/levelup), /hypetrain/end
    with ?level= and either &progress=&goal= or &percent="""
    action = request.match_info.get("action", "progress").lower()
    if action not in ("start", "progress", "levelup", "update", "end"):
        raise web.HTTPNotFound(text="use /hypetrain/start, /hypetrain/progress or /hypetrain/end")
    pct = request.query.get("percent", "").strip().rstrip("%")
    try:
        pct = float(pct) if pct else None
    except ValueError:
        pct = None
    await tv.hype_update("start" if action == "start" else "end" if action == "end" else "progress",
                         level=_int(request, "level", 1, 100), progress=_int(request, "progress"),
                         goal=_int(request, "goal", 1), percent=pct, screen=screen_param(request),
                         test=bool(flag(request, "test")))
    return web.json_response({"ok": True, "hype": tv.hype})


async def message(request):
    text = (request.query.get("text") or "").strip()
    if not text:
        raise web.HTTPBadRequest(text="text required")
    return queued(tv.dispatch({"type": "message", "text": text, "from": request.query.get("from", ""),
                               "screen": screen_param(request)}))


async def logo(request):
    """Clear the queue and go back to the logo: on both screens, or only on
    one with ?screen=tv / ?screen=overlay."""
    which = screen_param(request)
    targets = list(SCREENS) if which in (None, "both") else [which]
    if len(targets) == len(SCREENS):            # pending gifts and the hype bar belong to both
        for b in tv.gifts.values():
            if b["task"]:
                b["task"].cancel()
        tv.gifts.clear()
        if tv.hype:
            tv.hype = None
            await tv.broadcast(tv.hype_message())
    for name in targets:
        tv.screens[name].clear()
        await tv.broadcast({"type": "logo"}, name)
    if set(targets) & set(destinations("tts")):    # and stop reading chat there
        speaker.clear()
    if "tv" in targets:
        await tv.govee(None)
    return web.json_response({"ok": True, "cleared": targets})


async def tts(request):
    """Read a message aloud: /tts?text=$allargs&from=$username (TTS must be on)."""
    text = (request.query.get("text") or request.query.get("message") or "").strip()
    who = (request.query.get("from") or request.query.get("user") or "").strip().lstrip("@")[:40]
    ok, why = speaker.say(text, who, source="mixitup", screen=screen_param(request))
    if not ok:
        return web.json_response({"ok": False, "skipped": why})
    return web.json_response({"ok": True, "waiting": len(speaker.waiting)})


async def tts_skip(request):
    speaker.skip()
    return web.json_response({"ok": True})


async def api_twitch_connect(request):
    """Start Twitch's device login: returns the code to type at twitch.tv/activate."""
    try:
        login = await twitch_live.start_login()
    except Exception as e:
        return web.json_response({"ok": False, "result": str(e)[:200]})
    return web.json_response({"ok": True, **login})


async def api_twitch_disconnect(request):
    await twitch_live.disconnect()
    return web.json_response({"ok": True})


async def api_tts_voices(request):
    try:
        return web.json_response({"ok": True, "voices": await speaker.voices()})
    except Exception as e:
        return web.json_response({"ok": False, "result": f"Couldn't load the voices: {type(e).__name__}: {e}"[:200]})


async def api_tts_preview(request):
    """The chosen voice reading a line, for the settings page to play."""
    voice = request.query.get("voice") or S["tts_voice"]
    if not VOICE_RE.match(voice):
        raise web.HTTPBadRequest(text="unknown voice")
    try:
        rate = max(-50.0, min(100.0, float(request.query.get("rate", S["tts_rate"]))))
    except ValueError:
        rate = 0.0
    text = (request.query.get("text") or "VibeCaptain says: hello chat, welcome to the stream!").strip()[:200]
    try:
        audio = await speaker.synth(text, voice, rate)
    except Exception as e:
        return web.json_response({"ok": False, "result": f"{type(e).__name__}: {e}"[:200]}, status=502)
    return web.Response(body=audio, content_type="audio/mpeg", headers={"Cache-Control": "no-store"})


async def reload(request):
    await tv.broadcast({"type": "reload"})
    return web.json_response({"ok": True})


async def status(request):
    return web.json_response({
        "version": VERSION,
        "tvs_connected": tv.tv_count,
        "overlays_connected": tv.count("overlay"),
        "tiktok_overlays_connected": tv.count(TIKTOK_OVERLAY),
        "widgets_connected": tv.count("tiktok"),
        "credits_connected": tv.count("credits"),
        "queued": tv.queue.qsize(),
        "queued_overlay": tv.screens["overlay"].queue.qsize(),
        "showing": tv.current["type"] if tv.current else "logo",
        "showing_overlay": tv.screens["overlay"].current["type"] if tv.screens["overlay"].current else "nothing",
        "twitch_api": tv.twitch.enabled,
        "logo": logo_url() or "missing - upload one at /admin or put logo.mp4 in the media folder",
    })


# ── Admin page + API ─────────────────────────────────────────────────────

EVENT_PATHS = ("/shoutout/", "/raid/", "/follow/", "/gift/", "/giftbomb/", "/sub/", "/resub/", "/bits/",
               "/streak/", "/modiversary/", "/gigantify/", "/welcome/", "/hypetrain", "/message", "/logo",
               "/tts", "/credits/", "/tiktok/reset")


@web.middleware
async def request_log(request, handler):
    """Remember the last event URLs received, so the settings page can show
    exactly what MixItUp sent (and whether a variable came through empty)."""
    if not request.path.startswith(EVENT_PATHS):
        return await handler(request)
    entry = {"time": time.strftime("%H:%M:%S"), "method": request.method,
             "url": unquote(request.path_qs), "status": 500}
    tv.requests.appendleft(entry)
    # A value MixItUp left as text ("<emote ID or name>", "$emoteurl") is
    # treated as missing, so it never ends up on screen.
    kind = next((k for prefix, k in SOURCE_PATHS.items() if request.path.startswith(prefix)), None)
    if kind and S["alert_sources"].get(kind) == "twitch" and twitch_live.state == "live" and not flag(request, "test"):
        entry["status"], entry["note"] = 200, "ignored: this alert plays straight from Twitch (Settings > Setup)"
        return web.json_response({"ok": True, "skipped": "this alert plays straight from Twitch"})
    unfilled = [k for k, v in request.query.items() if PLACEHOLDER_RE.match(v)]
    if unfilled:
        request = request.clone(rel_url=request.rel_url.with_query(
            [(k, v) for k, v in request.query.items() if not PLACEHOLDER_RE.match(v)]))
        entry["note"] = "not filled in by MixItUp, ignored: " + ", ".join(unfilled)
    try:
        resp = await handler(request)
        entry["status"] = resp.status
        return resp
    except web.HTTPException as e:
        entry["status"] = e.status
        entry["note"] = "; ".join(filter(None, [entry.get("note"), (e.text or "")[:100]]))
        raise


@web.middleware
async def admin_auth(request, handler):
    if ADMIN_PASSWORD and (request.path == "/admin" or request.path.startswith("/api/")):
        ok = False
        header = request.headers.get("Authorization", "")
        if header.startswith("Basic "):
            try:
                _, _, pw = base64.b64decode(header[6:]).decode().partition(":")
                ok = hmac.compare_digest(pw.encode(), ADMIN_PASSWORD.encode())
            except Exception:
                ok = False
        if not ok:
            raise web.HTTPUnauthorized(headers={"WWW-Authenticate": 'Basic realm="Vibe TV"'})
    return await handler(request)


async def admin_page(request):
    return web.FileResponse(STATIC / "admin.html", headers={"Cache-Control": "no-cache"})


def list_media():
    out = []
    active = logo_url().rsplit("/", 1)[-1] if logo_url() else ""
    for p in sorted(MEDIA.iterdir(), key=lambda p: p.name.lower()):
        ext = p.suffix.lower()
        if p.is_file() and ext in VIDEO_EXT | IMAGE_EXT | AUDIO_EXT and not p.name.startswith("."):
            st = p.stat()
            out.append({"name": p.name, "url": f"/media/{p.name}",
                        "kind": "image" if ext in IMAGE_EXT else "audio" if ext in AUDIO_EXT else "video",
                        "size": st.st_size, "modified": int(st.st_mtime),
                        "active": p.name == active})
    return out


async def api_state(request):
    return web.json_response({
        "version": VERSION,
        "settings": S.public(),
        "status": {"tvs_connected": tv.tv_count, "queued": tv.queue.qsize(),
                   "showing": tv.current["type"] if tv.current else "logo",
                   "overlays_connected": tv.count("overlay"), "queued_overlay": tv.screens["overlay"].queue.qsize(),
                   "showing_overlay": tv.screens["overlay"].current["type"] if tv.screens["overlay"].current else "nothing",
                   "twitch_api": tv.twitch.enabled, "last_lights": tv.last_govee, "lights_failed": tv.lights_failed, "vibesmas": {"on": vibesmas_on()},
                   "tiktok": tiktok.status(), "mixitup": mixit.status(), "wrapped": wrapped_mark(),
                   "roulette": {"phase": game.phase, "count": len(game.players), "test": game.test}, "tts": speaker.status(), "twitch_live": twitch_live.status(),
                   "tiktok_overlays": tv.sizes(TIKTOK_OVERLAY), "widgets_connected": tv.count("tiktok"), "credits_connected": tv.count("credits"),
                   "tiktok_stats": tiktok_stats.snapshot(3), "credits_stats": session.snapshot()["stats"], "activity": list(ACTIVITY)[:8],
                   "brb": {"phase": brb.phase, "pages": tv.count("brb"), "name": brb_name(),
                           "trivia_ready": len(brb.bank("trivia")), "polls_ready": len(brb.bank("polls")),
                           "typing_ready": len(brb.bank("typing"))},
                   **logo_info()},
        "media": list_media(),
        "password_protected": bool(ADMIN_PASSWORD),
        "text_defaults": TEXT_DEFAULTS,
        "color_events": COLOR_EVENTS,
        "color_defaults": COLOR_DEFAULTS,
        "themes": THEMES,
        "route_events": ROUTE_EVENTS,
        "route_defaults": ROUTE_DEFAULTS,
        "size_events": SIZE_EVENTS,
        "credit_sections": CREDIT_SECTIONS,
        "brb_games": ["guess"] + BRB_GAMES,
        "goals": {"likes": [], "shares": [], **(S["tiktok_goals"] or {})}, "goals_now": goals_now(), "goal_does": GOAL_DOES,
        "viewers": {"on": crowd_on(), "count": crowd.count() if crowd_on() else 0, "lives": crowd.lives_before() if crowd_on() else 0},
        "gift_fx": gift_fx_settings(), "gift_tiers": [{"name": n, "from": low} for n, low in GIFT_TIERS],
        "gifts_seen": sorted(({"name": k, **v} for k, v in GIFTS_SEEN.items()), key=lambda g: (g["coins"], g["name"].lower())),
        "brb_defaults": {"brb_trivia": DEFAULT_TRIVIA, "brb_polls": DEFAULT_POLLS, "brb_typing": DEFAULT_TYPING},
        "credit_effects": CREDIT_EFFECTS,
        "source_events": SOURCE_EVENTS,
        "credits_backgrounds": CREDITS_BACKGROUNDS,
        "size_defaults": SIZE_DEFAULTS,
        "overlay_positions": OVERLAY_POSITIONS,
        "active_theme": active_theme_id(),
        "requests": list(tv.requests),
    })


async def api_backup(request):
    """All settings in one JSON file. The secrets (Twitch, TikTok) only with ?secrets=1."""
    data = dict(S.data)
    if request.query.get("secrets") != "1":
        for k in SECRET_KEYS:
            data.pop(k, None)
    body = {"vibe_tv_backup": 1, "version": VERSION, "created": time.strftime("%Y-%m-%d %H:%M"),
            "settings": data}
    name = f"vibe-tv-settings-{time.strftime('%Y-%m-%d')}.json"
    return web.Response(text=json.dumps(body, indent=2), content_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})


async def api_restore(request):
    try:
        body = await request.json()
    except Exception:
        raise web.HTTPBadRequest(text="Not a Vibe TV backup file (not JSON)")
    settings = body.get("settings") if isinstance(body, dict) else None
    if not (isinstance(body, dict) and body.get("vibe_tv_backup") and isinstance(settings, dict)):
        return web.json_response({"ok": False, "errors": ["Not a Vibe TV backup file"]}, status=400)
    notes = []
    settings = {k: v for k, v in settings.items() if k in SCHEMA}
    for key in ("starjar_riser", "starjar_fanfare"):     # sounds aren't in a backup: without the file, back to Vibe TV's own
        if settings.get(key) and not media_path(str(settings[key])):
            settings[key] = ""
    if settings.get("logo") and not media_path(settings["logo"]):
        notes.append(f"Logo '{settings['logo']}' isn't on this server; upload it, then pick it again.")
        settings.pop("logo")
    before = screen_info()
    errors = S.update(settings)
    if errors:
        return web.json_response({"ok": False, "errors": errors}, status=400)
    if screen_info() != before:
        await tv.broadcast({"type": "logo_src", **screen_info()})
    tiktok.reconfigure()
    wrapped_sync()
    return web.json_response({"ok": True, "notes": notes, "restored": len(settings)})


async def api_settings(request):
    try:
        body = await request.json()
    except Exception:
        raise web.HTTPBadRequest(text="JSON body required")
    before = screen_info()
    errors = S.update(body if isinstance(body, dict) else {})
    if errors:
        return web.json_response({"ok": False, "errors": errors}, status=400)
    after = screen_info()
    if after != before:
        await tv.broadcast({"type": "logo_src", **after})
    tiktok.reconfigure()
    wrapped_sync()
    if any(str(k).startswith("starjar_") for k in (body if isinstance(body, dict) else {})):
        starjar_push()
    if "credits_ignore" in (body if isinstance(body, dict) else {}) and session.on_change:
        session.on_change()                     # open credits pages drop anyone just put on the list
    if {"twitch_client_id", "twitch_client_secret"} & set(body if isinstance(body, dict) else {}):
        twitch_live.reconfigure(force=True)
    return web.json_response({"ok": True, "settings": S.public()})


def safe_upload_name(raw):
    name = Path(raw or "").name
    stem, ext = os.path.splitext(name)
    stem = re.sub(r"[^A-Za-z0-9 _.-]", "", stem).strip(" .")[:80] or "logo"
    return stem + ext.lower()


async def api_upload(request):
    reader = await request.multipart()
    field = await reader.next()
    while field is not None and field.name != "file":
        field = await reader.next()
    if field is None or not field.filename:
        raise web.HTTPBadRequest(text="no file")
    # some clients send the name percent-encoded (my%20logo.png)
    name = safe_upload_name(unquote(field.filename))
    if Path(name).suffix not in VIDEO_EXT | IMAGE_EXT | AUDIO_EXT:
        raise web.HTTPBadRequest(text="Use a video (mp4, webm, mov), an image (png, jpg, gif, webp) or a sound (mp3, ogg, wav, m4a)")
    dest = MEDIA / name
    n = 2
    while dest.exists():
        dest = MEDIA / f"{Path(name).stem}-{n}{Path(name).suffix}"
        n += 1
    tmp = MEDIA / f".upload-{os.getpid()}-{time.time_ns()}"
    size = 0
    try:
        with open(tmp, "wb") as f:
            while chunk := await field.read_chunk(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise web.HTTPRequestEntityTooLarge(max_size=MAX_UPLOAD, actual_size=size)
                f.write(chunk)
        os.replace(tmp, dest)
    finally:
        if tmp.exists():
            tmp.unlink()
    log.info("uploaded %s (%d bytes)", dest.name, size)
    return web.json_response({"ok": True, "name": dest.name, "media": list_media()})


async def api_delete_media(request):
    p = media_path(request.match_info["name"])
    if not p:
        raise web.HTTPNotFound(text="no such file")
    before = screen_info()
    p.unlink()
    if S["logo"] == p.name:
        S.update({"logo": ""})
    after = screen_info()
    if after != before:
        await tv.broadcast({"type": "logo_src", **after})
    return web.json_response({"ok": True, "media": list_media()})


async def api_test_lights(request):
    which = request.query.get("which", "color")
    hex_color = request.query.get("hex", "9146ff")
    if not HEX_RE.match(hex_color):
        raise web.HTTPBadRequest(text="hex must be 6 digits")
    template = {"color": S["govee_color_url"], "raid": S["govee_raid_url"],
                "tier2": S["govee_tier2_url"], "tier3": S["govee_tier3_url"],
                "reset": S["govee_reset_url"]}.get(which, "")
    result = await tv.call_url(template, hex_color.lower())
    return web.json_response({"ok": not result.startswith(("failed", "not set")), "result": result})


async def api_test_twitch(request):
    if not tv.twitch.enabled:
        return web.json_response({"ok": False, "result": "Client ID and secret not set"})
    tv.twitch.token = None
    try:
        user = await tv.twitch.user(clean_user(request.query.get("user", "twitch")).lower())
        text = f"Connected. Found {user['display_name']}" if user else "Connected (user not found)"
        return web.json_response({"ok": True, "result": text})
    except Exception as e:
        return web.json_response({"ok": False, "result": f"{e.__class__.__name__}: {e}"})


TIKTOK_TEST_LIKERS = ["DanceQueen", "PixelPanda", "LuckyLuna", "NightOwlTV", "SunnyVibes", "TacoTues"]
TIKTOK_TEST_GIFTS = {"small": ("Rose", 1, 5), "medium": ("Doughnut", 30, 4), "big": ("Lion", 29999, 1)}


async def api_guests(request):
    """The viewer list: GET ?stream=id (the newest without it). POST {id, visited: true|false}, {id, hidden: true|false} or {erase: true}."""
    if request.method == "POST":
        try:
            body = await request.json()
            if body.get("erase") is True:
                guests.erase()
                return web.json_response({"ok": True})
            what = "visited" if "visited" in body else "hidden"
            return web.json_response({"ok": guests.mark(str(body["id"]), what, body[what] is True)})
        except (ValueError, KeyError, TypeError, AttributeError):
            raise web.HTTPBadRequest(text="{id, visited}, {id, hidden} or {erase: true}")
    tw = twitch_live.status()
    out = {"on": S["viewers_on"], "connected": bool(twitch_live.auth), "chatters": tw["chatters"], "trouble": guests.trouble,
           "live": bool(guests.stream), "stream": 0, "streams": [], "people": [], "raids": [], "live_known": False}
    if not S["viewers_on"] and not guests.path.exists():
        return web.json_response(out)
    out["streams"] = guests.streams()
    if not out["streams"]:
        return web.json_response(out)
    asked = request.query.get("stream", "")
    out["stream"] = next((s["id"] for s in out["streams"] if str(s["id"]) == asked), out["streams"][0]["id"])
    people = guests.people(out["stream"])
    out["raids"] = [{k: r[k] for k in ("id", "at", "name", "viewers", "sure")} for r in guests.raids(out["stream"])]
    if twitch_live.auth:
        try:
            live = await guests.who_is_live(twitch_live.get, [p["id"] for p in people if p["streams"] and not p["hidden"]])
            for p in people:
                p["live"] = live.get(p["id"])
            out["live_known"] = True
        except Exception as e:
            log.warning("viewer list: couldn't see who's live: %s", e)
    out["people"] = [{**p, "time": duration(p["secs"])} for p in people]
    return web.json_response(out)


async def api_viewers(request):
    """The viewer list: GET ?q=name. POST {key, hours} corrects someone's watch time, {key, remove: true} forgets them."""
    if request.method == "POST":
        try:
            body = await request.json()
            key = str(body["key"])
            if body.get("remove") is True:
                crowd.forget(key)
                ok = True
            else:
                ok = crowd.set_watched(key, max(0.0, min(100000.0, float(body["hours"]))) * 3600)
        except (ValueError, KeyError, TypeError):
            raise web.HTTPBadRequest(text="{key, hours} or {key, remove: true}")
        return web.json_response({"ok": ok})
    return web.json_response({"people": [{**p, "time": duration(p["watched"])} for p in crowd.top(request.query.get("q", "")[:60])],
                              "count": crowd.count()})


def playing(what):
    """What a test says, and why it can't be seen if the page isn't open."""
    return what if tv.count(TIKTOK_OVERLAY) else f"{what}. Only in the preview: the TikTok overlay isn't open in your streaming software"


async def api_test_tiktok(request):
    """Play a made-up TikTok alert (no TikTok connection needed):
    ?kind=follow|sub|gift|share|likes&size=small|medium|big, plus the usual &screen=.
    ?kind=chat&text=!blue pretends someone typed that in TikTok chat (chat commands only).
    Test gifts and likes add to the real widget counts (Reset clears them).
    Like the real thing, it also runs the MixItUp command chosen for it."""
    kind = request.query.get("kind", "gift")
    if kind == "curtain":
        ok, result = await test_curtain()
        return web.json_response({"ok": ok, "result": result})
    if kind == "gift_streak":
        later(test_streak())
        return web.json_response({"ok": True, "result": playing("A Rose combo, ×25")})
    if kind == "gift_fx":
        gift = request.query.get("gift", "")[:40]
        tier = request.query.get("tier", "small")
        if gift:
            seen = GIFTS_SEEN.get(gift, {})
            image, each = seen.get("image", ""), seen.get("coins", 1)
        else:
            each = dict(GIFT_TIERS).get(tier, 1)
            image = ""
        ok, result = gifted({"user": "tiktok_tester", "display": "TikTok Tester", "avatar": ""}, gift or "Test gift", image, each, 1, test=True)
        return web.json_response({"ok": ok, "result": playing(result) if ok else result})
    if kind == "like_moment":
        name = random.choice(TIKTOK_TEST_LIKERS)
        why = like_moment({"name": name, "avatar": "", "likes": int(S["tiktok_like_moment_at"])}, test=True)
        return web.json_response({"ok": not why, "result": why or playing(f"{name} reached {int(S['tiktok_like_moment_at'])} likes")})
    if kind in ("new", "away", "back", "streak", "watch", "share_card"):
        p = {"name": random.choice(TIKTOK_TEST_LIKERS), "avatar": ""}
        if kind == "new":
            why = big_card("new", p, "Welcome!", "First time here!")
        elif kind == "away":
            why = big_card("away", p, "Welcome back!", "We missed you!")
        elif kind == "back":
            why = small_card("back", p, f"Welcome back, {p['name']}!", "On a 4 Stream streak!", {"count": 4})
        elif kind == "streak":
            why = small_card("streak", p, p["name"], "is on a 5 Stream streak!", {"count": 5})
        elif kind == "share_card":
            why = share_card(p, tiktok_stats.data["shares"] + 1)
        else:
            why = None
            watch_card(p, 4 * 3600 + 25 * 60, 12, 4)
        return web.json_response({"ok": not why, "result": why or playing(f"Playing on the TikTok overlay, with {p['name']}")})
    if kind == "goal":
        which = "shares" if request.query.get("of") == "shares" else "likes"
        g = next((g for g in (S["tiktok_goals"] or {}).get(which) or [] if str(g["at"]) == request.query.get("at")), None)
        if not g:
            return web.json_response({"ok": False, "result": "Save the goal first"})
        done = goal_reached(which, g)
        return web.json_response({"ok": done in GOAL_DOES, "result": f"{g['at']:,} {which} reached" + ("" if done in GOAL_DOES else f", but {done}")})
    if kind == "likes":
        for name in random.sample(TIKTOK_TEST_LIKERS, 3):
            tiktok_stats.like({"user": name.lower(), "display": name, "avatar": ""}, random.randint(20, 120))
        return web.json_response({"ok": True, "likes": tiktok_stats.data["likes"]})
    who = {"user": "tiktok_tester", "display": "TikTok Tester", "avatar": ""}
    override = screen_param(request)
    if kind == "share":
        task = mixit.trigger("share", who)
        return web.json_response({"ok": True, "command": bool(task)})
    if kind == "chat":
        text = request.query.get("text", "")[:200]
        parsed = mixitup.parse_chat(text)
        if mixit.chat(who, text):
            return web.json_response({"ok": True, "command": True, "result": f"Ran !{parsed[0]}"})
        if not parsed:
            why = "Chat commands start with !"
        elif not any(r["trigger"] == parsed[0] for r in S["tiktok_chat_commands"]):
            why = f"!{parsed[0]} isn't one of your saved chat commands"
        elif not mixit.base():
            why = "Enter MixItUp's address first"
        else:
            why = f"!{parsed[0]} is cooling down"
        return web.json_response({"ok": False, "command": False, "result": why})
    if kind == "follow":
        ev = {"type": "follow", "platform": "tiktok", **who, "clip": False}
        mixit.trigger("follow", who)
    elif kind == "sub":
        ev = {"type": "sub", "platform": "tiktok", **who, "clip": False, "tier": None}
        mixit.trigger("sub", who, months=1)
    elif kind == "gift":
        name, coins, count = TIKTOK_TEST_GIFTS.get(request.query.get("size", "small"), TIKTOK_TEST_GIFTS["small"])
        ev = {"type": "tiktok_gift", "platform": "tiktok", **who, "clip": False,
              "gift": {"name": name, "image": ""}, "count": count, "coins": coins * count}
        tiktok_stats.gift(who, coins * count)
        mixit.trigger("gift", who, gift=name, count=count, coins=coins * count)
    else:
        raise web.HTTPBadRequest(text="kind must be follow, sub, gift, share, chat or likes")
    ev["screen"] = override
    return queued(tv.dispatch(ev))


def wrapped_problems():
    """What Wrapped isn't getting, for the tab and the mark on its button."""
    if not rec.on and not rec.error:
        return []
    tw, tt = twitch_live.status(), tiktok.status()
    if not rec.error and not rec.open():
        return wrapped.health.problems(rec, {}, time.time())
    try:
        free = shutil.disk_usage(CONFIG).free
    except OSError:
        free = None
    return wrapped.health.problems(rec, {
        "twitch": tw["state"], "twitch_detail": tw["detail"], "chatters": tw["chatters"], "rewards": tw["rewards"], "subscribers": tw["subscribers"],
        "missing": twitch_live.missing, "revoked": twitch_live.revoked,
        "tiktok_on": S["tiktok_enabled"], "tiktok": tt["state"], "tiktok_detail": tt["detail"]}, time.time(), free)


def wrapped_mark():
    try:
        found = wrapped_problems()
    except Exception as e:                    # the settings page must open whatever happens here
        log.warning("wrapped: %s", e)
        return "bad"
    return "bad" if any(p["level"] == "bad" for p in found) else "warn" if found else ""


def wrapped_signals():
    """Each thing Wrapped listens to, and when it last came in."""
    on = twitch_live.state == "live"
    can = twitch_live.status()
    off = {"chatters": not can["chatters"], "rewards": not can["rewards"], "sublist": not can["subscribers"]}
    return [{"name": name, "at": rec.heard.get(sig),
             "state": ("off" if not S["tiktok_enabled"] else "ok") if sig.startswith("tt_") else "bad" if not on else "off" if off.get(sig) else "ok"}
            for sig, name in wrapped.health.SIGNALS.items()]


async def api_wrapped_dismiss(request):
    body = await request.json()
    if rec.path.exists() and rec.open():
        rec.dismiss(str(body.get("key") or ""))
    return web.json_response({"ok": True})


async def api_wrapped(request):
    rec.commit()
    return web.json_response({**rec.summary(), "twitch": twitch_live.state, "chatters": twitch_live.status()["chatters"],
                              "rewards_allowed": twitch_live.status()["rewards"],
                              "tiktok": bool(S["tiktok_enabled"]),
                              "problems": wrapped_problems(), "signals": wrapped_signals()})


async def api_wrapped_download(request):
    """A fresh copy of the whole recording, or ?name= one of the saved backups."""
    name = request.query.get("name")
    if name:
        path = next((f for f in rec.backup_files() if f.name == name), None)
        if not path:
            raise web.HTTPNotFound(text="No such backup")
    else:
        if not rec.path.exists() or not rec.open():
            raise web.HTTPNotFound(text="Nothing recorded yet")
        rec.commit()
        path = await asyncio.to_thread(rec.copy_to, CACHE / "wrapped-download.db")
        name = f"wrapped-{rec.day()}.db"
    return web.FileResponse(path, headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


async def api_wrapped_restore(request):
    """Put back a backup: an uploaded file, or ?name= one of the saved ones."""
    tmp = CONFIG / "wrapped-restore.part"
    try:
        if request.query.get("name"):
            path = next((f for f in rec.backup_files() if f.name == request.query["name"]), None)
            if not path:
                return web.json_response({"ok": False, "error": "No such backup"})
            shutil.copy(path, tmp)
        else:
            reader = await request.multipart()
            field = await reader.next()
            while field is not None and field.name != "file":
                field = await reader.next()
            if field is None:
                return web.json_response({"ok": False, "error": "No file"})
            size = 0
            with open(tmp, "wb") as f:
                while chunk := await field.read_chunk(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_UPLOAD:
                        raise web.HTTPRequestEntityTooLarge(max_size=MAX_UPLOAD, actual_size=size)
                    f.write(chunk)
        wrong = rec.restore(tmp)
        if not wrong and rec.on:
            rec.start()
        return web.json_response({"ok": not wrong, "error": wrong})
    except (OSError, sqlite3.Error) as e:
        log.warning("wrapped restore: %s", e)
        return web.json_response({"ok": False, "error": f"Couldn't restore it: {e}"})
    finally:
        tmp.unlink(missing_ok=True)


async def api_wrapped_forget(request):
    """Erase one person and stop recording them (the same as them typing !wrapped off)."""
    body = await request.json()
    found = rec.remove(str(body.get("name") or "")) if rec.path.exists() and rec.open() else 0
    return web.json_response({"ok": bool(found), "result": f"Erased {found}, and they won't be recorded again" if found else "Nobody by that name has been recorded"})


async def api_mixitup_commands(request):
    """MixItUp's commands, for the TikTok tab's pickers (?fresh=1 skips the 30 s cache)."""
    try:
        cmds = await mixit.commands(fresh=request.query.get("fresh") == "1")
    except Exception as e:
        msg = str(e) if isinstance(e, RuntimeError) else f"Couldn't reach MixItUp ({type(e).__name__})"
        return web.json_response({"ok": False, "error": msg})
    return web.json_response({"ok": True, "commands": cmds})


# ── app ──────────────────────────────────────────────────────────────────

async def on_startup(app):
    tv.session = aiohttp.ClientSession()
    tv.twitch = Twitch(tv.session)
    app["workers"] = [asyncio.create_task(screen.worker()) for screen in tv.screens.values()]
    app["themes"] = asyncio.create_task(tv.theme_watch())
    tiktok.reconfigure()
    app["tts"] = asyncio.create_task(speaker.worker())
    app["brb"] = asyncio.create_task(brb_ticker())
    app["brb_physics"] = asyncio.create_task(brb_physics())
    twitch_live.reconfigure()
    wrapped_sync()
    app["wrapped"] = asyncio.create_task(wrapped_ticker())
    app["roulette"] = asyncio.create_task(roulette_ticker())
    app["guests"] = asyncio.create_task(guests_ticker())
    log.info("Vibe TV v%s on :%d (twitch api: %s, logo: %s, admin password: %s)",
             VERSION, PORT, tv.twitch.enabled, logo_url() or "none", "on" if ADMIN_PASSWORD else "off")


async def on_cleanup(app):
    for w in app["workers"]:
        w.cancel()
    app["themes"].cancel()
    app["tts"].cancel()
    app["brb"].cancel()
    app["brb_physics"].cancel()
    app["wrapped"].cancel()
    app["roulette"].cancel()
    app["guests"].cancel()
    await tiktok.stop()
    await twitch_live.stop()
    rec.close()
    crowd.close()
    guests.close()
    tiktok.config = None
    await tv.session.close()


async def static_headers(request, response):
    """Browsers ask whether a script changed before using their copy, so an update is never half old."""
    if request.path.startswith("/static/"):
        response.headers.setdefault("Cache-Control", "no-cache")


def make_app():
    for d in (MEDIA, CACHE, CONFIG):
        d.mkdir(parents=True, exist_ok=True)
    app = web.Application(middlewares=[request_log, admin_auth], client_max_size=4 * 1024 * 1024)
    app.on_response_prepare.append(static_headers)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    app.router.add_get("/", index)
    app.router.add_get("/tv", index)
    app.router.add_get("/overlay", overlay_page)
    app.router.add_get("/brb", brb_page)
    app.router.add_route("*", "/brb/start", brb_start)
    app.router.add_route("*", "/brb/back", brb_back)
    app.router.add_route("*", "/brb/stop", brb_stop)
    app.router.add_get("/credits", credits_page)
    app.router.add_route("*", "/credits/seen/{user}", credits_seen)
    app.router.add_route("*", "/credits/reset", credits_reset)
    app.router.add_route("*", "/credits/play", credits_play)
    app.router.add_route("*", "/tiktok/reset", tiktok_reset)
    app.router.add_get("/tiktok/{kind}", tiktok_widget)
    app.router.add_get("/roulette", roulette_page)
    app.router.add_get("/stars", starjar_page)
    app.router.add_get("/starjar", starjar_page)
    app.router.add_get("/api/starjar", api_starjar_state)
    app.router.add_post("/api/starjar/{action}", api_starjar)
    app.router.add_get("/api/roulette", api_roulette_state)
    app.router.add_post("/api/roulette/{action}", api_roulette)
    app.router.add_get("/ws", ws_handler)
    app.router.add_route("*", "/shoutout/{user}", shoutout)
    app.router.add_route("*", "/raid/{user}", raid)
    app.router.add_route("*", "/follow/{user}", follow)
    app.router.add_route("*", "/gift/{user}", gift)
    app.router.add_route("*", "/giftbomb/{user}", giftbomb)
    app.router.add_route("*", "/sub/{user}", sub)
    app.router.add_route("*", "/sub/{user}/{tier}", sub)
    app.router.add_route("*", "/resub/{user}/{tier}", resub)
    app.router.add_route("*", "/streak/{user}", streak)
    app.router.add_route("*", "/modiversary/{user}", modiversary)
    app.router.add_route("*", "/gigantify/{user}", gigantify)
    app.router.add_route("*", "/resub/{user}", resub)
    app.router.add_route("*", "/bits/{user}", bits)
    app.router.add_route("*", "/welcome/{user}", welcome)
    app.router.add_route("*", "/hypetrain", hypetrain)
    app.router.add_route("*", "/hypetrain/{action}", hypetrain)
    app.router.add_route("*", "/message", message)
    app.router.add_route("*", "/logo", logo)
    app.router.add_route("*", "/reload", reload)
    app.router.add_route("*", "/tts", tts)
    app.router.add_route("*", "/tts/skip", tts_skip)
    app.router.add_get("/status", status)
    app.router.add_get("/favicon.ico", favicon)
    app.router.add_get("/admin", admin_page)
    app.router.add_get("/api/state", api_state)
    app.router.add_post("/api/settings", api_settings)
    app.router.add_post("/api/media", api_upload)
    app.router.add_delete("/api/media/{name}", api_delete_media)
    app.router.add_post("/api/test/lights", api_test_lights)
    app.router.add_post("/api/test/twitch", api_test_twitch)
    app.router.add_post("/api/test/tiktok", api_test_tiktok)
    app.router.add_get("/api/viewers", api_guests)
    app.router.add_post("/api/viewers", api_guests)
    app.router.add_get("/api/tiktok/viewers", api_viewers)
    app.router.add_post("/api/tiktok/viewers", api_viewers)
    app.router.add_get("/api/mixitup/commands", api_mixitup_commands)
    app.router.add_get("/api/wrapped", api_wrapped)
    app.router.add_get("/api/wrapped/download", api_wrapped_download)
    app.router.add_post("/api/wrapped/restore", api_wrapped_restore)
    app.router.add_post("/api/wrapped/forget", api_wrapped_forget)
    app.router.add_post("/api/wrapped/dismiss", api_wrapped_dismiss)
    app.router.add_get("/api/tts/voices", api_tts_voices)
    app.router.add_post("/api/twitch/connect", api_twitch_connect)
    app.router.add_post("/api/twitch/disconnect", api_twitch_disconnect)
    app.router.add_get("/api/tts/preview", api_tts_preview)
    app.router.add_get("/api/backup", api_backup)
    app.router.add_post("/api/restore", api_restore)
    app.router.add_static("/media", MEDIA, show_index=False)
    app.router.add_static("/cache", CACHE, show_index=False)
    app.router.add_static("/static", STATIC, show_index=False)
    return app


if __name__ == "__main__":
    web.run_app(make_app(), port=PORT, access_log=None)
