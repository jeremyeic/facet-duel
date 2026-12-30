#!/usr/bin/env python3
"""Report a problem (games-ios docs/LAYOUT.md section 7): the shared REPORT sheet in Facet Duel.

test/mock_relay.py stands in for the game relay (it takes POST /report and keeps RELAY.reports).

Covers:
  * home: the link opens the sheet; Send waits for words; a picture the player picks; the report reaches the relay with
    the game id, the build, the device's screen and the picture; at home the state says so; the sheet closes after "Sent"
  * a one-device duel: the menu closes and the sheet opens; Escape and Cancel close it; the game's saved record goes with
    it (its moves); unticked "Include this game": no state; a recent error goes with it; letters, Space, Enter and
    Backspace typed in the sheet stay in it and the game is unchanged
  * the relay: answering 404 (an older relay) keeps it, never "Sent"; 400 refuses it and it is dropped; down: kept, then
    sent by itself after a reload once it is back
  * Classic table: a one-device table's menu (kind 'c', its seats and moves), an online Classic lobby (its own screen,
    no menu: the link under the panel), and a table device's menu
  * the app (stand-ins for its bridges): the app takes the picture (op 'snap' -> __reportSnapped), no file box, the report
    is handed to the app (op 'report', picture asked for), nothing goes to the relay from the page, __reportDone -> "Sent"
  * no seat or alert secrets (nonce, alertIds, pushToken, ...) in the state, at any depth
  * in the app the tutorial opens with the first game: with the report sheet up it waits, and opens once it is closed
  * an online game with alerts on: no alert key goes (this device's, nor the other player's), only that there is one
  * pictures for checking by eye, 393x852 at 2x: the sheet from the menu and from home (in RSHOTS, default a new temporary folder)

Usage: <venv>/bin/python test/report.py      (test/e2e.py runs it too)
"""
import http.server, json, os, re, socketserver, sys, tempfile, threading, time

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mock_relay import RELAY, serve_relay

RSHOTS = os.environ.get('RSHOTS') or tempfile.mkdtemp(prefix='facet-report-')
fails = checks = 0
def ok(cond, msg, extra=None):
    global fails, checks
    checks += 1
    if not cond: fails += 1; print('FAIL', msg, '' if extra is None else extra)
    elif os.environ.get('V'): print('ok', msg)

class Quiet(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k): super().__init__(*a, directory=ROOT, **k)
    def log_message(self, *a): pass
srv = socketserver.ThreadingTCPServer(('127.0.0.1', 0), Quiet); srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()
PAGE = f'http://127.0.0.1:{srv.server_address[1]}/index.html'
relay = serve_relay(0)

INIT = r'''
(() => {
  window.__RELAY = '%s';
  // the tutorial is marked seen, except on a device the test set 'test.fresh' on (it checks the tutorial)
  try { if (!localStorage.getItem('test.fresh')){ const p = JSON.parse(localStorage.getItem('facet.prefs') || '{}'); p.seen = Object.assign(p.seen || {}, {primer:1, cprimer:1}); localStorage.setItem('facet.prefs', JSON.stringify(p)); } } catch (e){}
})();
''' % ('http://127.0.0.1:%d' % relay.server_address[1])
BRIDGE = r'''
(() => {
  window.__sent = [];
  const h = n => ({postMessage: m => { try { window.__sent.push([n, JSON.parse(JSON.stringify(m))]); } catch (_){} }});
  window.webkit = {messageHandlers: {app: h('app'), nearby: h('nearby')}};
})();
'''
# what may show in the console here: the relay refusing on purpose (400, 404), no internet, the test's own error
EXPECTED = ('net::', 'status of 4', 'boom in a test', 'ggwave')

