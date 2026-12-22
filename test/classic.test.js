// Headless tests for the classic 2-4 player table (EC) and its protocol. Loads ENGINE, CLASSIC and PROTO from the source file.
// Node: node classic.test.js · this Mac (no Node): python3 test/run_jsc.py classic.test.js
const fs = require('fs'), path = require('path'), vm = require('vm');
const SRC = process.env.SRC || path.join(__dirname, '..', 'src', 'facet.src.html');
const src = fs.readFileSync(SRC, 'utf8');
const sec = n => { const a = src.indexOf(`/*@@${n}-BEGIN@@*/`), b = src.indexOf(`/*@@${n}-END@@*/`); if (a < 0 || b < 0) throw new Error('missing ' + n); return src.slice(a, b); };
const ctx = {crypto: require('crypto').webcrypto, console}; ctx.self = ctx; vm.createContext(ctx);
vm.runInContext(sec('ENGINE') + sec('CLASSIC') + sec('PROTO') + ';this.E=E;this.EC=EC;this.P=P;', ctx);
const {E, P} = ctx;
// (run_jsc.py cuts everything above, where EC is already a global from the CLASSIC section; under Node take it from the context)
if (typeof ctx !== 'undefined' && ctx.EC) globalThis.EC = ctx.EC;

let fails = 0, checks = 0;
const ok = (c, m) => { checks++; if (!c){ fails++; if (fails <= 60) console.log('FAIL', m); } };
let seed = 4242; const rnd = () => { seed = (seed * 1103515245 + 12345) & 0x7fffffff; return seed / 0x7fffffff; };
const pick = a => a[Math.floor(rnd() * a.length)];
const COL = EC.COLORS, TK = EC.TOKS, CARDS = EC.CARDS, NOBLES = EC.NOBLES;
const NAMES = {A:'Ann', B:'Bob', C:'Cy', D:'Dee'};
const mk = (gid, n) => EC.newGame({gid, n, names:NAMES, created:0});
// mirror of PROTO's canon for the classic table (everything that matters for play)
const canonC = S => JSON.stringify([S.turn, S.phase, S.bank, S.decks, S.mkt, S.nobles, S.pend, S.final, S.winner, S.P, S.rng, S.turnNo, S.moved, S.first, S.visited || 0]);
const gidOf = k => ('00000' + (k * 7919 + 1234).toString(36)).slice(-5);
const t0 = Date.now();

// ---------- 1. card set and setup ----------
ok(CARDS.length === 90, 'card count ' + CARDS.length);
ok(CARDS.every((c, i) => c.id === i), 'card ids are indexes');
[[1, 40, 8], [2, 30, 6], [3, 20, 4]].forEach(([l, tot, per]) => {
  ok(CARDS.filter(c => c.l === l).length === tot, 'level ' + l + ' count');
  COL.forEach(c => ok(CARDS.filter(x => x.l === l && x.c === c).length === per, 'level ' + l + ' colour ' + c + ' count'));
});
ok(new Set(CARDS.map(c => c.n)).size === 90, 'card names unique');
ok(CARDS.every(c => Object.keys(c.cost).every(t => COL.includes(t)) && Object.values(c.cost).every(n => n >= 1 && n <= 7)), 'costs: gem colours only, 1-7 each');
ok(CARDS.every(c => Object.values(c.cost).reduce((s, n) => s + n, 0) >= 3), 'every card costs at least 3');
ok(CARDS.every(c => c.l === 1 ? c.p <= 1 : c.l === 2 ? c.p >= 1 && c.p <= 3 : c.p >= 3 && c.p <= 5), 'points by level');
ok(NOBLES.length === 10 && new Set(NOBLES.map(x => x.n)).size === 10, 'ten patrons with unique names');
ok(NOBLES.every(x => x.p === 3 && Object.keys(x.req).every(t => COL.includes(t)) && [8, 9].includes(Object.values(x.req).reduce((s, n) => s + n, 0))), 'patron demands');
ok(new Set(NOBLES.map(x => JSON.stringify(Object.entries(x.req).sort()))).size === 10, 'patron demands distinct');
for (const n of [2, 3, 4]){
  const S = mk('abcde', n);
  ok(S.kind === 'c' && S.n === n && JSON.stringify(S.seats) === JSON.stringify(EC.SEATS.slice(0, n)), n + 'p seats');
  ok(COL.every(c => S.bank[c] === ({2:4, 3:5, 4:7})[n]) && S.bank.y === 5, n + 'p bank piles ' + JSON.stringify(S.bank));
  ok(S.nobles.length === n + 1 && new Set(S.nobles).size === n + 1 && S.nobles.every(r => NOBLES[r]), n + 'p patrons shown');
  ok([1, 2, 3].every(l => S.mkt[l].length === 4 && S.mkt[l].every(id => id != null && CARDS[id].l === l)), n + 'p market rows');
  ok(S.decks[1].length === 36 && S.decks[2].length === 26 && S.decks[3].length === 16, n + 'p deck sizes');
  ok(S.seats.includes(S.first) && S.turn === S.first && S.phase === 'turn' && S.moved === 0, n + 'p first seat');
  ok(S.seats.every(w => TK.every(t => S.P[w].tok[t] === 0) && !S.P[w].cards.length), n + 'p empty hands');
  ok(JSON.stringify(mk('q1w2e', n)) === JSON.stringify(mk('q1w2e', n)), n + 'p deterministic for the same gid');
  const seen = new Set(), firsts = {};
  for (let k = 0; k < 200; k++){ const T = mk(gidOf(k), n); seen.add(canonC(T)); firsts[T.first] = (firsts[T.first] || 0) + 1; }
  ok(seen.size === 200, n + 'p different gids give different tables (' + seen.size + ')');
  ok(Object.keys(firsts).length === n, n + 'p every seat can go first ' + JSON.stringify(firsts));
}
ok(canonC(mk('abcde', 3)) !== canonC(mk('abcde', 4)), 'player count changes the shuffle');

