#!/usr/bin/env node
// nclick.mjs - one browser session on a station's pages (headless Chrome over the DevTools protocol; Node 22, no
// packages), driven by JSON lines on stdin, one JSON answer line per command on stdout:
//   {"open": "station:|slot:/Plant|view:Overview"}      -> {"ok": true, "url": ..}
//   {"click": "Auto", "nth": 0}                          -> {"ok": true, "answer": "<what the station answered the press>",
//                                                            "reload": false, "dialog": false, "x": .., "y": ..}
//      a real click (move, press, release) on the centre of the nth button showing exactly that text, also inside
//      frames; a confirm dialog the station opens (an action without argument) is answered with its Ok
//   {"shot": "/path/file.png"}                           -> {"ok": true}
//   {"quit": true}
// Log-in through the station's own pages; password from the variable named by NIA_PW_ENV, never printed.
//   NIA_PW_ENV=VAR node nclick.mjs --host H [--user admin] [--chrome PATH]
// The station's certificate is not checked (a bench station has a self-signed one). Used by npxclick.py.
import { spawn } from 'node:child_process';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createInterface } from 'node:readline';
import { writeFileSync } from 'node:fs';

const A = {}; process.argv.slice(2).forEach((v, i, a) => { if (v.startsWith('--')) A[v.slice(2)] = a[i + 1]; });
const HOST = A.host || process.env.NIA_STATION_HOST, USER = A.user || process.env.NIA_STATION_USER || 'admin';
const PW = process.env[process.env.NIA_PW_ENV || 'NIA_STATION_PW'];
const CHROME = A.chrome || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
if (!HOST || !PW) { console.error('nclick: need --host and the password variable (NIA_PW_ENV)'); process.exit(2); }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const PORT = 9300 + Math.floor(Math.random() * 500);
const chrome = spawn(CHROME, ['--headless=new', `--remote-debugging-port=${PORT}`, `--user-data-dir=${mkdtempSync(join(tmpdir(), 'nclick-'))}`,
  '--ignore-certificate-errors', '--window-size=1920,1800', '--no-first-run', 'about:blank'], { stdio: 'ignore' });
let ws, id = 0; const wait = new Map(); const posted = new Map(); const finished = [];
function send(method, params = {}) { return new Promise((res, rej) => { const i = ++id; wait.set(i, { res, rej }); ws.send(JSON.stringify({ id: i, method, params })); }); }
async function js(expr) { const r = await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true }); return r.result && r.result.value; }
let url0 = null;
for (let i = 0; i < 50 && !url0; i++) { try { const t = (await (await fetch(`http://localhost:${PORT}/json/list`)).json()).find((x) => x.type === 'page'); if (t) url0 = t.webSocketDebuggerUrl; } catch { } if (!url0) await sleep(200); }
if (!url0) { console.error('nclick: chrome did not start'); process.exit(2); }
ws = new WebSocket(url0); await new Promise((r) => ws.addEventListener('open', r));
ws.addEventListener('message', (m) => {
  const d = JSON.parse(m.data);
  if (d.id && wait.has(d.id)) { const w = wait.get(d.id); wait.delete(d.id); d.error ? w.rej(new Error(JSON.stringify(d.error))) : w.res(d.result); return; }
  if (d.method === 'Network.requestWillBeSent' && d.params.request.method === 'POST' && /(^|&)id=mouse/.test(d.params.request.postData || '')) posted.set(d.params.requestId, Date.now());
  if (d.method === 'Network.loadingFinished' && posted.has(d.params.requestId)) finished.push(d.params.requestId);
});
for (const m of ['Network.enable', 'Runtime.enable', 'Page.enable']) await send(m);
const base = `https://${HOST}`;
await send('Page.navigate', { url: base + '/login' });
for (let step = 0; step < 12; step++) {
  await sleep(1500);
  const st = await js(`(() => { const u = document.querySelector('input[name=j_username],#j_username'); const p = document.querySelector('input[type=password]');
     return { url: location.href, u: !!(u && u.offsetParent), p: !!(p && p.offsetParent) }; })()`);
  if (!st) continue;
  const fill = (sel, val) => js(`(() => { const e = document.querySelector(${JSON.stringify(sel)}); e.focus(); e.value = ${JSON.stringify(val)};
     e.dispatchEvent(new Event('input', {bubbles: true})); const f = e.form; const b = f && f.querySelector('[type=submit],button'); if (b) b.click(); else if (f) f.submit(); })()`);
  if (st.p) await fill('input[type=password]', PW);
  else if (st.u) await fill('input[name=j_username],#j_username', USER);
  else if (!/login|prelogin|j_security/.test(st.url)) break;
}
const FIND = (text, nth) => `(() => { const want = ${JSON.stringify(text)}; const hits = [];
  function walk(doc, ox, oy) {
    for (const e of doc.querySelectorAll('*')) if (e.children.length === 0 && (e.textContent || '').trim() === want && e.closest('button')) {
      const r = e.getBoundingClientRect(); if (r.width > 0) hits.push({ x: ox + r.x + r.width / 2, y: oy + r.y + r.height / 2 }); }
    for (const f of doc.querySelectorAll('iframe,frame')) { try { const r = f.getBoundingClientRect(); walk(f.contentDocument, ox + r.x, oy + r.y); } catch (e) { } } }
  walk(document, 0, 0); return hits[${nth}] || null; })()`;
