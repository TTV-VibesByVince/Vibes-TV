# Changelog

What changed in each version of Vibe TV. The version is shown at the top of
the settings page. MixItUp URLs that worked in an earlier version keep
working in later ones.

## 3.7.2 (2026-12-31)

- Fixed: settings couldn't be saved ("theme_schedule #1: needs a theme and dates
  as MM-DD"). The icon dates on the Stars page were read as theme dates.

## 3.7.1 (2026-12-31)

- The Star Jar is now just called **Stars**. Its own address is `/stars`; the old
  `/starjar` still works, and your stars and settings stay as they are.

## 3.7 (2026-12-31)

- **Stars: a glowing one on your stream for every sub.** Subs and resubs get
  a star with their name on it, and gifters get one for each sub they gift. Tier
  2 stars are bigger and brighter, and Tier 3 stars have a rainbow aura. Every
  star shows, however many there are.
- **Draw a winner** with `!drawstar`, clear them with `!clearstars`, and bring
  them back with `!undostars` if that was a mistake. The last 6 times are kept.
- **Icons that change by date:** hearts in February, clovers in March,
  jack-o'-lanterns and ghosts in October, snowflakes, snowmen and trees in
  December. Change the dates, or use your own pictures.
- It's on the new **Stars** page, and off until you switch it on. See
  [docs/stars.md](docs/stars.md).
- **Who came with a raid**, on the Viewers page. A new **Raids** list shows each
  raid with the people who showed up right after it. Twitch doesn't say who came
  with one, so it's a good guess, and the page says "probably".
- Fixed: with the viewer list or a like goal on the page, some settings could
  stop loading, like the TikTok gift effects.

## 3.6 (2026-12-30)

- **TikTok pictures on your Govee curtain, without MixItUp.** When someone
  follows, subscribes or sends a gift on your TikTok LIVE, Vibe TV can show their
  profile picture on the curtain light itself. Pick which ones on the TikTok LIVE
  page. It uses the curtain address from the Roulette page unless you give it
  another. All off until you switch them on.

## 3.5 (2026-12-29)

- **See who came to your Twitch streams, lurkers too.** The new **Viewers** page
  lists everyone Twitch had in your chat, how long they were there and whether
  they talked. The ones who stream come first, with who's live now and a link to
  their channel, and a Visited box so you know who you still want to drop in on.
  Off until you switch it on, and it only shows in Settings. See
  [docs/viewers.md](docs/viewers.md).

## 3.4 (2026-12-20)

- **TikTok cards change color.** Welcomes, streaks, shares, watch time and goals
  each come in a different one of eight colors, never the same twice in a row.
  Switch it off under TikTok LIVE > TikTok overlay to keep one color per kind.

## 3.3 (2026-12-19)

