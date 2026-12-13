'use strict';
const { app, BrowserWindow, Menu, ipcMain, shell, session, dialog } = require('electron');
const { spawn } = require('child_process');
const path = require('path');
const fs = require('fs');
const os = require('os');
const net = require('net');
const http = require('http');

const SUPPORT = path.join(os.homedir(), 'Library', 'Application Support', 'Ezhuthu');
const DATA_DIR = path.join(SUPPORT, 'data');
const LOG_FILE = path.join(SUPPORT, 'server.log');
const CONFIG_FILE = path.join(SUPPORT, 'config.json');
const ENV_FILE = path.join(SUPPORT, '.env');
fs.mkdirSync(DATA_DIR, { recursive: true });

function readConfig() { try { return JSON.parse(fs.readFileSync(CONFIG_FILE, 'utf8')); } catch (e) { return {}; } }
function writeConfig(c) { fs.writeFileSync(CONFIG_FILE, JSON.stringify(c, null, 2)); }
function originOf(u) { try { return new URL(u).origin; } catch (e) { return null; } }

// ---- command-line switches (must be set before ready) ----
app.commandLine.appendSwitch('autoplay-policy', 'no-user-gesture-required');
const savedTeacher = readConfig().teacherAddr;
if (savedTeacher) app.commandLine.appendSwitch('unsafely-treat-insecure-origin-as-secure', originOf(savedTeacher) || savedTeacher);

// ---- keys ----
function parseEnv() {
  const out = {};
  let txt = '';
  try { txt = fs.readFileSync(ENV_FILE, 'utf8'); } catch (e) { return out; }
  for (const raw of txt.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith('#')) continue;
    const m = line.replace(/^export\s+/, '').match(/^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$/);
    if (!m) continue;
    let v = m[2].trim();
    if ((v.startsWith('"') && v.endsWith('"')) || (v.startsWith("'") && v.endsWith("'"))) v = v.slice(1, -1);
    out[m[1]] = v;
  }
  return out;
}
const KEYS = parseEnv();
const GROQ_KEY = KEYS.GROQ_API_KEY || '';

// ---- server ----
let child = null, port = 3210, lan = false, serverExited = false;

function resRoot() { return app.isPackaged ? process.resourcesPath : path.join(__dirname, 'build'); }

function portFree(p, host) {
  return new Promise(res => {
    const s = net.createServer();
    s.once('error', () => res(false));
    s.once('listening', () => s.close(() => res(true)));
    s.listen(p, host);
  });
}
async function pickPort() {
  for (let p = 3210; p <= 3219; p++) if (await portFree(p, '0.0.0.0') && await portFree(p, '127.0.0.1')) return p;
  throw new Error('No free port between 3210 and 3219');
}
function httpGet(url, timeout = 1500) {
  return new Promise(resolve => {
    const r = http.get(url, { timeout }, resp => {
      let b = ''; resp.on('data', d => b += d); resp.on('end', () => resolve({ status: resp.statusCode, body: b }));
    });
    r.on('error', () => resolve(null)); r.on('timeout', () => { r.destroy(); resolve(null); });
  });
}
const sleep = ms => new Promise(r => setTimeout(r, ms));

function stopServer() {
  return new Promise(resolve => {
    const c = child; child = null;
    if (!c || c.exitCode !== null) return resolve();
    c.once('exit', () => resolve());
    try { c.kill('SIGTERM'); } catch (e) {}
    setTimeout(() => { try { c.kill('SIGKILL'); } catch (e) {} resolve(); }, 3000);
  });
}

async function startServer() {
  const root = resRoot();
  const py = path.join(root, 'python', 'bin', 'python3');
  const serverDir = path.join(root, 'server');
  fs.mkdirSync(SUPPORT, { recursive: true });
  const logFd = fs.openSync(LOG_FILE, 'a');
  fs.writeSync(logFd, `\n--- start ${new Date().toISOString()} port=${port} lan=${lan} ---\n`);
  serverExited = false;
  const args = ['-m', 'uvicorn', 'app.main:app', '--app-dir', serverDir, '--host', lan ? '0.0.0.0' : '127.0.0.1',
    '--port', String(port), '--no-access-log', '--no-proxy-headers'];
  const env = Object.assign({}, process.env, KEYS, { DATA_DIR, PYTHONDONTWRITEBYTECODE: '1' });
  const c = spawn(py, args, { cwd: serverDir, env, stdio: ['ignore', logFd, logFd] });
  child = c;
  c.on('exit', () => { if (child === c) serverExited = true; });
  c.on('error', e => { try { fs.writeSync(logFd, 'spawn error: ' + e.message + '\n'); } catch (_) {} serverExited = true; });
  const deadline = Date.now() + 30000;
  while (Date.now() < deadline) {
    if (serverExited) return false;
    const r = await httpGet(`http://127.0.0.1:${port}/healthz`);
    if (r && r.status === 200) return true;
    await sleep(200);
  }
  return false;
}