const OK_BUTTON = `(() => { function walk(doc) { for (const e of doc.querySelectorAll('input[type=submit],button')) {
    if (((e.value || e.textContent || '') + '').trim() === 'Ok' && e.offsetParent) return e; }
  for (const f of doc.querySelectorAll('iframe,frame')) { try { const r = walk(f.contentDocument); if (r) return r; } catch (e) { } } return null; }
  const b = walk(document); if (!b) return null; const r = b.getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 }; })()`;
async function click(x, y) {
  await send('Input.dispatchMouseEvent', { type: 'mouseMoved', x, y, button: 'none' });
  await send('Input.dispatchMouseEvent', { type: 'mousePressed', x, y, button: 'left', clickCount: 1 }); await sleep(400);
  await send('Input.dispatchMouseEvent', { type: 'mouseReleased', x, y, button: 'left', clickCount: 1 });
}
let lastOrd = null;
const say = (o) => process.stdout.write(JSON.stringify(o) + '\n');
for await (const line of createInterface({ input: process.stdin })) {
  if (!line.trim()) continue;
  let c; try { c = JSON.parse(line); } catch { say({ ok: false, error: 'not JSON' }); continue; }
  try {
    if (c.quit) break;
    if (c.shot) { const s = await send('Page.captureScreenshot', { format: 'png' }); writeFileSync(c.shot, Buffer.from(s.data, 'base64')); say({ ok: true }); continue; }
    if (c.open) {
      lastOrd = c.open; await send('Page.navigate', { url: base + '/ord?' + encodeURI(c.open).replace(/\|/g, '%7C') });
      await sleep(c.settle || 8000); say({ ok: true, url: await js('location.href') }); continue;
    }
    if (c.click !== undefined) {
      let at = null;
      for (let i = 0; i < 20 && !at; i++) { at = await js(FIND(c.click, c.nth || 0)); if (!at) await sleep(500); }
      if (!at) { say({ ok: false, error: 'button not found: ' + c.click + ' #' + (c.nth || 0) }); continue; }
      const n0 = finished.length; const t0 = Date.now();
      await click(at.x, at.y);
      let answer = '';
      for (let i = 0; i < 30 && finished.length === n0; i++) await sleep(200);
      for (const rid of finished.slice(n0)) { try { answer += (await send('Network.getResponseBody', { requestId: rid })).body; } catch { } }
      const reload = /location\.reload/.test(answer);
      let dialog = false;
      if (!reload && /actionArg|name='root[^']*\.submit'|value='Ok'/.test(answer)) {
        await sleep(800); const ok = await js(OK_BUTTON);
        if (ok) { dialog = true; const n1 = finished.length; await click(ok.x, ok.y); for (let i = 0; i < 30 && finished.length === n1; i++) await sleep(200); }
      }
      if (reload) await sleep(c.settle || 8000); else await sleep(1500);
      say({ ok: true, answer: answer.replace(/\s+/g, ' ').slice(0, 200), reload, dialog, x: Math.round(at.x), y: Math.round(at.y), ms: Date.now() - t0 });
      continue;
    }
    say({ ok: false, error: 'unknown command' });
  } catch (e) { say({ ok: false, error: String(e.message || e).slice(0, 300) }); }
}
chrome.kill(); process.exit(0);
