// Test harness: static server for the built site + a tiny mock of ntfy.sh (POST + SSE), and Playwright helpers.
const http = require('http'), fs = require('fs'), path = require('path');
const {chromium} = require('playwright');
const ROOT = path.join(__dirname, '..');
const GG = fs.readFileSync(path.join(__dirname, 'node_modules/ggwave/ggwave.js'));
const types = {'.html':'text/html', '.js':'text/javascript', '.png':'image/png', '.webmanifest':'application/manifest+json', '.md':'text/plain'};

function startServer(){
  const topics = {}; let nextId = 1;
  const srv = http.createServer((req, res) => {
    const u = new URL(req.url, 'http://x');
    if (u.pathname.startsWith('/ntfy/')){
      res.setHeader('Access-Control-Allow-Origin', '*');
      const parts = u.pathname.slice(6).split('/'), topic = parts[0];
      const T = topics[topic] = topics[topic] || {msgs:[], subs:new Set()};
      if (req.method === 'OPTIONS'){ res.setHeader('Access-Control-Allow-Methods', 'POST,GET'); res.end(); return; }
      if (req.method === 'POST' && !topic){ let b = ''; req.on('data', c => b += c); req.on('end', () => { try { (srv.alerts = srv.alerts || []).push(JSON.parse(b)); res.end('{}'); } catch (e){ res.statusCode = 400; res.end('bad json'); } }); return; }
      if (req.method === 'POST'){ let b = ''; req.on('data', c => b += c); req.on('end', () => { const m = {id:'m' + (nextId++), time:Date.now() / 1000 | 0, event:'message', topic, message:b};
        T.msgs.push(m); srv.posts = (srv.posts || 0) + 1; for (const s of T.subs) s.write('data: ' + JSON.stringify(m) + '\n\n'); res.end(JSON.stringify(m)); }); return; }
      if (parts[1] === 'sse'){ res.writeHead(200, {'Content-Type':'text/event-stream', 'Cache-Control':'no-cache', 'Access-Control-Allow-Origin':'*'});
        res.write('data: ' + JSON.stringify({id:'o' + (nextId++), event:'open', topic}) + '\n\n');
        for (const m of T.msgs) res.write('data: ' + JSON.stringify(m) + '\n\n');
        T.subs.add(res); req.on('close', () => T.subs.delete(res)); return; }
      res.statusCode = 404; res.end(); return;
    }
    let f = path.join(ROOT, decodeURIComponent(u.pathname));
    if (u.pathname.endsWith('/')) f = path.join(f, 'index.html');
    if (!f.startsWith(ROOT) || !fs.existsSync(f)){ res.statusCode = 404; res.end('nf'); return; }
    res.setHeader('Content-Type', types[path.extname(f)] || 'application/octet-stream'); res.end(fs.readFileSync(f));
  });
  srv.topics = topics; srv.clearRelay = () => { for (const k in topics) topics[k].msgs = []; };   // simulate the relay's 12-hour expiry
  return new Promise(r => srv.listen(0, () => { srv.url = 'http://127.0.0.1:' + srv.address().port + '/'; r(srv); }));
}
// Route CDN + relay to local copies; collect console errors.
async function setupContext(ctx, srv){
  await ctx.route('https://cdn.jsdelivr.net/**', r => r.fulfill({body:GG, contentType:'text/javascript', headers:{'Access-Control-Allow-Origin':'*'}}));
  await ctx.route(/fonts\.(googleapis|gstatic)\.com/, r => r.fulfill({body:'', contentType:'text/css'}));
  await ctx.addInitScript(base => {
    const fix = u => typeof u === 'string' ? u.replace('https://ntfy.sh/', base + 'ntfy/') : u;
    const F = window.fetch; window.fetch = (u, o) => F(fix(u), o);
    const ES = window.EventSource; window.EventSource = function(u, o){ return new ES(fix(u), o); };
  }, srv.url);
}
function watchErrors(page, tag, errors){
  page.on('console', m => { if (m.type() === 'error') errors.push(tag + ' console: ' + m.text()); });
  page.on('pageerror', e => errors.push(tag + ' pageerror: ' + e.message + '\n' + (e.stack || '').split('\n').slice(0, 4).join('\n')));
}
async function newPhone(browser, srv, tag, errors, opts = {}){
  const ctx = opts.persistentDir
    ? await chromium.launchPersistentContext(opts.persistentDir, Object.assign({viewport:{width:390, height:844}, deviceScaleFactor:2, isMobile:true, hasTouch:true, permissions:['microphone']}, opts.launch || {}))
    : await browser.newContext({viewport:{width:390, height:844}, deviceScaleFactor:1, isMobile:true, hasTouch:true, permissions:['microphone']});
  await setupContext(ctx, srv);
  const page = ctx.pages()[0] || await ctx.newPage();
  watchErrors(page, tag, errors);
  await page.goto(srv.url);
  await page.waitForFunction(() => window.__FD);
  return {ctx, page};
}
module.exports = {startServer, setupContext, watchErrors, newPhone, chromium, ROOT};
