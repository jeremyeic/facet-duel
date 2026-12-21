#!/usr/bin/env python3
"""Browser end-to-end tests that run without Node (Python Playwright + Chromium).

Each "phone" is its own browser context. test/mock_relay.py stands in for the game relay (POST + WebSocket, the same
protocol as relay/worker.js); turn alerts (POSTs to ntfy.sh) are caught in each page as window.__alerts. pump() waits
until every phone has sent what it had and the relay has gone quiet.

Covers:
  * saves: a game saved by the build in git HEAD (the live site) opens in the new build with the same game check
  * duel: pass-and-play and two phones online, take-back, no page errors
  * classic: pass-and-play 4 players to the end, rematch
  * classic online: 3 phones (two guests with the same name), start, play, take-back, a late joiner who watches,
    an alert link for seat C that catches up and plays, one-phone mode and back
  * alerts: no push while the other phone has the game on screen; a push once it's hidden
  * relay: a dropped connection comes back by itself; a relay that forgot the game is refilled on reopen
  * sound: a 4-player classic table set up by sound in a simulated room (Air below): chirps take time, a phone hears
    nothing while it chirps, and two chirps that overlap are both lost. Every phone must get a seat and start.

LIVE=https://jeremyeic.github.io/facet-duel/ runs the online sections (duel, classic online, alerts) against the
published site and the real game relay.

Usage: python test/e2e.py            (needs playwright: pip install playwright && playwright install chromium)
       LIVE=https://jeremyeic.github.io/facet-duel/ python test/e2e.py
       HEADED=1 python test/e2e.py
"""
import http.server, json, os, random, shutil, socketserver, subprocess, sys, tempfile, threading, time

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
fails = 0
def ok(cond, msg):
    global fails
    if not cond:
        fails += 1; print('FAIL', msg)
    elif os.environ.get('V'): print('ok', msg)

# ---------- serve the old build (git HEAD) and the new build from one origin, so they share localStorage ----------
tmp = tempfile.mkdtemp(prefix='facet-e2e-')
os.makedirs(os.path.join(tmp, 'old'))
with open(os.path.join(tmp, 'old', 'index.html'), 'wb') as f:
    f.write(subprocess.run(['git', 'show', 'HEAD:index.html'], cwd=ROOT, capture_output=True, check=True).stdout)
os.symlink(ROOT, os.path.join(tmp, 'new'))
class Quiet(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k): super().__init__(*a, directory=tmp, **k)
    def log_message(self, *a): pass
srv = socketserver.ThreadingTCPServer(('127.0.0.1', 0), Quiet); srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f'http://127.0.0.1:{srv.server_address[1]}'

# ---------- relay: test/mock_relay.py (moves); turn alerts are caught in the page ----------
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mock_relay import RELAY, serve_relay
_relay = serve_relay(int(os.environ.get('RELAY_PORT') or 0))
RELAY_BASE = 'http://127.0.0.1:%d' % _relay.server_address[1]
LIVE = os.environ.get('LIVE')
INIT = r'''
(() => {
  try { const p = JSON.parse(localStorage.getItem('facet.prefs') || '{}'); p.seen = Object.assign(p.seen || {}, {primer:1, cprimer:1}); localStorage.setItem('facet.prefs', JSON.stringify(p)); } catch (e){}
  %RELAY%
  const realFetch = window.fetch.bind(window);
  window.__alerts = [];
  window.fetch = (url, o) => {
    url = String(url);
    if (url.startsWith('https://ntfy.sh') || /\/alert$/.test(url)){ try { window.__alerts.push(JSON.parse(o.body)); } catch (e){} return Promise.resolve(new Response('{}', {status:200})); }
    return realFetch(url, o);
  };
  window.__hide = h => { Object.defineProperty(document, 'visibilityState', {configurable:true, get:() => h ? 'hidden' : 'visible'}); Object.defineProperty(document, 'hidden', {configurable:true, get:() => !!h}); document.dispatchEvent(new Event('visibilitychange')); };
})();
'''.replace('%RELAY%', '' if LIVE else "window.__RELAY = '%s';" % RELAY_BASE)
pages = []

