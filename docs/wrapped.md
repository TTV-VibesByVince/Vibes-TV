# Wrapped

Counts a year of your channel as it happens, so you can make a Wrapped show
at the end of it. This version records; the show comes later. It's off until
you switch it on, in Settings > **Wrapped**.

## Before you switch it on

You'd be keeping information about your viewers for a year, so:

- **Tell them.** The Wrapped page has a notice to copy into your channel
  panels or a timed chat message.
- **Anyone can leave.** `!wrapped off` in your Twitch or TikTok chat erases
  everything about that person, in the backups too, and they aren't recorded
  again unless they type `!wrapped on`. The channel's totals stay, without
  them. You can also erase someone by name on the Wrapped page. A copy you
  downloaded earlier still has them: delete it or download a new one.
- **Read Twitch's
  [Developer Agreement](https://legal.twitch.com/en/legal/developer-agreement/).**
  It limits how long apps may keep data from Twitch, and asks for viewers'
  consent and a privacy notice. You run this copy of Vibe TV with your own
  Twitch app, so following it is up to you.

## Start

1. Connect Twitch on the **Twitch** page. If you connected before version 2.8,
   disconnect and connect again: it asks for three new permissions, all
   read-only: who's in chat, which channel point rewards are redeemed, and who
   subscribes. Without them, viewers who don't talk, rewards, or subscribers
   who don't announce it aren't counted.
2. Put your bots in **Credits > Never put these in the credits**. The same
   list keeps them out of Wrapped.
3. Switch on **Record my year** and save. The count starts then. Switching it
   off pauses it and keeps everything.

Set `TZ` in your container to your time zone
([Install](install.md)), or days and hours are counted in UTC.

## What's recorded

Totals for each person, each stream and each day. **Never what people say.**

| | |
| --- | --- |
| Streams | When, how long, categories, peak and average viewers |
| Chat | Messages, replies, commands, the hour of day, the first message of each stream |
| Emotes | Twitch's own, 7TV, BTTV and FFZ: how often, and in how many messages |
| Watching | Minutes in chat, talking or not (Twitch) |
| Streaks | The highest watch streak each person shares. Twitch only sends it when they share it. |
| Badges | The first time each badge appears beside someone's name. Ones they had the first time Vibe TV saw them don't count as earned. |
| Channel points | Each reward, who redeemed it and the points spent, including Twitch's own like highlighted messages. Rejected ones are taken back off. Never what they typed with it. |
| Subscribers | Once a day, everyone who's subscribed and their tier, announced or not, so a whole year's subscription counts. Subscriptions starting and ending are saved too, but an upgrade also ends the old one, so an end doesn't mean someone left. |
| Support | Follows, subs, months, gifted subs, bits, raids, hype trains, shoutouts, modiversaries |
| TikTok LIVE | Likes, gifts and coins, follows, subs, shares, messages, commands |
| Vibe TV | MixItUp commands run from TikTok, Be right back recaps and paintings, Vibesmas trains |

TikTok and Twitch accounts can't be matched, so someone on both counts as two
people. The test buttons, your bots, and other channels' messages in a shared
chat aren't recorded.

If you go live again within 45 minutes, it counts as the same stream.

7TV, BTTV and FFZ are asked for your channel's emotes every hour, with your
channel's public Twitch ID.

## Keeping it safe

- It's one file, `wrapped.db` in the config folder: about 15 MB for a busy
  year. It saves every 10 seconds.
- A copy is made every night after 5 AM in `config/wrapped-backups`: the last
  7 nights, and one a month for a year.
- Those are on the same drive. **Download a copy** now and then and keep it
  somewhere else. It's a list of your viewers, so keep it private.
- **Restore** saves what's there now as a backup first. People who opted out
  stay out.
- If the file is ever damaged, Vibe TV stops recording and says so, and never
  overwrites it. Restore a backup.
- Set a [settings page password](install.md), so nobody else on your network
  can download it.

## If data stops coming in

Twitch and TikTok change things now and then. Wrapped watches for it, lists
what's wrong at the top of its page with what to do, and puts a red or yellow
dot next to Wrapped in the menu, and under Needs a look on Home:

| | |
| --- | --- |
| **Refused** | Twitch won't send a kind of event, or stopped sending it |
| **Changed** | An event arrived without something that's counted, or of a kind Vibe TV doesn't know. Only the names of the missing fields are kept. |
| **Silent** | Something stopped for longer than chance explains, going by how often it comes in on your channel: usually 3 to 6 streams for things you get nearly every stream, more for rarer ones. Chat, who's in chat and viewer counts: after one stream. It needs about 8 streams to learn what's usual for you. Streams under 20 minutes don't count. |
| **Missing** | Every 15 minutes, the newest followers on Twitch's list are compared with the follows that arrived, and once a day the new subscribers with the subs |
| **Vibe TV's own** | Not connected, not saving, no backup for two days, the disk nearly full, emote lists failing |

**What's coming in** shows when each thing last arrived.

It can't notice a number that's wrong but still there, or something that
rarely happens on your channel going missing. A look at the page after your
first streams, and one a month, is worth it.

What happens while Vibe TV is off, or Twitch is disconnected, can't be
recovered. The Wrapped page lists streams it missed (from your VODs), and says
when something needs a look.
