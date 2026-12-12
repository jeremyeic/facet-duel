#!/usr/bin/env python3
"""Browser end-to-end tests that run without Node (Python Playwright + Chromium).

Each "phone" is its own browser context. The ntfy.sh relay is replaced by an in-process fake: an init script swaps
EventSource and POSTs to ntfy.sh for stubs that talk to this script, which keeps each topic's history (like the
relay's since=all) and delivers messages when pump() is called.

Covers:
  * saves: a game saved by the build in git HEAD (the live site) opens in the new build with the same game check
  * duel: pass-and-play and two phones online, take-back, no page errors
  * classic: pass-and-play 4 players to the end, rematch
  * classic online: 3 phones (two guests with the same name), start, play, take-back, a late joiner who watches,
    an alert link for seat C that catches up and plays, one-phone mode and back

Usage: python test/e2e.py            (needs playwright: pip install playwright && playwright install chromium)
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

# ---------- fake relay ----------
INIT = r'''
(() => {
  try { const p = JSON.parse(localStorage.getItem('facet.prefs') || '{}'); p.seen = Object.assign(p.seen || {}, {primer:1, cprimer:1}); localStorage.setItem('facet.prefs', JSON.stringify(p)); } catch (e){}
  const realFetch = window.fetch.bind(window);
  window.__alerts = [];
  class FakeES {
    constructor(url){ this.url = url; this.topic = url.split('/')[3]; window.__es = this; setTimeout(() => { this.onopen && this.onopen(); }, 0); window.__relayConnect(this.topic); }
    __deliver(m){ if (this.closed) return; this.onmessage && this.onmessage({data:JSON.stringify(m)}); }
    close(){ this.closed = true; if (window.__es === this) window.__es = null; }
  }
  window.EventSource = FakeES;
  window.fetch = (url, o) => {
    url = String(url);
    if (url.startsWith('https://ntfy.sh')){
      const path = url.slice('https://ntfy.sh'.length);
      if (path === '/' || path === ''){ try { window.__alerts.push(JSON.parse(o.body)); } catch (e){} return Promise.resolve(new Response('{}', {status:200})); }
      window.__relayPub(path.slice(1), String(o && o.body || ''));
      return Promise.resolve(new Response('{}', {status:200}));
    }
    return realFetch(url, o);
  };
})();
'''
history = {}          # topic -> [(id, body, sender)]
conn = {}             # page -> topic
queue = []            # (page, msg)
seq = [0]

def on_connect(source, topic):
    conn[source['page']] = topic
    for mid, body, sender in history.get(topic, []):
        if sender is not source['page']: queue.append((source['page'], {'id': mid, 'event': 'message', 'message': body, 'time': int(time.time())}))

def on_pub(source, topic, body):
    seq[0] += 1; mid = 'm%d' % seq[0]
    history.setdefault(topic, []).append((mid, body, source['page']))
    for pg, t in list(conn.items()):
        if t == topic and pg is not source['page'] and not pg.is_closed():
            queue.append((pg, {'id': mid, 'event': 'message', 'message': body, 'time': int(time.time())}))

def pump(rounds=40):
    for _ in range(rounds):
        time.sleep(0.05)
        for pg in list(conn):
            if not pg.is_closed(): pg.evaluate('0')        # let pages run their pending publishes
        if not queue:
            time.sleep(0.05)
            if not queue: return
        while queue:
            pg, m = queue.pop(0)
            if not pg.is_closed(): pg.evaluate('m => window.__es && window.__es.__deliver(m)', m)

errors = []
def phone(browser, name, url=None):
    ctx = browser.new_context(viewport={'width': 390, 'height': 844}, service_workers='block')
    ctx.add_init_script(INIT)
    ctx.expose_binding('__relayConnect', on_connect)
    ctx.expose_binding('__relayPub', on_pub)
    ctx.route('**/*', lambda r: r.abort() if any(h in r.request.url for h in ('fonts.googleapis', 'fonts.gstatic', 'jsdelivr')) else r.continue_())
    pg = ctx.new_page()
    pg.on('pageerror', lambda e, n=name: errors.append(f'{n}: {e}'))
    pg.on('console', lambda m, n=name: errors.append(f'{n} console: {m.text}') if m.type == 'error' and 'net::' not in m.text and 'ggwave' not in m.text.lower() and 'status of 404' not in m.text else None)
    pg.goto(url or BASE + '/new/index.html')
    pg.wait_for_function('window.__FD')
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

def by_seat(pages, seat):
    for p in pages:
        if state(p).get('seat') == seat: return p
    return None

with sync_playwright() as pw:
    try: browser = pw.chromium.launch(headless=not os.environ.get('HEADED'))
    except Exception: browser = pw.chromium.launch(channel='chrome', headless=not os.environ.get('HEADED'))   # use installed Chrome

    # ===== 1. saves from the live build open unchanged =====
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
    host.context.close(); guest.context.close(); conn.clear()

    # ===== 3. classic pass-and-play, 4 players to the end =====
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
    late = phone(browser, 'late'); late.fill('#myname', 'Zed'); late.click('[data-act=joinnet]'); late.fill('#jcode', gid); late.click('[data-act=joingo]'); pump(); pump()
    ls = state(late)
    ok(ls.get('seat') is None and not ls.get('none'), f'late joiner watches without a seat ({ls})')
    same(phones + [late], 'late joiner caught up')
    ok(late.evaluate("() => !document.querySelector('.selbar [data-act=ctake]')") , 'spectator gets no move controls')
    # alert link for seat C opens on a new phone, catches up from the relay history and can play
    seatC = by_seat(phones, 'C')
    url = host.evaluate("() => { const G = window.__FD.G; return location.origin + location.pathname + '?g=' + G.gid + '&k=c&n=' + G.n + '&s=C&h=A' + ['A','B','C'].map(w => '&' + w.toLowerCase() + '=' + encodeURIComponent(G.names[w])).join(''); }")
    link = phone(browser, 'linkC', url); pump(); pump()
    lk = state(link)
    ok(lk.get('seat') == 'C', f'alert link opens as seat C ({lk})')
    same(phones + [late, link], 'alert-link copy caught up')
    seatC.context.close(); conn.pop(seatC, None)
    phones = [p for p in phones if p is not seatC] + [link]
    for i in range(12):
        a = state(host)
        if a['phase'] == 'over': break
        mover = by_seat(phones, a['turn']); clear(mover)
        act(mover, legal_move(mover)); pump()
    same(phones + [late], 'play continues with the alert-link copy as seat C')
    # one phone mode: the host plays every seat, then hands back
    clear(host); host.click('[data-act=menu]'); host.click('[data-act=onephone]'); pump()
    ok(all(state(p).get('one') == 'A' for p in phones + [late]), 'every phone knows the host is playing all seats')
    for i in range(6):
        if state(host)['phase'] == 'over': break
        clear(host); act(host, legal_move(host)); pump()
    w = phones[1]; v0 = state(w)['v']
    if state(w)['phase'] != 'over': act(w, legal_move(w)); pump()
    ok(state(w)['v'] == v0, 'a watching phone cannot move while the host plays every seat')
    clear(host); host.click('[data-act=menu]'); host.click('[data-act=twophones]'); pump()
    ok(all(state(p).get('one') is None for p in phones + [late]), 'back to every phone')
    same(phones + [late], 'after one-phone mode')
    # page text never shows another game's name for the mode
    ok('Splendor' not in host.content(), 'no third-party game name in the page')
    for p in phones + [late]: p.context.close()

    browser.close()

srv.shutdown(); shutil.rmtree(tmp, ignore_errors=True)
for e in errors[:20]: print('ERROR', e)
ok(not errors, f'no page errors ({len(errors)})')
print(f'e2e: {fails} failure(s)')
sys.exit(1 if fails else 0)
