# TikTok LIVE

[← Back to the README](../README.md) · [All docs](README.md)

If you also go live on TikTok, Vibe TV can show your TikTok **follows**,
**subscriptions** and **gifts** with the same cards, on the TV and the
stream overlay. It's optional and off until you switch it on.

## How it works (and its limits)

TikTok has no public API for live events, so Vibe TV uses
[TikTokLive](https://github.com/isaackogan/TikTokLive), a well-known open
source Python library that reads the same live feed the TikTok app shows
viewers. It's **unofficial**: TikTok doesn't support it, and when TikTok
changes something it can stop working until the library is updated (pulling
the latest Vibe TV image picks up the newest compatible version).

TikTokLive's servers (eulerstream.com) sign the connection requests. That
works without an account at a low rate; if connecting fails often, a free
or paid key from eulerstream.com can help (see below).

## Switch it on

Settings > **TikTok LIVE**:

1. Turn on **Listen to my TikTok LIVE**.
2. Enter **your TikTok username** (with or without the `@`).
3. Save.

Vibe TV then checks every minute whether you're live, and connects when you
are. The chip next to the section title says what it's doing: waiting for
you to go live, connected (with a count of this session's follows, subs and
gifts), or the problem if something is wrong. It reconnects by itself.

You can also set these on the container instead: `TIKTOK_ENABLED=1`,
`TIKTOK_USERNAME=yourname` and, optionally, `TIKTOK_SIGN_KEY`.

## What shows

TikTok **chat** can also be read aloud: see [Text to speech](tts.md).

| TikTok event | Card |
| --- | --- |
| Follow | The follow card, with a small **TIKTOK** tag. Someone who unfollows and follows again within an hour is only shown once. |
| Subscription | The sub card (or resub, with the month count), with the **TIKTOK** tag. |
| Gift | A **TikTok gift** card: the gift's picture, its name, how many and the coin total, with gems raining in colours by value. |

**Combos**: tapping the same gift again and again (a "streak") sends one
event per tap. Vibe TV waits for the combo to end and shows it **once**, with
the total ("5× Rose!").

**Smallest gift shown**: gifts worth fewer coins than this (the combo
total) are skipped, so a stream of Roses doesn't flood the queue. Default 1
(everything shows).

The TikTok gift card has its own text, colour and routing on the settings
page (**Text & colours** and **Stream overlay > Where each alert plays**).
Follows and subscriptions use the follow and sub settings.

## The TikTok overlay

Everything that's only for your TikTok LIVE plays on its own page, so it never
shows on your main [stream overlay](overlay.md): like moments, gift effects,
combo counters, goals, welcomes, streaks, shares and `!watchtime`.

1. Add a **Browser** source to your TikTok scene.
2. **URL**: `http://<server-ip>:8777/tiktok/overlay` (Settings > **TikTok LIVE**
   > **TikTok overlay** has it with a copy button).
3. **Width** `1080`, **Height** `1920`, covering the whole canvas.

It's made for a vertical canvas: one column, so nothing covers anything else,
and clear of TikTok's name bar, chat and buttons. Change how much room that is,
and the size of the cards, next to the address. A source with another shape
works too: the cards scale to fit it and use all of it. The chip there shows
whether the page is open, and at what size.

Follow, subscription and gift alerts, the voice and the roulette stay on the
stream overlay.

**Coming from a version before 3.3?** All of this played on `/overlay`. Add the
new address to your scene, or it won't show on stream.

## Widgets for OBS

Four see-through widgets, each its own Browser Source, with profile
pictures. They update live and start over when a new TikTok live begins
(or with **Settings > TikTok LIVE > Reset counts**, or `/tiktok/reset`).

| Address | Widget | OBS source size |
| --- | --- | --- |
| `/tiktok/likes` | **Like counter**: the live's total likes rolling up, how many are watching, hearts flying on big bursts, and an optional **like goal** bar with a celebration when it's reached | about 360 x 240 |
| `/tiktok/likers` | **Top likers**: who tapped the most, with their pictures; rows slide into place when the ranking changes, and a "NEW #1!" pops when someone takes the lead | about 420 x 560 |
| `/tiktok/gifters` | **Top gifters**: who gifted the most coins this live (every gift counts, even ones too small for an alert) | about 420 x 560 |
| `/tiktok/combined` | All three in one | about 420 x 1200, or 1300 x 600 with `layout=row` |

Settings > **TikTok > TikTok widgets**: how many people on each list (1 to
10), stacked or side by side, size, panel opacity, the like goal, and
whether to hide them while you're not live. Any widget's URL can override
those for that one source: `?count=3`, `&layout=row`, `&scale=1.2`,
`&opacity=0.6`, `&goal=5000`, `&hide=0`. Add `?sample=1` to see one with
made-up names.

Leave **Shutdown source when not visible** off in OBS, so the numbers stay
current.

## Like moments

When one viewer reaches so many likes in a live (100 by default), a video plays
on your [TikTok overlay](#the-tiktok-overlay) with their TikTok picture, their name and "100 likes!".
Each viewer gets it once per live. Switch it on in Settings > **TikTok** >
**Like moments**.

- **Video:** upload one there. A tall (9:16) video fits best. It plays on the
  left, in the middle or on the right, at full height.
- **Green screen:** leave **Take out the green screen** on for a video on a
  green background, straight from a green-screen pack. Vibe TV removes the
  green as it plays, so you don't need to edit the video first. Turn it off
  for a video that's already see-through (a keyed .webm).
- **When their name shows:** with **Show their name at** left at 0, their
  picture and name are up for the whole video. Set it to the second something
  happens in your video, like a balloon popping, and their name comes in right
  then and fades out with the end of the video. Set **For** to fade it sooner,
  after that many seconds (0, the default, keeps it to the end). To find
  the second, play the video and pause it at that moment. For a balloon that
  pops at 4.3 seconds, set 4.3.
- **Several at once:** they take turns. Up to five wait in line; more than
  that at the same moment are skipped, so a flood of likes can't hold up
  your overlay for minutes. Alerts don't wait for like moments, and like
  moments don't wait for alerts.
- TikTok sends likes in bursts, so the moment may come at 104 or 112 likes
  rather than exactly 100. The card always says the number you set.
- **Test it** plays one for a made-up viewer.

## Gift effects

Every TikTok gift can set off an effect on the TikTok overlay, on top of its
alert. Switch it on in **Settings → TikTok LIVE → Gift effects**.

**By coins.** Gifts fall into four sizes, by the total coins of the combo (a
Rose sent 50 times in a row is one 50-coin gift, and plays once):

| Size | Coins | Out of the box |
|---|---|---|
| Small | 1–99 | Hearts float up the sides |
| Medium | 100–999 | Confetti |
| Big | 1,000–9,999 | The gift's own picture rains down |
| Legendary | 10,000+ | The gift rains down, and the lights flash |

**Favourites.** Give any gift its own effect: pick it from the list (every gift
your viewers have sent is there, with its picture and coins) or type its name.
A favourite wins over its size.

Each effect can be:

- **Nothing**, **Hearts**, **Confetti** or **The gift rains down**
- **A video** from the media folder (or upload one there and then). Videos
  with a green screen have it taken out, like the like moments. Videos play
  one at a time, and never get skipped, since someone paid for them.

And for any of them:

- **Lights**: the lights flash the gift's colour for 3 seconds. They never cut
  into an alert on the TVs, and don't flicker more often than every 4 seconds.
- **TVs too**: the effect also plays on the TV page, over whatever's showing.

Each row has a **Test** button (save first). Tests play even with gift effects
switched off.

**Combo counter.** While someone taps the same gift again and again, a pill on
the overlay shows their picture and name, the gift, and a ×count that bumps
up with every tap. When the combo ends it glows gold for a moment and the
gift's effect plays. Up to 4 show at once, stacked on the side you pick, and
one that goes quiet for 6 seconds fades by itself. **Test a combo** plays a
Rose ×25. Switch it off under **Combo counter** if you'd rather not have it.

## Their picture on your Govee curtain

Settings > TikTok LIVE > **Their picture on your Govee curtain** shows someone's
profile picture on a Govee curtain light when they follow, subscribe or send a
gift (one big enough for an alert). MixItUp isn't involved.

It needs Govee Light Controller V1.5 or newer, open on your PC, with your Govee
account connected and **Accept requests from my network** on. The address is

`http://<your PC>:8765/gif/avatar?url={avatar}&seconds=10`

or leave it blank to use the one on the Roulette page. Don't use `localhost`
unless Vibe TV runs on that same PC. **Test with my Twitch picture** tries it out
with the saved address.

Pictures take turns, for the number of seconds in the address (8 without one).
In a rush, the newest five wait. It shows a few seconds late, as it goes
through Govee's cloud.

## Goals

Settings > **TikTok LIVE** > **Goals**: a ladder of goals for the whole live's
likes, and another for its shares. Each one has a number, what viewers see
("Roulette time!") and what it sets off:

- **Confetti**, **Lights go wild** or **Play a video** (green screen taken out)
- **Start a roulette**, with a prize if you type one (the roulette must be on)
- **Run a MixItUp command**. It gets `$tiktokgoal` (the number),
  `$tiktokgoalkind` (likes or shares) and `$tiktokgoaltext`.
- **Just show it**

When a goal is reached it shows in the middle of your TikTok overlay, and the
bar on the **Like counter** widget moves on to the next one. Each goal plays
once per live. If the count passes several at once (after a dropped
connection), only the biggest plays.

The same person's shares count once every five minutes.

Keep the rewards fun rather than prizes for likes or shares: check TikTok's
current LIVE rules on giveaways first.

## Welcomes, streaks and shares

Settings > **TikTok LIVE** > **Welcomes, streaks and shares**. Each is its own
switch, and they all play on the [TikTok overlay](#the-tiktok-overlay):

| Card | When | Size |
| --- | --- | --- |
| **Welcome! First time here!** | The first time ever someone chats | Big |
| **Welcome back!** | Someone comes in after 30 days away (you pick) | Big |
| **Welcome back, Ann!** | A regular comes in: at least 3 lives before (you pick) | Small |
| **Ann is on a 5 Stream streak!** (with a little fire) | At 3, 5, 10, 15, 25, 50, 75, 100 and then every 50 | Small |
| **Ann shared the LIVE!** | A share, with the share goal if you have one | Small |

- **Small cards** show just above TikTok's chat, or near the top (you pick).
- **A different color each time.** Eight of them, never the same twice in a row.
  Goals and `!watchtime` too. Switch it off under **TikTok overlay** to give each
  kind of card its own color.
- Several at once **queue up**. Gifts and goals go ahead of waiting welcomes.
- **It learns first.** For the first 3 lives nobody is called new, so your
  regulars aren't greeted as strangers. If you record
  [Wrapped](wrapped.md), it starts with the people Wrapped already knows.
- **Streaks count your lives, not days.** Chatting, liking, sharing or gifting
  counts as being there; only opening the live doesn't. One missed live is
  forgiven, then again after five more in a row (you can turn that off). Lives
  under 10 minutes never break a streak, and coming back within 45 minutes is
  the same live.

## Watch time

Someone types `!watchtime` in your TikTok chat, and a small card shows their
picture and how long they've watched: "3 hours 20 minutes". Switch it on in
Settings > **TikTok LIVE** > **Watch time**. Set **Hours needed to play with
you** and the card also shows how long until they can play, or "Ready to play!".

**It's an estimate, and a careful one.** TikTok says who comes in but never who
leaves, so Vibe TV counts the time between the signs it gets from someone
(joining, chatting, liking, sharing, gifting), up to half an hour at a time.
Someone who watches without tapping or chatting gets less than they really
watched, and what they watch after their last sign isn't counted. TikTok may
also leave out some people joining when a live is very busy.

It counts from the day you switch it on. For someone who watched long before
that, find them under **Your viewers**, type their hours and press **Set**.

**What's kept:** for people who chatted, liked, shared, gifted or followed:
their name, picture, lives and watch time, in `tiktok_viewers.db` in your
config folder. It never leaves your server. The ✕ in the list forgets someone,
and anyone who typed `!wrapped off` is left out (while Wrapped is on). It isn't
part of the settings backup: copy the file to keep it.

## Test it

The **Follow**, **Subscription**, **Small gift** and **Big gift** buttons
under Settings > TikTok LIVE play made-up TikTok alerts. They don't need a
TikTok connection, and they follow **Send tests to**.

## Run MixItUp commands

There's also a [commands overlay](tiktok-mixitup.md#commands-overlay) that lists your
chat commands on stream.

Follows, subscriptions, gifts and shares can also run a MixItUp command,
for sounds, chat messages and the rest of your MixItUp setup. See
[TikTok to MixItUp](tiktok-mixitup.md).

## Signing key (optional)

Settings > TikTok LIVE > **Signing key**: a key from
[eulerstream.com](https://www.eulerstream.com) raises the signing limits.
It's stored like the Twitch secret: never shown again on the page, and left
out of backups unless you tick **Include the secrets**. Leave the box empty
to keep it, or type `-` to remove it.

## Troubleshooting

- **"isn't live" while you are**: TikTok can take a minute to report a new
  live. Wait for the next check, or check the username.
- **A problem about signing or rate limits**: wait a few minutes, or add a
  signing key.
- **"The TikTokLive library isn't installed"**: you're running an image
  built before 1.5, or a custom one. Pull the latest image.

## License

TikTokLive is © Isaac Kogan and contributors, under the AGPL-3.0 with an
added permission that allows using it in overlays and bots like Vibe TV.
Vibe TV doesn't include its code; the library is installed into the image
from PyPI.
