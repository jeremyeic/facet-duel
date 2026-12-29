#!/usr/bin/env python3
"""Pocket Table's list of games in progress and deleting from it (games-ios docs/LAYOUT.md sections 3 and 4).

The page gets stand-ins for the app's bridges (window.webkit.messageHandlers.app and .nearby) that keep what it tells
the app, and spies on what it writes, connects, plays and registers. test/mock_relay.py stands in for the game relay.

Covers:
  * canDelete: true on every list the page tells the app
  * window.__deleteSaved: a one-device duel and a table device (from home), a hosted nearby duel and a one-device Classic
    table (open: the page goes home first; the nearby game is closed as a host and its marks go), a game while another one
    is open (that one stays open, untouched), an unknown code (false)
  * ?appdelete=<id>: a Classic lobby online and a Classic lobby nearby. The list is told once, nothing else changes in
    storage (the other games byte for byte), nothing connects, sounds, registers or draws; the end is the same as the ✕ in
    Your games and its confirm; the game that was open last (facet.cur) deleted this way, the next load goes home
  * one name for every game (section 6): window.__appPlayer's name cleaned as the name box does and saved, used when
    hosting a duel or a Classic table; the appplayer event (the box changes, a game already open keeps its names); a name
    typed in the box goes to the app ({op:'name'}), not the other player's; a saved name goes to it once while it has none
  * ?applist=1 writes nothing and tells no name; on the website (no bridge) ?appdelete and __appPlayer are ignored

Usage: <venv>/bin/python test/app.py      (test/e2e.py runs it too)
"""
import http.server, json, os, socketserver, sys, threading, time

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mock_relay import serve_relay

fails = checks = 0
def ok(cond, msg):
    global fails, checks
    checks += 1
    if not cond: fails += 1; print('FAIL', msg)
    elif os.environ.get('V'): print('ok', msg)

class Quiet(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k): super().__init__(*a, directory=ROOT, **k)
    def log_message(self, *a): pass
srv = socketserver.ThreadingTCPServer(('127.0.0.1', 0), Quiet); srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f'http://127.0.0.1:{srv.server_address[1]}'
PAGE = BASE + '/index.html'
BLANK = BASE + '/manifest.webmanifest'          # same origin, no game: for setting storage before the page loads
relay = serve_relay(0)

SPY = r'''
(() => {
  window.__RELAY = '%s';
  try { const p = JSON.parse(localStorage.getItem('facet.prefs') || '{}'); if (!(p.seen || {}).primer){ p.seen = Object.assign(p.seen || {}, {primer:1, cprimer:1}); localStorage.setItem('facet.prefs', JSON.stringify(p)); } } catch (e){}
  const spy = window.__spy = {set:[], del:[], ws:0, fetch:[], sw:0, play:0, audio:0, raf:0};
  const si = Storage.prototype.setItem, ri = Storage.prototype.removeItem, cl = Storage.prototype.clear;
  Storage.prototype.setItem = function(k, v){ spy.set.push(k); return si.call(this, k, v); };
  Storage.prototype.removeItem = function(k){ spy.del.push(k); return ri.call(this, k); };
  Storage.prototype.clear = function(){ spy.del.push('*'); return cl.call(this); };
  window.WebSocket = new Proxy(window.WebSocket, {construct(t, a){ spy.ws++; return new t(...a); }});
  const f = window.fetch; window.fetch = function(u, o){ spy.fetch.push(String(u)); return f.call(this, u, o); };
  if (window.ServiceWorkerContainer){ const r = ServiceWorkerContainer.prototype.register; ServiceWorkerContainer.prototype.register = function(...a){ spy.sw++; return r.apply(this, a); }; }
  const pl = HTMLMediaElement.prototype.play; HTMLMediaElement.prototype.play = function(){ spy.play++; return pl.call(this); };
  for (const k of ['AudioContext', 'webkitAudioContext']) if (window[k]) window[k] = new Proxy(window[k], {construct(t, a){ spy.audio++; return new t(...a); }});
  const raf = window.requestAnimationFrame; window.requestAnimationFrame = function(cb){ spy.raf++; return raf.call(window, cb); };
})();
''' % ('http://127.0.0.1:%d' % relay.server_address[1])
BRIDGE = r'''
(() => {
  window.__sent = [];
  const h = n => ({postMessage: m => { try { window.__sent.push([n, JSON.parse(JSON.stringify(m))]); } catch (_){} }});
  window.webkit = {messageHandlers: {app: h('app'), nearby: h('nearby')}};
})();
'''