function logTail() {
  try { const t = fs.readFileSync(LOG_FILE, 'utf8'); return t.split('\n').slice(-40).join('\n'); } catch (e) { return '(no log)'; }
}
function showError(msg) {
  const w = new BrowserWindow({ width: 640, height: 480, title: 'Ezhuthu — Error' });
  const esc = s => s.replace(/&/g, '&amp;').replace(/</g, '&lt;');
  w.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent(
    `<body style="font:14px system-ui;padding:20px"><h2>Ezhuthu could not start its server</h2><p>${esc(msg)}</p><pre style="white-space:pre-wrap;background:#f3f0ea;padding:10px;border-radius:8px">${esc(logTail())}</pre></body>`));
}

const base = () => `http://127.0.0.1:${port}`;
const ownOrigins = () => [originOf(base()), originOf(`http://localhost:${port}`), originOf(readConfig().teacherAddr || '')].filter(Boolean);
const isOurs = u => { const o = originOf(u); return !!o && ownOrigins().includes(o); };

// ---- windows ----
let launcher = null;
function prep(win, title) {
  win.on('page-title-updated', e => { e.preventDefault(); win.setTitle(title); });
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (isOurs(url)) {
      const w = appWindow(url, 'Ezhuthu', 1100, 800);
      return { action: 'deny', _: w };
    }
    shell.openExternal(url); return { action: 'deny' };
  });
  win.webContents.on('will-navigate', (e, url) => {
    if (url.startsWith('data:')) return;
    if (!isOurs(url)) { e.preventDefault(); shell.openExternal(url); }
  });
}
function appWindow(url, title, w, h) {
  const win = new BrowserWindow({
    width: w, height: h, title, backgroundColor: '#ffffff',
    webPreferences: { preload: path.join(__dirname, 'student-preload.js'), contextIsolation: false, nodeIntegration: false, sandbox: false,
      additionalArguments: ['--ez-stt=' + (GROQ_KEY ? '1' : '0')] }
  });
  prep(win, title);
  win.loadURL(url);
  return win;
}
const openTeacher = () => appWindow(base() + '/teacher', 'Ezhuthu — Teacher', 1280, 860);
function openStudent() {
  const t = readConfig().teacherAddr;
  const url = t ? t.replace(/\/$/, '') + '/join' : base() + '/exams';
  return appWindow(url, 'Ezhuthu — Student', 1100, 800);
}
function openLauncher() {
  if (launcher && !launcher.isDestroyed()) { launcher.show(); launcher.focus(); return; }
  launcher = new BrowserWindow({
    width: 420, height: 600, resizable: false, maximizable: false, fullscreenable: false, titleBarStyle: 'hiddenInset', title: 'Ezhuthu',
    webPreferences: { preload: path.join(__dirname, 'launcher-preload.js'), contextIsolation: true, nodeIntegration: false, sandbox: true }
  });
  launcher.on('page-title-updated', e => e.preventDefault());
  launcher.webContents.on('will-navigate', e => e.preventDefault());
  launcher.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  launcher.loadFile(path.join(__dirname, 'launcher.html'));
  launcher.on('closed', () => { launcher = null; });
}