// ---------- invariants ----------
function invariants(S, tag){
  const n = S.n, pile = EC.PILE[n];
  COL.forEach(c => { let t = S.bank[c]; S.seats.forEach(w => { t += S.P[w].tok[c]; }); ok(t === pile, tag + ' conservation ' + c + ' = ' + t); ok(S.bank[c] >= 0, tag + ' bank negative'); });
  let y = S.bank.y; S.seats.forEach(w => { y += S.P[w].tok.y; }); ok(y === 5 && S.bank.y >= 0, tag + ' gold conservation ' + y);
  const cards = new Set(); let total = 0; const add = id => { total++; ok(!cards.has(id), tag + ' duplicate card ' + id); cards.add(id); };
  [1, 2, 3].forEach(l => { S.decks[l].forEach(add); S.mkt[l].forEach(id => { if (id != null) add(id); }); ok(S.mkt[l].length === 4, tag + ' row length'); });
  S.seats.forEach(w => { const p = S.P[w];
    p.cards.forEach(add); p.res.forEach(add);
    TK.forEach(t => ok(p.tok[t] >= 0, tag + ' negative tokens ' + w + t));
    ok(p.res.length <= 3, tag + ' reserve limit');
    ok(p.hid.every(id => p.res.includes(id)), tag + ' hidden cards are reserved');
    ok(EC.points(p) === p.cards.reduce((s, id) => s + CARDS[id].p, 0) + 3 * p.nob.length, tag + ' points formula');
    if (S.phase === 'turn') ok(EC.tokTotal(p) <= 10, tag + ' 10-token limit ' + w);
  });
  ok(total === 90 && cards.size === 90, tag + ' card conservation ' + total);
  const taken = S.seats.reduce((s, w) => s + S.P[w].nob.length, 0), all = S.nobles.concat(...S.seats.map(w => S.P[w].nob));
  ok(S.nobles.length + taken === n + 1 && new Set(all).size === n + 1, tag + ' patrons shown + taken');
  if (S.phase === 'turn'){
    ok(S.moved === 0 && !S.pend.length, tag + ' a turn phase is a fresh turn');
    if (S.final) ok(S.turn !== S.first, tag + ' the round should have ended');
    ok(S.final === S.seats.some(w => EC.points(S.P[w]) >= 15), tag + ' final flag matches 15 points');
  }
  if (S.phase === 'pend'){ const pd = S.pend[0]; ok(pd && (pd.k === 'discard' || pd.k === 'noble'), tag + ' pend kind');
    if (pd && pd.k === 'discard') ok(EC.tokTotal(S.P[S.turn]) > 10, tag + ' discard only when over 10');
    if (pd && pd.k === 'noble') ok(pd.opts.length >= 2, tag + ' patron choice only with 2+'); }
  if (S.phase === 'over') ok(S.winner && S.winner.who.length >= 1 && S.final, tag + ' winner set');
}

