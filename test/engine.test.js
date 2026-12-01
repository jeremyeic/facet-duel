// Headless rules-engine + protocol tests. Loads the ENGINE and PROTO sections straight from the single source file.
const fs = require('fs'), path = require('path'), vm = require('vm');
const SRC = process.env.SRC || path.join(__dirname, '..', 'src', 'facet.src.html');
const src = fs.readFileSync(SRC, 'utf8');
const sec = n => { const a = src.indexOf(`/*@@${n}-BEGIN@@*/`), b = src.indexOf(`/*@@${n}-END@@*/`); if (a < 0 || b < 0) throw new Error('missing ' + n); return src.slice(a, b); };
const ctx = {crypto: require('crypto').webcrypto, console}; ctx.self = ctx; vm.createContext(ctx);
vm.runInContext(sec('ENGINE') + sec('PROTO') + ';this.E=E;this.P=P;', ctx);
const {E, P} = ctx;
let fails = 0, checks = 0;
const ok = (c, m) => { checks++; if (!c){ fails++; console.log('FAIL', m); } };
// deterministic pseudo-random for test choices
let seed = 12345; const rnd = () => { seed = (seed * 1103515245 + 12345) & 0x7fffffff; return seed / 0x7fffffff; };
const pick = a => a[Math.floor(rnd() * a.length)];

function invariants(S, tag){
  const count = {w:0,u:0,g:0,r:0,k:0,p:0,y:0};
  S.board.forEach(t => { if (t) count[t]++; }); S.bag.forEach(t => count[t]++);
  ['A','B'].forEach(w => E.TOKS.forEach(t => { count[t] += S.P[w].tok[t]; ok(S.P[w].tok[t] >= 0, tag + ' negative tokens'); }));
  ok(E.COLORS.every(c => count[c] === 4) && count.p === 2 && count.y === 3, tag + ' token conservation ' + JSON.stringify(count));
  const cards = new Set(); const add = id => { ok(!cards.has(id), tag + ' duplicate card ' + id); cards.add(id); };
  [1,2,3].forEach(l => { S.decks[l].forEach(add); S.pyr[l].forEach(id => { if (id != null) add(id); }); });
  ['A','B'].forEach(w => { S.P[w].cards.forEach(x => add(x.id)); S.P[w].res.forEach(add); ok(S.P[w].res.length <= 3, tag + ' reserve limit'); });
  ok(cards.size === 67, tag + ' card conservation ' + cards.size);
  ok(S.priv.A + S.priv.B <= 3 && S.priv.A >= 0 && S.priv.B >= 0, tag + ' favors');
  ok(S.royals.length + S.P.A.roy.length + S.P.B.roy.length === 4, tag + ' royals');
  if (S.phase === 'turn') ok(E.tokTotal(S.P[E.opp(S.turn)]) <= 10, tag + ' token limit respected by previous player');
}
function bot(S){
  const L = E.legal(S); if (!L.length) return null;
  // prefer main actions most of the time, buy when possible, sometimes use favors/refill/undo
  const buys = L.filter(m => m.type === 'buy'), takes = L.filter(m => m.type === 'take'), res = L.filter(m => m.type === 'reserve');
  const r = rnd();
  if (buys.length && r < 0.75) return pick(buys);
  if (S.phase === 'turn' && r < 0.08 && L.some(m => m.type === 'favor')) return pick(L.filter(m => m.type === 'favor'));
  if (S.phase === 'turn' && r < 0.12 && L.some(m => m.type === 'refill')) return {type:'refill'};
  if (res.length && r < 0.2) return pick(res);
  if (takes.length){ const t3 = takes.filter(m => m.cells.length === 3); return pick(t3.length && rnd() < .8 ? t3 : takes); }
  return pick(L);
}
let wins = {points:0, crowns:0, color:0}, totalMoves = 0, maxLen = 0, undos = 0;
const kinds = new Set();
for (let g = 0; g < 400; g++){
  const G = {gid: ('g' + g.toString(36) + 'zzzz').slice(0, 5), names:{A:'Ann', B:'Bob'}, moves:[]};
  let S = E.newGame({gid:G.gid, a:'Ann', b:'Bob'});
  invariants(S, 'start');
  let n = 0;
  while (S.phase !== 'over' && n < 600){
    let m = bot(S);
    if (!m){ ok(false, 'no legal move in phase ' + S.phase + ' game ' + g); break; }
    if (rnd() < 0.03 && E.canUndo(S)) m = {type:'undo', by:pick(['A','B'])};
    kinds.add(m.type);
    const code = P.encode(S, m);
    ok(code.length <= 4 && /^[0-9a-zAB\-]+$/.test(code), 'code shape ' + code);
    const back = P.decode(S, code);
    ok(JSON.stringify(back) === JSON.stringify(m.type === 'take' ? {type:'take', cells:m.cells} : m), 'decode roundtrip ' + code + ' ' + JSON.stringify(m) + ' vs ' + JSON.stringify(back));
    const before = S;
    S = E.apply(S, back); G.moves.push(code); n++;
    if (m.type === 'undo'){ undos++; ok(S.moved === 0, 'undo lands on a turn start'); }
    invariants(S, 'g' + g + ' m' + n + ' ' + code);
    // message fits
    const msg = P.msgM(G, G.moves.length - 1, P.check(S)); ok(msg.length <= 16, 'message length ' + msg);
    const pm = P.parse(msg); ok(pm && pm.code === code && pm.i === G.moves.length - 1, 'message parse ' + msg);
  }
  ok(S.phase === 'over', 'game ' + g + ' finished (moves ' + n + ')');
  if (S.winner){
    wins[S.winner.how]++;
    const w = S.P[S.winner.who];
    ok(E.points(w) >= 20 || E.crowns(w) >= 10 || E.bestColor(w).n >= 10, 'winner meets a condition');
  }
  // replay from codes gives the identical state
  const R = P.replay(G); ok(P.stateHash(R) === P.stateHash(S) && JSON.stringify(R.P) === JSON.stringify(S.P), 'replay identical game ' + g);
  totalMoves += n; maxLen = Math.max(maxLen, n);
}
console.log('move kinds seen:', [...kinds].sort().join(' '));
console.log('wins by', JSON.stringify(wins), 'avg moves', (totalMoves / 400).toFixed(1), 'max', maxLen, 'undos', undos);

