# Roulette

A giveaway in the middle of your stream overlay. A mod types
`!roulette Steam key`, chat types `!join` while the timer runs, then
everyone's pictures spin past and land on a winner. It's off until you
switch it on in Settings > **Roulette**.

Vibe TV picks the winner before the reel moves and sends the same reel to
every screen, so the stream overlay, a second copy of it and the TV always
show the same winner, and a page that reloads mid-spin catches up.

## Commands

| Who | Type | What happens |
| --- | --- | --- |
| You and your mods | `!roulette` | Opens a lobby with no prize |
| | `!roulette Steam key` | ... with a prize, shown in the lobby and on the win |
| | `!roulette 3 Steam keys` | Three winners: the reel spins three times, each winner leaving it before the next spin |
| | `!roulette now` | Spins straight away |
| | `!roulette +30` | Adds 30 seconds (any number) |
| | `!reroll` | The latest winner is out; spins again without them |
| | `!roulettereset` | Cancels |
| | `!roulettetest` | A lobby full of made-up players, to try it |
| Everyone | `!join` | Joins the lobby |
| The winner | `!claim` | Claims it (when claiming is on) |

You can change `!roulette` and `!join` on the Roulette page. The same page has
**Start**, **Spin now**, **+30 seconds**, **Reroll**, **Cancel** and **Test**
buttons, a box for the prize and how many winners, and the list of winners.

**Turn off any other roulette widget that uses the same commands**, or both
will answer `!roulette`.

## Who can join

- **Twitch chat**, with Twitch connected on the Twitch page.
- **When you share chat**, people in the other channel too (on by default).
  They get a small note on the win, "from their chat". Only you and your own
  mods can start, spin or reroll: the other channel's mods can't.
- **TikTok LIVE chat**, when TikTok LIVE is on. A small mark on each picture
  shows Twitch or TikTok.
- Not your bots: anyone on the Credits page's "never" list.
- **Followers only** (optional): only people who follow you on Twitch, or who
  have followed for at least so many days. TikTok viewers can always join,
  since TikTok doesn't say who follows. If Twitch can't be asked (not
  connected, or down), people are let in.
- **Winners sit out** for a round by default, so the same person can't win
  twice in a row. Test rounds don't count.

## The win

- The reel slows and lands; the winner's picture grows, with a shine, sparks,
  and their name and prize. Ticks as each picture passes and a chime on the
  win, made by the browser (switch them off on the page).
- **Big crowd:** with 25 players or more the reel goes gold, spins longer and
  the ticks drop to a drum.
- **Said out loud**, in the Text to speech voice: "Ten seconds left to join!"
  and "And the winner is…". These play even when reading chat is off.
- **Claiming** (on by default, 60 seconds): the winner types `!claim`. If they
  don't, the reel spins again without them.
- **The TV** shows WINNER above their picture and Congrats beneath, for 8
  seconds, in turn with your alerts.
- **Your lights** flash the colour of their picture, using the colour address
  on the Alerts page.
- **Your Govee curtain** can show their picture, with Govee Light Controller
  V1.5 or newer (Twitch and TikTok pictures):
  `http://<your PC>:8765/gif/avatar?url={avatar}&seconds=20`
  Vibe TV fills in `{avatar}`. The controller needs **Accept requests from my
  network** on. It shows a few seconds after the win, as it goes through
  Govee's cloud.
- **A MixItUp command** of your choice runs on each win, for a chat message
  or anything else, with `$roulettewinner`, `$roulettewinnerlogin`,
  `$rouletteprize`, `$rouletteplatform` (twitch or tiktok), `$roulettenumber`
  and `$roulettewinners`. It needs MixItUp set up on the MixItUp page.

Test rounds play everything except the MixItUp command, the curtain and the
winners list.

## On its own

It's already in the stream overlay, in the middle, while your alerts keep
playing in their corners. For a separate source (a vertical TikTok scene, say)
add `/roulette` as its own browser source or layer, about 1000 x 560, or bigger
with the **Size** setting.