def pump(rounds=40):
    # wait until nothing is waiting to send and nothing has moved for a while (longer live: real network)
    need = 6 if LIVE else 4; stable = 0; last = None
    for _ in range(rounds * 3):
        time.sleep(0.1)
        sig = [RELAY.seq]
        for pg in pages:
            if pg.is_closed(): continue
            try: sig.append(pg.evaluate('() => { const F = window.__FD; return F ? [F.NET.pending, F.G ? F.G.moves.length : -1, F.S ? F.S.v : -1, F.G ? F.G.mySeat : null, F.G ? !!F.G.started : null] : null; }'))
            except Exception: sig.append(None)
        busy = any(isinstance(x, list) and x[0] for x in sig[1:])
        stable = stable + 1 if (sig == last and not busy) else 0
        last = sig
        if stable >= need: return

# ---------- sound: a simulated room instead of speakers and microphones ----------
# The page's SND uses window.__AIR when it exists. A chirp lasts about as long as a real ultrasonic one; a phone hears
# it only if its microphone was open the whole time and nothing else was chirping at any moment of it (a collision
# loses both; 'missed' when every other phone had its microphone closed to chirp itself, a near-collision). While a chirp is in the air, every listening phone is told the air is busy (its real microphone would
# pick up the high-pitched energy).
AIR_INIT = r'''
window.__AIR = { _h:null, attach(h){ this._h = h; setInterval(() => window.__airBusy().then(b => { if (b) h.busy(); }), 50); }, mic(on){ window.__airMic(!!on); },
  tx(text){ return window.__airTx(text).then(ms => new Promise(r => setTimeout(r, ms))); },
  deliver(t){ this._h && this._h.hear(t); } };
'''
class Air:
    def __init__(self): self.reset()
    def reset(self): self.mics = {}; self.txs = []; self.ids = {}; self.log = []
    def pid(self, page):
        return self.ids.setdefault(page, len(self.ids))
    def mic(self, source, on): self.mics.setdefault(self.pid(source['page']), []).append((time.time(), on))
    def tx(self, source, text):
        # the sound starts after the chirp's silent lead-in (0.25 s) and the player's start-up (up to 0.15 s)
        lead, dur = 0.25 + random.random() * 0.15, 0.6 + 0.055 * len(text)    # ultrasonic-fast: about 1.4 s for a seat request
        s = time.time() + lead
        self.txs.append({'src': self.pid(source['page']), 'text': text, 's': s, 'e': s + dur, 'done': False})
        return int((lead + dur) * 1000)
    def busy(self, source):
        pid, now = self.pid(source['page']), time.time()
        return any(t['s'] <= now < t['e'] and t['src'] != pid for t in self.txs)
    def open_throughout(self, pid, s, e):
        ev = self.mics.get(pid, []); state = False
        for t, on in ev:
            if t <= s: state = on
            elif t <= e and not on: return False
        return state
    def step(self, pages):
        now = time.time(); byid = {self.ids[p]: p for p in pages if p in self.ids and not p.is_closed()}
        for t in self.txs:
            if t['done'] or now < t['e'] + 0.05: continue
            t['done'] = True
            hit = any(o is not t and o['s'] < t['e'] and o['e'] > t['s'] for o in self.txs)
            heard = []
            for pid, pg in byid.items():
                if pid == t['src'] or hit or not self.open_throughout(pid, t['s'], t['e']): continue
                try: pg.evaluate('t => window.__AIR.deliver(t)', t['text']); heard.append(pid)
                except Exception: pass
            self.log.append((t['src'], t['text'].split('\n')[0][:1], 'collision' if hit else heard or 'missed'))
AIR = Air()
def air_wait(pgs, cond, limit=120):
    # run the room until cond() holds; returns the seconds it took (or None)
    t0 = time.time()
    while time.time() - t0 < limit:
        pgs[0].wait_for_timeout(100)
        AIR.step(pgs)
        if cond(): return round(time.time() - t0, 1)
    return None

errors = []
def phone(browser, name, url=None, air=False):
    ctx = browser.new_context(viewport={'width': 390, 'height': 844}, service_workers='block')
    ctx.add_init_script(INIT)
    if air:
        ctx.expose_binding('__airMic', AIR.mic); ctx.expose_binding('__airTx', AIR.tx); ctx.expose_binding('__airBusy', AIR.busy); ctx.add_init_script(AIR_INIT)
    ctx.route('**/*', lambda r: r.abort() if any(h in r.request.url for h in ('fonts.googleapis', 'fonts.gstatic', 'jsdelivr')) else r.continue_())
    pg = ctx.new_page()
    pg.on('pageerror', lambda e, n=name: errors.append(f'{n}: {e}'))
    pg.on('console', lambda m, n=name: errors.append(f'{n} console: {m.text}') if m.type == 'error' and 'net::' not in m.text and 'ggwave' not in m.text.lower() and 'status of 404' not in m.text else None)
    pg.goto(url or LIVE or BASE + '/new/index.html')
    pg.wait_for_function('window.__FD')
    pages.append(pg)
    return pg