def device(browser, name, app=False, w=393, h=852):
    ctx = browser.new_context(viewport={'width': w, 'height': h}, device_scale_factor=2, service_workers='block')
    ctx.add_init_script(INIT)
    if app: ctx.add_init_script(BRIDGE)
    ctx.route(re.compile(r'fonts\.googleapis|fonts\.gstatic|jsdelivr'), lambda r: r.abort())     # only these: the relay's requests are never held up
    pg = ctx.new_page(); pg.errs = []
    pg.on('pageerror', lambda e, p=pg: p.errs.append('page: ' + str(e)) if not any(x in str(e) for x in EXPECTED) else None)
    pg.on('console', lambda m, p=pg: p.errs.append('console: ' + m.text) if m.type == 'error' and not any(x in m.text for x in EXPECTED) else None)
    pg.goto(PAGE); pg.wait_for_function('window.__FD')
    return pg

def js(pg, body, arg=None):
    return pg.evaluate('(arg) => { const {G, S, games, ui, NET, P, E, EC} = window.__FD; ' + body + ' }', arg)
def until(pg, cond, secs=6):
    t = time.time()
    while time.time() - t < secs:
        if pg.evaluate('() => { try { return !!(' + cond + '); } catch (e){ return false; } }'): return True
        time.sleep(0.1)
    return False
def clear(pg):
    # toasts, recaps and the "Pass to" screen go away as a player would tap them
    for _ in range(10):
        did = False
        for sel in ['.toast [data-act=toastok]', '.recap[data-act=recapok]', '[data-act=gateok]']:
            el = pg.query_selector(sel)
            if el:
                try: el.click(timeout=1500); did = True
                except Exception: pass
                break
        if not did: return
def move(pg):
    # one legal move (no take-back), as the player to move
    js(pg, "const X = G.kind === 'c' ? EC : E; const L = X.legal(S).filter(a => a.type !== 'undo'); window.__FD.act(L.find(a => a.type === 'take') || L[0]);")
    pg.wait_for_timeout(150); clear(pg)

def sheet(pg): return pg.locator('#report-sheet')
def say(pg): return pg.evaluate('() => { const h = document.querySelector("#report-sheet"); return h && h.shadowRoot ? h.shadowRoot.querySelector(".say").textContent : null; }')
def focused(pg): return pg.evaluate('() => { const h = document.querySelector("#report-sheet"); return !!(h && h.shadowRoot && h.shadowRoot.activeElement && h.shadowRoot.activeElement.tagName === "TEXTAREA"); }')
def from_menu(pg):
    clear(pg); pg.click('header [data-act=menu]'); pg.click('.scrim [data-act=report]')
    pg.wait_for_selector('#report-sheet textarea', timeout=3000)
def send(pg, text):
    pg.locator('#report-sheet textarea').fill(text); pg.locator('#report-sheet .go').click()
def got(n, t=8):
    t0 = time.time()
    while time.time() - t0 < t and len(RELAY.reports) < n: time.sleep(0.1)
    return len(RELAY.reports) >= n
def closed(pg, t=5000):
    try: pg.wait_for_function('() => !document.querySelector("#report-sheet")', timeout=t); return True
    except Exception: return False
def queue(pg): return json.loads(pg.evaluate("() => localStorage.getItem('report.queue.v1')") or '[]')
def shoot(pg, name):
    os.makedirs(RSHOTS, exist_ok=True)
    until(pg, '(() => { const h = document.querySelector("#report-sheet"); return h && h.shadowRoot.activeElement && h.shadowRoot.activeElement.tagName === "TEXTAREA"; })()', 3)
    pg.wait_for_timeout(150); pg.screenshot(path=os.path.join(RSHOTS, name))

