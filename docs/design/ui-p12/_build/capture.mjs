// P1/P2 效果图截图 + 自检（docs/design/ui-p12/_build/capture.mjs）
// 依赖：本机 Edge（msedge.exe）+ Node 内置 fetch/WebSocket；不安装任何依赖。
// 用法（仓库根目录）：node docs/design/ui-p12/_build/capture.mjs [m10 d09 mobile-m12 desktop-d17 ...]
//   不带参数 = 截图 manifest（_build/pages.json）里的全部页面；带参数 = 只截匹配的页（id / key / num 均可）。
// 输出：docs/design/ui-p12/<prefix>-<key>.png 与 _build/report.json（部分截图时与旧 report 合并）。
import { spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync, statSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const outDir = resolve(here, '..');
const root = resolve(here, '..', '..', '..', '..');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const manifest = JSON.parse(readFileSync(resolve(here, 'pages.json'), 'utf-8'));
const args = process.argv.slice(2).filter((a) => !a.startsWith('--')).map((a) => a.toLowerCase());
const pages = args.length
  ? manifest.filter((p) => args.some((a) => p.id.toLowerCase() === a || p.key.toLowerCase() === a || p.num.toLowerCase() === a || p.id.toLowerCase().endsWith('-' + a)))
  : manifest;
if (!pages.length) {
  console.log('没有匹配的页面；manifest 共 ' + manifest.length + ' 页');
  process.exit(2);
}
const missing = pages.filter((p) => !existsSync(resolve(outDir, p.file)));
if (missing.length) {
  console.log('HTML 不存在（先跑 build_pages.py）：' + missing.map((p) => p.file).join(', '));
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

const port = 9500 + Math.floor(Math.random() * 400);
// Edge 临时 profile 放 .cache/ui-p12（gitignored，本地产物），不写进交付目录；cleanup 按唯一 profile 名结束整组无头进程。
const profile = resolve(root, '.cache', 'ui-p12', 'edge-profile-' + Date.now() + '-' + Math.floor(Math.random() * 1000));
mkdirSync(profile, { recursive: true });

const child = spawn(
  edge,
  [
    '--headless=new',
    '--disable-gpu',
    '--hide-scrollbars',
    '--no-first-run',
    '--no-default-browser-check',
    '--disable-extensions',
    '--force-device-scale-factor=2',
    '--remote-debugging-port=' + port,
    '--user-data-dir=' + profile,
    '--window-size=1440,900',
    'about:blank',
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
    try {
      rmSync(profile, { recursive: true, force: true });
      break;
    } catch {
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 150);
    }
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

const CHECK = `(() => {
  const vw = window.innerWidth, vh = window.innerHeight;
  const de = document.documentElement;
  const res = { vw, vh, docScrollW: de.scrollWidth, docScrollH: de.scrollHeight, bodyScrollW: document.body.scrollWidth, bodyScrollH: document.body.scrollHeight, overflow: [], clipped: [], grids: [] };
  const desc = (el) => el.tagName.toLowerCase() + (typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\\s+/).join('.') : '');
  for (const el of document.querySelectorAll('body *')) {
    const cs = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    if (r.width <= 0.5 || r.height <= 0.5 || cs.display === 'none' || cs.visibility === 'hidden') continue;
    if (el.namespaceURI === 'http://www.w3.org/2000/svg' && el.tagName.toLowerCase() !== 'svg') continue;
    const txt = (el.textContent || '').trim().replace(/\\s+/g, ' ').slice(0, 26);
    if (r.right > vw + 0.6 || r.bottom > vh + 0.6 || r.left < -0.6 || r.top < -0.6) {
      res.overflow.push({ el: desc(el), l: Math.round(r.left), t: Math.round(r.top), r: Math.round(r.right), b: Math.round(r.bottom), txt });
    }
    const oy = cs.overflowY, ox = cs.overflowX;
    const sy = el.scrollHeight, cy = el.clientHeight, sx = el.scrollWidth, cx = el.clientWidth;
    if (el.tagName !== 'svg' && (sy > cy + 1.5 || sx > cx + 1.5)) {
      if (['hidden','clip','auto','scroll'].includes(oy) || ['hidden','clip','auto','scroll'].includes(ox)) {
        res.clipped.push({ el: desc(el), sh: sy, ch: cy, sw: sx, cw: cx, oy, ox, txt });
      }
    }
  }
  for (const el of document.querySelectorAll('body div')) {
    const cs = getComputedStyle(el);
    if (cs.display === 'grid') {
      const r = el.getBoundingClientRect();
      res.grids.push({ cls: (el.className || '') + '', t: Math.round(r.top), h: Math.round(r.height), kids: [...el.children].map((c) => Math.round(c.getBoundingClientRect().height)) });
    }
  }
  return res;
})()`;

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

  const reportRows = [];
  for (const p of pages) {
    const htmlPath = resolve(outDir, p.file);
    const pngPath = resolve(outDir, p.png);
    await send('Emulation.setDeviceMetricsOverride', {
      width: p.w, height: p.h, deviceScaleFactor: 2, mobile: false,
      screenWidth: p.w, screenHeight: p.h,
    });
    await send('Page.navigate', { url: pathToFileURL(htmlPath).href });
    let ready = false;
    for (let i = 0; i < 120; i++) {
      await sleep(120);
      try {
        const st = await evaluate('document.readyState');
        if (st === 'complete') { ready = true; break; }
      } catch { /* 导航中 */ }
    }
    if (!ready) throw new Error('页面加载超时: ' + p.file);
    try { await evaluate('document.fonts && document.fonts.ready ? document.fonts.ready.then(() => true) : true'); } catch { /* 忽略 */ }
    await sleep(450);

    const check = await evaluate(CHECK);
    const shot = await send('Page.captureScreenshot', {
      format: 'png', fromSurface: true, captureBeyondViewport: false,
      clip: { x: 0, y: 0, width: p.w, height: p.h, scale: 1 },
    });
    writeFileSync(pngPath, Buffer.from(shot.data, 'base64'));
    const size = statSync(pngPath).size;
    const row = { id: p.id, file: p.file, png: p.png, logical: p.w + 'x' + p.h, scale: 2, bytes: size, check };
    reportRows.push(row);
    const issues = [...check.clipped.map((x) => ({ ...x, type: 'clipped' })), ...check.overflow.map((x) => ({ ...x, type: 'overflow' }))];
    console.log(
      `${issues.length ? '[CHECK]' : '[ok]   '} ${p.id}  ${p.w * 2}x${p.h * 2}  ${size}b  doc=${check.docScrollW}x${check.docScrollH}  clipped=${check.clipped.length} overflow=${check.overflow.length}`
    );
    for (const g of (check.grids || [])) console.log(`         grid .${g.cls} top=${g.t} h=${g.h} kids=[${g.kids.join(', ')}]`);
    for (const it of issues.slice(0, 12)) {
      if (it.type === 'clipped') console.log(`         clipped  <${it.el}> sh=${it.sh}/ch=${it.ch} sw=${it.sw}/cw=${it.cw} oy=${it.oy} ox=${it.ox}  «${it.txt}»`);
      else console.log(`         overflow <${it.el}> rect=(${it.l},${it.t})-(${it.r},${it.b})  «${it.txt}»`);
    }
  }
  // 合并报告：按 manifest 顺序输出
  const reportPath = resolve(here, 'report.json');
  let old = [];
  try { old = JSON.parse(readFileSync(reportPath, 'utf-8')).pages || []; } catch { old = []; }
  const byId = new Map(old.map((r) => [r.id, r]));
  for (const r of reportRows) byId.set(r.id, r);
  const merged = manifest.map((p) => byId.get(p.id)).filter(Boolean);
  writeFileSync(reportPath, JSON.stringify({ at: new Date().toISOString(), browser: version.Browser, pages: merged }, null, 1), 'utf-8');
  console.log('report:', reportPath, '| captured:', reportRows.length, '| in report:', merged.length, '/', manifest.length);
} catch (err) {
  console.log('截图失败：' + (err && err.message ? err.message : String(err)));
  code = 1;
} finally {
  try { if (ws) ws.close(); } catch { /* 忽略 */ }
  cleanup();
}
process.exit(code);
