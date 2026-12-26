#!/usr/bin/env node
// browser_click.mjs - click a button of a Px view in a real browser (headless Chrome over the DevTools protocol, Node 22,
// no packages) and record what the click sends: every /box/ request after the click with its body, the console,
// page errors. Exit 0 only if a request after the click carries the expected text (e.g. the action and its argument).
//
//   NIA_PW_ENV=<variable holding the password> node browser_click.mjs --host H --user admin \
//       --ord 'station:|slot:/PidTune/Tune_GA|view:Tuning' --button 'Fast PI' --expect set [--out DIR] [--chrome PATH]
//
// The password is read from the variable named by NIA_PW_ENV, typed into the station's login page by the page's own
// form, never printed. The certificate of the station is not checked (a bench station has a self-signed one).
import { spawn } from 'node:child_process';
import { mkdtempSync, writeFileSync, mkdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const A = Object.fromEntries(process.argv.slice(2).reduce((acc, v, i, a) => (v.startsWith('--') ? acc.push([v.slice(2), a[i + 1]]) : 0, acc), []));
const HOST = A.host || process.env.NIA_STATION_HOST, USER = A.user || 'admin', BUTTON = A.button, EXPECT = A.expect || 'set';
const PW = process.env[process.env.NIA_PW_ENV || 'NIA_STATION_PW'];
const OUT = A.out || mkdtempSync(join(tmpdir(), 'nclick-'));
const CHROME = A.chrome || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const PORT = 9300 + Math.floor(Math.random() * 500);
if (!HOST || !A.ord || !BUTTON || !PW) { console.error('need --host, --ord, --button and the password variable'); process.exit(2); }
mkdirSync(OUT, { recursive: true });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const log = [];
const say = (s) => { const l = `${new Date().toISOString().slice(11, 23)} ${s}`; log.push(l); console.log(l); };

const prof = mkdtempSync(join(tmpdir(), 'nclick-prof-'));
const chrome = spawn(CHROME, ['--headless=new', `--remote-debugging-port=${PORT}`, `--user-data-dir=${prof}`,
  '--ignore-certificate-errors', '--window-size=1400,1000', '--no-first-run', 'about:blank'], { stdio: 'ignore' });
let ws, id = 0; const wait = new Map(); const events = [];
async function connect() {
  for (let i = 0; i < 50; i++) {
    try { const r = await fetch(`http://localhost:${PORT}/json/list`); const t = (await r.json()).find((x) => x.type === 'page'); if (t) return t.webSocketDebuggerUrl; } catch { }
    await sleep(200);
  }
  throw new Error('chrome did not start');
}
function send(method, params = {}) {
  return new Promise((res, rej) => { const i = ++id; wait.set(i, { res, rej }); ws.send(JSON.stringify({ id: i, method, params })); });
}
async function js(expr) { const r = await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true }); return r.result && r.result.value; }
async function done(code) {
  writeFileSync(join(OUT, 'click-log.txt'), log.join('\n') + '\n');
  try { const s = await send('Page.captureScreenshot', { format: 'png' }); writeFileSync(join(OUT, 'click-after.png'), Buffer.from(s.data, 'base64')); } catch { }
  chrome.kill(); process.exit(code);
}

ws = new WebSocket(await connect());
await new Promise((r) => ws.addEventListener('open', r));
const reqs = new Map(), evIds = new Map(), evDone = [];
ws.addEventListener('message', (m) => {
  const d = JSON.parse(m.data);
  if (d.id && wait.has(d.id)) { const w = wait.get(d.id); wait.delete(d.id); d.error ? w.rej(new Error(JSON.stringify(d.error))) : w.res(d.result); return; }
  if (d.method === 'Network.loadingFinished' && evIds.has(d.params.requestId)) evDone.push(d.params.requestId);
  if (d.method === 'Network.requestWillBeSent') { const q = d.params.request; reqs.set(d.params.requestId, q.url);
    if (q.method === 'POST' && /(^|&)id=(mouse|root\.)/.test(q.postData || '')) evIds.set(d.params.requestId, q.postData); events.push({ t: Date.now(), kind: 'req', url: q.url, method: q.method, body: q.postData || '' }); }
  else if (d.method === 'Network.responseReceived') events.push({ t: Date.now(), kind: 'resp', url: d.params.response.url, status: d.params.response.status });
  else if (d.method === 'Runtime.consoleAPICalled') events.push({ t: Date.now(), kind: 'console', text: d.params.type + ' ' + d.params.args.map((a) => a.value ?? a.description ?? '').join(' ') });
  else if (d.method === 'Runtime.exceptionThrown') events.push({ t: Date.now(), kind: 'exception', text: (d.params.exceptionDetails.exception || {}).description || d.params.exceptionDetails.text });
  else if (d.method === 'Log.entryAdded') events.push({ t: Date.now(), kind: 'log', text: d.params.entry.level + ' ' + d.params.entry.text });
});
for (const m of ['Network.enable', 'Runtime.enable', 'Log.enable', 'Page.enable']) await send(m);

