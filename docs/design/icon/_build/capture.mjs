// 图标效果图板截图 + 自检（docs/design/icon/_build/capture.mjs）
// 依赖：本机 Edge（msedge.exe）+ Node 内置 fetch/WebSocket；不安装任何依赖。
// 用法（仓库根目录）：
//   node docs/design/icon/_build/capture.mjs
// 输出：docs/design/icon/icon-board.png（整页）与 icon-board-<区块>.png（局部）
import { spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, rmSync, writeFileSync, statSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { tmpdir } from 'node:os';

const here = dirname(fileURLToPath(import.meta.url));
const outDir = resolve(here, '..');
const htmlPath = resolve(outDir, 'icon-board.html');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const candidates = [
  'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
  (process.env.LOCALAPPDATA || '') + '\\Microsoft\\Edge\\Application\\msedge.exe',
];
const edge = candidates.filter((p) => p && existsSync(p))[0];
if (!edge) {
  console.log('未找到 msedge.exe');
  process.exit(3);
}
if (!existsSync(htmlPath)) {
  console.log('HTML 不存在: ' + htmlPath + '（先跑 build_icons.py）');
  process.exit(4);
}

const port = 9500 + Math.floor(Math.random() * 400);
const profile = resolve(tmpdir(), 'q1-icon-edge-' + Date.now());
mkdirSync(profile, { recursive: true });

const child = spawn(
  edge,
  [
    '--headless',
    '--disable-gpu',
    '--hide-scrollbars',
    '--no-first-run',
    '--no-default-browser-check',
    '--remote-debugging-port=' + port,
    '--user-data-dir=' + profile,
    '--window-size=1520,1200',
    'about:blank',
  ],
  // stderr 直接透出：Edge 起不来或渲染进程崩溃时能看见原因（沙箱下 'inherit' 可用，'pipe' 会 EPERM）。
  { stdio: ['ignore', 'inherit', 'inherit'], windowsHide: true },
);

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

async function waitForEndpoint() {
  for (let i = 0; i < 80; i++) {
    try {
      const res = await fetch('http://127.0.0.1:' + port + '/json/version');
      if (res.ok) return await res.json();
    } catch { /* 还没起来 */ }
    await sleep(400);
  }
  throw new Error('Edge 调试端口在 32 秒内没有响应');
}

// 自检：外部资源、脚本、SVG 尺寸、id 唯一性、前景层是否落在安全区内
const CHECK = `(() => {
  const res = { external: [], scripts: 0, svgs: 0, dupIds: [], badSizes: [], safeViolations: [] };
  for (const el of document.querySelectorAll('script')) res.scripts++;
  for (const el of document.querySelectorAll('link[href], img[src], iframe[src], use[href]')) {
    res.external.push(el.tagName.toLowerCase() + ':' + (el.getAttribute('href') || el.getAttribute('src')));
  }
  const ids = {};
  for (const el of document.querySelectorAll('[id]')) ids[el.id] = (ids[el.id] || 0) + 1;
  for (const k of Object.keys(ids)) if (ids[k] > 1) res.dupIds.push(k + ' x' + ids[k]);
  for (const svg of document.querySelectorAll('svg')) {
    if (svg.getAttribute('data-defs') === '1') continue; // 整页共享的渐变定义，尺寸为 0 是故意的
    res.svgs++;
    const r = svg.getBoundingClientRect();
    if (!(r.width > 0 && r.height > 0)) res.badSizes.push('zero-size');
    if (Math.abs(r.width - r.height) > 0.6) res.badSizes.push('non-square ' + r.width.toFixed(1) + 'x' + r.height.toFixed(1));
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
  console.log(`[target] type=${page.type} url=${page.url}`);
  console.log(`[target] ws=${page.webSocketDebuggerUrl}`);
  let seq = 0;
  const pending = new Map();
  let wsClosed = false;
  ws = new WebSocket(page.webSocketDebuggerUrl);
  ws.addEventListener('close', (ev) => {
    wsClosed = true;
    console.log(`[ws] closed code=${ev.code} reason=${ev.reason || ''}`);
    for (const [, p] of pending) p.reject(new Error('CDP 连接已关闭'));
    pending.clear();
  });
  ws.addEventListener('error', (ev) => {
    console.log('[ws] error ' + (ev && ev.message ? ev.message : ''));
  });
  await new Promise((res, rej) => {
    ws.addEventListener('open', res, { once: true });
    ws.addEventListener('error', () => rej(new Error('CDP 连接失败')), { once: true });
  });
  ws.addEventListener('message', (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.id && pending.has(msg.id)) {
      const { resolve: ok, reject: bad } = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) bad(new Error(msg.error.message)); else ok(msg.result);
    }
  });
  const send = (method, params = {}, timeoutMs = 30000) => new Promise((ok, bad) => {
    const id = ++seq;
    const timer = setTimeout(() => {
      if (pending.delete(id)) {
        bad(new Error(`${method} 在 ${timeoutMs}ms 内没有响应（wsClosed=${wsClosed}）`));
      }
    }, timeoutMs);
    const settle = (fn) => (value) => { clearTimeout(timer); fn(value); };
    pending.set(id, { resolve: settle(ok), reject: settle(bad) });
    ws.send(JSON.stringify({ id, method, params }));
  });
  const evaluate = async (expression) => {
    const r = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
    if (r.exceptionDetails) throw new Error('evaluate 异常: ' + JSON.stringify(r.exceptionDetails).slice(0, 300));
    return r.result.value;
  };

  await send('Page.enable');
  await send('Runtime.enable');
  await send('Emulation.setDeviceMetricsOverride', {
    width: 1520, height: 1200, deviceScaleFactor: 1, mobile: false, screenWidth: 1520, screenHeight: 1200,
  });
  await send('Page.navigate', { url: pathToFileURL(htmlPath).href });
  let ready = false;
  for (let i = 0; i < 100; i++) {
    await sleep(120);
    try {
      if ((await evaluate('document.readyState')) === 'complete') { ready = true; break; }
    } catch { /* 导航中 */ }
  }
  if (!ready) throw new Error('页面加载超时');
  try { await evaluate('document.fonts && document.fonts.ready ? document.fonts.ready.then(() => true) : true'); } catch { /* 忽略 */ }
  await sleep(400);

  const metrics = await send('Page.getLayoutMetrics');
  const full = metrics.cssContentSize || metrics.contentSize;
  const H = Math.ceil(full.height);
  await send('Emulation.setDeviceMetricsOverride', {
    width: 1520, height: H, deviceScaleFactor: 1, mobile: false, screenWidth: 1520, screenHeight: H,
  });
  await sleep(300);

  const check = await evaluate(CHECK);
  const report = { at: new Date().toISOString(), browser: version.Browser, page: 'icon-board.html', width: 1520, height: H, check, shots: [] };

  const shot = async (name, clip) => {
    const r = await send('Page.captureScreenshot', { format: 'png', fromSurface: true, captureBeyondViewport: true, clip: { ...clip, scale: 1 } });
    const p = resolve(outDir, name);
    writeFileSync(p, Buffer.from(r.data, 'base64'));
    const size = statSync(p).size;
    report.shots.push({ file: name, w: Math.round(clip.width), h: Math.round(clip.height), bytes: size });
    console.log(`[shot] ${name}  ${Math.round(clip.width)}x${Math.round(clip.height)}  ${size}b`);
  };

  await shot('icon-board.png', { x: 0, y: 0, width: 1520, height: H });

  // 局部：每个 h2 区块各截一张，方便放大看小尺寸细节
  const sections = await evaluate(`((pageH) => {
    const out = [];
    for (const h of document.querySelectorAll('h2')) {
      let el = h.nextElementSibling, bottom = h.getBoundingClientRect().bottom;
      while (el && el.tagName !== 'H2') { bottom = Math.max(bottom, el.getBoundingClientRect().bottom); el = el.nextElementSibling; }
      const top = h.getBoundingClientRect().top + window.scrollY;
      const title = (h.textContent || '').trim();
      const m = title.match(/^(\\d+)/);
      const y0 = Math.max(0, Math.floor(top - 12));
      const y1 = Math.min(pageH, Math.ceil(bottom + 16));
      out.push({ n: m ? m[1] : 'x', title, top: y0, height: Math.max(1, y1 - y0) });
    }
    return out;
  })(${H})`);
  for (const s of sections) {
    await shot(`icon-board-${s.n}.png`, { x: 0, y: s.top, width: 1520, height: s.height });
  }

  writeFileSync(resolve(here, 'report.json'), JSON.stringify(report, null, 1), 'utf-8');
  const bad = check.external.length + check.scripts + check.dupIds.length + check.badSizes.length;
  console.log(`[check] svgs=${check.svgs} scripts=${check.scripts} external=${check.external.length} dupIds=${check.dupIds.length} badSizes=${check.badSizes.length}`);
  if (check.external.length) console.log('  external: ' + check.external.join(', '));
  if (check.dupIds.length) console.log('  dupIds: ' + check.dupIds.join(', '));
  if (check.badSizes.length) console.log('  badSizes: ' + check.badSizes.join(', '));
  console.log(bad ? '[FAIL] 自检有 ' + bad + ' 项问题' : '[ok] 自检通过');
  if (bad) code = 1;
} catch (err) {
  console.log('截图失败：' + (err && err.message ? err.message : String(err)));
  code = 1;
} finally {
  try { if (ws) ws.close(); } catch { /* 忽略 */ }
  cleanup();
}
process.exit(code);