// ---------- 2/5/6. random full games: invariants, undo, end rule, protocol ----------
function randomBot(S, undoP){
  const L = EC.legal(S); if (!L.length) return null;
  const r = rnd();
  if (undoP && EC.canUndo(S) && r < undoP) return {type:'undo', by:pick([null, ...S.seats])};
  if (S.phase === 'pend') return pick(L);
  const by = t => L.filter(x => x.type === t);
  if (by('buy').length && r < .8) return pick(by('buy'));
  if (by('take').length && r < .9){ const t3 = by('take').filter(x => x.cols.length === 3); return pick(t3.length && rnd() < .7 ? t3 : by('take')); }
  if (by('reserve').length && r < .96) return pick(by('reserve'));
  return pick(L);
}
const kinds = {}; let games = 0, finished = 0, stalled = 0, undos = 0, moveTotal = 0, maxMoves = 0, roundTrips = 0, replays = 0;
function playRandom(gid, n, undoP, cap){
  let S = mk(gid, n); const moves = [], starts = [canonC(S)], turns = {}; let startNob = null, finalAt = null, done = 0;
  S.seats.forEach(w => { turns[w] = 0; });
  invariants(S, gid + '#0');
  while (S.phase !== 'over' && moves.length < cap){
    const L = EC.legal(S);
    // protocol: every legal move survives encode/decode
    for (const a of L){ const code = P.encode(S, a), d = P.decode(S, code); roundTrips++;
      ok(JSON.stringify(d) === JSON.stringify(a), 'round trip ' + JSON.stringify(a) + ' -> ' + code + ' -> ' + JSON.stringify(d));
      ok(code.length >= 1 && code.length <= 4 && /^[0-9a-z-]+$/.test(code), 'code shape ' + code); }
    const a = randomBot(S, undoP); if (!a) break;
    if (S.phase === 'turn' && S.moved === 0) startNob = {w:S.turn, n:S.P[S.turn].nob.length};
    const code = P.encode(S, a), d = P.decode(S, code);
    ok(JSON.stringify(d) === JSON.stringify(a), 'round trip ' + code);
    const N = EC.apply(S, a); kinds[a.type] = (kinds[a.type] || 0) + 1;
    if (a.type === 'undo'){ undos++;
      if (S.moved > 0) ok(canonC(N) === starts[starts.length - 1], gid + ' undo back to the start of this turn');
      else { starts.pop(); ok(canonC(N) === starts[starts.length - 1], gid + ' undo back to the start of the previous turn'); }
      ok(N.fx.some(f => f.k === 'undo'), 'undo fx');
    } else {
      ok(N.v === S.v + 1, 'version bumps');
      const ended = N.turnNo !== S.turnNo || N.phase === 'over';
      if (ended){
        if (startNob && startNob.w === S.turn) ok(N.P[S.turn].nob.length - startNob.n <= 1, gid + ' at most one patron per turn');
        if (N.phase !== 'over'){ starts.push(canonC(N)); ok(N.turn === EC.nextSeat(S, S.turn), gid + ' turn passes to the next seat'); }
        if (!undoP){ turns[S.turn]++; done++; if (N.final && finalAt == null) finalAt = done; }
      } else ok(N.turn === S.turn && N.phase === 'pend', gid + ' mid-turn means a pending choice');
    }
    moves.push(code); S = N;
    invariants(S, gid + '#' + moves.length);
  }
  games++; moveTotal += moves.length; maxMoves = Math.max(maxMoves, moves.length);
  if (S.phase === 'over'){ finished++;
    ok(EC.nextSeat(S, S.lastActor) === S.first, gid + ' game ends when the turn would return to the first player');
    ok(S.seats.some(w => EC.points(S.P[w]) >= 15), gid + ' someone reached 15');
    const st = EC.standings(S), top = S.winner.who;
    ok(top.every(w => EC.points(S.P[w]) === S.winner.pts) && S.seats.every(w => EC.points(S.P[w]) <= S.winner.pts), gid + ' winner has the most points');
    const best = S.seats.filter(w => EC.points(S.P[w]) === S.winner.pts), fewest = Math.min(...best.map(w => S.P[w].cards.length));
    ok(JSON.stringify(top.slice().sort()) === JSON.stringify(best.filter(w => S.P[w].cards.length === fewest).sort()), gid + ' tie-break by fewest cards');
    ok(S.winner.how === (top.length > 1 ? 'shared' : best.length > 1 ? 'cards' : 'points'), gid + ' winner.how ' + S.winner.how);
    ok(st[0] === top[0] || top.includes(st[0]), 'standings lead with a winner');
    if (!undoP){ const counts = S.seats.map(w => turns[w]); ok(counts.every(c => c === counts[0]), gid + ' everyone had the same number of turns ' + JSON.stringify(turns));
      ok(finalAt != null && done - finalAt <= n - 1, gid + ' the game ends within one round of reaching 15'); }
  } else stalled++;
  // protocol: message sizes and replay
  const G = {kind:'c', gid, n, names:NAMES, moves, created:0};
  moves.forEach((c, i) => { const m = P.msgM(G, i, 'z'); ok(m.length <= 16, 'move message too long ' + m); });
  const R = P.replay(G); replays++;
  ok(canonC(R) === canonC(S) && P.check(R) === P.check(S) && P.stateHash(R) === P.stateHash(S), gid + ' replay reproduces the game');
  return S;
}
const GAMES = {2:220, 3:200, 4:180};
for (const n of [2, 3, 4]) for (let k = 0; k < GAMES[n]; k++) playRandom(gidOf(k * 3 + n), n, k % 3 === 0 ? 0 : 0.05, 1200);
ok(finished >= games * 0.97, 'random games mostly finish: ' + finished + '/' + games);

