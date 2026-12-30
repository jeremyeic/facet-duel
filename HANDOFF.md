# Facet Duel: handoff notes

Read this first if you are picking up this project in a new session. Last updated 2026-12-12.

- **Live site:** https://jeremyeic.github.io/facet-duel/ (GitHub Pages, served from the repo root on `main`)
- **Repo:** https://github.com/jeremyeic/facet-duel
- **Original brief:** the Docs artifact "Prompt: two-player phone game with online, sound and one-phone play"
  (https://claude.ai/artifact/DUPNZaBFHmdvdEYsn6mtA7). It has been updated with everything below, including turn alerts.
- **Owner:** Jeremy (GitHub `jeremyeic`). He plays it with a second person, mostly on two iPhones side by side, often
  from the Home Screen (PWA).

## What it is

Two games in one app, both with original names, cards and art (never use the name of the published games in the UI):

- **Duel** (2 players, the original app): mechanics like Splendor Duel.
- **Classic table** (2-4 players, added 2026-12-12): mechanics like the classic multi-player gem game: one shared bank
  (4/5/7 of each colour for 2/3/4 players + 5 gold), 90 original cards over three levels, 10 original patrons (n+1
  shown), take 3 different or 2 of one colour from a pile of 4+, reserve for a gold (max 3), 10-token limit, one
  patron visit per turn (choose if several). Reaching 15 finishes the round; most points wins, fewest cards breaks ties.

Duel details: win at 20 points,
10 crowns, or 10 points in one colour. Play modes: one phone (pass and play), two phones online through the game relay
(a Cloudflare Worker, `Games/relay/`; ntfy.sh before 2026-12-12), two phones by sound (ggwave chirps, ultrasonic by default). Modes can be switched mid-game. Extras: tutorial,
coach, one-time tips, rules and icon guide, tap-to-explain, between-turn recap, turn flash, synced take-back, saved
games, rematch, offline PWA, and ntfy push alerts when it's your turn.

## Status

Everything the brief and follow-up requests asked for is built, published and passing tests. No known open bugs.

2026-12-29: Pocket Table layout (games-ios `docs/LAYOUT.md`). On an iPhone Duo the clock corner (`--sbox-r`/`--sbox-h`) is kept
clear: the top bar's right padding, a `.head` block (banners, and on a phone the rival's vault or the classic rivals) padded by
`--cr` with a min-height so what follows starts below the corner, sheets/choices/gate/recap pushed below it when they reach it.
A corner on the left (`--sbox-l`, none today) is kept clear the same way (`--cl`). From 760px wide the column is 720, from 900
the board is two columns (`wide()` in render: gems, patrons and rivals left; shelf, your vault and coach right; `.pg-a`/`.pg-b`)
and the home screen two columns (`.hl`/`.hr`, Your games left). Under 760 tall (the open Duo) the duel's patrons sit beside the
gems (`.trow`) and a Classic table's rivals two to a row, so only the coach is below the turn bar there. The app's list of
games in progress: `ongoingList`/`tellOngoing` (posts `op:'ongoing'` at start and 250 ms after each save), `?applist=1` (posts and
stops at the top of the UI block), `window.__openSaved(id)`, `?open=<id>` at load.
Deleting from the app's list (LAYOUT.md section 4): every `ongoing` post says `canDelete:true`; `window.__deleteSaved(id)` runs
`deleteGame(id)`, the same function as the ✕ in Your games (the game open goes home first), and posts the list at once;
`?appdelete=<id>` (only with the app bridge) takes the game out of `facet.games` and drops its NEAR marks (what SYNC's tick
would do), posts the list once and stops like `?applist=1`. Test: `test/app.py` (also run by `test/e2e.py`). The app's sound
settings (section 5) need nothing here: the only sound is SND's chirps, hidden in the app.
One name for every game (section 6): in the app, `window.__appPlayer.name` (cleaned by `P.cleanName`, as the name box) is
`myName` and saved as `facet.name`; the `appplayer` event updates it and the box (games already started keep their names);
`saveName()` posts `{op:'name'}` when the box changed it (in the app also on the box's change event); a saved name is posted
once at start while the app's name is empty. Not in `?applist`/`?appdelete` loads (they stop before).

2026-12-29: Report a problem (games-ios `docs/LAYOUT.md` section 7). The shared `REPORT` block sits between `/*@@REPORT-BEGIN@@*/`
and `/*@@REPORT-END@@*/` before the UI (never edit it by hand: `games-ios/tools/report_copy.py`). `REPORT.setup` after `ui`:
`state()` is the open game's record `G` (duel or Classic, its lobby too), which screen (home, lobby, duel, classic, table) and
sheet, `ui.kind`, the state check, the prefs without the alert key (`reportGame`: the record's alert keys, `alert` and `sentA`,
only say 'set'). The button: home (next to How to play · Rules), the menu,
the table device's menu, and the Classic lobby (under its panel: it has no menu). `case 'report'` closes the sheet first. No
capture-phase listeners in the game. In the app the tutorial that opens with the first game (`nearPrimer`) waits while the
report sheet is up. Test: `test/report.py` (also run by `test/e2e.py`, not with LIVE).

2026-12-21: one order of moves, switching online/nearby, and the table device (branch `classic-table`, not published yet).
- **`SYNC`** (master `games-ios/nearby/sync.js`, copied in with `NEAR` by `tools/near_copy.py`): every device reads the game's
  log in the same order, its own moves included, and the first move that fits a place counts. A move made here that lost
  the race is taken back ("Already played"). "Resend everything" makes everyone take this device's copy. The hooks are in
  `SYNC.setup` next to `NET.onText`. NET forgets seen ids on disconnect, so opening a game again replays the whole log:
  SYNC skips places that are already settled.
- **Table device:** a record with `table:true` and no seat (`beTable`, `joinGame`, home: Use this device as the table; Just
  watch on the "Which player are you?" sheet does the same, and old `watch:true` records turn into one). It works in the
  classic lobby too, never asks for a seat, and follows the players into a rematch once the game is over. `tableHTML()`
  draws the board with everybody's area, `body.table` is the CSS hook. It must never tell what a face-down reserved card is,
  nor that it can be paid for: `tableMay(action)`, `openMain()`/`mustRefill()`, `seesSecrets()`. No coach, tips or recap.
- **Seats after the start** come only from the start line (`seatsHeard`): a replayed lobby used to give a removed guest its
  old seat back.


2026-12-20: Nearby play, only inside the Games iPhone app (`~/Documents/Games/games-ios`, brief in its
`nearby/BRIEF.md`). The `NEAR` block at the end of the NET section is a copy of `games-ios/nearby/near.js`: never edit
it by hand, re-copy it with `games-ios/tools/near_copy.py`. It wraps `NET`, so a game marked nearby (`NEAR.mark`)
talks to the app instead of the relay. Host nearby / Join nearby on the home screen (duel and Classic table), rematches,
invites and "Play on two/more phones" stay nearby; no ntfy alerts in nearby games. On the website `NEAR.on` is false
and nothing changes. Tests: `games-ios/tests/desktop/nearby_desktop.py facet` (duel) and `facet_extra.py` (Classic
table, 2-4 devices).

2026-12-13: joining by code on a phone that doesn't have the game reads the game first (see Joining by code below):
a fresh duel invite joins as the guest as before; a duel under way, or a classic table that has started, asks "Which
player are you?" and that phone takes over the player's side (classic also offers Just watch).

2026-12-12 (build 20261212-1656-603d2019): moves go through the game relay instead of ntfy.sh (no daily limit;
turn alerts skipped while the other player has the game on screen). See Relay and Limits below.

2026-12-12 batch (branch `classic-table`, merged to `main`):
- Classic table mode: CLASSIC section (`EC` engine), lobby for several phones, pass-and-play for 2-4, alert links
  for seats C/D, one-phone mode and back, rematch (net rematch opens a new lobby and invites the old table).
- UI pass for both modes: cost pips in rows of three that never leave the card, crowns in the card band, decks drawn
  as stacks of card backs (thicker when fuller, tinted by level), opaque blurred top bar, one-line player headers,
  overlays keep still on re-render instead of replaying their entrance animation, faint gem watermark on cards.
- 2026-12-19: sound fixes for a 4-phone classic lobby (see Sound and Taking turns below), e2e section 8.
- 2026-12-20: slots line up on every phone and are 1.4 s, a phone's own chirp counts as noise for its next one, a 30 s
  cap on waiting; the same `SND` block copied to the five other sound games (Marvels' grand table uses seat slots).
- Later the same day: gem tray (classic: gem bank) moved above the shelf; owned cards drawn as piles per colour
  (`pileHTML`); shelf cards keep the "tokens short" tag for your seat when it isn't your turn; turn bar has labelled
  Undo and Log buttons (`tbarTools`); sheet titles leave room for the sticky close button.
- Duel wire format, move codes and saves are unchanged: `test/e2e.py` loads a save made by the previous live build
  (`git show HEAD:index.html`) into the new build and checks the game check code matches.

Last feature batch (Dec 1):
- Gem tray: empty rows keep their size (grid-template-rows as well as columns).
- Push alerts: per-phone setting (Home screen bell button, Menu, Connection sheet), persists across games.
- Alert links carry game code, seat and both names (`?g=&s=&h=&a=&b=`). Opening one in any browser rebuilds the
  game, catches up over the relay quietly (no recap, flash, animations or scoring pop-ups), and play can continue
  there. The Home Screen copy catches up the next time it opens, and vice versa.
- Catch-up request message `R` so a fresh copy can recover moves the relay has already expired (needs the other
  phone open).

## Layout

| Path | What it is |
| --- | --- |
| `src/facet.src.html` | The single source file. Edit only this. Sections (begin/end markers): `ENGINE` (duel rules, `E`), `CLASSIC` (classic rules, `EC`), `PROTO` (messages, replay, `P`), `NET` (relay and sound), `UI`. In the UI section the classic table's drawing and lobby code sits together under the `CLASSIC TABLE (2-4 players)` banner comment (functions prefixed `c`), and shared code routes to it when `G.kind === 'c'`. |
| `build.py` | Writes the site into the repo root: `index.html` (with `@@VERSION@@` replaced), `sw.js` (cache `facet-<version>`), `manifest.webmanifest`, icons, `README.md`. Needs Pillow. |
| `index.html`, `sw.js`, `manifest.webmanifest`, `*.png`, `README.md` | Build output. Commit them; Pages serves them. Don't hand-edit. |
| `test/engine.test.js` | Duel rules engine, encode/decode fuzz, checksums (about 4.3 million checks). |
| `test/classic.test.js` | Classic rules: card set, setup per player count, 600 random games with conservation invariants, end-of-round and tie-breaks, rule edges, take-back, protocol round trips, L/Q/P/G parsing, balance stats (about 10.8 million checks). |
| `test/run_jsc.py` | Runs the two engine suites under macOS's built-in JavaScriptCore (`jsc`), no Node needed: `python3 test/run_jsc.py [files]`. |
| `test/e2e.py` | Python Playwright end-to-end (no Node): old-save compatibility, duel online, 4-player classic to the end + rematch, 3-phone classic online (same-name guests, late joiner asked which player then Just watch, a new phone taking over seat B and playing its turn, alert link for seat C, one-phone mode), turn alerts skipped while the other phone is looking, relay drop/reconnect and forgotten-game recovery, and a new phone taking over a duel by code (host side mid-game; after the relay forgot, the guest side). `test/mock_relay.py` (copy of `Games/relay/testing/mock_relay.py`) stands in for the game relay; alerts are caught in the page (`window.__alerts`). `LIVE=https://jeremyeic.github.io/facet-duel/` runs the online sections against the published site and the real relay. Falls back to installed Chrome if Playwright's Chromium is missing. Section 8 sets up a 4-phone classic table by sound in a simulated room (`window.__AIR`; overlapping chirps are both lost). Section 9 is the table device: duel, classic lobby, two devices moving at once, rematches at the same moment, Remove in the lobby. |
| `test/ui.test.js` | Playwright, 390x844, two contexts = two phones, against a mock ntfy. Five sections, listed below. **Stale since the relay switch (2026-12-12):** its mock is ntfy (SSE); it needs `window.__RELAY` and a WebSocket mock like `test/mock_relay.py` before it can pass again. |
| `test/sound.test.js` | Two phones by sound, using real ggwave WAV files as fake microphones. |
| `test/harness.js` | Static server + mock ntfy (topic POST + SSE, root JSON POST recorded as `srv.alerts`, `srv.clearRelay()`), `newPhone()` (supports `persistentDir`), console-error watcher. Stale since the relay switch, see above. |

Version string format: `YYYYMMDD-HHMM-<first 8 of sha256(src)>`. The deployed build at handoff is
`20261201-1838-caad0be9`; `README.md` ends with the build line.

## Build and test

This Mac has no Node: use `python3 test/run_jsc.py` and a venv with `pip install pillow playwright` for
`build.py` and `test/e2e.py`. The Node suites below need Node.

```sh
pip install pillow --break-system-packages   # if missing
python3 build.py
cd test && npm install && npx playwright install chromium   # first time
node engine.test.js && node ui.test.js && node sound.test.js   # or: npm test
V=1 node ui.test.js   # print every passing check, not just failures
```

`ui.test.js` sections: 1 pass-and-play full games with take-backs; 2 online host/join, alerts, undo by either
player, one-phone and back, play to the end, rematch; 3 upgrade pass-and-play to two phones, saved game survives
restart; 4 alert setting from the home screen persists; 5 alert link opened in a fresh browser, quiet catch-up,
play there, original catches up, recovery via `R` after the relay is cleared.

Test gotchas:
- The random bot can leave a choice modal open (gem pick, steal, discard). Call `finishChoice(page)` before tapping the menu.
- A full UI run takes several minutes; run it in the background and push in parallel (Jeremy asked for that).
- If an evaluated expression returns a function, Playwright calls it; end such snippets with `; 1`.

## Architecture in brief

- **Engine:** pure `E.apply(state, move)`, seeded RNG kept inside the state, seed from the game id. Phases `turn`,
  `pend` (queue of gem / steal / royal / discard choices), `over`. Favors are `S.priv`. Take-back (`undo`) is a move
  and rewinds to the start of the current or previous turn (`S.cp`, `S.hist`, `S.moved`).
- **A game** = game id (5 base-36 chars), names, host seat, list of move codes. Both phones replay the list.
  `P.stateHash` gives the 4-char game check code; one checksum char rides on each move message.
- **Messages** (16 chars max), built in the PROTO section:
  `N` invite, `J` join, `M` move (index, code, checksum), `X`/`Y` one-phone on/off,
  `A` alert topic for a seat (`-` = off), `R` catch-up request (index + 3 random chars so it isn't dropped as an echo).
  Classic table adds `L` lobby (`'L'+gid+'1'+hostTag+hostName`), `Q` seat request (`'Q'+gid+tag+name`), `P` seat
  (`'P'+gid+seat+tag+name`, or `-` for an empty seat) and `G` start (`'G'+gid+n`). Seats A-D. The tag is one random
  base-36 char per phone so same-name guests get different seats; a phone still asking avoids tags already seated
  under its name. The host is the only one that assigns seats; the roster is fixed once `G` is sent. A phone that
  joins after the start picks a roster player to take over, or Just watch (a table device). Classic move codes: `t`+colours, `v`+slot or
  `x/y/z` (reserve from deck), `b`+slot or `r/s/t` (buy reserved), `d`+colour, `k`+patron, `n` pass, `u` take-back.
- **Game record:** classic games add `kind:'c'`, `n`, `started`, `roster {seat:{t,n,open?}}`, `tag`, `me`. Duel
  games have no `kind`. `P.fresh(G)` / `P.engOf(G)` pick the engine.
- **Relay:** the game relay, https://game-relay.jeremyeichhorn.workers.dev (`Games/relay/worker.js`, a Cloudflare
  Worker + one Durable Object per game, same account as Foxglove; replaced ntfy.sh on 2026-12-12 because ntfy's free
  tier allows 250 messages a day per network). Topic `facet-<gid>-<shortHash(gid)>` (the relay only accepts the five
  games' topic shapes). Send = POST text to `/<topic>`, several lines per POST, outbox with backoff (4xx other than
  408/429 dropped). Receive = WebSocket `/<topic>/ws?since=all` (then `since=<last id>` on reconnect, with backoff;
  reconnects on becoming visible or online), frames `{id, time, message}` as ntfy's, dedupe by `gid:id`; of its own
  messages only the M, B, T, X and Y lines are read back (SYNC needs their place in the log). Keeps a game's messages 30 days after its last one, no daily limit. `window.__RELAY` overrides the address
  (tests). Presence: each phone sends `h<seat>` every 15 s while visible and `g<seat>` when hidden; `NET.here(seat)`
  is true for 35 s after the last `h`.
- **Alerts:** still ntfy.sh. The phone that makes the move POSTs JSON to `https://ntfy.sh/` (`NET.alert`) with
  `{topic, title, message, tags, priority, click}` (one retry), only when its move hands the turn to the other seat
  (and at game over), not in one-phone mode, and not to a seat whose phone is looking at the game (`NET.here`). Each phone's alert topic lives in its prefs (`alertKey`) and is shared through `A`.
- **Joining by code** (`LOOK`, `startLook`, `decideJoin`, `pickSeat`, `seatSheet`): a phone that enters a code it
  doesn't have (role join, no seat, not `watch`) first GETs the relay's `/<topic>/json?since=all` (`NET.history`) and
  feeds it through `onText` with toasts held back, then decides. Duel: `N` with no `J`, no moves, no `X` = fresh
  invite, join as the guest (`applyN`, sends `J`); `N` plus a guest or moves = the seat sheet with both names (or
  "Join as <me>" for a guest seat nobody took). Picking a seat seats the phone like an alert link (role from host
  seat, names from `N`/`J`, `joined`, `sentJnet`; no new `J`). Classic: a lobby keeps asking the host with `Q` as
  before; a started table lists its roster (host seat found from the `L` tag + name) plus Just watch (`g.table`).
  Picking a player adopts that seat's tag and name (`g.tag`, `g.me`); the host's seat makes it role host (after `G`
  the host only answers `Q`, sends `L`, and both copies would answer alike). An open placeholder seat (`open:true`,
  from turning a one-phone table into an online one) is asked for with `Q` under its name, and the host assigns it.
  Nothing on the relay: the phone sends `R` (index 0) and decides when an answer arrives. The old device is not told;
  if it stays open in the same seat, both play that seat. A duel full resend (`helloLines`) carries `N` and `J`.
- **Catch-up:** opening an online game sends `R`. The other phone answers requests under 2 minutes old (event time)
  (and any `R` with index 0, even before the first move) with hello + moves from that index + `X` if one-phone + `A`. If the requester is ahead, it sends its own `R`
  (at most once per 30 s). `ui.quietUntil` (about 5 s, extended while messages arrive) makes `syncCurrent` apply
  moves without flash, vibration, recap or animations.
- **Sound:** ggwave 0.4.0 from jsDelivr with an SRI hash, 48 kHz decode, chirps played through an `<audio>` element.
  iPhone routing (2026-12-19): while listening, `navigator.audioSession.type = 'play-and-record'`; before each chirp the
  mic is closed, the type set to `'playback'`, 700 ms allowed for the switch, and the chirp starts with 250 ms of
  silence. With `'auto'` while listening, replies sent after the mic had been on a while came out of the earpiece
  (Jeremy's 4-phone classic lobby; WebKit bugs 218012, 236219, 295889). Not verified on a real iPhone by Claude.
- **Taking turns by sound:** every chirp waits until the air has been quiet 1.2 s: nothing decoded, no high-pitched
  energy on the mic (`sense()`, second-difference energy 10x over a rising floor), and its own last chirp over.
  Automatic lobby chirps are polite and then take a random slot (seat requests: 2.6 s quiet + one of 6 slots of 1.4 s;
  host replies: 1.2 s quiet, no slot, and only the asker's `P` line before the start). Slots count from the moment the
  air went quiet, so they line up on every phone; a slot (1.4 s) is longer than the time from deciding to chirp until
  the sound starts (700 ms switch + 250 ms lead-in + the player's start-up), so only phones in the same slot collide.
  `SND.send(text, {slot, frame})` gives a seat a fixed slot instead (Marvels' grand table in play: each
  person's seat has its own slot, so seated phones never chirp together). A move someone tapped stops waiting
  4 s after the last chirp heard; polite chirps keep waiting through busy air (collided chirps can't be decoded but
  are real traffic); nothing waits more than 30 s. A phone still
  asking repeats its `Q` 5-10 s after its last chirp; a seated phone checks in every 25-31 s until the start
  (`lobbyTick`). Lobby buttons: host "Chirp the invite again", guest "Ask again now". Tests replace speaker and mic
  with `window.__AIR` (chirps start 0.25-0.4 s after they're sent, like a real lead-in). The same `SND` block is in
  blackwire-duel, marvels-duel, nine-cairns, saltmarket and windvale (only its storage key differs): change it here
  and copy it there.
- **Storage:** localStorage keys `facet.games`, `facet.cur`, `facet.name`, `facet.prefs` (alerts, alertKey, recap,
  flash and other settings), `fd.snd` (sound settings). On iPhone the Home Screen app and Safari/Chrome have separate
  storage, so they are two copies kept in step by the relay.
- **Test hook:** `window.__FD` exposes `G`, `S`, `games`, `ui`, `onText`, `NET`, `SND`, `P`, `E`, `EC`, `act(move)`, `canAct()`, `tableMay(move)`.
- **Alert links:** duel `?g=&s=&h=&a=&b=`; classic `?g=&k=c&n=&s=&h=&a=&b=&c=&d=`.

## Publishing (important)

As of 2026-12-12 `gh auth status` shows jeremyeic logged in and a normal `git push` works. Push `main` to deploy
(Pages updates in about a minute; the service worker fetches the page network-first, so a refresh picks it up).

In earlier sessions the `gh` CLI was not usable (the `GH_TOKEN` was invalid, and attaching the repo with push access
was blocked by a permission check). Try `gh auth status` and a normal `git push` first; if they work, use them.

Otherwise publish through GitHub's web upload page in Claude's built-in browser, where Jeremy is signed in:
1. Open `https://github.com/jeremyeic/facet-duel/upload/main` (subfolders: `/upload/main/src`, `/upload/main/test`).
2. In page JS, build the file contents, put them on `input[type=file]` with a `DataTransfer`, dispatch `change`.
3. Set the commit message in `#commit-summary-input` (use the native value setter + `input` event), click "Commit changes".
4. For big files, don't paste the whole file through the tool: send a line-diff patch (`[lineIndex, deleteCount, newLines]`
   ops), fetch the current file from `raw.githubusercontent.com/jeremyeic/facet-duel/main/<path>` in the page,
   check its SHA-256 against the expected base, apply the ops, check the result's SHA-256, then upload.
   `index.html` = the source plus the build-stamp line, so the same ops apply to both.
5. Check the deploy: fetch `https://jeremyeic.github.io/facet-duel/?v=<sha>` and look for the new build string.

Live check after a deploy: `LIVE=https://jeremyeic.github.io/facet-duel/ <venv>/bin/python test/e2e.py` (Playwright
from the shell reached github.io and the relay on 2026-12-12).

## Limits worth knowing

- The relay keeps a game 30 days after its last move; after that, recovery needs the other phone to have the game open
  (or Resend everything). Only pages from jeremyeic.github.io and localhost may use it (`RELAY.origins` in worker.js).
- Turn alerts still use ntfy.sh's anonymous limit (about 250 a day per network), but only alerts count now, and none
  are sent to a player who has the game on screen.
- Phones on a build from before 2026-12-12 (ntfy) and after (relay) can't see each other: reload both once.
- Alerts sent before Dec 1 carry the old plain link.
- Not tested on real hardware by Claude: sound between two physical phones, tapping a real ntfy notification on iPhone.
- Classic table by sound: tested only in the simulated room (`test/e2e.py` section 8, where overlapping chirps are
  both lost, and chirps start after a realistic lead-in): 3 guests get seats in roughly 30-60 s (Marvels' grand table
  50-80 s). Internet is still the reliable route for 3+ phones.
- Two same-name guests asking for a seat in the same instant pick their tag before seeing each other, so they clash
  1 time in 36 (both would think they hold one seat). Joining one after the other is always fine.
- The Node suites (`ui.test.js`, `sound.test.js`) were not re-run in the 2026-12-12 session (no Node on that Mac);
  `test/e2e.py` covers the duel paths they check most. Since the relay switch their harness mocks the old ntfy relay,
  so they need a relay mock (window.__RELAY + WebSocket) before they can pass.

## Loose ends

- An unused artifact "Facet Duel upload bundle" (slug `97e9658e-6c5a-4cfc-a130-fbe2628da587`) from an abandoned
  upload route. Delete only if Jeremy confirms.
- Offered and not yet answered: change the brief's "How to use" line so the browser sign-in is only needed when
  the GitHub CLI isn't connected.
