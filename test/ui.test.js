// End-to-end tests through the real UI: pass-and-play full games, two phones online, mode switching,
// take-back, upgrade one phone -> two phones, saved games after reopening, and zero console errors.
const {startServer, newPhone, chromium} = require('./harness');
const fs = require('fs'), os = require('os'), path = require('path');
let fails = 0; const ok = (c, m) => { if (!c){ fails++; console.log('FAIL', m); } else if (process.env.V) console.log('ok', m); };
const sleep = ms => new Promise(r => setTimeout(r, ms));
let rs = 7; const rnd = () => { rs = (rs * 1103515245 + 12345) & 0x7fffffff; return rs / 0x7fffffff; };
const pick = a => a[Math.floor(rnd() * a.length)];

async function clear(page){
  for (let k = 0; k < 8; k++){
    let did = false;
    for (const sel of ['.toast [data-act=toastok]', '.recap[data-act=recapok]', '[data-act=gateok]', '.scrim[data-act=scrim] .close']){
      if (await page.$(sel)){ try { await page.click(sel, {timeout:1500}); did = true; } catch (e){} break; }
    }
    if (!did) break;
  }
}
const st = page => page.evaluate(() => { const S = window.__FD.S, G = window.__FD.G; return S ? {phase:S.phase, turn:S.turn, v:S.v, moves:G.moves.length, hash:window.__FD.P.stateHash(S), mySeat:G.mySeat, oneSeat:G.oneSeat, role:G.role, warn:G.warn, over:S.phase === 'over'} : null; });
// Choose a legal move (biased like a person would play) and perform it by clicking the UI.
// a pending choice (gem pick, steal, discard) can still be open after the last bot move; finish it before using the menu
async function finishChoice(page){
  for (let k = 0; k < 6 && (await page.$('.scrim.center')); k++){ if (!(await botMove(page))) break; await clear(page); }
}
async function botMove(page, opts = {}){
  await clear(page);
  const info = await page.evaluate(() => { const {S, E} = window.__FD; return {L:E.legal(S), canUndo:E.canUndo(S), phase:S.phase, pend:S.pend[0] || null, golds:S.board.map((t, i) => t === 'y' ? i : -1).filter(i => i >= 0), turn:S.turn}; });
  let L = info.L; if (!L.length) return null;
  let m;
  const by = t => L.filter(x => x.type === t);
  const r = rnd();
  if (opts.undo && info.canUndo && r < opts.undo) m = {type:'undo'};
  else if (info.phase === 'pend') m = pick(L);
  else if (by('buy').length && r < .7) m = pick(by('buy'));
  else if (by('favor').length && r < .1) m = pick(by('favor'));
  else if (by('refill').length && (r < .14 || L.every(x => x.type === 'refill'))) m = {type:'refill'};
  else if (by('reserve').length && r < .25) m = pick(by('reserve'));
  else if (by('take').length){ const t3 = by('take').filter(x => x.cells.length === 3); m = pick(t3.length && rnd() < .8 ? t3 : by('take')); }
  else m = pick(L);
  const c = async sel => { try { await page.click(sel, {timeout:4000}); } catch (e){ await clear(page); await page.click(sel, {timeout:8000}); } };
  switch (m.type){
    case 'take': for (const cell of m.cells) await c('#cell-' + cell); await c('.selbar [data-act=take]'); break;
    case 'favor': await c('#cell-' + m.cell); await c('[data-act=usefavor]'); break;
    case 'refill': await c('.trayhead [data-act=refill], .turnbar [data-act=refill]'); if (await page.$('[data-act=confirmok]')) await c('[data-act=confirmok]'); break;
    case 'reserve': {
      const viaGold = info.golds.length > 1 && rnd() < .5;
      if (viaGold){ await c('#cell-' + m.gold); }
      if (typeof m.from === 'string'){ await c('#deck-' + m.from[1]); }
      else await c('#slot-' + m.from);
      if (!viaGold){ await c('.sheet [data-act=reserve]'); if (info.golds.length > 1){ await clear(page); await c('#cell-' + m.gold); } }
      break; }
    case 'buy': {
      if (typeof m.src === 'string') await c(`#res-${info.turn}-${m.src.slice(1)}`); else await c('#slot-' + m.src);
      await c(m.col ? `.sheet [data-act=buy][data-col=${m.col}]` : '.sheet [data-act=buy]'); break; }
    case 'gem': await c('#cell-' + m.cell); break;
    case 'steal': await c(`[data-act=steal][data-t=${m.c}]`); break;
    case 'royal': await c(`[data-act=royal][data-r="${m.r}"]`); break;
    case 'discard': await c(`[data-act=discard][data-t=${m.c}]`); break;
    case 'pass': await c('[data-act=pass]'); break;
    case 'undo': {
      // the confirm sheet can be dismissed by clear() if the first tap misses; retry the whole take-back once
      const v0 = await page.evaluate(() => window.__FD.S.v);
      for (let k = 0; k < 2; k++){
        await c((await page.$('.scrim.center [data-act=undo]')) ? '.scrim.center [data-act=undo]' : '.turnbar [data-act=undo]'); await c('[data-act=doundo]');
        try { await page.waitForFunction(v => window.__FD.S.v > v, v0, {timeout:3000}); break; } catch (e){ await clear(page); }
      }
      break; }
  }
  return m;
}
async function waitSame(a, b, label, ms = 8000){
  const t0 = Date.now(); let x, y;
  while (Date.now() - t0 < ms){ x = await st(a); y = await st(b); if (x && y && x.moves === y.moves && x.hash === y.hash) return true; await sleep(80); }
  ok(false, label + ' phones in sync: ' + JSON.stringify(x) + ' vs ' + JSON.stringify(y)); return false;
}