- **TikTok has its own overlay address: `/tiktok/overlay`.** Welcomes, streaks,
  shares, watch time, goals, like moments, gift effects and combo counters play
  there and no longer on `/overlay`, so they stay off your main stream. **Add it
  as a Browser source in your TikTok scene**, or they won't show. Alerts, the
  voice and the roulette stay on `/overlay`. See
  [docs/tiktok.md](docs/tiktok.md#the-tiktok-overlay).
- **It always fits.** The page is laid out for a vertical canvas whatever size
  the source is, and has its own card size and room at the top and bottom.
- **Settings show whether it's open, and at what size**, and the live preview
  has a TikTok overlay view.
- **Small TikTok cards** now go near the top or above TikTok's chat, instead of
  in a corner.

## 3.2.1 (2026-12-19)

- **Open pages update themselves.** An overlay or widget left open in your
  streaming software kept running the old version after an update, so new cards
  only showed in the Settings preview. Now it loads the new one by itself.
- **The TikTok card tests say so** when no overlay is open.

## 3.2 (2026-12-19)

- **The stream overlay fits a vertical canvas.** A Browser source that's taller
  than it is wide (1080 x 1920, for TikTok) gets its own layout by itself:
  everything in one column, so cards never cover each other or run off the
  edge, and long names take a second line. It keeps clear of TikTok's name bar,
  chat and buttons; two sliders set how much room. A wide overlay looks the
  same as before. See [docs/overlay.md](docs/overlay.md#a-vertical-canvas-tiktok).
- **A vertical preview** in Settings, under the stream overlay's live preview.
- **Streak cards are livelier.** "Username is on a 5 Stream streak!", with a
  little fire burning next to it and the number in the flames. "Welcome back"
  and `!watchtime` cards show the same fire for someone on a streak.
- **The voice keeps up with chat.** The next messages are now made while one is
  being read, so there's no more silence between them. If the voice service is
  slow or stuck, Vibe TV asks again after 2 seconds instead of waiting.
- **Skip messages that waited over** is new under Text to speech: 20 seconds by
  default, down from a fixed minute.
- **See where a delay comes from.** The status line under Text to speech shows
  how long the last message waited, how long making the voice took, and how
  late TikTok hands over the chat.

## 3.1 (2026-12-19)

All of this is for TikTok LIVE, off until you switch it on, under Settings >
TikTok LIVE. See [docs/tiktok.md](docs/tiktok.md).

- **Goals that unlock things.** A ladder of like goals and share goals. Each
  one can throw confetti, run the lights, play a video, start a roulette or run
  a MixItUp command. Then the bar moves on to the next.
- **Share moments.** Someone shares your live, and a card shows their picture
  and how close the share goal is.
- **Welcomes.** A big "Welcome! First time here!" the first time ever someone
  chats, a small "Welcome back!" for regulars, and a big one for someone who's
  been away for 30 days. Several at once queue up.
- **Loyalty streaks.** A card at 3, 5, 10 and more lives in a row. One missed
  live is forgiven.
- **!watchtime.** A card with the viewer's picture and how long they've watched
  your lives, and, if you set one, how long until they can play with you. It's
  an estimate: TikTok never says who leaves.
- **Your viewers** in Settings: who watched the most, with a search, and a way
  to set the hours for people who watched before this was counting.

## 3.0.1 (2026-12-15)

- **A like moment's name can come in with the pop.** Set **Show their name
  at** (Settings > TikTok LIVE > Like moments) to the second something happens
  in your video, like a balloon bursting, and the viewer's picture and name
  appear right then and fade out with the end of the video (or sooner: **For**).
  At 0, as before, their name is up for the whole video.

## 3.0 (2026-12-15)

- **The lights follow shoutouts and raids on the stream overlay.** Before,
  only alerts that played on the TV page changed the lights, so an alert set
  to the overlay alone never did. Now it does, in the colour of the person's
  picture (a switch on the Lights page turns it off). A light call that
  fails shows on Home under Needs a look, and the Lights page says when,
  where and what came back.
- **A new look for Settings.** A menu down the side groups every page (On
  stream, Games & giveaways, Connections, After the show), with dots for what
  needs a look. **Home** shows what's connected, quick actions (start a
  roulette, be right back, show a message, roll the credits, flash the
  lights), anything that needs a look, and recent alerts and winners. Feature
  pages keep their settings on the left and the live preview beside them, with
  links to each part. **Search** (Ctrl K) finds any setting and jumps to it.
  The save bar only shows when something changed, and names what. On a phone,
  the menu slides in and a tab bar sits at the bottom. Old links (`#setup`,
  `#tiktok`) still work.
- **Like moments** (TikTok LIVE page): when one TikTok viewer reaches 100 likes in a
  live (you choose the number), a video plays over the stream overlay with
  their picture and name. Once per viewer per live; several take turns. See
  [TikTok LIVE](docs/tiktok.md#like-moments).
- **Gift effects:** each TikTok gift sets off an effect on the overlay by
  its combo's coins (small, medium, big, legendary): hearts, confetti, the
  gift's own picture raining down, or your own video (green screen keyed
  out). Favourite gifts get their own effect, picked from every gift your
  viewers have sent. Optional lights and TVs, and a Test button on each.
  While someone's on a combo, a live counter (×37) counts up on the overlay
  and turns gold when it ends.
- **TikTok chat plays the BRB games:** trivia, this-or-that, typing, the
  vote, `!guess` and every arcade game, with a TikTok ring on their picture.
  Timed rounds run 4 seconds longer while TikTok LIVE is on, since its chat
  arrives late, and game moves aren't read out by text to speech.
- **Green screens come out by themselves:** a video on a green background
  plays see-through on the overlay, keyed as it plays (`moments.js`), with no
  editing needed.

## 2.9.2 (2026-12-13)

- Roulette: `!join` counts the moment it arrives. Before, each new chatter's
  picture was looked up at Twitch before the next chat message was read, so
  when Twitch was slow a burst of joins could reach Vibe TV after the timer
  ran out and be ignored. Pictures now arrive a moment after the join.
- Roulette: the log says when a lobby opens, and why a `!join` was turned
  away (no lobby open, already in, a bot, not following, won recently).
- Twitch: the log says when chat and events arrive more than 5 seconds late.

## 2.9.1 (2026-12-11)

- Wrapped: a TikTok stream with no chat no longer sets off a red "No chat
  messages in the last stream". TikTok chat is a handful of messages a stream,
  so it's only flagged after a run of silent streams that luck can't explain,
  and the notice now says "TikTok". Twitch chat is checked as before.
- The missing-follow notice mentions restarts, updates included.

## 2.9 (2026-12-11)

- **Roulette** (new Settings tab, off until you switch it on): a giveaway in
  the middle of the stream overlay. A mod types `!roulette Steam key`, chat
  types `!join`, and everyone's pictures spin past and land on a winner. See
  [Roulette](docs/roulette.md).
  - Twitch chat, the other channel of a shared chat, and TikTok LIVE chat can
    join. Bots can't; followers-only is optional.
  - Several winners (`!roulette 3 Steam keys`), `!roulette now`,
    `!roulette +30`, `!reroll`, and `!claim` with a timer.
  - A gold spin for a big crowd, ticks and a chime, and "And the winner is…"
    said out loud.
  - The winner on the TV, your lights in their colour, their picture on your
    Govee curtain, and a MixItUp command with their name and the prize.
  - `/roulette` on its own, for a separate source.
- The overlay and TV pages ask for the newest font list, so Poppins always
  loads after an update.

## 2.8 (2026-11-28)

- **Wrapped: record your year** (new Settings tab, off until you switch it
  on). Counts messages, emotes (Twitch, 7TV, BTTV and FFZ), commands, time
  watched, watch streaks, badges, channel point rewards, follows, subs, gifts, bits, raids, hype
  trains, categories and more, on Twitch and TikTok LIVE, for a Wrapped show
  at the end of the year. It saves totals, never what people say.
  - `!wrapped off` in chat erases a person, backups included.
  - Nightly backups, download and restore. Streams it missed are listed.
  - It tells you when data isn't coming in: something Twitch refuses to send,
    an event that changed, something that usually comes in and stopped, or
    follows that never arrived. A dot on the tab's name shows from any tab.
  - Reconnect Twitch on the Setup tab to count viewers who don't talk,
    channel point rewards, and subscribers who don't announce it: it asks for
    those three permissions, all read-only.
- If Twitch sends the same event twice, it's only used once.

## 2.7 (2026-11-28)

- **Commands overlay** (`/tiktok/commands`): your TikTok chat commands on
  your stream, see-through, with its own address, separate from the main
  overlay. Two styles: a **slim panel** and a **ribbon**, both with your
  Twitch name. Set it up in Settings > TikTok > **Commands overlay**.
  - The border takes the color of the command that's up. It's picked from
    the command's name (`!blue` is blue), or you choose it.
  - Your own line, like "Follow = Lightshow", always shows, and **lightning**
    in the border's color traces it every 5 seconds.
  - Each chat command has a box for what it does, a color, and a **Show** box.
- The Poppins font (for that overlay) is served locally, like the others.

## 2.6 (2026-11-27)

- **TikTok chat commands run MixItUp commands.** Add words like `!blue`
  under Settings > TikTok > MixItUp commands > **Chat commands**, each with a
  MixItUp command and a cooldown. When someone types one in your TikTok LIVE
  chat, its command runs, with the rest of their message passed along
  (`$tiktokmessage`, `$arg1text`). Each person waits 3 seconds between
  commands, and text to speech never reads them.
- **Pretend chat** on the TikTok tab tries a chat command without TikTok.

## 2.5 (2026-11-27)

- **TikTok events run MixItUp commands.** New follows, subscriptions,
  gifts and shares on your TikTok LIVE can each run a MixItUp command you
  pick from a list (Settings > TikTok > **MixItUp commands**), alongside the
  alert. The command gets who it was and the details, as `$tiktokname`,
  `$tiktokuser`, `$tiktokgift`, `$tiktokcoins` and more. Gifts have their own
  minimum in coins; shares run once per person every 5 minutes. MixItUp only
  listens on its own PC, so it needs a one-time port forward there: see
  [TikTok to MixItUp](docs/tiktok-mixitup.md).
- The TikTok test buttons run the chosen commands too, and there's a new
  **Share** test.

## 2.4 (2026-11-26)

- **Hype train video on the stream overlay.** When a hype train starts in
  Vibesmas, the overlay can play its own video, with the same glowing gold
  "Hype train started!!" title as the TV. Use a video with a see-through
  background (a keyed .webm), and it plays over your stream. Pick it on the
  Vibesmas tab, under **On the stream overlay**. The TV keeps its own video.
- The overlay's hype train bar steps aside while the video plays.

## 2.3 (2026-11-25)

- **The Vibesmas Express** (new Settings tab): for the holidays, follows,
  subs, gift subs, bits and raids roll across the screen as a train instead
  of a card, on the TV and the stream overlay.
  - The locomotive says what happened; each passenger car carries a person's
    picture and name.
  - Gift subs: the gifter rides first class, then a car for each person who
    got a sub, up to 10, and "+15 passengers" on the caboose past that.
  - Bits fill coal cars with gems; raids bring cars full of passengers.
  - Short trains stop in the middle with a bell; long ones crawl past.
  - On between two dates (November 25 to December 31 to start with), or
    always, or off. Left to right or right to left. Whistle, bell and chuffs.
- **Hype train video**: when a hype train starts in Vibesmas, the TV plays a
  video of your choice with a glowing gold "Hype train started!!" title.
  Upload it on the Vibesmas tab; it stays on your NAS.
- The Cinzel font (for the train's gold lettering) is served locally, like
  the others.

## 2.2 (2026-11-09)

- **Be right back: multiple-choice trivia.** Add up to three wrong answers
  to a question and it becomes multiple choice: the screen shows four
  options, chat types `1` to `4`, and only each person's first pick counts.
  When time's up the right one lights up, with how much of chat picked each
  option and the first three to get it right. Everyone who got it right
  scores. Questions without wrong answers stay type-the-answer, and both
  kinds can be in the same list.

  ```
  What's {name}'s favourite snack? = popcorn | Popcorn | Pretzels | Nachos | Trail mix
  ```

## 2.1 (2026-11-08)

- **Be right back: six arcade games.** One command each, once every 5
  seconds per person:
  - **Plinko** (`!drop`): a coin bounces down the pegs into a slot. The
    edges pay 500.
  - **Coin pusher** (`!push`): drop a coin on the pile. Coins pushed off the
    edge are yours, and the gold star is worth 25.
  - **Boss fight** (`!hit`): beat the boss together before time runs out.
    Critical hits do triple damage, and each boss is tougher than the last.
  - **Piñata** (`!whack`): it breaks after a secret number of whacks.
  - **Sumo arena** (`!join`, then `!bump`): the ring shrinks; the last one
    in it wins.
  - **Tower stack** (`!stack`): drop blocks from a swinging crane. Lean the
    tower too far and it topples, and the screen says who did it.
- The vote now shows 4 games, picked at random from the ones you've ticked
  (never the one just played).
- The welcome-back screen gives out awards for the arcade games: Plinko high
  score, boss slayer, piñata smasher, sumo champ, tallest tower and the most
  coins pushed.
- Settings > Be right back > *Arcade games last* (3 minutes to start with),
  and samples of each game in the preview.

## 2.0 (2026-11-07)

- **Be right back** (new Settings tab, and `/brb` for OBS): a BRB screen with
  a countdown ("Back in 9:42", then "Back soon"), on stream and on the TV,
  while chat plays games in Twitch chat. Needs Connect Twitch.
  - **Guess when I'm back** runs the whole time: `!guess 8:42`, one each.
  - **Chat paints a picture**: `!paint C4 pink` on a 26 x 15 canvas.
  - **Trivia about you**, from your own questions and answers.
  - **Typing race**: the first three to type the sentence exactly.
  - **This or that**: 45 starter polls (Coke or Pepsi? Ranch or ketchup?).
  - Chat votes for the next game (or they take turns, or one repeats).
    10 questions a game, shuffled, with no repeats until all have been asked.
  - When you're back: who guessed closest, the painting, the trivia champ,
    the fastest typist, and what chat decided in each poll.
  - Start and end it from the settings page, a Stream Deck or MixItUp
    (`/brb/start`, `/brb/back`), or `!brb` and `!back` in chat (you and your
    mods).
- **Credits: chat's painting** from Be right back rolls in the end credits
  (Settings > Credits > *Chat's painting*).

## 1.96 (2026-11-03)

- **Credits: lead mods count as mods.** Twitch gives a lead moderator their
  own badge instead of the mod badge, so with Connect Twitch they were left
  out of the credits. They're now in the mods section with everyone else.
- **Credits: leave bots out** (Settings > Credits > *Never put these in the
  credits*). Chat bots like StreamElements have a mod badge, so they showed
  up as mods. The well-known bots are on the list already; add your own.
  It covers every section and MixItUp's `/credits/seen` too.

## 1.95 (2026-11-02)

- **Credits: show your logo at the end, or not** (Settings > Credits > *Show
  my logo at the end*). Off: the end card is just the last line.
- **Credits speed is a slider** (0.5× to 3×) that says what it's set to, so
  speeding them up a little is one drag. The preview shows it before you
  save.
- Docs: why the credits play when OBS starts (*When the source appears*),
  and the setting that keeps them waiting until `/credits/play`.

## 1.9 (2026-11-01)

- **Connect Twitch** (Settings > Setup, optional): log in once with a code
  at twitch.tv/activate, and Vibe TV hears your channel's events straight
  from Twitch (EventSub). Your server connects out; nothing is opened to the
  internet. The login is kept in its own file, renews itself, and is never
  in settings or backups.
- **End credits, with Twitch connected**: mods and VIPs who chat are added
  by themselves (no Entrance Commands), and a new list starts when you go
  live (no Stream Start request).
- **Alerts straight from Twitch** (Settings > Setup > Alerts from Twitch):
  follows, subs and resubs (tier, months, message), gifted subs (a gift bomb
  is one screen with exactly who got them), bits, raids (with the raider's
  picture), watch streaks, modiversaries, gigantified emotes, the hype train
  (exact progress) and Twitch's own `/shoutout`, each ticked separately.
  MixItUp's request for a ticked alert is ignored while Twitch is connected,
  so nothing plays twice; if the connection drops, MixItUp's requests play
  again. First-time chatters stay with MixItUp.
- **Fill the credits from Twitch directly** (Settings > Credits): follows,
  subs, resubs, gifted subs with their recipients, cheers, raids, watch
  streaks, gigantified emotes and the hype train come from Twitch instead
  of from the alerts. The alerts still play from MixItUp, and nobody is
  counted twice. First-time chatters still come from MixItUp's `/welcome`.

## 1.8 (2026-10-29)

- **End credits** (`/credits`): movie-style credits for an "Ending" scene in
  OBS. Thank you to the mods (and VIPs), raiders, new subs, resubs, gifted
  subs (who gifted, and to whom), cheers, watch streaks, new followers,
  first-time chatters, gigantified emotes, the hype train level and a stats
  card, with everyone's profile pictures, then your logo. Section titles
  slam in, pictures pop in as they roll up, theme particles drift behind.
  Everyone is remembered automatically from your alerts (test alerts
  aren't). MixItUp's Stream Start calls `/credits/reset`; each mod's
  Entrance Command calls `/credits/seen/$username?role=mod`. `/credits/play`
  rolls them again. Six backgrounds (dark, starfield, neon grid, aurora,
  your logo, see-through), an animation per list (swords for the mods,
  sirens for raiders, gems for cheers, a train for the hype train…), and
  they can start only on `/credits/play` and fade away at the end, so they
  can sit invisibly on top of your main scene. Twitch only. The settings
  preview follows changes before you save.
- **TikTok widgets**, each its own OBS source with profile pictures:
  `/tiktok/likes` (like counter with an optional goal), `/tiktok/likers`
  (top likers), `/tiktok/gifters` (top gifters by coins) and
  `/tiktok/combined`. They update live and start over with each new TikTok
  live. Count, layout, size, opacity, goal and "hide while not live" are
  settings, and any widget's URL can override them.
- **Settings page tabs**: Alerts, Stream overlay, TikTok, Credits and Setup.
  The live preview can show the TikTok widgets and the credits, with sample
  names.

## 1.7 (2026-10-25)

- **Alert sizes on the stream overlay**: for each alert type, **Compact** (a
  card in your corner), **Centre** (a bigger card in the middle) or **Full
  screen** (the TV's own animation over your game). Raids are full screen
  by default. Behind big alerts the stream is darkened, with a setting for
  how much.
- **Fix**: the TV's "play a clip after shoutouts and raids" switch also
  turned clips off on the overlay. Each screen now has its own switch,
  clearly named. `&clip=0` still skips clips everywhere; `&clip=1` forces
  one on the TV.

## 1.6 (2026-10-25)

- **Text to speech** (optional, off by default): TikTok LIVE chat, and
  anything MixItUp sends to `/tts`, read aloud in a Microsoft Edge voice
  (edge-tts: free, no key). One message at a time from its own queue, on
  the stream overlay by default, with a "now reading" bubble. Voice picker
  with preview, speed, volume and what it says. Against trolls: commands and
  links are skipped, a per-person cooldown, a length limit and a
  blocked-words list. `/tts/skip` stops it.
- **Giant emotes from MixItUp**: `/gigantify/$username?emote=$emoteurl&name=$emotename`.
  Twitch emote links are switched to the biggest, animated size, and the
  name goes in the caption.
- **Unfilled MixItUp variables are ignored** instead of shown on screen (no
  more a giant `<EMOTE ID OR NAME>`). **Last requests received** says which
  ones arrived unfilled.
- The settings page's MixItUp URLs (and the docs) use MixItUp's real
  variable names for every event, so the copy buttons give working URLs.
- Pillow 13 and aiohttp 3.14.

## 1.5 (2026-10-22)

- **Stream overlay** (`/overlay`): the same alerts on your stream, as an
  OBS Browser Source. Fully transparent, nothing on screen between alerts,
  and each alert a compact, see-through card in the corner you pick, with
  the same words, colours, themes and pictures as the TV. Welcome pop-ups
  and the hype train bar work there too. Settings for position, size,
  panel opacity and how long each alert stays up (6 seconds by default).
- **Two queues**: the TV and the overlay each have their own, so an overlay
  alert never waits for a clip on the TV. Room lights follow the TV only.
- **Choose where each alert plays**: TV, overlay or both, per alert type
  (everything on both by default, except gigantified emotes: TV only). Any
  alert URL can override it with `&screen=tv|overlay|both`; `/logo` clears
  both screens, or one with `?screen=`.
- **No clips on the overlay by default**, so a clip's sound doesn't play
  twice. It can be switched on.
- **TikTok LIVE** (optional, off by default): follows, subscriptions and
  gifts from your TikTok live as Vibe TV alerts, through the unofficial
  open source TikTokLive library. Gift combos show once, with the total;
  small gifts can be skipped. A new TikTok gift card on the TV and overlay.
- Settings page: a TV / Stream overlay switch on the live preview (the
  overlay over a stand-in game scene), a **Send tests to** picker for the
  test buttons, a **Stream overlay** section with the OBS address and tips,
  and a **TikTok LIVE** section with status and test buttons.
- Existing settings files and backups load as before; the new settings
  start at their defaults. MixItUp URLs are unchanged.

## 1.4 (2026-10-17)

- **Bigger subs for bigger tiers**: Tier 2 subs and resubs get two stars,
  confetti cannons and a short shake; Tier 3 gets spotlights, a gold crown,
  a slamming "TIER 3" and gold coins raining. Optional light URLs per tier.
  The tier can also be part of the URL: `/sub/<user>/tier3`.
- **Watch streak** (`/streak`): a fuse of dots lights up, the streak counts
  up, and a bed of fire burns along the bottom.
- **Modiversary** (`/modiversary`): a sword slash across the screen, then
  two swords cross behind a shield with their picture, in mod green.
- **Gigantified emotes** (`/gigantify`): the emote bursts onto the TV, huge
  and wobbling (animated emotes play animated). Works with an emote ID, an
  image link, or a name (looked up on Twitch).
- **Last requests received** on the settings page: the exact URLs MixItUp
  sent, to check its variables came through.
- **GO FOLLOW** on the shoutout card is twice as big.
- Settings: your Twitch channel (for finding emotes by name), timings and
  text for the new screens, test buttons for all of them.

## 1.3.1 (2026-10-17)

- **Icon**: Vibe TV has an icon, used for the browser tab on the TV and
  settings pages and in the settings page header.
- **Ready-built image**: GitHub builds the image and publishes it as
  `ghcr.io/ttv-vibesbyvince/vibes-tv` for Intel/AMD and ARM, and rebuilds it
  every week with the newest yt-dlp. No more building it yourself: updating
  is a re-pull.
- **Tests**: an automated test suite runs on every change.
- **Fix**: uploaded logo names that a browser sends percent-encoded
  (`my%20logo.png`) are now decoded instead of mangled.
- Docs reorganised: the README is an overview; the how-tos live in `docs/`.

## 1.3 (2026-10-16)

- **New screens**: subs (`/sub`), resubs with the month count and their
  message (`/resub`), bits with gems raining in Twitch's cheer colours
  (`/bits`).
- **First-time chatters** (`/welcome`): a small pop-up in the corner that
  doesn't wait in the queue or interrupt anything.
- **Hype train** (`/hypetrain/start|progress|end`): a progress bar along the
  bottom, with banners when it starts, levels up and ends.
- **Editable text**: every line on every screen, with `{placeholders}` and
  `[optional parts]`.
- **Colours per event**: the avatar's, the theme's, or one you pick. Lights
  follow it.
- **Themes**: Halloween (bats), Winter holidays (snowflakes), Valentine's,
  St Patrick's (clovers). One-click switch and a yearly date schedule.
- **Backup and restore** of all settings in one file.
- **Fonts are bundled**, so the TV page no longer needs Google Fonts.
- Change: when a profile picture has no usable colour, the theme colour is
  used (for the screen and the lights) instead of leaving the lights alone.

## 1.2 (2026-10-15)

- **Follows** (`/follow`) and **gifted subs** (`/gift`, `/giftbomb`).
  Gift events from the same person arriving together become one screen.
- **Lite mode** for TV sticks and smart TVs, chosen automatically.
- **Fix**: a white flash before clips on Android TV browsers. Clips now
  buffer while the card is on screen and only appear once playing.

## 1.1 (2026-10-15)

- **Settings page** (`/admin`): live preview, test buttons, logo library
  with uploads, timings, Twitch keys, light URLs, and the MixItUp URLs to
  copy. Optional password.
- **New raid animation**.
- Cards show straight away and the clip downloads in the background.
- Names keep their capitals without Twitch keys; a big initial replaces a
  missing picture.

## 1.0

- The first version: a looping logo, shoutout and raid cards, messages,
  Twitch clips and light colour URLs, triggered by MixItUp.