with sync_playwright() as pw:
    try: browser = pw.chromium.launch(headless=not os.environ.get('HEADED'))
    except Exception: browser = pw.chromium.launch(channel='chrome', headless=not os.environ.get('HEADED'))
    RELAY.reports.clear()

    # ----- the website, from home
    W = device(browser, 'web')
    W.fill('#myname', 'Ana'); W.click('[data-act=kind][data-k=d]')
    build = W.evaluate('() => document.querySelector("meta[name=build]").content')
    W.click('.home:not(.lobby) [data-act=report]')
    ok(sheet(W).count() == 1 and W.locator('#report-sheet h2').inner_text() == 'Report a problem', 'home: the link opens the sheet')
    ok(until(W, 'document.querySelector("#report-sheet").shadowRoot.activeElement', 2) and focused(W), 'home: the text box takes the cursor at once')
    ok(W.locator('#report-sheet .go').is_disabled(), 'Send waits for words')
    W.locator('#report-sheet input[type=file]').set_input_files(os.path.join(ROOT, 'icon-512.png'))
    W.wait_for_function('() => { const i = document.querySelector("#report-sheet").shadowRoot.querySelector(".pic img"); return i && !i.hidden; }')
    W.locator('#report-sheet textarea').fill('The home screen looks odd'); W.locator('#report-sheet textarea').focus()
    shoot(W, 'facet-home.png')
    W.locator('#report-sheet .go').click(); okk = got(1)
    r = RELAY.reports[0] if okk else {}
    ok(okk and r.get('game') == 'facet' and r.get('where') == 'web' and r.get('text') == 'The home screen looks odd' and r.get('name') == 'Ana', 'home: it reaches the relay', {k: r.get(k) for k in ('game', 'where', 'text', 'name')})
    ok(r.get('build') == build and (r.get('device') or {}).get('w') == 393 and (r.get('shot') or '').startswith('data:image/jpeg') and len(r['shot']) < 600000, 'with the build, the screen and the picture', (r.get('build'), build, len(r.get('shot') or '')))
    st = r.get('state') or {}
    ok(st.get('screen') == 'home' and st.get('game') is None and st.get('kind') == 'd' and 'alertKey' not in (st.get('prefs') or {}) and 'coach' in (st.get('prefs') or {}), 'at home the state says so (and the prefs, without the alert key)', st)
    ok(until(W, '/Sent/.test(document.querySelector("#report-sheet") ? document.querySelector("#report-sheet").shadowRoot.querySelector(".say").textContent : "Sent")', 3) and closed(W), 'the sheet says "Sent" and closes')

    # ----- a one-device duel: from the menu
    W.click('[data-act=local]'); clear(W); move(W); move(W)
    from_menu(W)
    ok(sheet(W).count() == 1 and not js(W, 'return ui.sheet'), 'duel: the menu closes, the sheet opens')
    shoot(W, 'facet-menu.png')
    W.keyboard.press('Escape'); ok(sheet(W).count() == 0, 'Escape closes it')
    from_menu(W); W.click('#report-sheet .no'); ok(sheet(W).count() == 0 and not js(W, 'return ui.sheet'), 'Cancel closes it')
    # seat and alert secrets never go with a report, at any depth (the shared block drops them)
    js(W, "G.alertIds = {A:'s3cr3t-a'}; G.nonce = 'n0nce-1'; G.net.nonces = ['n0nce-2']; G.exp.pushToken = 'tok-1';")
    from_menu(W); send(W, 'A move went wrong'); okk = got(2); r = RELAY.reports[1] if okk else {}
    st = r.get('state') or {}; g = st.get('game') or {}
    dump = json.dumps(st)
    ok(okk and all(k not in dump for k in ('alertIds', 'nonce', 'pushToken', 's3cr3t', 'n0nce', 'tok-1')) and g.get('net', {}).get('internet') is False, 'no seat or alert secrets in the state, at any depth', [k for k in ('alertIds', 'nonce', 'pushToken') if k in dump])
    js(W, "delete G.alertIds; delete G.nonce; delete G.net.nonces; delete G.exp.pushToken;")
    ok(okk and st.get('screen') == 'duel' and g.get('gid') == js(W, 'return G.gid') and g.get('role') == 'local' and len(g.get('moves', [])) == js(W, 'return G.moves.length') >= 2
       and (st.get('now') or {}).get('hash') == js(W, 'return P.stateHash(S)'), 'duel: its saved record goes with it', (st.get('screen'), g.get('gid'), len(g.get('moves', []))))
    closed(W)
    from_menu(W); W.locator('#report-sheet input.st').uncheck(); send(W, 'No game please'); okk = got(3)
    ok(okk and RELAY.reports[2].get('state') is None and RELAY.reports[2].get('text') == 'No game please', 'unticked: no game goes')
    closed(W)
    ok(not W.errs, 'no page errors so far', W.errs[:3])
    W.evaluate('() => setTimeout(() => { throw new Error("boom in a test"); })'); W.wait_for_timeout(300)
    from_menu(W); send(W, 'After an error'); okk = got(4)
    ok(okk and any('boom in a test' in e for e in RELAY.reports[3].get('errors', [])), 'recent errors go with it', RELAY.reports[3].get('errors') if okk else None)
    closed(W)
    # keys typed into the sheet stay in it
    SIG = 'return [G.moves.length, S.v, P.stateHash(S), JSON.stringify(ui.sel), JSON.stringify(ui.csel), ui.sheet, ui.home]'
    before = js(W, SIG)
    from_menu(W); W.locator('#report-sheet textarea').click()
    for k in ['t', 'a', 'k', 'e', 'Space', 'Enter', '1', 'Backspace', 'ArrowLeft', 'u']: W.keyboard.press(k)
    typed = W.locator('#report-sheet textarea').input_value()
    ok(typed == 'take u\n', 'typing in the sheet stays in the sheet', repr(typed))
    W.keyboard.press('Escape')
    ok(js(W, SIG) == before, 'and the game is as it was', (before, js(W, SIG)))
    # an older relay (no /report yet): kept, never "Sent"; one that says it isn't a report: refused and dropped
    RELAY.report_status = 404
    from_menu(W); send(W, 'An old relay')
    ok(until(W, '/Kept on this device/.test(document.querySelector("#report-sheet").shadowRoot.querySelector(".say").textContent)', 8) and len(queue(W)) == 1 and len(RELAY.reports) == 4, 'a relay without /report: kept, not "Sent"', say(W))
    closed(W)
    RELAY.report_status = 400
    from_menu(W); send(W, 'Not a report')
    ok(until(W, '/refused/.test(document.querySelector("#report-sheet").shadowRoot.querySelector(".say").textContent)', 8) and queue(W) == [], 'refused as not a report: dropped, and it says so', say(W))
    RELAY.report_status = 0
    closed(W)
    # no internet: kept on the device, sent by itself on the next load once it is back
    RELAY.go_down()
    from_menu(W); send(W, 'Sent while offline')
    ok(until(W, '/Kept on this device/.test(document.querySelector("#report-sheet").shadowRoot.querySelector(".say").textContent)', 8) and len(RELAY.reports) == 4 and len(queue(W)) == 1, 'offline: it is kept', say(W))
    closed(W)
    RELAY.come_up(); W.reload(); W.wait_for_function('window.__FD && window.__FD.S'); okk = got(5, 12)
    ok(okk and RELAY.reports[4].get('text') == 'Sent while offline' and queue(W) == [], 'back online: it goes by itself', [x.get('text') for x in RELAY.reports])

    # ----- Classic table on one device: the same menu, with the Classic game
    W.click('header [data-act=menu]'); W.click('.scrim [data-act=home]'); W.click('[data-act=kind][data-k=c]'); W.click('[data-act=local]')
    W.click('[data-act=cn][data-n="3"]'); W.click('[data-act=cstart]'); clear(W); move(W); move(W)
    from_menu(W); ok(sheet(W).count() == 1 and not js(W, 'return ui.sheet'), 'Classic: the menu closes, the sheet opens')
    before = js(W, SIG); W.locator('#report-sheet textarea').click()
    for k in ['x', 'Space', 'Enter', 'Backspace', 'y']: W.keyboard.press(k)
    ok(W.locator('#report-sheet textarea').input_value() == 'x y', 'Classic: typing stays in the sheet', W.locator('#report-sheet textarea').input_value())
    send(W, 'Classic went wrong'); okk = got(6); r = RELAY.reports[5] if okk else {}
    st = r.get('state') or {}; g = st.get('game') or {}
    ok(okk and st.get('screen') == 'classic' and g.get('kind') == 'c' and g.get('n') == 3 and len(g.get('names') or {}) == 3 and len(g.get('moves', [])) == js(W, 'return G.moves.length') >= 2,
       'Classic: its saved record goes with it (kind, seats, moves)', (st.get('screen'), g.get('kind'), g.get('n'), len(g.get('moves', []))))
    closed(W); ok(js(W, SIG) == before, 'Classic: the game is as it was', (before, js(W, SIG)))
    # an online Classic lobby: its own screen, no menu: the link under the panel
    W.click('header [data-act=menu]'); W.click('.scrim [data-act=home]'); W.click('[data-act=kind][data-k=c]'); W.click('[data-act=hostnet]'); clear(W)
    ok(W.locator('.lobby').count() == 1 and W.locator('.lobby [data-act=report]').count() == 1, 'the Classic lobby has the link')
    W.click('.lobby [data-act=report]'); W.wait_for_selector('#report-sheet textarea', timeout=3000)
    send(W, 'The lobby is stuck'); okk = got(7); r = RELAY.reports[6] if okk else {}
    st = r.get('state') or {}; g = st.get('game') or {}
    ok(okk and st.get('screen') == 'lobby' and g.get('kind') == 'c' and g.get('started') is False and (g.get('roster') or {}).get('A', {}).get('n') == 'Ana' and g.get('gid') == js(W, 'return G.gid'),
       'the lobby: the table being gathered goes with it', (st.get('screen'), g.get('kind'), g.get('roster')))
    closed(W)
    ok(not W.errs, 'website: no unexpected page errors', W.errs[:3])
    W.context.close()

    # ----- a table device (no seat) has the button in its menu
    H = device(browser, 'host'); H.fill('#myname', 'Ben'); H.click('[data-act=kind][data-k=d]')
    H.click('#homealerts'); H.click('.scrim [data-act=talerts]'); clear(H); H.keyboard.press('Escape')      # turn alerts on, as a player would
    key = json.loads(H.evaluate("() => localStorage.getItem('facet.prefs')"))['alertKey']
    H.click('[data-act=hostnet]'); clear(H)
    code = js(H, 'return G.gid')
    T = device(browser, 'table', w=820, h=1180); T.click('[data-act=astable]'); T.fill('#jcode', code); T.click('[data-act=joingo]')
    ok(until(T, 'window.__FD.G && window.__FD.G.table && window.__FD.G.hostSeat', 12), 'the table device finds the game')
    clear(T); T.click('header [data-act=menu]')
    ok(T.locator('.scrim [data-act=report]').count() == 1, "the table device's menu has the button")
    T.click('.scrim [data-act=report]'); T.wait_for_selector('#report-sheet textarea', timeout=3000)
    ok(not js(T, 'return ui.sheet'), 'table: the menu closes, the sheet opens')
    send(T, 'From the table'); okk = got(8); r = RELAY.reports[7] if okk else {}
    st = r.get('state') or {}
    ok(okk and st.get('screen') == 'table' and (st.get('game') or {}).get('table') is True and (st.get('game') or {}).get('gid') == code, 'table: its record goes with it', (st.get('screen'), (st.get('game') or {}).get('table')))
    # the host, alerts on: its own key went with the invite, and another player's arrives; neither goes with a report
    ok(js(H, 'return G.sentA') == key and len(key) == 9, 'host: alerts on, its key was announced', js(H, 'return G.sentA'))
    js(H, "G.alert.B = 'zzk3yb0th'")
    from_menu(H); send(H, 'Alerts went wrong'); okk = got(9); r = RELAY.reports[8] if okk else {}
    st = r.get('state') or {}; dump = json.dumps(st)
    ok(okk and key not in dump and 'zzk3yb0th' not in dump and (st.get('game') or {}).get('alert') == {'B': 'set'} and (st.get('game') or {}).get('sentA') == 'set' and (st.get('prefs') or {}).get('alerts') is True,
       'host: no alert key goes, only that there is one', ((st.get('game') or {}).get('alert'), (st.get('game') or {}).get('sentA'), key in dump))
    ok(not H.errs and not T.errs, 'host and table: no unexpected page errors', (H.errs[:2], T.errs[:2]))
    H.context.close(); T.context.close()

    # ----- in the app: the app takes the picture and sends it (op snap, then op report)
    A = device(browser, 'app', app=True)
    A.click('.home [data-act=report]')
    ok(until(A, 'window.__sent.some(m => m[1].op === "snap")', 3), 'app: the app is asked for a picture of the screen')
    A.evaluate('() => window.__reportSnapped("data:image/jpeg;base64,/9j/4AAQ")')
    A.wait_for_selector('#report-sheet input.sh', timeout=3000)
    ok(A.locator('#report-sheet input[type=file]').count() == 0, 'app: no file box, a picture box instead')
    A.locator('#report-sheet textarea').fill('From the app'); A.locator('#report-sheet .go').click()
    ok(until(A, 'window.__sent.some(m => m[1].op === "report")', 3), 'app: the report is handed to the app')
    m = ([x[1] for x in A.evaluate('() => window.__sent') if x[1].get('op') == 'report'] or [{}])[0]
    rep = m.get('report') or {}
    ok(rep.get('game') == 'facet' and rep.get('text') == 'From the app' and m.get('shot') is True and rep.get('where') == 'app' and (rep.get('state') or {}).get('nearby') is True, 'app: the game, the words and the picture asked for', {k: rep.get(k) for k in ('game', 'text', 'where')})
    A.wait_for_timeout(300)
    ok(len(RELAY.reports) == 9, 'app: nothing went to the relay from the page', len(RELAY.reports))
    A.evaluate('() => window.__reportDone({sent: true})')
    ok(until(A, '/Sent/.test(document.querySelector("#report-sheet").shadowRoot.querySelector(".say").textContent)', 3), 'app: the app says sent, and so does the sheet')
    ok(not A.errs, 'app: no unexpected page errors', A.errs[:3])
    A.context.close()

    # ----- in the app, the tutorial opens with the first game: with the report sheet up it waits, then opens on its first page
    A = device(browser, 'apptut', app=True)
    A.click('[data-act=kind][data-k=d]'); A.click('[data-act=hostnet]'); clear(A)
    A.evaluate("() => { localStorage.setItem('test.fresh', '1'); const p = JSON.parse(localStorage.getItem('facet.prefs')); p.seen = {}; p.coach = true; localStorage.setItem('facet.prefs', JSON.stringify(p)); }")
    A.reload()
    # the game opens again, and the tutorial is due 0.7 s later: the menu is opened at once, then Report a problem
    A.wait_for_function("() => { const F = window.__FD; if (!F || !F.S) return false; const b = document.querySelector('header [data-act=menu]'); if (b) b.click(); return !!b; }")
    A.click('.scrim [data-act=report]')
    ok(until(A, 'window.__sent.some(m => m[1].op === "snap")', 3), 'app tutorial: the report sheet is opening')
    A.evaluate('() => window.__reportSnapped(null)'); A.wait_for_selector('#report-sheet textarea', timeout=3000)
    A.wait_for_timeout(1800)
    ok(sheet(A).count() == 1 and js(A, 'return ui.sheet') is None and not js(A, "return JSON.parse(localStorage.getItem('facet.prefs')).seen.primer"), 'app tutorial: it does not open behind the report sheet', js(A, 'return ui.sheet'))
    A.click('#report-sheet .no')
    ok(until(A, "window.__FD.ui.sheet && window.__FD.ui.sheet.k === 'primer' && !window.__FD.ui.sheet.n", 4) and sheet(A).count() == 0, 'app tutorial: once the sheet is closed, the tutorial opens on its first page', js(A, 'return ui.sheet'))
    ok(not A.errs, 'app tutorial: no unexpected page errors', A.errs[:3])
    A.context.close()

    browser.close()

srv.shutdown()
print(f'report: {checks} checks, {fails} failure(s)')
sys.exit(1 if fails else 0)
