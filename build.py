#!/usr/bin/env python3
"""Build the standalone site from the single source file.
Writes the site next to this script: index.html, sw.js, manifest.webmanifest, icons, README.md.
The cache name in sw.js changes on every build so phones pick up new versions."""
import hashlib, json, os, re, sys, time
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, 'src', 'facet.src.html')
OUT = ROOT  # GitHub Pages serves the repo root
os.makedirs(OUT, exist_ok=True)

src = open(SRC, encoding='utf-8').read()
for name in ('ENGINE', 'CLASSIC', 'PROTO', 'NET', 'UI'):
    assert f'/*@@{name}-BEGIN@@*/' in src and f'/*@@{name}-END@@*/' in src, f'missing {name} markers'
digest = hashlib.sha256(src.encode()).hexdigest()[:8]
version = os.environ.get('FD_VERSION') or time.strftime('%Y%m%d-%H%M') + '-' + digest
html = src.replace('@@VERSION@@', version)
open(os.path.join(OUT, 'index.html'), 'w', encoding='utf-8').write(html)

LIB = 'https://cdn.jsdelivr.net/npm/ggwave@0.4.0/ggwave.js'
sw = f"""// Facet Duel service worker. Pages: network first (so updates arrive), everything else: cache first.
const CACHE = 'facet-{version}';
const LIB = '{LIB}';
const CORE = ['./', 'index.html', 'manifest.webmanifest', 'icon-192.png', 'icon-512.png', 'apple-touch-icon.png'];
self.addEventListener('install', e => {{
  e.waitUntil(caches.open(CACHE).then(async c => {{
    await c.addAll(CORE);
    try {{ const r = await fetch(LIB, {{mode: 'cors'}}); if (r.ok) await c.put(LIB, r); }} catch (_) {{}}
  }}).then(() => self.skipWaiting()));
}});
self.addEventListener('activate', e => {{
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim()));
}});
self.addEventListener('fetch', e => {{
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.hostname.endsWith('ntfy.sh') || url.hostname.startsWith('game-relay.')) return;   // live relay and alerts: never cache
  if (req.mode === 'navigate') {{
    e.respondWith(fetch(req).then(r => {{ if (r.ok) {{ const copy = r.clone(); caches.open(CACHE).then(c => c.put('index.html', copy)); }} return r; }})
      .catch(() => caches.match('index.html', {{ignoreSearch: true}})));
    return;
  }}
  e.respondWith(caches.open(CACHE).then(async c => {{
    const hit = await c.match(req, {{ignoreSearch: url.origin === location.origin}});
    if (hit) return hit;
    try {{ const r = await fetch(req); if (r.ok || r.type === 'opaque') c.put(req, r.clone()); return r; }}
    catch (_) {{ return url.origin === location.origin ? c.match('index.html') : Response.error(); }}
  }}));
}});
"""
open(os.path.join(OUT, 'sw.js'), 'w').write(sw)

manifest = {
    "name": "Facet Duel", "short_name": "Facet Duel",
    "description": "A gem-trading card game: a two-player duel, or a classic table for 2 to 4. One phone, several phones online, or by sound.",
    "start_url": "./", "scope": "./", "display": "standalone", "orientation": "portrait",
    "background_color": "#140818", "theme_color": "#2a1033",
    "icons": [{"src": "icon-192.png", "sizes": "192x192", "type": "image/png"},
              {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"}]}
open(os.path.join(OUT, 'manifest.webmanifest'), 'w').write(json.dumps(manifest, indent=2) + '\n')

# Original icon: a cut ruby on plum velvet inside a brass ring.
def icon(size):
    S = 1024
    im = Image.new('RGB', (S, S), (42, 16, 51))
    d = ImageDraw.Draw(im)
    d.ellipse([S*0.06, S*0.06, S*0.94, S*0.94], fill=(74, 30, 86))  # soft velvet disc
    d.ellipse([S*0.12, S*0.12, S*0.88, S*0.88], outline=(217, 180, 106), width=int(S*0.035))
    c = S/2; R = S*0.27; k = 0.42
    o = [(c-R*k, c-R), (c+R*k, c-R), (c+R, c-R*k), (c+R, c+R*k), (c+R*k, c+R), (c-R*k, c+R), (c-R, c+R*k), (c-R, c-R*k)]
    ri = R*0.55
    t = [(c-ri*k, c-ri), (c+ri*k, c-ri), (c+ri, c-ri*k), (c+ri, c+ri*k), (c+ri*k, c+ri), (c-ri*k, c+ri), (c-ri, c+ri*k), (c-ri, c-ri*k)]
    d.polygon(o, fill=(90, 10, 26))
    shades = [(255, 171, 184), (214, 51, 76), (148, 24, 46), (90, 10, 26), (148, 24, 46), (214, 51, 76), (255, 140, 160), (255, 171, 184)]
    for i in range(8):
        d.polygon([o[i], o[(i+1) % 8], t[(i+1) % 8], t[i]], fill=shades[i])
    d.polygon(t, fill=(214, 51, 76))
    d.polygon([t[0], t[1], (c, c)], fill=(240, 120, 140))
    d.line([(c-R*0.55, c-R*0.82), (c-R*0.15, c-R*0.92)], fill=(255, 255, 255), width=int(S*0.018))
    return im.resize((size, size), Image.LANCZOS)
for name, size in (('icon-512.png', 512), ('icon-192.png', 192), ('apple-touch-icon.png', 180)):
    icon(size).quantize(colors=40, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(os.path.join(OUT, name), optimize=True)  # small palette PNGs

readme = f"""# Facet Duel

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

Build: {version}
"""
open(os.path.join(OUT, 'README.md'), 'w').write(readme)
print('built', version, {f: os.path.getsize(os.path.join(OUT, f)) for f in sorted(os.listdir(OUT))})
