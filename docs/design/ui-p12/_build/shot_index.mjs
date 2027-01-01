// 可选：把 index.html 整页渲染为 _build/index-preview.png（评审留档；效果图本体仍是 30 张单页 PNG）。
// 依赖：本机 Edge（msedge.exe）+ Node 内置 fetch/WebSocket；不安装任何依赖。
// 用法（仓库根目录）：node docs/design/ui-p12/_build/shot_index.mjs
import { spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const outDir = resolve(here, '..');
const root = resolve(here, '..', '..', '..', '..');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const W = 1600;

const indexHtml = resolve(outDir, 'index.html');
if (!existsSync(indexHtml)) {
  console.log('index.html 不存在（先跑 build_pages.py）');
  process.exit(2);
}
const candidates = [
  'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
  (process.env.LOCALAPPDATA || '') + '\\Microsoft\\Edge\\Application\\msedge.exe',
  'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
];
const edge = candidates.filter((p) => p && existsSync(p))[0];
if (!edge) {
  console.log('未找到 msedge.exe / chrome.exe');
  process.exit(3);
}

const port = 9900 + Math.floor(Math.random() * 300);
const profile = resolve(root, '.cache', 'ui-p12', 'edge-index-' + Date.now() + '-' + Math.floor(Math.random() * 1000));
mkdirSync(profile, { recursive: true });

const child = spawn(
  edge,
  [
    '--headless=new', '--disable-gpu', '--hide-scrollbars', '--no-first-run', '--no-default-browser-check',
    '--disable-extensions', '--remote-debugging-port=' + port, '--user-data-dir=' + profile,
    '--window-size=1600,1000', 'about:blank',
  ],
  { stdio: 'ignore', windowsHide: true },
);

let cleaned = false;
function cleanup() {
  if (cleaned) return;
  cleaned = true;
  try { child.kill(); } catch { /* 已退出 */ }
  try {
    if (process.platform === 'win32') {
      const leaf = profile.split(/[\\/]/).pop();
      const ps = "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*" + leaf + "*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }";
      spawnSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', ps], { stdio: 'ignore', windowsHide: true });
    }
  } catch { /* 忽略 */ }
  for (let i = 0; i < 12; i++) {
    try { rmSync(profile, { recursive: true, force: true }); break; } catch { Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 150); }
  }
}
process.on('exit', cleanup);

async function waitForEndpoint() {
  for (let i = 0; i < 100; i++) {
    try {
      const res = await fetch('http://127.0.0.1:' + port + '/json/version');
      if (res.ok) return await res.json();
    } catch { /* 还没起来 */ }
    await sleep(400);
  }
  throw new Error('Edge 调试端口在 40 秒内没有响应');
}

let code = 0;
let ws = null;
try {
  const version = await waitForEndpoint();
  const targets = await (await fetch('http://127.0.0.1:' + port + '/json/list')).json();
  const page = targets.find((t) => t.type === 'page');
  if (!page) throw new Error('没有可用的页面目标');
  ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((res, rej) => {
    ws.addEventListener('open', res, { once: true });
    ws.addEventListener('error', () => rej(new Error('CDP 连接失败')), { once: true });
  });
  let seq = 0;
  const pending = new Map();
  ws.addEventListener('message', (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.id && pending.has(msg.id)) {
      const { resolve: ok, reject: bad } = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) bad(new Error(msg.error.message)); else ok(msg.result);
    }
  });
  const send = (method, params = {}) => new Promise((ok, bad) => {
    const id = ++seq;
    pending.set(id, { resolve: ok, reject: bad });
    ws.send(JSON.stringify({ id, method, params }));
  });
  const evaluate = async (expression) => {
    const r = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
    if (r.exceptionDetails) throw new Error('evaluate 异常: ' + JSON.stringify(r.exceptionDetails).slice(0, 300));
    return r.result.value;
  };

  await send('Page.enable');
  await send('Runtime.enable');
  await send('Emulation.setDeviceMetricsOverride', { width: W, height: 1000, deviceScaleFactor: 1, mobile: false });
  await send('Page.navigate', { url: pathToFileURL(indexHtml).href });
  let ready = false;
  for (let i = 0; i < 120; i++) {
    await sleep(120);
    try { if ((await evaluate('document.readyState')) === 'complete') { ready = true; break; } } catch { /* 导航中 */ }
  }
  if (!ready) throw new Error('index.html 加载超时');
  try { await evaluate('document.fonts && document.fonts.ready ? document.fonts.ready.then(() => true) : true'); } catch { /* 忽略 */ }
  await sleep(700);
  // 缩略图是 loading="lazy"：先全部改 eager 并滚到底触发加载，再等 30 张都 complete 后才量高度、截图。
  await evaluate('(() => { for (const i of document.images) i.loading = "eager"; window.scrollTo(0, document.documentElement.scrollHeight); return true; })()');
  for (let i = 0; i < 60; i++) {
    await sleep(250);
    const pendingImgs = await evaluate('[...document.images].filter((i) => !i.complete || i.naturalWidth === 0).length');
    if (pendingImgs === 0) break;
  }
  await evaluate('window.scrollTo(0, 0)');
  await sleep(300);
  const info = await evaluate(
    '(() => { const de = document.documentElement; const imgs = [...document.images];' +
    ' return { w: de.scrollWidth, h: Math.max(de.scrollHeight, document.body.scrollHeight), imgs: imgs.length,' +
    ' bad: imgs.filter((i) => !i.complete || i.naturalWidth === 0).map((i) => i.getAttribute("src")) }; })()'
  );
  await send('Emulation.setDeviceMetricsOverride', { width: W, height: info.h, deviceScaleFactor: 1, mobile: false });
  await sleep(500);
  const shot = await send('Page.captureScreenshot', {
    format: 'png', fromSurface: true, captureBeyondViewport: true,
    clip: { x: 0, y: 0, width: W, height: info.h, scale: 1 },
  });
  const pngPath = resolve(here, 'index-preview.png');
  writeFileSync(pngPath, Buffer.from(shot.data, 'base64'));
  console.log(`index preview: ${W}x${info.h} scrollW=${info.w} imgs=${info.imgs} bad=${info.bad.length} bytes=${statSync(pngPath).size}`);
  if (info.bad.length) console.log('  未加载的缩略图: ' + info.bad.join(', '));
} catch (err) {
  console.log('预览截图失败：' + (err && err.message ? err.message : String(err)));
  code = 1;
} finally {
  try { if (ws) ws.close(); } catch { /* 忽略 */ }
  cleanup();
}
process.exit(code);