errors = []
def device(browser, name, app=True, player=''):
    """A device; app: with the app's bridges; player: the app's name for every game (window.__appPlayer), None for none."""
    ctx = browser.new_context(viewport={'width': 390, 'height': 844}, service_workers='block')
    ctx.add_init_script(SPY)
    if app: ctx.add_init_script(BRIDGE)
    if player is not None: ctx.add_init_script('window.__appPlayer = {name: %s};' % json.dumps(player))
    ctx.route('**/*', lambda r: r.abort() if any(h in r.request.url for h in ('fonts.googleapis', 'fonts.gstatic', 'jsdelivr')) else r.continue_())
    pg = ctx.new_page()
    pg.errs = []
    pg.on('pageerror', lambda e, p=pg: p.errs.append(str(e)))
    pg.on('console', lambda m, n=name: errors.append(f'{n} console: {m.text}') if m.type == 'error' and 'net::' not in m.text and 'ggwave' not in m.text.lower() and 'status of 404' not in m.text else None)
    return pg

def js(pg, body, arg=None):
    return pg.evaluate('(arg) => { const {G, S, games, ui, NET} = window.__FD; ' + body + ' }', arg)
def tap(pg, act, **d):
    """A data-act tap, as the button would do it, whether or not it is on screen."""
    pg.evaluate("([a, d]) => { const b = document.createElement('button'); b.dataset.act = a; Object.assign(b.dataset, d); document.body.appendChild(b); b.click(); b.remove(); }", [act, d])
def sent(pg, op=None, bridge=None):
    return [m[1] for m in pg.evaluate('window.__sent || []') if (op is None or m[1].get('op') == op) and (bridge is None or m[0] == bridge)]
def lists(pg): return sent(pg, 'ongoing', 'app')
def names(pg): return [m.get('name') for m in sent(pg, 'name', 'app')]
def last_ids(pg):
    L = lists(pg); return [e['id'] for e in L[-1]['list']] if L else None
def storage(pg):
    return pg.evaluate('() => Object.fromEntries(Object.keys(localStorage).map(k => [k, localStorage.getItem(k)]))')
def seed(pg, snap):
    pg.goto(BLANK)
    pg.evaluate('s => { localStorage.clear(); for (const k in s) localStorage.setItem(k, s[k]); }', snap)
def until(pg, cond, secs=6):
    t = time.time()
    while time.time() - t < secs:
        if pg.evaluate('() => { try { return !!(' + cond + '); } catch (e){ return false; } }'): return True
        time.sleep(0.1)
    return False
def home(pg):
    tap(pg, 'home'); ok(until(pg, 'window.__FD.ui.home && !window.__FD.G'), 'back home')