// ---------- 3. end rule and tie-breaks, crafted ----------
function cardsFor(pts, count, used){
  // exact points with exactly `count` cards (zero-point cards pad), searched over the unused cards
  const by = {}; CARDS.forEach(c => { if (!used.has(c.id)) (by[c.p] = by[c.p] || []).push(c.id); });
  const vals = Object.keys(by).map(Number).filter(v => v > 0).sort((a, b) => b - a);
  const dfs = (left, k, from, acc) => { if (!left) return acc; if (!k) return null;
    for (let i = from; i < vals.length; i++){ const v = vals[i]; if (v > left) continue; const n = acc.filter(x => x === v).length; if (n >= by[v].length) continue;
      const r = dfs(left - v, k - 1, i, acc.concat([v])); if (r) return r; } return null; };
  const combo = dfs(pts, count, 0, []); if (!combo) throw new Error('cannot make ' + pts + ' points in ' + count + ' cards');
  const take = {}, out = combo.map(v => { take[v] = (take[v] || 0) + 1; return by[v][take[v] - 1]; });
  for (const id of (by[0] || [])){ if (out.length >= count) break; out.push(id); }
  if (out.length !== count) throw new Error('cannot make ' + count + ' cards');
  out.forEach(id => used.add(id));
  return out;
}
// n players; spec: {seat: [points, cards]}; first seat; whose turn it is (final already set). One take ends the game.
function crafted(n, spec, first, turn){
  const S = mk('craft', n), used = new Set();
  S.nobles = []; S.first = first; S.turn = turn; S.final = true; S.cp = null;
  for (const w in spec) S.P[w].cards = cardsFor(spec[w][0], spec[w][1], used);
  const N = EC.apply(S, {type:'take', cols:['w', 'u', 'g']});
  return N;
}
{ let N = crafted(2, {B:[15, 3], A:[16, 4]}, 'A', 'B');
  ok(N.phase === 'over' && JSON.stringify(N.winner.who) === '["A"]' && N.winner.how === 'points' && N.winner.pts === 16, 'crafted: most points wins ' + JSON.stringify(N.winner));
  N = crafted(2, {A:[15, 5], B:[15, 4]}, 'A', 'B');
  ok(N.phase === 'over' && JSON.stringify(N.winner.who) === '["B"]' && N.winner.how === 'cards', 'crafted: fewest cards breaks a tie ' + JSON.stringify(N.winner));
  N = crafted(2, {A:[15, 4], B:[15, 4]}, 'A', 'B');
  ok(N.phase === 'over' && N.winner.who.length === 2 && N.winner.how === 'shared', 'crafted: full tie is shared ' + JSON.stringify(N.winner));
  N = crafted(4, {A:[12, 5], B:[17, 6], C:[17, 6], D:[17, 7]}, 'B', 'A');
  ok(N.phase === 'over' && JSON.stringify(N.winner.who.slice().sort()) === '["B","C"]' && N.winner.how === 'shared', 'crafted 4p: two share, the third tied on points loses on cards ' + JSON.stringify(N.winner));
  N = crafted(3, {A:[10, 3], B:[16, 5], C:[9, 3]}, 'B', 'A');
  ok(N.phase === 'over' && JSON.stringify(N.winner.who) === '["B"]' && N.winner.how === 'points', 'crafted 3p: points win');
  // Timing in 3p with B first (order B, C, A): C reaches 15 -> A still plays -> then the game ends.
  const S = mk('craft2', 3), used = new Set(); S.nobles = []; S.first = 'B'; S.turn = 'C'; S.cp = null;
  S.P.C.cards = cardsFor(15, 5, used); S.P.A.cards = cardsFor(14, 4, used);
  const N1 = EC.apply(S, {type:'take', cols:['w', 'u', 'g']});
  ok(N1.final && N1.phase === 'turn' && N1.turn === 'A', 'crafted 3p: reaching 15 does not end the game before the round is done');
  const N2 = EC.apply(N1, {type:'take', cols:['r', 'k', 'w']});
  ok(N2.phase === 'over' && JSON.stringify(N2.winner.who) === '["C"]', 'crafted 3p: game ends when the turn returns to the first player');
  // The last seat in turn order reaching 15 ends the game at once.
  const T = mk('craft3', 2), u2 = new Set(); T.nobles = []; T.first = 'A'; T.turn = 'B'; T.cp = null; T.P.B.cards = cardsFor(15, 4, u2);
  const T1 = EC.apply(T, {type:'take', cols:['w', 'u', 'g']});
  ok(T1.phase === 'over' && T1.final && JSON.stringify(T1.winner.who) === '["B"]', 'crafted: last seat reaching 15 ends the game at once');
  // And the first seat reaching 15 does not.
  const U = mk('craft4', 2), u3 = new Set(); U.nobles = []; U.first = 'A'; U.turn = 'A'; U.cp = null; U.P.A.cards = cardsFor(15, 4, u3);
  const U1 = EC.apply(U, {type:'take', cols:['w', 'u', 'g']});
  ok(U1.phase === 'turn' && U1.final && U1.turn === 'B', 'crafted: first seat reaching 15 lets the others finish the round');
}