// ---- log in through the station's own pages (user first, then password: the page does its SCRAM itself)
const base = `https://${HOST}`;
await send('Page.navigate', { url: base + '/login' });
for (let step = 0; step < 12; step++) {
  await sleep(1500);
  const st = await js(`(() => { const u = document.querySelector('input[name=j_username],#j_username'); const p = document.querySelector('input[type=password]');
     return { url: location.href, u: !!(u && u.offsetParent), p: !!(p && p.offsetParent) }; })()`);
  if (!st) continue;
  if (st.p) {
    await js(`(() => { const p = document.querySelector('input[type=password]'); p.focus(); p.value = ${JSON.stringify(PW)};
       p.dispatchEvent(new Event('input', {bubbles: true})); const f = p.form; const b = f && f.querySelector('[type=submit],button');
       if (b) b.click(); else if (f) f.submit(); })()`);
    say('password page: submitted');
  } else if (st.u) {
    await js(`(() => { const u = document.querySelector('input[name=j_username],#j_username'); u.focus(); u.value = ${JSON.stringify(USER)};
       u.dispatchEvent(new Event('input', {bubbles: true})); const f = u.form; const b = f && f.querySelector('[type=submit],button');
       if (b) b.click(); else if (f) f.submit(); })()`);
    say('user page: submitted ' + USER);
  } else if (!/login|prelogin|j_security/.test(st.url)) { say('logged in: ' + st.url); break; }
}

// ---- the view
const url = base + '/ord?' + encodeURI(A.ord).replace(/\|/g, '%7C');
say('open ' + url);
await send('Page.navigate', { url });
let box = null;
for (let i = 0; i < 40 && !box; i++) {
  await sleep(1000);
  box = await js(`(() => { const want = ${JSON.stringify(BUTTON)};
    function find(doc, ox, oy, depth) {           // the view may sit in a frame of the same origin: look inside, add its offset
      const all = [...doc.querySelectorAll('*')].filter((e) => e.children.length === 0 && (e.textContent || '').trim() === want
        && e.getBoundingClientRect().width > 0);
      if (all.length) { const e = all[0], r = e.getBoundingClientRect(); const path = [];
        for (let x = e; x && path.length < 8; x = x.parentElement) path.push(x.tagName + (x.className && typeof x.className === 'string' ? '.' + x.className.split(' ').join('.') : ''));
        let anc = e; for (let i = 0; i < 4 && anc.parentElement; i++) anc = anc.parentElement;
        const html = anc.outerHTML.slice(0, 3000);
        return { html, x: ox + r.x + r.width / 2, y: oy + r.y + r.height / 2, w: r.width, h: r.height, path, depth }; }
      for (const f of doc.querySelectorAll('iframe,frame')) { try { const r = f.getBoundingClientRect(); const hit = find(f.contentDocument, ox + r.x, oy + r.y, depth + 1); if (hit) return hit; } catch (e) { } }
      return null; }
    return find(document, 0, 0, 0); })()`);
}
const shot = await send('Page.captureScreenshot', { format: 'png' }); writeFileSync(join(OUT, 'click-before.png'), Buffer.from(shot.data, 'base64'));
if (!box) { say(`button "${BUTTON}" not found on the page`); for (const e of events.filter((e) => e.kind !== 'req' && e.kind !== 'resp')) say(`  ${e.kind}: ${e.text}`); await done(3); }
if (A.dump) say('DOM around the button: ' + box.html);
say(`button "${BUTTON}" at ${Math.round(box.x)},${Math.round(box.y)} (${Math.round(box.w)}x${Math.round(box.h)}) in ${box.path.join(' < ')}`);

// ---- a real click: the mouse moves, presses and releases on the button's centre (after the page has settled)
await sleep(6000);
const t0 = Date.now();
for (const type of ['mouseMoved', 'mousePressed', 'mouseReleased']) {
  await send('Input.dispatchMouseEvent', { type, x: box.x, y: box.y, button: type === 'mouseMoved' ? 'none' : 'left', clickCount: 1 });
  await sleep(type === 'mousePressed' ? 1500 : 300);      // a human press: the page posts the press and waits for its answer
}
await sleep(4000);
const after = events.filter((e) => e.t >= t0);
let hit = false;
for (const e of after) {
  if (e.kind === 'req' && /\/box\//.test(e.url)) { say(`  BOX request: ${e.body.slice(0, 600)}`); if (e.body.includes(EXPECT)) hit = true; }
  else if (e.kind === 'req' && e.method === 'POST') { say(`  request POST ${e.url} body: ${e.body.slice(0, 600)}`); if (e.body.includes(EXPECT)) hit = true; }
  else if (e.kind === 'req') say(`  request ${e.method} ${e.url}`);
  else if (e.kind === 'resp' && e.status >= 400) say(`  answer ${e.status} ${e.url}`);
  else if (e.kind === 'resp' && /\/box\//.test(e.url)) say(`  BOX answer ${e.status}`);
  else if (e.kind !== 'resp') say(`  ${e.kind}: ${e.text}`);
}
for (const rid of evDone) { try { const b = await send('Network.getResponseBody', { requestId: rid });
  say(`  answer to the event ${evIds.get(rid).replace(/csrfToken=[^&]*&/, '').slice(-80)}: ${b.body.slice(0, 1500)}`); } catch (e) { say('  answer body not available: ' + e.message.slice(0, 100)); } }
say(hit ? `PASS: a request after the click carries "${EXPECT}"` : `FAIL: no request after the click carries "${EXPECT}" (${after.filter((e) => e.kind === 'req').length} requests)`);
await done(hit ? 0 : 1);
