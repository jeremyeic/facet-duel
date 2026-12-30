# Facet Duel

A two-player gem-trading duel. Take gems from a shared tray, buy jewel cards for permanent discounts,
win patrons with crowns, and be first to 20 points, 10 crowns, or 10 points in one colour.
Original names, art and text; mechanics inspired by modern two-player gem-trading games.

**Classic table (2–4 players):** pick *Classic table* on the home screen. Everyone shares one gem bank, buys cards
for permanent discounts, and patrons visit when your cards meet their demand. When someone reaches 15 points the
round finishes; most points wins (fewest cards breaks a tie). Play on one phone, or host online / by sound: the
host opens a lobby, up to three more phones join with the code, and the host starts the table.

**Play:** https://jeremyeic.github.io/facet-duel/

## Ways to play
- **One phone:** pass and play.
- **Two phones online:** one phone taps *Host online* and shares the 5-character code; the other taps *Join online*.
  Moves travel through the game relay, a small Cloudflare Worker (`relay/` in the Games folder). No accounts.
- **Two phones by sound:** *Host by sound* / *Join by sound*. Moves are sent as short chirps from speaker to
  microphone using [ggwave](https://github.com/ggerganov/ggwave). No internet needed. Ultrasonic by default (near-silent); audible modes if ultrasonic misses.
  When sound is on, a small button in the top bar re-chirps the last move.
- **A table device:** on a tablet, computer or spare phone tap *Use this device as the table* and type the code. It shows
  the board and everyone's area, takes no seat, and the player to move can play on it. Face-down cards stay on their
  owner's phone.
- **Game check:** the Connection menu shows a 4-letter code for the current game state. Both phones should match.
- The screen flashes when it becomes your turn in a two-phone game (Menu to turn off).
- **Turn alerts:** Menu → Push alerts (or *Turn alerts* on the home screen). Subscribe to the shown topic in the free
  [ntfy app](https://ntfy.sh); the other phone pushes a notification when it hands you the turn (not when you already
  have the game open in front of you). Tapping it reopens that game in your browser.
- Switch modes anytime from the menu: turn internet or sound on/off, switch to one phone (the other phone watches
  live), switch back, or upgrade a pass-and-play game to two phones.
- Take back: the undo button rewinds to the start of the current (or previous) turn, on both phones.

## How sync works
Both phones build the same game from a seed derived from the game code, then replay the same short move codes.
Each move message (at most 16 characters) carries the game code, the move number and a checksum of the
resulting state, so a phone that falls out of step shows a warning and can ask for a resend.

The relay (https://game-relay.jeremyeichhorn.workers.dev) keeps a game's moves for 30 days after its last one, with no
daily limit. Turn alerts still go through ntfy.sh, which allows about 250 a day per network. If the phones ever
disagree, tap *Resend everything* in the Connection menu.

## Development
Everything lives in one file, `src/facet.src.html`, split into marked sections: ENGINE (duel rules), CLASSIC
(classic-table rules), PROTO (messages and replay), NET (relay and sound) and UI. `python3 build.py` writes the site
files (index.html, sw.js, manifest, icons, README) next to it.

Tests: `python3 test/run_jsc.py` (rules and protocol, runs on macOS without Node), `python test/e2e.py` (browser
end-to-end with Playwright), and the Node suites in `test/` (`npm test`).

Build: 20261230-0058-f5b238d3