// ---------- 4. rules edges ----------
const throws = (f, m) => { let t = false; try { f(); } catch (e){ t = true; } ok(t, m); };
{ // takes
  const S = mk('edge1', 2), w = S.turn;
  ok(EC.takeOK(S, ['u', 'u']), 'take 2 from a pile of 4');
  ok(!EC.takeOK(S, ['w', 'u']) && !EC.takeOK(S, ['w']), 'must take 3 different when 3+ colours are left');
  ok(EC.takeOK(S, ['w', 'u', 'g']) && !EC.takeOK(S, ['w', 'w', 'u']) && !EC.takeOK(S, ['y', 'w', 'u']) && !EC.takeOK(S, ['w', 'u', 'g', 'r']), 'take shapes');
  ok(!EC.takeOK(S, ['y', 'y']) && !EC.takeOK(S, []) && !EC.takeOK(S, ['x', 'w', 'u']), 'no gold, no junk');
  const S1 = EC.apply(S, {type:'take', cols:['u', 'r', 'k']});
  ok(S1.bank.u === 3 && !EC.takeOK(S1, ['u', 'u']), 'pile of 3: no double');
  throws(() => EC.apply(S1, {type:'take', cols:['u', 'u']}), 'apply refuses a double from a pile of 3');
  ok(S1.P[w].tok.u === 1 && S1.P[w].tok.r === 1 && S1.P[w].tok.k === 1 && S1.turn !== w, 'take gives tokens and ends the turn');
  const T = mk('edge2', 3); T.bank.g = T.bank.r = T.bank.k = 0;
  ok(EC.takeOK(T, ['w', 'u']) && !EC.takeOK(T, ['w']), 'two colours left: take 2 different');
  T.bank.u = 0; ok(EC.takeOK(T, ['w']) && !EC.takeOK(T, ['w', 'u']), 'one colour left: take 1');
  ok(EC.takes(T).some(c => c.length === 2 && c[0] === 'w' && c[1] === 'w'), 'one colour left with a pile of 5: double allowed');
  T.bank.w = 0; ok(!EC.takes(T).length, 'empty bank: no takes');
}
{ // reserve and gold
  const S = mk('edge3', 2), w = S.turn, id0 = EC.cardAt(S, 0), top = S.decks[1][S.decks[1].length - 1];
  const S1 = EC.apply(S, {type:'reserve', from:0});
  ok(S1.P[w].res[0] === id0 && S1.P[w].tok.y === 1 && S1.bank.y === 4 && EC.cardAt(S1, 0) === top, 'reserve from the market takes a gold and refills the slot');
  const T = mk('edge4', 2), tw = T.turn; T.bank.y = 0;
  const T1 = EC.apply(T, {type:'reserve', from:5});
  ok(T1.P[tw].res.length === 1 && T1.P[tw].tok.y === 0 && T1.bank.y === 0, 'reserve with no gold left gives no gold');
  const U = mk('edge5', 2), uw = U.turn, top2 = U.decks[2][U.decks[2].length - 1];
  const U1 = EC.apply(U, {type:'reserve', from:'D2'});
  ok(U1.P[uw].res[0] === top2 && U1.P[uw].hid[0] === top2 && U1.decks[2].length === 25, 'blind reserve is secret and comes off the deck');
  U1.turn = uw; Object.assign(U1.P[uw].tok, CARDS[top2].cost);
  const U2 = EC.apply(U1, {type:'buy', src:'R0'});
  ok(U2.P[uw].cards.includes(top2) && !U2.P[uw].hid.length && !U2.P[uw].res.length, 'buying a blind reserve reveals it');
  const V = mk('edge6', 2), vw = V.turn; V.P[vw].res = [V.decks[1].pop(), V.decks[1].pop(), V.decks[1].pop()];
  ok(!EC.canReserve(V, vw) && !EC.legal(V).some(a => a.type === 'reserve'), 'no fourth reserve');
  throws(() => EC.apply(V, {type:'reserve', from:0}), 'apply refuses a fourth reserve');
  const W = mk('edge7', 2); [1, 2, 3].forEach(l => { W.decks[l] = []; });
  throws(() => EC.apply(W, {type:'reserve', from:'D1'}), 'reserve from an empty deck fails');
}
{ // buying: bonuses, gold, refill
  const S = mk('edge8', 2), w = S.turn, id = EC.cardAt(S, 4), C = CARDS[id];
  ok(!EC.quote(S, w, id).ok, 'nothing affordable at the start');
  throws(() => EC.apply(S, {type:'buy', src:4}), 'apply refuses an unaffordable card');
  const cols = Object.keys(C.cost); S.P[w].tok.y = 1; COL.forEach(c => { S.P[w].tok[c] = C.cost[c] || 0; }); S.P[w].tok[cols[0]]--; S.bank.y--; COL.forEach(c => { S.bank[c] -= S.P[w].tok[c]; });
  const q = EC.quote(S, w, id); ok(q.ok && q.gold === 1 && q.pay.y === 1, 'gold covers one missing gem');
  const S1 = EC.apply(S, {type:'buy', src:4});
  ok(S1.P[w].cards.includes(id) && TK.every(t => S1.P[w].tok[t] === 0) && S1.bank.y === 5, 'buying pays everything back to the bank');
  ok(EC.bonus(S1.P[w])[C.c] === 1, 'bonus from the bought card');
  invariants(S1, 'edge8');
}
{ // discard over 10
  const S = mk('edge9', 2), w = S.turn; S.P[w].tok.w = 3; S.P[w].tok.u = 3; S.P[w].tok.g = 3; S.bank.w--; S.bank.u--; S.bank.g--; // 9 tokens (bank piles of 4 -> 3 left each... fix bank)
  S.bank.w = 1; S.bank.u = 1; S.bank.g = 1;
  const S1 = EC.apply(S, {type:'take', cols:['r', 'k', 'w']});
  ok(S1.phase === 'pend' && S1.pend[0].k === 'discard' && S1.turn === w, 'over 10 tokens: return some');
  ok(EC.legal(S1).every(a => a.type === 'discard'), 'only discards while over 10');
  const S2 = EC.apply(S1, {type:'discard', c:'w'});
  ok(S2.phase === 'pend' && S2.turn === w, 'still over 10');
  const S3 = EC.apply(S2, {type:'discard', c:'u'});
  ok(S3.phase === 'turn' && S3.turn !== w && EC.tokTotal(S3.P[w]) === 10, 'back to 10, turn passes');
  throws(() => EC.apply(S3, {type:'discard', c:'w'}), 'no discard outside a pending discard');
}
{ // patrons: choice when 2+ qualify, one per turn, the other arrives next turn on its own
  const S = mk('edge10', 2), w = S.turn, o = EC.nextSeat(S, w);
  const n0 = NOBLES.findIndex(x => x.req.w === 4 && x.req.g === 4), n1 = NOBLES.findIndex(x => x.req.w === 3 && x.req.u === 3 && x.req.r === 3);
  ok(n0 >= 0 && n1 >= 0, 'expected patrons exist');
  S.nobles = [n0, n1];
  const take = (c, k) => { const ids = []; for (const l of [1, 2, 3]) for (const id of S.decks[l].slice()){ if (ids.length < k && CARDS[id].c === c){ ids.push(id); S.decks[l].splice(S.decks[l].indexOf(id), 1); } } return ids; };
  S.P[w].cards = [].concat(take('w', 4), take('g', 4), take('u', 3), take('r', 3));
  const S1 = EC.apply(S, {type:'take', cols:['w', 'u', 'g']});
  ok(S1.phase === 'pend' && S1.pend[0].k === 'noble' && JSON.stringify(S1.pend[0].opts.slice().sort()) === JSON.stringify([n0, n1].sort()), 'two patrons qualify: choose');
  ok(EC.legal(S1).length === 2 && EC.legal(S1).every(a => a.type === 'noble'), 'patron choice moves');
  const other = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9].find(x => x !== n0 && x !== n1);
  throws(() => EC.apply(S1, {type:'noble', r:other}), 'only an offered patron');
  const S2 = EC.apply(S1, {type:'noble', r:n1});
  ok(JSON.stringify(S2.P[w].nob) === JSON.stringify([n1]) && JSON.stringify(S2.nobles) === JSON.stringify([n0]) && S2.turn === o && S2.phase === 'turn', 'one patron per turn');
  const S3 = EC.apply(S2, {type:'take', cols:['r', 'k', 'w']});
  ok(S3.turn === w && !S3.P[o].nob.length, 'the rival gets no patron');
  const S4 = EC.apply(S3, {type:'take', cols:['u', 'g', 'r']});
  ok(S4.P[w].nob.length === 2 && !S4.nobles.length && S4.phase === 'turn', 'the second patron visits on its own next turn');
  ok(EC.points(S4.P[w]) === 6 + S4.P[w].cards.reduce((s, id) => s + CARDS[id].p, 0), 'patrons are 3 points each');
  // discard first, then the patron
  const T = mk('edge11', 2), tw = T.turn; T.nobles = [n0]; T.P[tw].cards = [];
  const take2 = (c, k) => { const ids = []; for (const l of [1, 2, 3]) for (const id of T.decks[l].slice()){ if (ids.length < k && CARDS[id].c === c){ ids.push(id); T.decks[l].splice(T.decks[l].indexOf(id), 1); } } return ids; };
  T.P[tw].cards = [].concat(take2('w', 4), take2('g', 4)); T.P[tw].tok.k = 4; T.P[tw].tok.r = 4; T.P[tw].tok.y = 1; T.bank.k = 0; T.bank.r = 0; T.bank.y = 4;
  const T1 = EC.apply(T, {type:'take', cols:['w', 'u', 'g']});
  ok(T1.phase === 'pend' && T1.pend[0].k === 'discard' && !T1.P[tw].nob.length, 'discard comes before the patron');
  const T2 = EC.apply(EC.apply(T1, {type:'discard', c:'k'}), {type:'discard', c:'r'});
  ok(T2.phase === 'turn' && JSON.stringify(T2.P[tw].nob) === JSON.stringify([n0]), 'then the patron visits');
}
{ // pass
  const S = mk('edge12', 2), w = S.turn;
  throws(() => EC.apply(S, {type:'pass'}), 'no pass while a move exists');
  ok(!EC.legal(S).some(a => a.type === 'pass'), 'pass not offered at the start');
  COL.forEach(c => { S.bank[c] = 0; }); S.bank.y = 0; S.P[w].res = [S.decks[3].pop(), S.decks[3].pop(), S.decks[3].pop()];
  const L = EC.legal(S);
  ok(L.length === 1 && L[0].type === 'pass' && !EC.canMain(S, w), 'stuck: only pass');
  const S1 = EC.apply(S, {type:'pass'});
  ok(S1.turn !== w && S1.phase === 'turn', 'pass ends the turn');
  ok(P.decode(S, P.encode(S, {type:'pass'})).type === 'pass', 'pass encodes');
}
{ // undo: specific shapes
  const S = mk('edge13', 2);
  ok(!EC.canUndo(S), 'nothing to take back at the start');
  throws(() => EC.apply(S, {type:'undo'}), 'undo refused at the start');
  const S1 = EC.apply(S, {type:'take', cols:['w', 'u', 'g']}), S2 = EC.apply(S1, {type:'undo', by:'B'});
  ok(canonC(S2) === canonC(S) && S2.turn === S.turn, 'undo after a full turn returns to its start');
  ok(S2.log.length === S1.log.length + 1, 'undo is logged');
  ['A', 'B', 'C', 'D', null].forEach(by => { const c = P.encode(S1, {type:'undo', by}); ok(JSON.stringify(P.decode(S1, c)) === JSON.stringify({type:'undo', by}), 'undo code ' + c); });
}

