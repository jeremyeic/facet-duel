# Facet Duel: handoff notes

Read this first if you are picking up this project in a new session. Last updated 2026-12-12.

- **Live site:** https://jeremyeic.github.io/facet-duel/ (GitHub Pages, served from the repo root on `main`)
- **Repo:** https://github.com/jeremyeic/facet-duel
- **Original brief:** the Docs artifact "Prompt: two-player phone game with online, sound and one-phone play"
  (https://claude.ai/artifact/DUPNZaBFHmdvdEYsn6mtA7). It has been updated with everything below, including turn alerts.
- **Owner:** Jeremy (GitHub `jeremyeic`). He plays it with a second person, mostly on two iPhones side by side, often
  from the Home Screen (PWA).

## What it is

A two-player gem-trading duel with original names and art (mechanics like Splendor Duel). Win at 20 points,
10 crowns, or 10 points in one colour. Play modes: one phone (pass and play), two phones online through the ntfy.sh
relay, two phones by sound (ggwave chirps, ultrasonic by default). Modes can be switched mid-game. Extras: tutorial,
coach, one-time tips, rules and icon guide, tap-to-explain, between-turn recap, turn flash, synced take-back, saved
games, rematch, offline PWA, and ntfy push alerts when it's your turn.

## Status

Everything the brief and follow-up requests asked for is built, published and passing tests. No known open bugs.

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
| `src/facet.src.html` | The single source file. Edit only this. Sections: `/*@@ENGINE-BEGIN@@*/`, `PROTO`, `NET`, `UI` (begin/end markers). |
| `build.py` | Writes the site into the repo root: `index.html` (with `@@VERSION@@` replaced), `sw.js` (cache `facet-<version>`), `manifest.webmanifest`, icons, `README.md`. Needs Pillow. |
| `index.html`, `sw.js`, `manifest.webmanifest`, `*.png`, `README.md` | Build output. Commit them; Pages serves them. Don't hand-edit. |
| `test/engine.test.js` | Rules engine, encode/decode fuzz, checksums (about 4.3 million checks). |
| `test/ui.test.js` | Playwright, 390x844, two contexts = two phones, against a mock ntfy. Five sections, listed below. |
| `test/sound.test.js` | Two phones by sound, using real ggwave WAV files as fake microphones. |
| `test/harness.js` | Static server + mock ntfy (topic POST + SSE, root JSON POST recorded as `srv.alerts`, `srv.clearRelay()`), `newPhone()` (supports `persistentDir`), console-error watcher. |

Version string format: `YYYYMMDD-HHMM-<first 8 of sha256(src)>`. The deployed build at handoff is
`20261201-1838-caad0be9`; `README.md` ends with the build line.

## Build and test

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
- **Relay:** ntfy topic `facet-<gid>-<shortHash(gid)>`. Send = POST text, several lines per POST, outbox with retry.
  Receive = EventSource `.../sse?since=all`, dedupe by id, skip own echoes. Relay keeps about 12 h; roughly 250
  messages a day per IP.
- **Alerts:** the phone that makes the move POSTs JSON to `https://ntfy.sh/` with `{topic, title, message, tags,
  priority, click}` (one retry), only when its move hands the turn to the other seat (and at game over), not in
  one-phone mode. Each phone's alert topic lives in its prefs (`alertKey`) and is shared through `A`.
- **Catch-up:** opening an online game sends `R`. The other phone answers requests under 2 minutes old (event time)
  with hello + moves from that index + `X` if one-phone + `A`. If the requester is ahead, it sends its own `R`
  (at most once per 30 s). `ui.quietUntil` (about 5 s, extended while messages arrive) makes `syncCurrent` apply
  moves without flash, vibration, recap or animations.
- **Sound:** ggwave 0.4.0 from jsDelivr with an SRI hash, 48 kHz decode, chirps played through an `<audio>` element.
- **Storage:** localStorage keys `facet.games`, `facet.cur`, `facet.name`, `facet.prefs` (alerts, alertKey, recap,
  flash and other settings), `fd.snd` (sound settings). On iPhone the Home Screen app and Safari/Chrome have separate
  storage, so they are two copies kept in step by the relay.
- **Test hook:** `window.__FD` exposes `G`, `S`, `games`, `ui`, `onText`, `NET`, `SND`, `P`, `E`.

## Publishing (important)

In past sessions the `gh` CLI was not usable (the `GH_TOKEN` was invalid, and attaching the repo with push access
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

The workspace shell usually can't reach ntfy.sh or github.io, so live checks happen in the built-in browser too.

## Limits worth knowing

- Relay retention about 12 h; after that, recovery needs the other phone to have the game open (or Resend everything).
- Anonymous ntfy limit, roughly 250 messages a day per IP, shared by moves and alerts.
- Alerts sent before Dec 1 carry the old plain link.
- Not tested on real hardware by Claude: sound between two physical phones, tapping a real ntfy notification on iPhone.

## Loose ends

- An unused artifact "Facet Duel upload bundle" (slug `97e9658e-6c5a-4cfc-a130-fbe2628da587`) from an abandoned
  upload route. Delete only if Jeremy confirms.
- Offered and not yet answered: change the brief's "How to use" line so the browser sign-in is only needed when
  the GitHub CLI isn't connected.