// ---- LAN ----
function computeLanUrl() {
  const ifs = os.networkInterfaces();
  for (const name of Object.keys(ifs)) for (const a of ifs[name]) {
    if (a.family !== 'IPv4' || a.internal) continue;
    const ip = a.address;
    const p = ip.split('.').map(Number);
    if (ip.startsWith('192.168.') || p[0] === 10 || (p[0] === 172 && p[1] >= 16 && p[1] <= 31)) return `http://${ip}:${port}`;
  }
  return null;
}
async function getState() {
  let lanUrl = null;
  if (lan) {
    const r = await httpGet(`http://127.0.0.1:${port}/api/config`);
    try { lanUrl = JSON.parse(r.body).lan_url || null; } catch (e) {}
    if (!lanUrl) lanUrl = computeLanUrl();
  }
  return { port, lan, lanUrl, teacherAddr: readConfig().teacherAddr || '', version: app.getVersion() };
}
function normalizeAddr(a) {
  let s = String(a || '').trim();
  if (!s) return null;
  if (!/^https?:\/\//i.test(s)) s = 'http://' + s;
  let u; try { u = new URL(s); } catch (e) { return null; }
  if (!u.port) u.port = '3210';
  return `${u.protocol}//${u.hostname}:${u.port}`;
}

ipcMain.handle('openTeacher', () => { openTeacher(); });
ipcMain.handle('openStudent', () => { openStudent(); });
ipcMain.handle('openData', () => shell.openPath(DATA_DIR));
ipcMain.handle('getState', () => getState());
ipcMain.handle('setLan', async (_e, on) => {
  lan = !!on;
  await stopServer();
  const ok = await startServer();
  if (!ok) { showError('The server did not restart.'); }
  return getState();
});
ipcMain.handle('joinTeacher', (_e, addr) => {
  const n = normalizeAddr(addr);
  if (!n) return { ok: false, error: 'Please type the teacher address, like 192.168.1.20' };
  const c = readConfig(); c.teacherAddr = n; writeConfig(c);
  app.relaunch(); app.exit(0);
  return { ok: true };
});
ipcMain.on('stt-available', e => { e.returnValue = !!GROQ_KEY; });
ipcMain.handle('stt', async (_e, { lang, bytes }) => {
  if (!GROQ_KEY) throw new Error('no key');
  const fd = new FormData();
  fd.append('file', new Blob([Buffer.from(bytes)], { type: 'audio/webm' }), 'audio.webm');
  fd.append('model', 'whisper-large-v3');
  fd.append('language', String(lang || '').toLowerCase().startsWith('ta') ? 'ta' : 'en');
  fd.append('response_format', 'json');
  const r = await fetch('https://api.groq.com/openai/v1/audio/transcriptions', {
    method: 'POST', headers: { Authorization: 'Bearer ' + GROQ_KEY }, body: fd
  });
  if (!r.ok) throw new Error('stt http ' + r.status);
  const j = await r.json();
  return (j.text || '').trim();
});

// ---- menu ----
function buildMenu() {
  const t = [
    { label: 'Ezhuthu', submenu: [{ role: 'about' }, { type: 'separator' }, { role: 'hide' }, { role: 'hideOthers' }, { role: 'unhide' }, { type: 'separator' }, { role: 'quit' }] },
    { label: 'File', submenu: [
      { label: 'New Teacher Window', accelerator: 'CmdOrCtrl+T', click: openTeacher },
      { label: 'New Student Window', accelerator: 'CmdOrCtrl+N', click: openStudent },
      { type: 'separator' },
      { label: 'Open Data Folder', click: () => shell.openPath(DATA_DIR) },
      { label: 'Open in Browser', click: () => {
        const w = BrowserWindow.getFocusedWindow(); const u = w && w.webContents.getURL();
        shell.openExternal(u && /^https?:/.test(u) ? u : base());
      } } ] },
    { label: 'Edit', submenu: ['undo', 'redo', 'separator', 'cut', 'copy', 'paste', 'pasteAndMatchStyle', 'selectAll'].map(r => r === 'separator' ? { type: 'separator' } : { role: r }) },
    { label: 'View', submenu: ['reload', 'forceReload', 'toggleDevTools', 'separator', 'resetZoom', 'zoomIn', 'zoomOut', 'separator', 'togglefullscreen'].map(r => r === 'separator' ? { type: 'separator' } : { role: r }) },
    { role: 'windowMenu' }
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(t));
}

// ---- downloads ----
function uniqueName(dir, name) {
  const ext = path.extname(name), stem = path.basename(name, ext);
  let p = path.join(dir, name), i = 1;
  while (fs.existsSync(p)) p = path.join(dir, `${stem} (${i++})${ext}`);
  return p;
}

app.whenReady().then(async () => {
  app.setName('Ezhuthu');
  buildMenu();
  const allowed = new Set(['media', 'clipboard-read', 'clipboard-sanitized-write']);
  const ses = session.defaultSession;
  ses.setPermissionRequestHandler((wc, perm, cb, details) => cb(allowed.has(perm) && isOurs(details.requestingUrl || wc.getURL())));
  ses.setPermissionCheckHandler((wc, perm, origin) => allowed.has(perm) && isOurs(origin));
  ses.on('will-download', (_e, item) => {
    const dest = uniqueName(app.getPath('downloads'), item.getFilename() || 'download');
    item.setSavePath(dest);
    item.once('done', (_ev, state) => { if (state === 'completed') shell.showItemInFolder(dest); });
  });
  try { port = await pickPort(); } catch (e) { showError(e.message); return; }
  const ok = await startServer();
  if (!ok) { showError('The server did not become ready within 30 seconds.'); return; }
  openLauncher();
  app.on('activate', () => { if (!BrowserWindow.getAllWindows().length) openLauncher(); });
});

app.on('window-all-closed', () => app.quit());
let quitting = false;
app.on('before-quit', () => { if (child && child.exitCode === null) try { child.kill('SIGTERM'); } catch (e) {} });
app.on('will-quit', e => {
  if (quitting) return;
  if (child && child.exitCode === null) {
    e.preventDefault(); quitting = true;
    stopServer().then(() => app.quit());
  }
});