// ---------- 6. messages ----------
{ const G = {kind:'c', gid:'k3x9q', n:4, names:{A:'Jeremyab', B:'x', C:'y', D:'z'}, roster:{A:{t:'q', n:'Jeremyab'}, C:{t:'7', n:'Abcdefgh'}}, moves:['twur', 'b5', 'u-'], hostSeat:'A'};
  const L = P.msgL(G, 'q'), m = P.parse(L);
  ok(L.length <= 16 && m && m.type === 'L' && m.gid === 'k3x9q' && m.tag === 'q' && m.name === 'Jeremyab', 'L round trip ' + L);
  const Q = P.msgQ(G, 'z', 'Bobbybob'), q = P.parse(Q);
  ok(Q.length <= 16 && q && q.type === 'Q' && q.tag === 'z' && q.name === 'Bobbybob', 'Q round trip ' + Q);
  ok(P.msgQ(G, '3', 'Bé$ky!lo').length <= 16 && P.parse(P.msgQ(G, '3', 'Bé$ky!lo')).name === 'Bekylo', 'Q cleans the name (an accent goes, its letter stays)');
  // a long name cut to 8 characters must not end in a space, or the name a phone sends differs from the one others parse
  ['Bé$ky!long name', 'Mary Ann Lee', 'Al  B'].forEach(nm => { const c = P.cleanName(nm), back = P.parse(P.msgQ(G, '3', nm));
    ok(c === c.trim() && back && back.name === c, 'cleanName round trip for "' + nm + '": sent "' + c + '", parsed "' + (back && back.name) + '"'); });
  const Pc = P.msgP(G, 'C'), pc = P.parse(Pc);
  ok(Pc.length <= 16 && pc && pc.type === 'P' && pc.seat === 'C' && pc.tag === '7' && pc.name === 'Abcdefgh', 'P round trip ' + Pc);
  const Pd = P.msgP(G, 'D'), pd = P.parse(Pd);
  ok(Pd === 'Pk3x9qD-' && pd && pd.seat === 'D' && pd.tag === null && pd.name === null, 'empty seat P ' + Pd);
  const pe = P.parse('Pk3x9qC-'); ok(pe && pe.seat === 'C' && pe.tag === null, 'empty seat C');
  ok(P.parse('Pk3x9qE7Abc') === null && P.parse('Pk3x9qC-Abc') === null, 'bad P rejected');
  const Gm = P.msgG(G), gm = P.parse(Gm); ok(Gm === 'Gk3x9q4' && gm && gm.type === 'G' && gm.n === 4, 'G round trip');
  ok(P.parse('Gk3x9q5') === null && P.parse('Gk3x9q1') === null && P.parse('Gk3x9q') === null, 'bad G rejected');
  ok(P.parse('Lk3x9q2qBob') === null, 'unknown lobby version rejected');
  ['C', 'D'].forEach(s => { const x = P.parse(P.msgX(G, s)), y = P.parse(P.msgY(G, s)); ok(x && x.type === 'X' && x.seat === s && y && y.type === 'Y' && y.seat === s, 'X/Y seat ' + s); });
  ok(P.parse('Xk3x9qE') === null, 'X seat E rejected');
  const A = P.msgA(G, 'D', 'abcdefghi'), a = P.parse(A); ok(A.length <= 16 && a && a.seat === 'D' && a.key === 'abcdefghi', 'A seat D ' + A);
  const A2 = P.parse(P.msgA(G, 'C', null)); ok(A2 && A2.seat === 'C' && A2.key === null, 'A seat C off');
  G.moves.forEach((c, i) => { const M = P.msgM(G, i, 'z'), mm = P.parse(M); ok(M.length <= 16 && mm && mm.type === 'M' && mm.i === i && mm.code === c && mm.chk === 'z', 'M round trip ' + M); });
  // the duel's messages still parse as before
  const D = {gid:'a1b2c', hostSeat:'B', names:{A:'Guestone', B:'Hostname'}, moves:['t0167', 'bsw']};
  const n = P.parse(P.msgN(D)); ok(n && n.type === 'N' && n.opts === '1' && n.hostSeat === 'B' && n.name === 'Hostname', 'duel N');
  const j = P.parse(P.msgJ(D)); ok(j && j.type === 'J' && j.name === 'Guestone', 'duel J');
  D.moves.forEach((c, i) => { const mm = P.parse(P.msgM(D, i, 'q')); ok(mm && mm.code === c, 'duel M ' + c); });
  const r = P.parse(P.msgR(D, 37)); ok(r && r.type === 'R' && r.i === 37, 'duel R');
  ok(P.parse(P.msgX(D, 'A')).seat === 'A' && P.parse(P.msgA(D, 'B', null)).seat === 'B', 'duel X/A');
  for (let k = 0; k < 200; k++){ const t = P.newTag(); ok(/^[0-9a-z]$/.test(t), 'tag shape ' + t); }
  // a classic record replays through the classic engine; a duel record still through the duel engine
  ok(P.isClassic(G) && P.engOf(G) === EC && !P.isClassic(D) && P.engOf(D) === E, 'engine routing');
  ok(P.fresh({kind:'c', gid:'k3x9q', n:3, names:NAMES}).n === 3 && P.fresh({gid:'k3x9q', names:{A:'a', B:'b'}}).board, 'fresh() by kind');
}