def clear(pg):
    for _ in range(8):
        did = False
        for sel in ['.toast [data-act=toastok]', '.recap[data-act=recapok]', '[data-act=gateok]', '.scrim[data-act=scrim] .close']:
            el = pg.query_selector(sel)
            if el:
                try: el.click(timeout=1500); did = True
                except Exception: pass
                break
        if not did: return

def state(pg):
    return pg.evaluate('''() => { const {S, G, P} = window.__FD; if (!S) return {none:true, kind:G && G.kind, started:G && G.started, seat:G && G.mySeat};
      return {v:S.v, phase:S.phase, turn:S.turn, moves:G.moves.length, hash:P.stateHash(S), seat:G.mySeat, one:G.oneSeat, n:S.n || 2, kind:G.kind || 'd', warn:G.warn}; }''')

rnd = random.Random(5)
def legal_move(pg, undo=0.0):
    info = pg.evaluate('''() => { const {S, G, P, E, EC} = window.__FD; const X = G.kind === 'c' ? EC : E; return {L:X.legal(S), canUndo:X.canUndo(S)}; }''')
    L = info['L']
    if undo and info['canUndo'] and rnd.random() < undo: return {'type': 'undo'}
    buys = [m for m in L if m['type'] == 'buy']
    if buys and rnd.random() < .7: return rnd.choice(buys)
    takes = [m for m in L if m['type'] == 'take']
    if takes and rnd.random() < .8: return rnd.choice(takes)
    return rnd.choice(L)

def act(pg, m):
    pg.evaluate('m => window.__FD.act(m)', m)

def same(pages, label):
    sts = [state(p) for p in pages]
    hs = {s.get('hash') for s in sts}
    ok(len(hs) == 1 and None not in hs, f'{label}: all phones agree {[(s.get("seat"), s.get("moves"), s.get("hash")) for s in sts]}')
    for s in sts: ok(not s.get('warn'), f'{label}: no out-of-step warning ({s.get("warn")})')
    return sts[0]

def settle(pgs, limit=8):
    # play out a choice still open (its sheet covers the table on every phone) so a menu tap reaches the menu
    for _ in range(limit):
        st = state(pgs[0])
        if st.get('phase') != 'pend': return
        who = st.get('one') or pgs[0].evaluate("() => { const {S, G, E, EC} = window.__FD; return (G.kind === 'c' ? EC : E).actor(S); }")
        mover = by_seat(pgs, who) or pgs[0]
        clear(mover); act(mover, legal_move(mover)); pump()

def by_seat(pages, seat):
    for p in pages:
        if state(p).get('seat') == seat: return p
    return None

