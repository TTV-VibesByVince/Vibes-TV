# Star Jar

Every sub puts a glowing star on your stream with their name on it. Draw a
winner from the stars, then empty the jar and start again. It's off until you
switch it on in Settings > **Star Jar**, and Twitch has to be connected on the
Twitch page.

## Who gets stars

| What happens | Stars |
| --- | --- |
| A sub or a resub (Prime too) | 1 |
| Gifted subs | 1 for each sub, to the gifter |
| A TikTok subscriber (when switched on) | 1 |

Tier 2 stars are bigger and brighter. Tier 3 stars have an aura of colored
light. A new star flickers on, shines for a few seconds, then settles to a
softer glow.

There's no limit to how many show: the stars get smaller as the jar fills up.
Stars belong to someone's Twitch account, so they keep them after a name change.
Anonymous gifters get stars too, but can't win.

## Commands

| Who | Type | What happens |
| --- | --- | --- |
| You and your mods | `!drawstar` | Draws a winner. Every star has the same chance, so more stars means better odds |
| | `!clearstars` | Empties the jar |
| | `!undostars` | Brings the last emptied jar back, with any stars added since |
| | `!addstar @name 3` | Adds 3 stars for someone (`-3` takes 3 away) |
| Everyone | `!showstars` | Shows the stars for a few seconds |
| | `!hidestars` | Hides them |
| | `!starcount` | How many stars you have (`!starcount @name` for someone else) |
| | `!starlb` | The top 10 |

`!showstars`, `!starcount` and `!starlb` have 8 seconds between uses, except
for mods. The answers show on the stream, not in chat.

The Star Jar page has the same buttons, who has how many stars, the winners and
the last 6 emptied jars. **Try it** plays everything with made-up stars.

**Turn off any other star widget that uses the same commands**, such as one in
StreamElements. To bring your stars over, paste them into **Add stars**, a
person on each line: `NeonNova 12`, or `NeonNova 12 3` for Tier 3.

A winner keeps their stars. Draw again for another winner, or empty the jar.

## On your stream

The stars show on the [stream overlay](overlay.md), behind the alerts. They come
up after a sub, a draw or `!showstars` and then leave; while they're hidden,
nothing is drawn. Or switch on **Always on screen**.

To place them separately, turn off **On my stream overlay** and add
`http://<your-nas-ip>:8777/starjar` as its own browser source. It fills any size
or shape, vertical too.

## Icons

| Dates | Icons |
| --- | --- |
| February | Hearts |
| March | Clovers |
| October | Jack-o'-lanterns and ghosts |
| December | Snowflakes, snowmen and Christmas trees |
| The rest of the year | Stars |

Change the dates and icons on the Star Jar page. **My own** uses up to 8
pictures you upload. All the stars in the jar change with the date.

## Sounds

Vibe TV has its own chimes, riser and fanfare. To use your own riser and
fanfare, upload them on the Star Jar page (mp3, ogg, wav or m4a), pick them in
the lists and save. They play in the browser source, so OBS has the volume too.

## When someone wins

Pick a MixItUp command to run, to say it in chat for example. It gets
`$starwinner`, `$starcount` (their stars) and `$startotal` (all the stars in the
draw), and runs once the name is on screen.

## Where it's kept

In `starjar.json` in your config folder, on your own server. It isn't part of
the settings backup file.