with sync_playwright() as pw:
    try: browser = pw.chromium.launch(headless=not os.environ.get('HEADED'))
    except Exception: browser = pw.chromium.launch(channel='chrome', headless=not os.environ.get('HEADED'))

    # ----- one device makes a game of every kind
    A = device(browser, 'A'); A.goto(PAGE); A.wait_for_function('window.__FD')
    A.fill('#myname', 'Ann')
    made = {}
    tap(A, 'kind', k='d'); tap(A, 'local'); made['duel'] = js(A, 'return G.gid'); A.wait_for_timeout(200); home(A)
    tap(A, 'kind', k='d'); tap(A, 'hostnear'); made['near'] = js(A, 'return G.gid'); home(A)
    tap(A, 'kind', k='d'); tap(A, 'hostnet'); made['online'] = js(A, 'return G.gid'); home(A)
    tap(A, 'kind', k='c'); tap(A, 'local'); tap(A, 'cn', n='3'); tap(A, 'cstart'); made['classic'] = js(A, 'return G.gid'); A.wait_for_timeout(200); home(A)
    tap(A, 'kind', k='c'); tap(A, 'hostnet'); made['clobby'] = js(A, 'return G.gid'); home(A)
    tap(A, 'kind', k='c'); tap(A, 'hostnear'); made['cnear'] = js(A, 'return G.gid'); home(A)
    tap(A, 'kind', k='d'); tap(A, 'astable'); A.fill('#jcode', 'tbl42'); tap(A, 'joingo'); ok(until(A, 'window.__FD.G && window.__FD.G.table'), 'a table device'); made['table'] = 'tbl42'; home(A)
    A.wait_for_timeout(1300)        # SYNC's tick has run
    ok(len(set(made.values())) == 7 and all(made.values()), f'seven games made {made}')
    L = lists(A)
    ok(L and all(m.get('canDelete') is True for m in L), f'every list says canDelete ({[m.get("canDelete") for m in L]})')
    modes = {e['id']: e['mode'] for e in L[-1]['list']}
    want = {'duel': 'One device', 'near': 'Nearby', 'online': 'Online', 'classic': 'One device', 'clobby': 'Online', 'cnear': 'Nearby', 'table': 'Table'}
    ok(all(modes.get(made[k]) == m for k, m in want.items()), f'the list has each with its mode {modes}')
    near = json.loads(storage(A).get('near.gids') or '[]'); hosts = json.loads(storage(A).get('near.hosts') or '[]')
    ok(made['near'] in near and made['cnear'] in near and made['near'] in hosts and made['cnear'] in hosts, f'the nearby ones are marked ({near}, {hosts})')

    # ----- __deleteSaved: an unknown code; then from home
    n0 = len(lists(A)); before = storage(A)
    ok(A.evaluate("() => window.__deleteSaved('zzzzz')") is False, 'an unknown code: false')
    A.wait_for_timeout(400)
    ok(len(lists(A)) == n0 and storage(A).get('facet.games') == before.get('facet.games'), 'an unknown code changes nothing and tells nothing')
    for k in ('duel', 'table'):
        n0 = len(lists(A))
        ok(A.evaluate('id => window.__deleteSaved(id)', made[k]) is True, f'{k}: deleted from home')
        ids = last_ids(A)
        ok(len(lists(A)) == n0 + 1 and made[k] not in ids and len(ids) == 7 - (1 if k == 'duel' else 2), f'{k}: the new list is told at once ({ids})')
        ok(made[k] not in json.loads(storage(A)['facet.games']) and js(A, 'return !games[arg]', made[k]), f'{k}: gone from the saved games')
        ok(js(A, 'return ui.home && !document.querySelector(`[data-act=gopen][data-g="${arg}"]`)', made[k]), f'{k}: gone from Your games on screen')
    A.wait_for_timeout(400)
    ok(len(lists(A)) == n0 + 1, f'told once, not again 250 ms later ({len(lists(A)) - n0})')

    # ----- __deleteSaved for the game that is open: home first. A hosted nearby duel is closed as its host.
    for k in ('near', 'classic'):
        tap(A, 'gopen', g=made[k]); ok(until(A, f'window.__FD.G && window.__FD.G.gid === "{made[k]}" && !window.__FD.ui.home'), f'{k}: open')
        A.evaluate("() => { window.__sent.length = 0; }")
        tap(A, 'menu'); ok(js(A, 'return !!ui.sheet'), f'{k}: a sheet is open over it')
        ok(A.evaluate('id => window.__deleteSaved(id)', made[k]) is True, f'{k}: deleted while open')
        ok(js(A, 'return ui.home && !G && !S && !ui.sheet && !!document.querySelector("[data-act=local]")'), f'{k}: the page went home')
        ok(made[k] not in (last_ids(A) or [made[k]]), f'{k}: the new list is told')
        ok(json.loads(storage(A)['facet.cur']) is None and made[k] not in json.loads(storage(A)['facet.games']), f'{k}: gone from storage, nothing open')
        if k == 'near':
            cl = [m for m in sent(A, 'close', 'nearby') if m.get('gid') == made[k]]
            ok(cl and cl[0].get('host') is True, f'near: closed nearby as its host ({cl})')
            A.wait_for_timeout(1300)
            s = storage(A)
            ok(made[k] not in json.loads(s['near.gids']) and made[k] not in json.loads(s['near.hosts']) and made['cnear'] in json.loads(s['near.gids']), f'near: its nearby marks are gone, the others stay ({s["near.gids"]})')
    # ----- __deleteSaved while another game is open (the usual case in the app): that one stays as it was
    tap(A, 'kind', k='d'); tap(A, 'local'); x = js(A, 'return G.gid'); A.wait_for_timeout(200); home(A)
    y = made['cnear']; tap(A, 'gopen', g=y); ok(until(A, f'window.__FD.G && window.__FD.G.gid === "{y}" && !window.__FD.ui.home'), 'another game open (a nearby Classic lobby)')
    A.wait_for_timeout(600); A.evaluate("() => { window.__sent.length = 0; }"); y0 = json.loads(storage(A)['facet.games'])[y]
    ok(A.evaluate('id => window.__deleteSaved(id)', x) is True, 'deleted while another game is open')
    A.wait_for_timeout(400); s = storage(A)
    ok(js(A, 'return G && G.gid === arg && !ui.home', y) and json.loads(s['facet.cur']) == y, 'the open game stays open')
    ok(x not in json.loads(s['facet.games']) and json.dumps(json.loads(s['facet.games'])[y]) == json.dumps(y0), 'the deleted one is gone, the open one is stored as it was')
    ok(not sent(A, 'close', 'nearby'), f'the open nearby game is not closed ({sent(A, "close")})')
    ok(len(lists(A)) == 1 and x not in last_ids(A) and y in last_ids(A), f'the list is told once without it ({[[e["id"] for e in m["list"]] for m in lists(A)]})')
    home(A)
    ok(not A.errs, f'no page errors on the live page {A.errs[:3]}')

    # ----- ?appdelete: one game out, nothing else touched
    A.wait_for_timeout(1300)
    snap = storage(A)
    left = sorted(json.loads(snap['facet.games']))
    ok(left == sorted([made['online'], made['clobby'], made['cnear']]), f'three games left ({left})')
    A.context.close()
    for k in ('clobby', 'cnear'):
        B = device(browser, 'B'); seed(B, snap)
        B.goto(PAGE + '?appdelete=' + made[k]); B.wait_for_timeout(1500)
        after, spy = storage(B), B.evaluate('window.__spy')
        L = lists(B)
        ok(len(L) == 1 and L[0].get('canDelete') is True and sorted(e['id'] for e in L[0]['list']) == sorted(x for x in left if x != made[k]), f'{k}: ?appdelete tells the new list once ({[[e["id"] for e in m["list"]] for m in L]})')
        ok(len(sent(B)) == 1, f'{k}: and nothing else to the app ({sent(B)})')
        g0, g1 = json.loads(snap['facet.games']), json.loads(after['facet.games'])
        ok(made[k] not in g1 and all(json.dumps(g0[x]) == json.dumps(g1.get(x)) for x in g0 if x != made[k]) and len(g1) == len(g0) - 1, f'{k}: that game is gone, the others are as they were')
        nb = {x: json.loads(snap.get(x) or '[]') for x in ('near.gids', 'near.hosts')}
        na = {x: json.loads(after.get(x) or '[]') for x in ('near.gids', 'near.hosts')}
        ok(all(na[x] == [y for y in nb[x] if y != made[k]] for x in nb), f'{k}: only its nearby marks go ({nb} -> {na})')
        ok({x for x in set(snap) | set(after) if snap.get(x) != after.get(x)} <= {'facet.games', 'near.gids', 'near.hosts'}, f'{k}: no other storage changed')
        ok(set(spy['set']) <= {'facet.games', 'near.gids', 'near.hosts'} and not spy['del'], f'{k}: writes only the deletion ({spy["set"]}, {spy["del"]})')
        ok(spy['ws'] == 0 and not spy['fetch'] and spy['sw'] == 0 and spy['play'] == 0 and spy['audio'] == 0 and spy['raf'] == 0, f'{k}: no connection, service worker, sound or animation ({spy})')
        ok(B.evaluate("() => !window.__FD && !document.querySelector('#app').innerHTML.trim()"), f'{k}: nothing drawn, no game opened')
        ok(len(B.errs) == 1 and B.errs[0].startswith('appdelete:'), f'{k}: the page stops on purpose and only there ({B.errs})')
        # the same end as the ✕ in Your games and its confirm
        C = device(browser, 'C'); seed(C, snap); C.goto(PAGE); C.wait_for_function('window.__FD')
        C.click(f'[data-act=gdel][data-g="{made[k]}"]'); C.click('[data-act=confirmok]'); C.wait_for_timeout(1400)
        c = storage(C)
        ok(json.loads(c['facet.games']) == g1, f'{k}: the saved games end as after the ✕ in Your games')
        ok(all(json.loads(c.get(x) or '[]') == na[x] for x in na), f'{k}: and so do the nearby marks ({c.get("near.gids")}, {c.get("near.hosts")})')
        ok(not C.errs, f'{k}: no page errors with the ✕ {C.errs[:3]}')
        B.context.close(); C.context.close()

    # ----- ?appdelete for the game that was open when the page closed (its code in facet.cur): the next load goes home
    B = device(browser, 'B'); seed(B, dict(snap, **{'facet.cur': json.dumps(made['clobby'])}))
    B.goto(PAGE + '?appdelete=' + made['clobby']); B.wait_for_timeout(1000)
    ok(made['clobby'] not in json.loads(storage(B)['facet.games']), 'the last open game: deleted')
    B.goto(PAGE); B.wait_for_function('window.__FD')
    ok(js(B, 'return ui.home && !G && !games[arg]', made['clobby']) and B.errs == ['appdelete: the list is told, nothing else runs'], f'the next load opens home, without errors ({B.errs})')
    B.context.close()

    # ----- ?appdelete for a code it doesn't have: the list is still told once, nothing written
    B = device(browser, 'B'); seed(B, snap); B.evaluate('() => { window.__spy.set.length = 0; }')
    B.goto(PAGE + '?appdelete=zzzzz'); B.wait_for_timeout(1200)
    ok(len(lists(B)) == 1 and storage(B) == snap and not B.evaluate('window.__spy.set'), 'an unknown code: told once, nothing written')
    B.context.close()

    # ----- ?applist=1 writes nothing
    B = device(browser, 'B'); seed(B, snap)
    B.goto(PAGE + '?applist=1'); B.wait_for_timeout(1200)
    spy = B.evaluate('window.__spy')
    ok(len(lists(B)) == 1 and lists(B)[0].get('canDelete') is True and len(lists(B)[0]['list']) == 3, '?applist=1 tells the list once, with canDelete')
    ok(storage(B) == snap and not spy['set'] and not spy['del'], f'?applist=1 writes nothing ({spy["set"]})')
    ok(not names(B) and json.loads(snap['facet.name']) == 'Ann', '?applist=1 doesn\'t tell the saved name')
    ok(spy['ws'] == 0 and not spy['fetch'] and spy['sw'] == 0 and spy['audio'] == 0, f'?applist=1 connects to nothing ({spy})')
    B.context.close()

    # ----- one name for every game (games-ios docs/LAYOUT.md section 6)
    N = device(browser, 'N', player=''); seed(N, snap); N.goto(PAGE); N.wait_for_function('window.__FD'); N.wait_for_timeout(300)
    ok(names(N) == ['Ann'], f'the app has no name: the saved one goes to it once ({names(N)})')
    N.context.close()
    N = device(browser, 'N', player='Jos\u00e9 Luis'); seed(N, snap); N.goto(PAGE); N.wait_for_function('window.__FD')
    ok(N.input_value('#myname') == 'Jose Lui' and json.loads(storage(N)['facet.name']) == 'Jose Lui', f'the app\'s name, cleaned and shortened as the box does it, is the name here and saved ({N.input_value("#myname")})')
    ok(not names(N), f'nothing told back ({names(N)})')
    tap(N, 'kind', k='d'); tap(N, 'hostnet'); ok(js(N, 'return G.names[G.mySeat]') == 'Jose Lui', 'a game hosted now has it')
    N.evaluate("() => { window.__appPlayer = {name:'Bo'}; dispatchEvent(new Event('appplayer')); }")
    ok(js(N, 'return G.names[G.mySeat]') == 'Jose Lui' and json.loads(storage(N)['facet.name']) == 'Bo', 'appplayer during a game: saved at once, the game keeps its names')
    home(N); ok(N.input_value('#myname') == 'Bo', 'and the box shows it at home')
    N.evaluate("() => { window.__appPlayer = {name:'Cyd'}; dispatchEvent(new Event('appplayer')); }")
    ok(N.input_value('#myname') == 'Cyd' and json.loads(storage(N)['facet.name']) == 'Cyd', 'appplayer at home: the box changes')
    tap(N, 'kind', k='c'); tap(N, 'hostnet'); ok(js(N, 'return G.me') == 'Cyd' and js(N, 'return G.names[G.mySeat]') == 'Cyd', 'a Classic table hosted now has it'); home(N)
    ok(not names(N), f'still nothing told back ({names(N)})')
    N.fill('#myname', 'Zo\u00eb'); N.locator('#myname').blur(); N.wait_for_timeout(200)
    ok(names(N) == ['Zoe'] and json.loads(storage(N)['facet.name']) == 'Zoe', f'a name typed in the box goes to the app, cleaned as saved ({names(N)})')
    tap(N, 'kind', k='d'); N.evaluate("() => { const e = document.getElementById('name2'); e.value = 'Other'; e.dispatchEvent(new Event('change', {bubbles:true})); }"); tap(N, 'kind', k='c')
    ok(names(N) == ['Zoe'] and json.loads(storage(N)['facet.name2']) == 'Other', f'the other player\'s name on one device isn\'t told ({names(N)})')
    N.evaluate("() => { window.__appPlayer = {name:'Zoe'}; dispatchEvent(new Event('appplayer')); }"); N.wait_for_timeout(200)
    ok(names(N) == ['Zoe'] and not N.errs, f'the app\'s answer changes nothing ({names(N)}, {N.errs[:2]})')
    N.context.close()

    # ----- the website: no bridge, ?appdelete is ignored and the page works as before
    W = device(browser, 'W', app=False, player='Web'); seed(W, snap)
    W.goto(PAGE + '?appdelete=' + made['online']); W.wait_for_function('window.__FD')
    ok(W.evaluate('id => !!window.__FD.games[id]', made['online']) and made['online'] in json.loads(storage(W)['facet.games']), 'website: ?appdelete deletes nothing')
    ok(W.evaluate('window.__spy.sw') == 1, 'website: the page starts as before (its service worker is registered: the spy works)')
    ok(W.input_value('#myname') == 'Ann' and json.loads(storage(W)['facet.name']) == 'Ann', 'website: a __appPlayer without the app changes no name')
    ok(not W.errs, f'website: no page errors {W.errs[:3]}')
    W.context.close()

    browser.close()

srv.shutdown()
for e in errors[:10]: print('ERROR', e)
ok(not errors, f'no console errors ({len(errors)})')
print(f'app: {checks} checks, {fails} failure(s)')
sys.exit(1 if fails else 0)