// ---------- 7. balance: a greedy bot in every seat ----------
function short(S, who, id){ const p = S.P[who], C = CARDS[id], b = EC.bonus(p); let s = 0; const per = {}; COL.forEach(c => { const n = Math.max(0, (C.cost[c] || 0) - b[c] - p.tok[c]); if (n){ per[c] = n; s += n; } }); return {s:Math.max(0, s - p.tok.y), per}; }
function nobleHelp(S, who, c){ const b = EC.bonus(S.P[who]); return S.nobles.some(r => (NOBLES[r].req[c] || 0) > b[c]) ? 0.6 : 0; }
function targets(S, who){
  const ids = []; for (let s = 0; s < 12; s++){ const id = EC.cardAt(S, s); if (id != null) ids.push(id); } S.P[who].res.forEach(id => ids.push(id));
  return ids.map(id => { const C = CARDS[id], sh = short(S, who, id); return {id, sh, v:(C.p * 1.3 + 0.7 + nobleHelp(S, who, C.c)) / (sh.s + 1.5)}; }).sort((a, b) => b.v - a.v);
}
function greedy(S){
  const who = EC.actor(S), me = S.P[who], L = EC.legal(S);
  if (S.phase === 'pend'){
    if (S.pend[0].k === 'noble') return L[0];
    const tg = targets(S, who)[0], need = tg ? CARDS[tg.id].cost : {}, b = EC.bonus(me);
    let best = null, bv = -1e9; for (const a of L){ const c = a.c, v = c === 'y' ? -50 : me.tok[c] - Math.max(0, (need[c] || 0) - b[c]); if (v > bv){ bv = v; best = a; } }
    return best;
  }
  const buys = L.filter(a => a.type === 'buy');
  if (buys.length){ let best = null, bv = -1e9;
    for (const a of buys){ const id = EC.srcCard(S, who, a.src), C = CARDS[id], q = EC.quote(S, who, id); const v = C.p * 4 + nobleHelp(S, who, C.c) + 1 - q.total * 0.3 - q.gold * 0.5; if (v > bv){ bv = v; best = a; } }
    return best; }
  const tg = targets(S, who), takesL = L.filter(a => a.type === 'take');
  if (tg.length && takesL.length){
    let best = null, bv = -1e9;
    for (const a of takesL){ const tok = Object.assign({}, me.tok); a.cols.forEach(c => tok[c]++);
      let v = 0; tg.slice(0, 3).forEach((t, k) => { const C = CARDS[t.id], b = EC.bonus(me); let s = 0; COL.forEach(c => { s += Math.max(0, (C.cost[c] || 0) - b[c] - tok[c]); }); v += (t.sh.s - Math.max(0, s - tok.y)) * (k === 0 ? 1.5 : 0.5); });
      const over = EC.tokTotal(me) + a.cols.length - 10; if (over > 0) v -= over * 0.8;
      if (v > bv){ bv = v; best = a; } }
    if (bv > 0) return best;
  }
  if (tg.length && EC.canReserve(S, who) && S.bank.y > 0){ for (let s = 0; s < 12; s++) if (EC.cardAt(S, s) === tg[0].id) return {type:'reserve', from:s}; }
  if (takesL.length) return pick(takesL);
  const res = L.filter(a => a.type === 'reserve'); if (res.length) return pick(res);
  return L[0];
}
const bal = {};
for (const n of [2, 3, 4]){
  const B = bal[n] = {games:0, over:0, stalls:0, rounds:0, winPts:0, posWins:Array(n).fill(0), byLevel:{1:0, 2:0, 3:0}, bought:Array(90).fill(0), shared:0, cards:0};
  for (let k = 0; k < 300; k++){
    let S = mk(gidOf(5000 + k * 5 + n), n), guard = 0;
    while (S.phase !== 'over' && S.round <= 120 && guard++ < 3000) S = EC.apply(S, greedy(S));
    B.games++;
    if (S.phase !== 'over'){ B.stalls++; continue; }
    B.over++; B.rounds += S.round; B.winPts += S.winner.pts; if (S.winner.who.length > 1) B.shared++;
    S.winner.who.forEach(w => { B.posWins[(S.seats.indexOf(w) - S.seats.indexOf(S.first) + n) % n] += 1 / S.winner.who.length; });
    S.seats.forEach(w => S.P[w].cards.forEach(id => { B.byLevel[CARDS[id].l]++; B.bought[id]++; B.cards++; }));
  }
}
console.log('balance (greedy bot, 300 games each):');
console.log(' n | done | stalls | rounds | winner pts | shared | win % by seat from first | buys L1/L2/L3 %');
for (const n of [2, 3, 4]){ const B = bal[n];
  console.log(' ' + n + ' | ' + B.over + ' | ' + B.stalls + ' | ' + (B.rounds / Math.max(1, B.over)).toFixed(1) + ' | ' + (B.winPts / Math.max(1, B.over)).toFixed(1) + ' | ' + B.shared + ' | ' +
    B.posWins.map(x => (100 * x / Math.max(1, B.over)).toFixed(0)).join('/') + ' | ' + [1, 2, 3].map(l => (100 * B.byLevel[l] / Math.max(1, B.cards)).toFixed(0)).join('/'));
  ok(B.stalls <= B.games * 0.02, n + 'p greedy games rarely stall (' + B.stalls + ')');
}
{ const tot = Array(90).fill(0), gamesAll = [2, 3, 4].reduce((s, n) => s + bal[n].over, 0); [2, 3, 4].forEach(n => bal[n].bought.forEach((c, i) => { tot[i] += c; }));
  const avg = tot.reduce((s, c) => s + c, 0) / 90, rare = [], hot = [];
  tot.forEach((c, i) => { if (c < gamesAll * 0.01) rare.push(CARDS[i].n + ' L' + CARDS[i].l + ' (' + c + ')'); if (c > avg * 2) hot.push(CARDS[i].n + ' L' + CARDS[i].l + ' (' + c + ')'); });
  console.log('card buys per ' + gamesAll + ' games: avg ' + avg.toFixed(0) + ', min ' + Math.min(...tot) + ', max ' + Math.max(...tot));
  console.log('rarely bought (<1% of games): ' + (rare.join(', ') || 'none'));
  console.log('hot (>2x average): ' + (hot.join(', ') || 'none'));
  const byTpl = {}; tot.forEach((c, i) => { const C = CARDS[i], key = 'L' + C.l + ' p' + C.p + ' cost' + Object.values(C.cost).reduce((s, n) => s + n, 0); byTpl[key] = (byTpl[key] || 0) + c; });
  console.log('buys by level/points/cost: ' + Object.entries(byTpl).sort().map(([k, v]) => k + ':' + v).join(' '));
  ok([1, 2, 3].every(l => [2, 3, 4].some(n => bal[n].byLevel[l] > 0)), 'every level gets bought');
}

console.log('move kinds seen: ' + Object.keys(kinds).sort().join(' ') + ' · random games ' + finished + '/' + games + ' finished, ' + stalled + ' capped, avg moves ' + (moveTotal / games).toFixed(1) + ', max ' + maxMoves + ', undos ' + undos + ', round trips ' + roundTrips + ', replays ' + replays);
console.log(checks + ' checks, ' + fails + ' failures · ' + ((Date.now() - t0) / 1000).toFixed(1) + ' s');
process.exit(fails ? 1 : 0);