with sync_playwright() as pw:
    try: browser = pw.chromium.launch(headless=not os.environ.get('HEADED'))
    except Exception: browser = pw.chromium.launch(channel='chrome', headless=not os.environ.get('HEADED'))   # use installed Chrome

    # ===== 1. saves from the live build open unchanged =====
    if not LIVE:
        pg = phone(browser, 'save', BASE + '/old/index.html')
        pg.evaluate("() => document.querySelector('[data-act=local]').click()")
        saved = pg.evaluate('''() => { const {G, P, E} = window.__FD; let s = P.replay(G); let r = 3;
          for (let i = 0; i < 70 && s.phase !== 'over'; i++){ const L = E.legal(s).filter(a => a.type !== 'undo'); r = (r * 1103515245 + 12345) % 2147483648; const a = L[r % L.length]; const c = P.encode(s, a); s = E.apply(s, P.decode(s, c)); G.moves.push(c); }
          localStorage.setItem('facet.games', JSON.stringify(window.__FD.games)); return {gid:G.gid, moves:G.moves.length, hash:P.stateHash(s)}; }''')
        pg.goto(BASE + '/old/index.html'); pg.wait_for_function('window.__FD && window.__FD.S')
        old = state(pg)
        ok(old['hash'] == saved['hash'], f'old build reopens its own save ({old["hash"]} vs {saved["hash"]})')
        pg.goto(BASE + '/new/index.html'); pg.wait_for_function('window.__FD && window.__FD.S')
        new = state(pg)
        ok(new['hash'] == saved['hash'] and new['moves'] == saved['moves'], f'new build opens the old save: moves {new["moves"]}/{saved["moves"]}, check {new["hash"]}/{saved["hash"]}')
        ok(pg.query_selector('.shelf .card') is not None, 'old save renders the shelf')
        for _ in range(12):
            clear(pg)
            if state(pg)['phase'] == 'over': break
            act(pg, legal_move(pg))
        ok(state(pg)['moves'] > saved['moves'], 'old save can keep playing in the new build')
        pg.context.close()

    # ===== 2. duel online: two phones =====
    host = phone(browser, 'duelhost'); guest = phone(browser, 'duelguest')
    host.fill('#myname', 'Ana'); host.click('[data-act=kind][data-k=d]'); host.click('[data-act=hostnet]'); clear(host)
    gid = host.evaluate('window.__FD.G.gid')
    guest.fill('#myname', 'Ben'); guest.click('[data-act=joinnet]'); guest.fill('#jcode', gid); guest.click('[data-act=joingo]')
    pump()
    ok(state(guest).get('seat') == 'B', 'duel guest takes seat B')
    for i in range(30):
        a = state(host)
        if a['phase'] == 'over': break
        mover = by_seat([host, guest], a['turn'])
        clear(mover); act(mover, legal_move(mover, undo=.08)); pump()
    same([host, guest], 'duel online')
    # leave the game and join it again by code in the same page (no reload): the relay replays the invite and the moves
    settle([host, guest])
    clear(guest); guest.click('[data-act=menu]'); guest.click('[data-act=home]')
    ok(guest.evaluate('window.__FD.NET.status') == 'off', 'duel guest left the game (relay off)')
    guest.click('[data-act=joinnet]'); guest.fill('#jcode', gid); guest.click('[data-act=joingo]'); pump(); clear(guest)
    ok(state(guest).get('seat') == 'B', 'duel guest rejoins its seat in the same page')
    for i in range(4):
        a = state(host)
        if a['phase'] == 'over': break
        mover = by_seat([host, guest], a['turn'])
        clear(mover); act(mover, legal_move(mover)); pump()
    same([host, guest], 'duel after rejoining in the same page')
    host.context.close(); guest.context.close()

    # ===== 3. classic pass-and-play, 4 players to the end =====
    if not LIVE:
        pg = phone(browser, 'classiclocal')
        pg.click('[data-act=kind][data-k=c]'); pg.click('[data-act=local]')
        pg.click('[data-act=cn][data-n="4"]')
        for i, n in enumerate(['Ann', 'Bo', 'Cy', 'Di']): pg.fill(f'#cname{i}', n)
        pg.click('[data-act=cstart]'); clear(pg)
        s0 = state(pg); ok(s0.get('n') == 4 and s0.get('kind') == 'c', f'4-player classic table starts ({s0})')
        ok(pg.query_selector_all('.opps .vault') and len(pg.query_selector_all('.opps .vault')) == 3, 'three rival panels shown')
        ok(len(pg.query_selector_all('.nobles .ntile')) == 5, 'five patrons for four players')
        # a few turns through real taps: pick three bank colours, then Take
        for _ in range(3):
            clear(pg)
            cols = pg.evaluate("() => window.__FD.EC.takes(window.__FD.S).find(c => c.length === 3)")
            if not cols: break
            v0 = state(pg)['v']
            for c in cols: pg.click(f'#bk-{c}')
            pg.click('.selbar [data-act=ctake]'); clear(pg)
            ok(state(pg)['v'] == v0 + 1, 'taking three gems by tapping the bank works')
        for i in range(400):
            clear(pg)
            s = state(pg)
            if s['phase'] == 'over': break
            act(pg, legal_move(pg, undo=.03))
        s = state(pg); ok(s['phase'] == 'over', f'4-player game reaches the end ({s["moves"]} moves)')
        pg.evaluate("() => { const b = document.querySelector('[data-act=showover]'); b && b.click(); }")
        ok(pg.query_selector('table.score') is not None, 'final scores table shows')
        ok(len(pg.query_selector_all('table.score tr')) == 5, 'score table lists all four players')
        pg.evaluate("() => document.querySelector('[data-act=rematch]').click()")
        s2 = state(pg); ok(s2.get('n') == 4 and s2['moves'] == 0, 'rematch starts a fresh 4-player table')
        pg.context.close()

    # ===== 4. classic online: 3 phones, same-name guests, late joiner, alert link, one-phone mode =====
    host = phone(browser, 'host'); g1 = phone(browser, 'sam1'); g2 = phone(browser, 'sam2')
    host.fill('#myname', 'Jeremy'); host.click('[data-act=kind][data-k=c]'); host.click('[data-act=hostnet]'); clear(host)
    gid = host.evaluate('window.__FD.G.gid')
    ok(host.query_selector('.lobby') is not None, 'host sees the lobby')
    for g in (g1, g2):
        g.fill('#myname', 'Sam'); g.click('[data-act=joinnet]'); g.fill('#jcode', gid); g.click('[data-act=joingo]')
        pump()
    seats = [state(p).get('seat') for p in (host, g1, g2)]
    ok(sorted(seats) == ['A', 'B', 'C'], f'three phones hold three different seats, same-name guests included ({seats})')
    ok(host.evaluate("() => document.querySelector('[data-act=lstart]').disabled") is False, 'host can start with 3 seated')
    host.click('[data-act=lstart]'); pump()
    for p in (host, g1, g2): clear(p)
    st = same([host, g1, g2], 'classic start')
    ok(st.get('n') == 3, 'table started for 3')
    names = host.evaluate('Object.values(window.__FD.S.names)')
    ok(sorted(names) == ['Jeremy', 'Sam', 'Sam'], f'names carried over ({names})')
    phones = [host, g1, g2]
    for i in range(24):
        a = state(host)
        if a['phase'] == 'over': break
        mover = by_seat(phones, a['turn']); clear(mover)
        act(mover, legal_move(mover, undo=.1)); pump()
    same(phones, 'classic online after 24 moves')
    # late joiner: becomes a spectator and catches up
    late = phone(browser, 'late'); late.fill('#myname', 'Zed'); late.click('[data-act=joinnet]'); late.fill('#jcode', gid); late.click('[data-act=joingo]')
    late.wait_for_selector('[data-act=seatpick]', timeout=20000)
    labels = late.locator('[data-act=seatpick]').all_inner_texts()
    ok(len(labels) == 3 and sum('Sam' in l for l in labels) == 2 and any('Jeremy' in l and 'hosts' in l for l in labels), f'late joiner is asked which player it is, all three listed ({labels})')
    late.click('[data-act=seatwatch]'); pump(); pump()
    ls = state(late)
    ok(ls.get('seat') is None and not ls.get('none'), f'late joiner that chose Just watch watches without a seat ({ls})')
    same(phones + [late], 'late joiner caught up')
    ok(late.evaluate("() => !document.querySelector('.selbar [data-act=ctake]')") , 'spectator gets no move controls')
    # a new phone takes over seat B (a guest) at the started table and plays that seat's turn
    names0 = host.evaluate('window.__FD.G.names')
    seatB = by_seat(phones, 'B')
    nb = phone(browser, 'pickB'); nb.fill('#myname', 'Kim'); nb.click('[data-act=joinnet]'); nb.fill('#jcode', gid); nb.click('[data-act=joingo]')
    nb.wait_for_selector('[data-act=seatpick]', timeout=20000)
    nb.click('[data-act=seatpick][data-s=B]'); pump(); clear(nb)
    ok(state(nb).get('seat') == 'B' and nb.evaluate('window.__FD.G.role') == 'join', f'classic: the new phone holds seat B ({state(nb)})')
    same(phones + [late, nb], 'classic: the new seat-B phone caught up')
    seatB.context.close(); phones = [p for p in phones if p is not seatB] + [nb]
    movedB = False
    for i in range(16):
        a = state(host)
        if a['phase'] == 'over' or (movedB and a['turn'] != 'B'): break
        mover = by_seat(phones, a['turn']); clear(mover)
        if a['turn'] == 'B': movedB = movedB or mover is nb
        act(mover, legal_move(mover)); pump()
    ok(movedB, 'classic: the new phone played seat B’s turn')
    same(phones + [late], 'classic: play goes on with the new seat-B phone')
    ok(host.evaluate('window.__FD.G.names') == names0 == nb.evaluate('window.__FD.G.names'), f'classic: names unchanged ({names0})')
    # alert link for seat C opens on a new phone, catches up from the relay history and can play
    seatC = by_seat(phones, 'C')
    url = host.evaluate("() => { const G = window.__FD.G; return location.origin + location.pathname + '?g=' + G.gid + '&k=c&n=' + G.n + '&s=C&h=A' + ['A','B','C'].map(w => '&' + w.toLowerCase() + '=' + encodeURIComponent(G.names[w])).join(''); }")
    link = phone(browser, 'linkC', url); pump(); pump()
    lk = state(link)
    ok(lk.get('seat') == 'C', f'alert link opens as seat C ({lk})')
    same(phones + [late, link], 'alert-link copy caught up')
    seatC.context.close()
    phones = [p for p in phones if p is not seatC] + [link]
    for i in range(12):
        a = state(host)
        if a['phase'] == 'over': break
        mover = by_seat(phones, a['turn']); clear(mover)
        act(mover, legal_move(mover)); pump()
    same(phones + [late], 'play continues with the alert-link copy as seat C')
    # one phone mode: the host plays every seat, then hands back
    settle(phones)
    clear(host); host.click('[data-act=menu]'); host.click('[data-act=onephone]'); pump()
    ok(all(state(p).get('one') == 'A' for p in phones + [late]), 'every phone knows the host is playing all seats')
    for i in range(6):
        if state(host)['phase'] == 'over': break
        clear(host); act(host, legal_move(host)); pump()
    w = phones[1]; v0 = state(w)['v']
    if state(w)['phase'] != 'over': act(w, legal_move(w)); pump()
    ok(state(w)['v'] == v0, 'a watching phone cannot move while the host plays every seat')
    settle(phones)
    if state(host)['phase'] == 'over': host.evaluate("() => { const b = document.querySelector('[data-act=closeover]'); b && b.click(); }")
    clear(host); host.click('[data-act=menu]'); host.click('[data-act=twophones]'); pump()
    ok(all(state(p).get('one') is None for p in phones + [late]), 'back to every phone')
    same(phones + [late], 'after one-phone mode')
    # page text never shows another game's name for the mode
    ok('Splendor' not in host.content(), 'no third-party game name in the page')
    for p in phones + [late]: p.context.close()

    # ===== 5. turn alerts: none while the other phone has the game on screen, one once it's hidden =====
    def actor(pg): return pg.evaluate("() => { const {S, G, E, EC} = window.__FD; return (G.kind === 'c' ? EC : E).actor(S); }")
    def duel_pair(hn, gn, guest_alerts=False):
        h = phone(browser, hn); g = phone(browser, gn)
        if guest_alerts:
            g.evaluate("() => { const p = JSON.parse(localStorage.getItem('facet.prefs') || '{}'); p.alerts = true; localStorage.setItem('facet.prefs', JSON.stringify(p)); }")
            g.reload(); g.wait_for_function('window.__FD')
        h.fill('#myname', 'Ana'); h.click('[data-act=kind][data-k=d]'); h.click('[data-act=hostnet]'); clear(h)
        code = h.evaluate('window.__FD.G.gid')
        g.fill('#myname', 'Ben'); g.click('[data-act=joinnet]'); g.fill('#jcode', code); g.click('[data-act=joingo]')
        pump(); time.sleep(0.6); pump()
        return h, g
    def play_while(pages2, seat, limit=30):
        for _ in range(limit):
            if state(pages2[0])['phase'] == 'over' or actor(pages2[0]) != seat: return
            mover = by_seat(pages2, seat); clear(mover); act(mover, legal_move(mover)); pump()
    host, guest = duel_pair('alhost', 'alguest', guest_alerts=True)
    ok(state(guest).get('seat') == 'B', 'alerts: guest takes seat B')
    ok(host.evaluate('() => !!(window.__FD.G.alert || {}).B'), 'alerts: host learned the guest alert topic')
    try: host.wait_for_function('() => window.__FD.NET.here("B")', timeout=20000); here = True
    except Exception: here = False
    ok(here, 'alerts: host sees the guest looking at the game')
    play_while([host, guest], 'B')
    host.evaluate('() => { window.__alerts = []; }')
    play_while([host, guest], 'A'); time.sleep(1)
    ok(actor(host) == 'B' and host.evaluate('() => window.__alerts.length') == 0, 'alerts: no push while the other phone is looking (%s)' % host.evaluate('() => JSON.stringify(window.__alerts)'))
    play_while([host, guest], 'B')
    guest.evaluate('() => window.__hide(true)')
    try: host.wait_for_function('() => !window.__FD.NET.here("B")', timeout=10000); gone = True
    except Exception: gone = False
    ok(gone, 'alerts: a hidden phone counts as away')
    host.evaluate('() => { window.__alerts = []; }')
    play_while([host, guest], 'A')
    try: host.wait_for_function('() => window.__alerts.length > 0', timeout=10000)
    except Exception: pass
    al = host.evaluate('() => window.__alerts')
    ok(len(al) == 1 and al[0].get('topic', '').startswith('fda-') and al[0].get('title') == 'Your turn in Facet Duel' and 's=B' in al[0].get('click', ''), f'alerts: one push once the other phone is away ({al})')
    same([host, guest], 'alerts game')
    host.context.close(); guest.context.close()

    # ===== 6. relay: dropped connections come back; a relay that forgot the game is refilled =====
    if not LIVE:
        host, guest = duel_pair('rhost', 'rguest')
        for i in range(6):
            a = actor(host); mover = by_seat([host, guest], a); clear(mover); act(mover, legal_move(mover)); pump()
        same([host, guest], 'relay: first moves')
        topic = host.evaluate('window.__FD.NET.topicOf(window.__FD.G.gid)')
        ok(topic.startswith('facet-' + host.evaluate('window.__FD.G.gid') + '-'), f'relay: topic shape ({topic})')
        ok(len(RELAY.sockets(topic)) == 2, f'relay: both phones hold a socket ({len(RELAY.sockets(topic))})')
        RELAY.drop(topic); time.sleep(0.5)
        t0 = time.time()
        while time.time() - t0 < 15 and not (len(RELAY.sockets(topic)) == 2 and all(p.evaluate('window.__FD.NET.status') == 'online' for p in (host, guest))): time.sleep(0.2)
        ok(len(RELAY.sockets(topic)) == 2, 'relay: both reconnect after a dropped connection')
        for i in range(6):
            a = actor(host); mover = by_seat([host, guest], a); clear(mover); act(mover, legal_move(mover)); pump()
        same([host, guest], 'relay: moves flow after reconnecting')
        RELAY.clear(); n0 = state(host)['moves']
        guest.reload(); guest.wait_for_function('window.__FD && window.__FD.S'); time.sleep(0.5); pump(); clear(guest)
        for i in range(4):
            a = actor(host); mover = by_seat([host, guest], a); clear(mover); act(mover, legal_move(mover)); pump()
        st = same([host, guest], 'relay: after the relay forgot the game and a phone reopened')
        ok(st.get('moves', 0) > n0, 'relay: play continued')
        host.context.close(); guest.context.close()

    # ===== 7. a new phone takes over a player of a duel under way, by code =====
    host, guest = duel_pair('shost', 'sguest')
    ok(state(guest).get('seat') == 'B' and not guest.query_selector('[data-act=seatpick]'), 'seat: a fresh invite joins as the guest without asking')
    code = host.evaluate('window.__FD.G.gid')
    def duel_moves(pgs, k):
        for i in range(k):
            if state(pgs[0])['phase'] == 'over': return
            mover = by_seat(pgs, actor(pgs[0])); clear(mover); act(mover, legal_move(mover)); pump()
    def join_code(name):
        pg = phone(browser, 'seat-' + name); pg.fill('#myname', name); pg.click('[data-act=joinnet]'); pg.fill('#jcode', code); pg.click('[data-act=joingo]')
        pg.wait_for_selector('[data-act=seatpick]', timeout=20000)
        return pg, pg.locator('[data-act=seatpick]').all_inner_texts()
    duel_moves([host, guest], 6); same([host, guest], 'seat: first moves')
    nh, labels = join_code('Cyd')
    ok(any('Ana' in l for l in labels) and any('Ben' in l for l in labels), f'seat: the picker names both players ({labels})')
    nh.click('[data-act=seatpick][data-s=A]'); pump(); clear(nh)
    ok(state(nh).get('seat') == 'A' and nh.evaluate('window.__FD.G.role') == 'host', f'seat: the new phone holds the host seat ({state(nh)})')
    same([host, guest, nh], 'seat: the new phone caught up')
    nms = [p.evaluate('window.__FD.G.names') for p in (host, guest, nh)]
    ok(all(n == {'A': 'Ana', 'B': 'Ben'} for n in nms), f'seat: names unchanged on every phone ({nms})')
    host.context.close()
    duel_moves([nh, guest], 6); same([nh, guest], 'seat: the new phone and the guest play on')
    if not LIVE:
        RELAY.clear()
        nd, labels = join_code('Dee')
        ok(any('Ana' in l for l in labels) and any('Ben' in l for l in labels), f'seat: after the relay forgot, the picker still names both players ({labels})')
        nd.click('[data-act=seatpick][data-s=B]'); pump(); clear(nd)
        ok(state(nd).get('seat') == 'B', f'seat: that phone holds the guest seat ({state(nd)})')
        same([nh, guest, nd], 'seat: it caught up on every move')
        guest.context.close()
        duel_moves([nh, nd], 4); same([nh, nd], 'seat: play goes on with two replacement phones')
        nms = [p.evaluate('window.__FD.G.names') for p in (nh, nd)]
        ok(all(n == {'A': 'Ana', 'B': 'Ben'} for n in nms), f'seat: names still unchanged ({nms})')
        nd.context.close()
    else: guest.context.close()
    nh.context.close()

    # ===== 8. classic table set up by sound: 4 phones in one room =====
    if not LIVE:
        AIR.reset()
        # three phones listen (Join by sound), then the host opens the table: all three hear the invite at once
        sj = []
        for n in ('Ivo', 'Jun', 'Kit'):
            p = phone(browser, 'snd-' + n, air=True); p.fill('#myname', n); p.click('[data-act=kind][data-k=c]'); p.click('[data-act=joinsnd]')
            p.wait_for_function('window.__FD.SND.started'); sj.append(p)
        sh = phone(browser, 'snd-host', air=True)
        sh.fill('#myname', 'Hana'); sh.click('[data-act=kind][data-k=c]'); sh.click('[data-act=hostsnd]')
        sh.wait_for_function('window.__FD.G && window.__FD.SND.started'); clear(sh)
        room = [sh] + sj
        seats = lambda: [p.evaluate('window.__FD.G && window.__FD.G.mySeat') for p in sj]
        took = air_wait(room, lambda: all(seats()), 150)
        ok(took is not None and took <= 120, f'sound: all three joiners got a seat within 2 minutes ({took} s, {seats()}, air log {AIR.log[-12:]})')
        hits = sum(1 for l in AIR.log if l[2] in ('collision', 'missed'))
        ok(hits * 3 <= len(AIR.log), f'sound: at most a third of the chirps collide or go unheard ({hits} of {len(AIR.log)})')
        if took: print(f'  sound: three joiners seated after {took} s; chirps {len(AIR.log)}, collisions {sum(1 for l in AIR.log if l[2] in ("collision", "missed"))}')
        ok(sorted(seats() + ['A']) == ['A', 'B', 'C', 'D'], f'sound: four different seats ({seats()})')
        air_wait(room, lambda: len(sh.evaluate('Object.keys(window.__FD.G.roster)')) == 4, 30)
        ok(sh.evaluate("() => document.querySelector('[data-act=lstart]').textContent").startswith('Start with 4'), 'sound: the host can start with 4')
        ok(sh.query_selector('[data-act=lchirp]') is not None, 'sound: the host has a Chirp the invite again button')
        sh.click('[data-act=lstart]')
        took = air_wait(room, lambda: all(p.evaluate('!!(window.__FD.G && window.__FD.G.started && window.__FD.S)') for p in sj), 120)
        ok(took is not None, f'sound: every joiner started, missed start chirps included ({[p.evaluate("!!window.__FD.G.started") for p in sj]})')
        for p in room: clear(p)
        st = same(room, 'sound: the table after the start')
        ok(st.get('n') == 4, f'sound: a table of 4 ({st})')
        # a few moves by sound: each lands on every phone
        for i in range(3):
            a = state(sh); mover = next(p for p in room if state(p).get('seat') == a['turn']); clear(mover)
            want = a['moves'] + 1; act(mover, legal_move(mover))
            air_wait(room, lambda: all(state(p).get('moves', 0) >= want for p in room), 40)
        before = len(errors); fails0 = fails
        same(room, 'sound: after three moves by sound')
        if fails != fails0: print('  air:', AIR.log)
        for p in room: p.context.close()

    browser.close()

srv.shutdown(); shutil.rmtree(tmp, ignore_errors=True)
for e in errors[:20]: print('ERROR', e)
ok(not errors, f'no page errors ({len(errors)})')
print(f'e2e: {fails} failure(s)')
sys.exit(1 if fails else 0)