// ---- targeted rules
{
  let S = E.newGame({gid:'rules', a:'A', b:'B'});
  ok(S.priv.B === 1 && S.priv.A === 0 && E.tableFavors(S) === 2, 'second player starts with a favor');
  ok(S.board.every(t => t), 'board full at start');
  ok(S.pyr[1].length === 5 && S.pyr[2].length === 4 && S.pyr[3].length === 3, 'pyramid 5/4/3');
  ok(E.lineOK([0,1,2]) && E.lineOK([2,1,0]) && E.lineOK([0,6,12]) && E.lineOK([4,8,12]) && !E.lineOK([0,2]) && !E.lineOK([0,1,7]) && !E.lineOK([4,5]) && !E.lineOK([0,1,2,3]), 'line shapes');
  // gold blocks lines
  S.board = Array(25).fill('w'); S.board[1] = 'y';
  ok(!E.takeOK(S, [0,1,2]) && E.takeOK(S, [2,3,4]), 'gold cannot be taken or skipped');
  S.board[3] = null; ok(!E.takeOK(S, [2,3,4]), 'no gaps');
  // three of a kind gives the opponent a favor
  S.board = Array(25).fill(null); S.board[0] = S.board[1] = S.board[2] = 'r'; S.bag = S.bag.concat(['w','w']);
  let T = E.apply(S, {type:'take', cells:[0,1,2]}); ok(T.priv.B === 2, 'three same colour gives a favor');
  // favors run out: taken from opponent
  S.priv = {A:1, B:2}; T = E.apply(S, {type:'take', cells:[0,1,2]}); ok(T.priv.B === 3 && T.priv.A === 0, 'favor taken from opponent when table empty');
  // two pearls
  S.priv = {A:0, B:1}; S.board = Array(25).fill(null); S.board[5] = 'p'; S.board[6] = 'p'; S.board[7] = 'g';
  T = E.apply(S, {type:'take', cells:[5,6,7]}); ok(T.priv.B === 2, 'two pearls give a favor');
  // refill gives opponent a favor; favors cannot be used after refilling
  S = E.newGame({gid:'rules2'}); S.board[0] = null; S.board[1] = null; S.bag = ['r','g']; S.priv.A = 1;
  T = E.apply(S, {type:'refill'}); ok(T.priv.B === 2 && T.board[0] && T.board[1], 'refill fills and gives a favor');
  ok(!E.canFavor(T), 'no favors after refill');
  // token limit forces a discard
  S = E.newGame({gid:'rules3'}); S.P.A.tok = {w:3,u:3,g:3,r:0,k:0,p:0,y:0}; S.board = Array(25).fill(null); S.board[0] = 'r'; S.board[1] = 'r'; S.bag = ['k'];
  // fix conservation not needed for this unit test
  T = E.apply(S, {type:'take', cells:[0,1]}); ok(T.phase === 'pend' && T.pend[0].k === 'discard' && T.turn === 'A', 'over 10 tokens must discard');
  T = E.apply(T, {type:'discard', c:'w'}); ok(T.phase === 'turn' && T.turn === 'B', 'discard down to 10 ends turn');
  // mimic needs a bonus card
  S = E.newGame({gid:'rules4'}); const mim = E.CARDS.find(c => c.ab === 'm' && c.l === 1); S.pyr[1][0] = mim.id; S.P.A.tok = {w:5,u:5,g:5,r:5,k:5,p:2,y:0};
  ok(!E.quote(S, 'A', mim.id).ok, 'mimic not buyable without a bonus card');
  S.P.A.cards = [{id:0, c:'w'}]; ok(E.quote(S, 'A', mim.id).ok, 'mimic buyable with a bonus card');
  T = E.apply(S, {type:'buy', src:0, col:'w'}); ok(T.P.A.cards[1].c === 'w' && E.bonus(T.P.A).w === 2, 'mimic copies colour');
  // crowns -> patron
  S = E.newGame({gid:'rules5'}); const cr = E.CARDS.filter(c => c.cr === 1 && c.l === 1); S.P.A.cards = [{id:cr[0].id, c:cr[0].c}, {id:cr[1].id, c:cr[1].c}];
  S.pyr[1][0] = cr[2].id; S.P.A.tok = {w:0,u:0,g:0,r:0,k:0,p:0,y:0}; Object.assign(S.P.A.tok, cr[2].cost);
  T = E.apply(S, {type:'buy', src:0}); ok(T.phase === 'pend' && T.pend[0].k === 'royal', '3rd crown earns a patron');
  T = E.apply(T, {type:'royal', r:1}); ok(T.turn === 'A' && T.phase === 'turn', 'Herald gives another turn');
  // snatch
  S = E.newGame({gid:'rules6'}); const st = E.CARDS.find(c => c.ab === 's'); S.pyr[2][0] = st.id; S.P.A.tok = {w:5,u:5,g:5,r:5,k:5,p:0,y:0}; S.P.B.tok.r = 2;
  T = E.apply(S, {type:'buy', src:E.slotOf(2,0)}); ok(T.phase === 'pend' && T.pend[0].k === 'steal', 'snatch pending');
  T = E.apply(T, {type:'steal', c:'r'}); ok(T.P.B.tok.r === 1, 'snatch moves a token');
  // victory: color
  S = E.newGame({gid:'rules7'}); S.P.A.cards = E.CARDS.filter(c => c.c === 'w' && c.l === 3).map(c => ({id:c.id, c:'w'})).concat([{id:30, c:'w'}]);
  // 4 + 3 + ... check bestColor counts
  ok(E.bestColor(S.P.A).c === 'w', 'best colour');
  // undo returns to turn start
  S = E.newGame({gid:'rules8'}); const take = E.takeLines(S).find(l => l.length === 3);
  T = E.apply(S, {type:'take', cells:take}); const U = E.apply(T, {type:'undo', by:'A'});
  ok(P.stateHash(U) === P.stateHash(S) && U.turn === 'A', 'undo restores previous turn start');
  // must refill when no main action is possible
  S = E.newGame({gid:'rules9'}); S.board = Array(25).fill(null); S.bag = ['w']; S.P.A.res = [1,2,3];
  ok(E.mustRefill(S) && E.legal(S).every(m => m.type === 'refill'), 'must refill when stuck');
}
console.log(`${checks} checks, ${fails} failures`);
process.exit(fails ? 1 : 0);
