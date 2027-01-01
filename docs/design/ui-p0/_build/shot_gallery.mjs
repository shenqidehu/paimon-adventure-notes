// gallery.html 整页预览（docs/design/ui-p0/_build/shot_gallery.mjs）
// 用法：node docs/design/ui-p0/_build/shot_gallery.mjs
// 输出：docs/design/ui-p0/_build/gallery-preview.png（仅自检用，不是 P0 效果图本体）
import { spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, rmSync, writeFileSync, statSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { tmpdir } from 'node:os';

const here = dirname(fileURLToPath(import.meta.url));
const outDir = resolve(here, '..');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const edge = [
  'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
].find((p) => existsSync(p));
if (!edge) { console.log('未找到 msedge.exe'); process.exit(3); }
const port = 9950 + Math.floor(Math.random() * 40);
const profile = resolve(tmpdir(), 'q1-p0-edge-gallery-' + Date.now());
mkdirSync(profile, { recursive: true });
const child = spawn(edge, [
  '--headless', '--disable-gpu', '--hide-scrollbars', '--no-first-run', '--no-default-browser-check',
  '--remote-debugging-port=' + port, '--user-data-dir=' + profile, '--window-size=1600,1100', 'about:blank',
], { stdio: 'ignore', windowsHide: true });
let cleaned = false;
function cleanup() {
  if (cleaned) return;
  cleaned = true;
  try { child.kill(); } catch { /* 已退出 */ }
  try {
    if (process.platform === 'win32') {
      const leaf = profile.split(/[\\/]/).pop();
      const ps = "Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\" | Where-Object { $_.CommandLine -like '*" + leaf + "*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }";
      spawnSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', ps], { stdio: 'ignore', windowsHide: true });
    }
  } catch { /* 忽略 */ }
  for (let i = 0; i < 12; i++) {
    try {
      rmSync(profile, { recursive: true, force: true });
      break;
    } catch {
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 150);
    }
  }
}
process.on('exit', cleanup);
let ws = null;
try {
  let ver = null;
  for (let i = 0; i < 80 && !ver; i++) {
    try { const r = await fetch('http://127.0.0.1:' + port + '/json/version'); if (r.ok) ver = await r.json(); } catch { /* wait */ }
    if (!ver) await sleep(400);
  }
  if (!ver) throw new Error('Edge 调试端口无响应');
  const targets = await (await fetch('http://127.0.0.1:' + port + '/json/list')).json();
  const page = targets.find((t) => t.type === 'page');
  ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.addEventListener('open', res, { once: true }); ws.addEventListener('error', () => rej(new Error('CDP 连接失败')), { once: true }); });
  let seq = 0; const pending = new Map();
  ws.addEventListener('message', (ev) => { const m = JSON.parse(ev.data); if (m.id && pending.has(m.id)) { const { resolve: ok, reject: bad } = pending.get(m.id); pending.delete(m.id); m.error ? bad(new Error(m.error.message)) : ok(m.result); } });
  const send = (method, params = {}) => new Promise((ok, bad) => { const id = ++seq; pending.set(id, { resolve: ok, reject: bad }); ws.send(JSON.stringify({ id, method, params })); });
  const ev = async (expression) => { const r = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true }); if (r.exceptionDetails) throw new Error('evaluate 异常'); return r.result.value; };
  await send('Page.enable');
  await send('Emulation.setDeviceMetricsOverride', { width: 1600, height: 1100, deviceScaleFactor: 1, mobile: false });
  await send('Page.navigate', { url: pathToFileURL(resolve(outDir, 'gallery.html')).href });
  for (let i = 0; i < 80; i++) { await sleep(200); try { if (await ev('document.readyState') === 'complete') break; } catch { /* wait */ } }
  await sleep(2500);
  const h = await ev('Math.max(document.documentElement.scrollHeight, document.body.scrollHeight)');
  const w = 1600; const fullH = Math.min(Math.ceil(h), 9000);
  await send('Emulation.setDeviceMetricsOverride', { width: w, height: fullH, deviceScaleFactor: 1, mobile: false });
  await sleep(1500);
  const shot = await send('Page.captureScreenshot', { format: 'png', fromSurface: true, captureBeyondViewport: true, clip: { x: 0, y: 0, width: w, height: fullH, scale: 1 } });
  const out = resolve(here, 'gallery-preview.png');
  writeFileSync(out, Buffer.from(shot.data, 'base64'));
  console.log('OK gallery-preview.png ' + w + 'x' + fullH + ' ' + statSync(out).size + 'b');
} catch (e) {
  console.log('gallery 预览失败：' + (e && e.message ? e.message : String(e)));
  process.exitCode = 1;
} finally { try { if (ws) ws.close(); } catch { /* 忽略 */ } cleanup(); }
process.exit(process.exitCode || 0);