(async () => {
  const srv = await startServer(); const browser = await chromium.launch(); const errors = [];
  // ---------- 1. pass-and-play: full games through the UI, with take-backs
  {
    const {ctx, page} = await newPhone(browser, srv, 'local', errors);
    await clear(page);
    for (let game = 0; game < 3; game++){
      await page.click('[data-act=local]'); await clear(page);
      let n = 0, s;
      while (n < 400){ s = await st(page); if (s.over) break; const m = await botMove(page, {undo:.04}); if (!m) break; n++;
        const s2 = await st(page); ok(s2.v > s.v, `local game ${game}: move ${n} (${m.type}) applied`); if (s2.v === s.v){ await page.screenshot({path:`/tmp/stuck-${game}.png`}); break; } }
      s = await st(page);
      ok(s.over, `local game ${game} reached the end in ${n} moves`);
      const win = await page.evaluate(() => { const {S, E} = window.__FD, w = S.winner, p = S.P[w.who]; return {how:w.how, pts:E.points(p), cr:E.crowns(p), col:E.bestColor(p).n, shown:document.querySelector('.banner h2')?.textContent || ''}; });
      ok((win.how === 'points' && win.pts >= 20) || (win.how === 'crowns' && win.cr >= 10) || (win.how === 'color' && win.col >= 10), 'winner condition real ' + JSON.stringify(win));
      ok(/wins!/.test(win.shown), 'final screen shows the winner: ' + win.shown);
      if (game === 0) await page.screenshot({path:'/tmp/ui-over.png'});
      await page.click('[data-act=closeover]');
      await page.click('[data-act=menu]'); await page.click('[data-act=home]');
    }
    const list = await page.$$eval('.grow', els => els.length); ok(list >= 3, 'home lists saved games: ' + list);
    await ctx.close();
  }
  // ---------- 2. two phones online: host + join, play, undo from both sides, one-phone switch and back
  {
    const A = await newPhone(browser, srv, 'A', errors), B = await newPhone(browser, srv, 'B', errors);
    for (const p of [A.page, B.page]) await clear(p);
    await A.page.fill('#myname', 'Ann'); await A.page.click('[data-act=hostnet]'); await clear(A.page);
    const gid = await A.page.evaluate(() => window.__FD.G.gid);
    await B.page.fill('#myname', 'Bob'); await B.page.click('[data-act=joinnet]'); await B.page.fill('#jcode', gid); await B.page.click('[data-act=joingo]');
    await B.page.waitForFunction(() => window.__FD.G && window.__FD.G.mySeat, null, {timeout:8000});
    await A.page.waitForFunction(() => window.__FD.G.joined, null, {timeout:8000});
    ok((await A.page.evaluate(() => window.__FD.S.names.B)) === 'Bob', 'host sees guest name');
    ok((await B.page.evaluate(() => window.__FD.S.names.A)) === 'Ann', 'guest sees host name');
    await clear(A.page); await clear(B.page);
    // push alerts: Bob turns them on; Ann's phone learns his topic and alerts him when it becomes his turn
    await B.page.click('[data-act=menu]'); await B.page.click('.sheet [data-act=alerts]'); await B.page.click('[data-act=talerts]');
    const bKey = await B.page.evaluate(() => JSON.parse(localStorage.getItem('facet.prefs')).alertKey);
    await A.page.waitForFunction(() => window.__FD.G.alert && window.__FD.G.alert.B, null, {timeout:8000});
    ok((await A.page.evaluate(() => window.__FD.G.alert.B)) === bKey, 'host learned the guest alert topic');
    await B.page.click('[data-act=testalert]'); await sleep(800);
    ok((srv.alerts || []).some(x => x.topic === 'fda-' + bKey && /test/i.test(x.title)), 'test alert published to own topic');
    await clear(B.page);
    let n = 0;
    const turnPage = async () => { const a = await st(A.page); const actor = await A.page.evaluate(() => window.__FD.E.actor(window.__FD.S)); return actor === a.mySeat ? A.page : B.page; };
    while (n < 40){ const p = await turnPage(); const m = await botMove(p); if (!m) break; n++; await waitSame(A.page, B.page, 'online move ' + n + ' ' + m.type); }
    const turnAlerts = (srv.alerts || []).filter(x => x.topic === 'fda-' + bKey && /Your turn/.test(x.title));
    ok(turnAlerts.length >= 3 && turnAlerts.every(x => /code /.test(x.message) && x.click), 'turn alerts sent to the guest: ' + turnAlerts.length);
    ok(!(srv.alerts || []).some(x => x.topic !== 'fda-' + bKey), 'no alerts to the host (alerts off there)');
    // take-back by the player who just moved, then by the other player
    for (const who of ['mover', 'other']){
      const p = await turnPage(); await botMove(p); await waitSame(A.page, B.page, 'before undo');
      const before = await st(A.page);
      const q = who === 'mover' ? (p === A.page ? A.page : B.page) : (p === A.page ? B.page : A.page);
      await clear(q);
      if (await q.$('.turnbar [data-act=undo]')){ await q.click((await q.$('.scrim.center [data-act=undo]')) ? '.scrim.center [data-act=undo]' : '.turnbar [data-act=undo]'); await q.click('[data-act=doundo]'); }
      else ok(false, 'undo button visible for ' + who);
      await waitSame(A.page, B.page, 'after undo by ' + who);
      const after = await st(A.page); ok(after.v > before.v && after.moves === before.moves + 1, 'undo synced (' + who + ')');
    }
    // one phone: A plays both sides; B watches read-only
    await clear(A.page); await finishChoice(A.page); await A.page.click('[data-act=menu]'); await A.page.click('[data-act=onephone]');
    await B.page.waitForFunction(() => window.__FD.G.oneSeat, null, {timeout:8000});
    ok(!(await B.page.evaluate(() => { const b = document.querySelector('.turnbar .msg'); return !b || !/Watching/.test(b.textContent); })), 'other phone shows watching live');
    for (let k = 0; k < 8; k++){ const m = await botMove(A.page); if (!m) break; await clear(A.page); }
    await waitSame(A.page, B.page, 'watching phone caught up');
    await clear(A.page);
    await finishChoice(A.page);
    await waitSame(A.page, B.page, 'choice finished');
    await A.page.click('[data-act=menu]'); await A.page.click('[data-act=twophones]');
    await B.page.waitForFunction(() => !window.__FD.G.oneSeat, null, {timeout:8000});
    await waitSame(A.page, B.page, 'back to two phones');
    // keep playing to the end
    n = 0; while (n < 400){ const s = await st(A.page); if (s.over) break; const p = await turnPage(); const m = await botMove(p); if (!m) break; n++; await waitSame(A.page, B.page, 'online late move ' + n); }
    ok((await st(A.page)).over && (await st(B.page)).over, 'online game finished on both phones');
    // state check code equal + no warnings
    const ha = await st(A.page), hb = await st(B.page); ok(ha.hash === hb.hash && !ha.warn && !hb.warn, 'game check codes match, no warnings');
    // rematch: B gets an invite
    await clear(A.page); await A.page.click('[data-act=closeover]').catch(() => {}); await A.page.click('[data-act=menu]'); await A.page.click('[data-act=askrematch]'); await A.page.click('[data-act=confirmok]');
    await B.page.waitForSelector('[data-act=invjoin]', {timeout:8000}); await B.page.click('[data-act=invjoin]');
    await B.page.waitForFunction(g => window.__FD.G.gid !== g && window.__FD.G.mySeat, gid, {timeout:8000});
    await A.page.waitForFunction(() => window.__FD.G.joined, null, {timeout:8000});
    ok((await A.page.evaluate(() => window.__FD.G.gid)) === (await B.page.evaluate(() => window.__FD.G.gid)), 'rematch joined');
    await A.ctx.close(); await B.ctx.close();
  }
  // ---------- 3. upgrade a pass-and-play game to two phones; saved game survives a restart
  {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'fd-'));
    const C = await newPhone(browser, srv, 'C', errors, {persistentDir:dir});
    await clear(C.page); await C.page.click('[data-act=local]'); await clear(C.page);
    for (let k = 0; k < 12; k++){ await botMove(C.page); }
    const before = await st(C.page);
    await C.ctx.close();
    const C2 = await newPhone(browser, srv, 'C2', errors, {persistentDir:dir});
    const after = await st(C2.page); ok(after && after.hash === before.hash && after.moves === before.moves, 'saved game reopened identically after restart');
    await clear(C2.page); await finishChoice(C2.page); await C2.page.click('[data-act=menu]'); await C2.page.click('[data-act=upgrade]'); await C2.page.click('[data-act=upseat][data-s=B]'); await C2.page.click('[data-act=upgo]');
    const gid = await C2.page.evaluate(() => window.__FD.G.gid);
    const D = await newPhone(browser, srv, 'D', errors); await clear(D.page);
    await D.page.click('[data-act=joinnet]'); await D.page.fill('#jcode', gid); await D.page.click('[data-act=joingo]');
    await D.page.waitForFunction(() => window.__FD.G && window.__FD.G.mySeat, null, {timeout:8000});
    await waitSame(C2.page, D.page, 'upgraded game caught up');
    ok((await st(D.page)).mySeat === 'A' && (await st(C2.page)).mySeat === 'B', 'seats after upgrade');
    for (let k = 0; k < 10; k++){ const p = (await C2.page.evaluate(() => window.__FD.E.actor(window.__FD.S))) === 'B' ? C2.page : D.page; await botMove(p); await waitSame(C2.page, D.page, 'upgraded move ' + k); }
    await C2.ctx.close(); await D.ctx.close();
  }
  // ---------- 4. turn alerts from the home screen persist across restarts and reach new games
  {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'fda-'));
    const H = await newPhone(browser, srv, 'H', errors, {persistentDir:dir}); await clear(H.page);
    ok(/off/.test(await H.page.textContent('#homealerts')), 'home shows turn alerts off');
    await H.page.click('#homealerts'); await H.page.click('[data-act=talerts]'); await clear(H.page);
    ok(/on/.test(await H.page.textContent('#homealerts')), 'home shows turn alerts on after toggling');
    const key = await H.page.evaluate(() => JSON.parse(localStorage.getItem('facet.prefs')).alertKey);
    await H.ctx.close();
    const H2 = await newPhone(browser, srv, 'H2', errors, {persistentDir:dir}); await clear(H2.page);
    ok(/on/.test(await H2.page.textContent('#homealerts')), 'alerts setting survives a restart');
    ok((await H2.page.evaluate(() => JSON.parse(localStorage.getItem('facet.prefs')).alertKey)) === key, 'same topic after restart');
    await H2.page.click('[data-act=hostnet]'); await clear(H2.page);
    const gid = await H2.page.evaluate(() => window.__FD.G.gid);
    const J = await newPhone(browser, srv, 'J', errors); await clear(J.page);
    await J.page.click('[data-act=joinnet]'); await J.page.fill('#jcode', gid); await J.page.click('[data-act=joingo]');
    await J.page.waitForFunction(() => window.__FD.G && window.__FD.G.alert && window.__FD.G.alert.A, null, {timeout:8000}).catch(() => {});
    ok((await J.page.evaluate(() => (window.__FD.G.alert || {}).A)) === key, 'a brand-new game learns the host alert topic');
    await H2.ctx.close(); await J.ctx.close();
  }
  // ---------- 5. alert link opens the game in another browser, catches up quietly, both copies stay in step
  {
    const dirD = fs.mkdtempSync(path.join(os.tmpdir(), 'fdd-'));
    const C = await newPhone(browser, srv, 'C5', errors); await clear(C.page);
    await C.page.fill('#myname', 'Cat'); await C.page.click('[data-act=hostnet]'); await clear(C.page);
    const gid = await C.page.evaluate(() => window.__FD.G.gid);
    let D = await newPhone(browser, srv, 'D5', errors, {persistentDir:dirD}); await clear(D.page);
    await D.page.fill('#myname', 'Dan'); await D.page.click('[data-act=joinnet]'); await D.page.fill('#jcode', gid); await D.page.click('[data-act=joingo]');
    await D.page.waitForFunction(() => window.__FD.G && window.__FD.G.mySeat, null, {timeout:8000});
    await D.page.click('[data-act=menu]'); await D.page.click('.sheet [data-act=alerts]'); await D.page.click('[data-act=talerts]'); await clear(D.page);
    await C.page.waitForFunction(() => window.__FD.G.alert && window.__FD.G.alert.B, null, {timeout:8000});
    const actorPage = async () => (await C.page.evaluate(() => window.__FD.E.actor(window.__FD.S))) === 'A' ? C.page : D.page;
    for (let k = 0; k < 10; k++){ const p = await actorPage(); await botMove(p); await waitSame(C.page, D.page, 'link setup move ' + k); }
    const dKey = await D.page.evaluate(() => JSON.parse(localStorage.getItem('facet.prefs')).alertKey);
    const al = (srv.alerts || []).filter(x => x.topic === 'fda-' + dKey && /Your turn/.test(x.title)).pop();
    ok(al && /[?&]g=/.test(al.click) && /[?&]s=B/.test(al.click) && /[?&]h=A/.test(al.click) && /a=Cat/.test(al.click) && /b=Dan/.test(al.click), 'alert link carries code, seat, host and names: ' + (al && al.click));
    // open the link in a different browser (separate storage), like tapping the notification
    const E5 = await chromium.launch(); const errsBefore = errors.length;
    const Ectx = await E5.newContext({viewport:{width:390, height:844}, isMobile:true, hasTouch:true}); await require('./harness').setupContext(Ectx, srv);
    const Ep = await Ectx.newPage(); require('./harness').watchErrors(Ep, 'E5', errors);
    await Ep.goto(al.click); await Ep.waitForFunction(() => window.__FD && window.__FD.G);
    await waitSame(C.page, Ep, 'link copy caught up');
    const eInfo = await Ep.evaluate(() => ({seat:window.__FD.G.mySeat, role:window.__FD.G.role, names:window.__FD.S.names, url:location.search, recap:!!document.querySelector('.recap'), splash:!!document.querySelector('.splash,.confetti')}));
    ok(eInfo.seat === 'B' && eInfo.role === 'join' && eInfo.names.A === 'Cat' && eInfo.names.B === 'Dan' && eInfo.url === '', 'link copy rebuilt the game for the right seat: ' + JSON.stringify(eInfo));
    ok(!eInfo.recap && !eInfo.splash, 'catch-up was quiet (no recap or splash)');
    // close the Home Screen copy, keep playing from the link copy
    await D.ctx.close();
    for (let k = 0; k < 6; k++){ const p = (await C.page.evaluate(() => window.__FD.E.actor(window.__FD.S))) === 'A' ? C.page : Ep; await botMove(p); await waitSame(C.page, Ep, 'link copy move ' + k); }
    D = await newPhone(browser, srv, 'D5b', errors, {persistentDir:dirD});
    await waitSame(C.page, D.page, 'Home Screen copy caught up on reopening');
    // relay forgot everything (12-hour expiry): a brand-new browser asks the host to resend
    await D.ctx.close(); srv.clearRelay();
    const Fctx = await E5.newContext({viewport:{width:390, height:844}, isMobile:true, hasTouch:true}); await require('./harness').setupContext(Fctx, srv);
    const Fp = await Fctx.newPage(); require('./harness').watchErrors(Fp, 'F5', errors);
    await Fp.goto(al.click); await Fp.waitForFunction(() => window.__FD && window.__FD.G);
    await waitSame(C.page, Fp, 'fresh browser recovered moves after relay expiry', 12000);
    await E5.close(); await C.ctx.close();
  }
  console.log('relay posts:', srv.posts);
  if (errors.length){ fails += errors.length; console.log(errors.slice(0, 20).join('\n')); }
  await browser.close(); srv.close();
  console.log(fails ? `${fails} failures` : 'all UI tests passed');
  process.exit(fails ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
