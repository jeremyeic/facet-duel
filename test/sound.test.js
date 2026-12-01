// Sound transport test: real ggwave chirps rendered to WAV in Node and fed to headless Chrome as its microphone.
// Phone A hosts by sound and moves; B hears A's chirps, joins and catches up; B moves; A (reopened from its
// saved game) hears B's chirps and catches up. Both must end with the same game-check code.
const {startServer, newPhone, chromium} = require('./harness');
const fs = require('fs'), os = require('os'), path = require('path');
let fails = 0; const ok = (c, m) => { if (!c){ fails++; console.log('FAIL', m); } else console.log('ok', m); };
const sleep = ms => new Promise(r => setTimeout(r, ms));
let gg, inst;
async function wav(texts, file){
  if (!gg){ gg = await require('ggwave')(); const p = gg.getDefaultParameters(); p.sampleRateInp = 48000; p.sampleRateOut = 48000; inst = gg.init(p); }
  const parts = [new Float32Array(24000)];
  for (const t of texts){ const w = gg.encode(inst, t, gg.ProtocolId.GGWAVE_PROTOCOL_ULTRASOUND_FAST, 50); parts.push(new Float32Array(w.buffer.slice(w.byteOffset, w.byteOffset + w.byteLength))); parts.push(new Float32Array(36000)); }
  const n = parts.reduce((s, p) => s + p.length, 0), buf = Buffer.alloc(44 + n * 2);
  buf.write('RIFF', 0); buf.writeUInt32LE(36 + n * 2, 4); buf.write('WAVEfmt ', 8); buf.writeUInt32LE(16, 16); buf.writeUInt16LE(1, 20); buf.writeUInt16LE(1, 22);
  buf.writeUInt32LE(48000, 24); buf.writeUInt32LE(96000, 28); buf.writeUInt16LE(2, 32); buf.writeUInt16LE(16, 34); buf.write('data', 36); buf.writeUInt32LE(n * 2, 40);
  let o = 44; for (const p of parts) for (let i = 0; i < p.length; i++, o += 2) buf.writeInt16LE(Math.round(Math.max(-1, Math.min(1, p[i])) * 32767), o);
  fs.writeFileSync(file, buf); return file;
}
const args = f => ({launch:{args:['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', '--use-file-for-fake-audio-capture=' + f, '--autoplay-policy=no-user-gesture-required']}});
const st = page => page.evaluate(() => { const S = window.__FD.S, G = window.__FD.G; return S ? {moves:G.moves.length, hash:window.__FD.P.stateHash(S), mySeat:G.mySeat, net:G.net, warn:G.warn} : null; });
async function clear(page){ for (let k = 0; k < 8; k++){ let did = false; for (const sel of ['.toast [data-act=toastok]', '.recap[data-act=recapok]', '.scrim[data-act=scrim] .close']){ if (await page.$(sel)){ try { await page.click(sel, {timeout:1500}); did = true; } catch (e){} break; } } if (!did) break; } }
async function takeMove(page){   // a simple take through the UI
  await clear(page);
  const cells = await page.evaluate(() => { const {S, E} = window.__FD; return E.takeLines(S).find(l => l.length === 2) || E.takeLines(S)[0]; });
  for (const c of cells) await page.click('#cell-' + c);
  await page.click('.selbar [data-act=take]');
}
(async () => {
  const srv = await startServer(); const errors = []; const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'fds-'));
  const silence = await wav([], path.join(tmp, 'silence.wav'));
  // A hosts by sound and plays the first move
  const dirA = path.join(tmp, 'A'), dirB = path.join(tmp, 'B');
  let A = await newPhone(null, srv, 'A', errors, Object.assign({persistentDir:dirA}, args(silence)));
  await clear(A.page); await A.page.fill('#myname', 'Ann'); await A.page.click('[data-act=hostsnd]');
  await A.page.waitForFunction(() => window.__FD.G && window.__FD.SND.started, null, {timeout:10000});
  await clear(A.page);
  await takeMove(A.page);
  await A.page.waitForFunction(() => (window.__sndLog || []).length >= 2 && !window.__FD.SND.sending, null, {timeout:20000});
  const logA = await A.page.evaluate(() => window.__sndLog.slice());
  ok(logA.some(t => /^N/.test(t)) && logA.some(t => /(^|\n)M/.test(t)), 'host chirped invite and move: ' + JSON.stringify(logA));
  ok(await A.page.$('.syncw .qrs') !== null, 'quick resend button in the top bar');
  const sa = await st(A.page);
  // B hears A
  const wB = await wav(logA, path.join(tmp, 'toB.wav'));
  const B = await newPhone(null, srv, 'B', errors, Object.assign({persistentDir:dirB}, args(wB)));
  await clear(B.page); await B.page.fill('#myname', 'Bob'); await B.page.click('[data-act=joinsnd]');
  await B.page.waitForFunction(() => window.__FD.G && window.__FD.G.mySeat && window.__FD.G.moves.length >= 1, null, {timeout:30000}).catch(() => {});
  const sb = await st(B.page);
  ok(sb && sb.mySeat === 'B' && sb.hash === sa.hash && sb.moves === sa.moves, 'joiner heard the invite and the move by sound: ' + JSON.stringify(sb) + ' vs ' + JSON.stringify(sa));
  // B moves; its chirps (join + move) go back to A
  await clear(B.page);
  await B.page.evaluate(() => { window.__sndLog = []; });
  await takeMove(B.page);
  await B.page.waitForFunction(() => (window.__sndLog || []).some(t => /(^|\n)M/.test(t)) && !window.__FD.SND.sending, null, {timeout:20000});
  const logB = await B.page.evaluate(() => window.__sndLog.slice());
  ok(logB.join('\n').includes('J'), 'guest chirped its join with the first move');
  const sb2 = await st(B.page);
  await B.ctx.close(); await A.ctx.close();
  const wA = await wav(logB, path.join(tmp, 'toA.wav'));
  A = await newPhone(null, srv, 'A2', errors, Object.assign({persistentDir:dirA}, args(wA)));
  await clear(A.page);
  ok(await A.page.$('[data-act=soundon]') !== null, 'reopened game offers to turn sound back on');
  await A.page.click('.bar2 [data-act=soundon]');
  await A.page.waitForFunction(m => window.__FD.G.moves.length >= m, sb2.moves, {timeout:30000}).catch(() => {});
  const sa2 = await st(A.page);
  ok(sa2.hash === sb2.hash && sa2.moves === sb2.moves, 'host heard the guest move by sound after reopening: ' + JSON.stringify(sa2) + ' vs ' + JSON.stringify(sb2));
  ok((await A.page.evaluate(() => window.__FD.G.names.B)) === 'Bob', 'host learned guest name by sound');
  // connection sheet shows the game check code
  await clear(A.page); await A.page.click('.syncw .sync'); const code = await A.page.textContent('#shash'); ok(code === sa2.hash, 'game check code in connection sheet');
  await A.page.screenshot({path:'/tmp/ui-link.png'});
  await A.ctx.close();
  if (errors.length){ fails += errors.length; console.log(errors.join('\n')); }
  srv.close(); console.log(fails ? fails + ' failures' : 'sound tests passed'); process.exit(fails ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
