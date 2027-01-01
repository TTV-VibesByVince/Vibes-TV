# Viewers

A list of who came to each of your Twitch streams, whether they talked or
lurked, so you can return the visit to the ones who stream too. It only shows
in your settings, never on stream or in chat.

## Switch it on

1. Settings > **Twitch** > **Connect Twitch**, if you haven't. If you connected
   with a version before 2.8, disconnect and connect once more, so
   Vibe TV may see who's in chat. The Viewers page says so if it's needed.
2. Settings > **Viewers** > **Keep a list of who comes to my Twitch streams**,
   then save.

It starts from that moment. Streams from before aren't in it.

## The list

Pick a stream at the top. Then:

- **To visit**: streamers you haven't ticked yet. **Streamers**, **Everyone**
  and **Hidden** show the rest.
- **LIVE** people come first, with what they're playing. Their name opens their
  channel.
- **Visited** lasts until they come to another of your streams. Then they're
  back under To visit, with when you last dropped in.
- **Raids** shows each raid of that stream with the people who probably came with
  it. In the other lists they have a small note, and whoever led the raid has
  **RAIDED YOU**.
- **✕** hides someone: a bot, or anyone you don't want listed. Known bots and
  the Credits page's "never" list are left out already.

It refreshes every minute while the page is open.

## What it can and can't see

- **Once a minute**, Twitch lists the accounts connected to your chat. People
  who aren't logged in, or watch without chat, aren't on it, so expect fewer
  names than your viewer count. Someone who leaves within a minute can be missed.
- **Connected isn't the same as watching.** A chat left open in a tab counts.
- **Twitch doesn't say who's a streamer.** Here that's anyone who is an
  affiliate or partner, or whose channel has ever had a category or a title. When
  they last streamed comes from their saved streams, which many people don't keep.
- **Twitch doesn't say who came with a raid.** Here that's anyone who hadn't been
  there that stream and showed up within 4 minutes after it. So a regular who
  happens to arrive right then is counted too, and a raider who never connects to
  chat isn't. Who led the raid is always right. If Vibe TV had only just started
  looking when the raid came, it says it can't tell.
- **Twitch only.** TikTok doesn't say who streams.

## Where it's kept

In `viewers.db` in your config folder, on your own server. Streams are forgotten
after 90 days, and people with them. Never what anyone typed, only that they
did. Someone who types `!wrapped off` while [Wrapped](wrapped.md) is recording
is taken off this list too. **Erase the whole list** does what it says. It isn't
in the settings backup.

Anyone who can open your settings page can see the list, so set a
[password](install.md#settings-page-password) if others use your network.
