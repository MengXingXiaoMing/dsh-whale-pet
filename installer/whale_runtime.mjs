/**
 * dsh-whale-pet · 可移植运行层（零依赖）
 *
 * - 开发/自用版：仓库里已有真实的 runtime/ 与 assets/<轨道>/ 时保持原行为（legacy）。
 * - 发布版：插件包目录只读不改；用户数据放在系统用户数据目录（可用 WHALE_PET_HOME 覆盖），
 *   插件目录里的 runtime/ 与缺失的动画素材目录通过目录联接/符号链接指向用户数据目录。
 *   因此 npm / 插件市场 / git 更新替换插件代码时，聊天记录、日记、小屋、配对、配置都不会丢；
 *   更新前配置会先备份并只补新增默认项，绝不覆盖用户已经改过的值。
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

export const INSTALLER_DIR = path.dirname(fileURLToPath(import.meta.url));
export const DEFAULT_PACKAGE_DIR = path.resolve(INSTALLER_DIR, '..');
export const ASSET_CATEGORIES = ['A_core', 'B_session', 'C_interaction', 'D_autonomous', 'E_emotion', 'F_transition', 'G_environment'];
export const STATE_FILE_NAMES = ['state.json', 'environment.json', 'config.json', 'pet.pid', 'pet.heartbeat', 'pet_window_state.json', 'pet_ui.json'];

export function defaultHome() {
  const env = String(process.env.WHALE_PET_HOME || '').trim();
  if (env) return path.resolve(env);
  if (process.platform === 'win32') {
    return path.join(process.env.LOCALAPPDATA || path.join(os.homedir(), 'AppData', 'Local'), 'WhalePet');
  }
  if (process.platform === 'darwin') return path.join(os.homedir(), 'Library', 'Application Support', 'WhalePet');
  return path.join(process.env.XDG_DATA_HOME || path.join(os.homedir(), '.local', 'share'), 'whale-pet');
}

function isPortable(packageDir) {
  const forced = String(process.env.WHALE_PET_PORTABLE || '').trim();
  if (forced === '1' || forced === 'true') return true;
  if (forced === '0' || forced === 'false') return false;
  if (String(process.env.WHALE_PET_HOME || '').trim()) return true;
  const rt = path.join(packageDir, 'runtime');
  try {
    const st = fs.lstatSync(rt);
    if (st.isSymbolicLink()) return true;
    // 真实存在的 runtime/config.json（开发/自用版）：保持旧的便携前行为
    return !fs.existsSync(path.join(rt, 'config.json'));
  } catch {
    return true;
  }
}

export function getLayout(packageDir = DEFAULT_PACKAGE_DIR) {
  const portable = isPortable(packageDir);
  const pkgRuntime = path.join(packageDir, 'runtime');
  if (!portable) {
    return {
      portable: false,
      packageDir,
      homeDir: path.dirname(packageDir),
      runtimeDir: pkgRuntime,
      stateDir: null,
      setupFile: null,
      logsDir: null,
      assetsHome: null,
      configDefaultFile: path.join(packageDir, 'config.default.json'),
    };
  }
  const homeDir = defaultHome();
  return {
    portable: true,
    packageDir,
    homeDir,
    runtimeDir: pkgRuntime,
    homeRuntimeDir: path.join(homeDir, 'runtime'),
    stateDir: path.join(homeDir, 'state'),
    logsDir: path.join(homeDir, 'logs'),
    downloadsDir: path.join(homeDir, 'downloads'),
    venvsDir: path.join(homeDir, 'venvs'),
    setupFile: path.join(homeDir, 'state', 'setup.json'),
    progressFile: path.join(homeDir, 'state', 'progress.json'),
    lockFile: path.join(homeDir, 'state', 'install.lock'),
    assetsHome: path.join(homeDir, 'assets'),
    configDefaultFile: path.join(packageDir, 'config.default.json'),
  };
}

export function readJson(file, fallback = null) {
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''));
  } catch {
    return fallback;
  }
}

function writeJsonAtomic(file, value) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const tmp = `${file}.tmp.${process.pid}.${Date.now()}`;
  fs.writeFileSync(tmp, JSON.stringify(value, null, 2), 'utf8');
  fs.renameSync(tmp, file);
}

function deepMergeMissing(base, extra) {
  const out = { ...base };
  for (const [k, v] of Object.entries(extra || {})) {
    if (v && typeof v === 'object' && !Array.isArray(v)) {
      out[k] = deepMergeMissing(base && typeof base[k] === 'object' && !Array.isArray(base[k]) ? base[k] : {}, v);
    } else if (!(k in out)) {
      out[k] = v;
    }
  }
  return out;
}

function makeDirLink(target, linkPath, type) {
  fs.mkdirSync(path.dirname(linkPath), { recursive: true });
  try {
    fs.symlinkSync(target, linkPath, type);
  } catch (err) {
    // Windows 上目录联接/符号链接可能因权限失败；给出清晰错误，不破坏已有文件
    throw new Error(`无法创建目录链接 ${linkPath} -> ${target}：${err && err.message ? err.message : err}`);
  }
}

/** 在用户数据目录建立可移植布局，并把配置从包内模板种入；只在 portable 模式生效。幂等。 */
export function ensurePortableLayout(packageDir = DEFAULT_PACKAGE_DIR) {
  const layout = getLayout(packageDir);
  if (!layout.portable) return { ...layout, changed: false, errors: [] };
  const errors = [];
  let changed = false;
  for (const d of [layout.homeDir, layout.stateDir, layout.logsDir, layout.downloadsDir, layout.venvsDir, layout.homeRuntimeDir, path.join(layout.homeDir, 'backups')]) {
    try { fs.mkdirSync(d, { recursive: true }); } catch (err) { errors.push(`创建目录失败 ${d}：${err.message}`); }
  }
  // 1) 插件目录 runtime -> 用户数据 runtime
  try {
    let needLink = false;
    let st = null;
    try { st = fs.lstatSync(layout.runtimeDir); } catch { st = null; }
    if (!st) needLink = true;
    else if (st.isSymbolicLink()) {
      // 已是指向旧 home 的链接：更新为当前 home
      let current = '';
      try { current = fs.realpathSync(layout.runtimeDir); } catch { current = ''; }
      if (current.toLowerCase() !== fs.realpathSync(layout.homeRuntimeDir).toLowerCase()) {
        try { fs.unlinkSync(layout.runtimeDir); needLink = true; } catch (err) { errors.push(`runtime 链接仍指向旧目录且无法更新：${err.message}`); }
      }
    } else if (st.isDirectory()) {
      const entries = fs.readdirSync(layout.runtimeDir);
      if (entries.length === 0) {
        try { fs.rmdirSync(layout.runtimeDir); needLink = true; } catch (err) { errors.push(`无法替换空 runtime 目录：${err.message}`); }
      } else if (fs.existsSync(path.join(layout.runtimeDir, 'config.json'))) {
        // 极少见：发布包里意外带了真实 runtime；不用它覆盖用户数据，只警告
        errors.push('插件目录里已有真实 runtime 目录（非便携布局），为保护数据不会自动替换。');
      } else {
        try { fs.rmdirSync(layout.runtimeDir, { recursive: true }); needLink = true; } catch (err) { errors.push(`无法替换空壳 runtime 目录：${err.message}`); }
      }
    }
    if (needLink) {
      makeDirLink(layout.homeRuntimeDir, layout.runtimeDir, process.platform === 'win32' ? 'junction' : 'dir');
      changed = true;
    }
  } catch (err) {
    errors.push(err && err.message ? err.message : String(err));
  }
  // 2) 配置：首次种入 / 更新时只补新增默认项并先备份
  try {
    const cfgFile = path.join(layout.homeRuntimeDir, 'config.json');
    const defFile = path.join(packageDir, 'config.default.json');
    if (!fs.existsSync(cfgFile)) {
      if (fs.existsSync(defFile)) {
        fs.copyFileSync(defFile, cfgFile);
        changed = true;
      } else {
        fs.writeFileSync(cfgFile, '{}\n', 'utf8');
        changed = true;
      }
      writeJsonAtomic(path.join(layout.stateDir, 'config-migration.json'), { schemaVersion: 1, createdAt: new Date().toISOString(), seeded: true });
    } else {
      const existing = readJson(cfgFile, null);
      const defaults = readJson(defFile, null);
      if (existing && typeof existing === 'object' && !Array.isArray(existing) && defaults && typeof defaults === 'object') {
        const merged = deepMergeMissing(existing, defaults);
        if (JSON.stringify(merged) !== JSON.stringify(existing)) {
          const backup = path.join(layout.homeDir, 'backups', `config-before-migrate-${Date.now()}.json`);
          fs.mkdirSync(path.dirname(backup), { recursive: true });
          fs.copyFileSync(cfgFile, backup);
          writeJsonAtomic(cfgFile, merged);
          changed = true;
          writeJsonAtomic(path.join(layout.stateDir, 'config-migration.json'), { schemaVersion: 1, migratedAt: new Date().toISOString(), backup, addedDefaults: true });
        } else {
          if (!fs.existsSync(path.join(layout.stateDir, 'config-migration.json'))) {
            writeJsonAtomic(path.join(layout.stateDir, 'config-migration.json'), { schemaVersion: 1, checkedAt: new Date().toISOString(), seeded: false });
          }
        }
      }
    }
  } catch (err) {
    errors.push(`配置迁移失败：${err && err.message ? err.message : err}`);
  }
  // 3) 素材：已下载到用户目录的动画轨目录，链接到插件 assets/ 下（不覆盖包内已有目录）
  try { linkAssetCategories(layout); } catch (err) { errors.push(`链接动画素材失败：${err && err.message ? err.message : err}`); }
  return { ...layout, changed, errors };
}

export function linkAssetCategories(layout) {
  if (!layout.portable) return [];
  const linked = [];
  for (const cat of ASSET_CATEGORIES) {
    const target = path.join(layout.assetsHome, cat);
    const linkPath = path.join(layout.packageDir, 'assets', cat);
    if (!fs.existsSync(target)) continue;
    let st = null;
    try { st = fs.lstatSync(linkPath); } catch { st = null; }
    if (st && !st.isSymbolicLink()) continue; // 包内自带真实目录（开发版/内置）
    if (st && st.isSymbolicLink()) {
      let current = '';
      try { current = fs.realpathSync(linkPath); } catch { current = ''; }
      const want = fs.realpathSync(target);
      if (current.toLowerCase() === want.toLowerCase()) continue;
      try { fs.unlinkSync(linkPath); } catch { continue; }
    }
    fs.mkdirSync(path.dirname(linkPath), { recursive: true });
    try {
      fs.symlinkSync(target, linkPath, process.platform === 'win32' ? 'junction' : 'dir');
      linked.push(cat);
    } catch {
      // 单条链接失败不致命；就绪检查会指出缺少的素材
    }
  }
  return linked;
}

export function assetsStatus(layout) {
  const out = { ready: false, linked: [], version: null, tracks: 0, frames: 0, reason: '' };
  if (!layout.portable) {
    out.ready = true;
    out.reason = 'legacy';
    out.version = 'bundled';
    return out;
  }
  try {
    const pack = readJson(path.join(layout.assetsHome, '.pack.json'), null);
    const manifest = readJson(path.join(layout.packageDir, 'assets', 'manifest.json'), null);
    const deps = readJson(path.join(layout.packageDir, 'installer', 'dependencies.json'), null) || {};
    const wanted = (deps.githubDependencies || []).find((d) => d && d.id === 'animation-pack') || {};
    if (!pack || !manifest || !Array.isArray(manifest.tracks)) {
      out.reason = '动画素材包尚未安装（首次运行会自动下载，或运行 installer/cli.mjs install）';
      return out;
    }
    if (wanted.sha256 && wanted.sha256 !== 'TO_BE_FILLED' && pack.sha256 !== wanted.sha256) {
      out.reason = `已安装素材包 v${pack.version || '?'} 与当前插件期望的 v${wanted.version || '?'} 不一致，需要更新`;
      return out;
    }
    if (wanted.version && String(pack.version) !== String(wanted.version)) {
      out.reason = `已安装素材包 v${pack.version || '?'} 与当前插件期望的 v${wanted.version} 不一致，需要更新`;
      return out;
    }
    const missingDirs = ASSET_CATEGORIES.filter((c) => !fs.existsSync(path.join(layout.packageDir, 'assets', c)) || !fs.existsSync(path.join(layout.assetsHome, c)));
    if (missingDirs.length) {
      out.reason = `动画素材目录缺失：${missingDirs.join(', ')}`;
      return out;
    }
    if (!fs.existsSync(path.join(layout.packageDir, 'assets', 'A_core', 'idle_breathe'))) {
      out.reason = '动画素材目录缺少待机轨（可能未完成链接）';
      return out;
    }
    out.ready = true;
    out.version = pack.version || '';
    out.tracks = Number(pack.tracks || manifest.tracks.length || 0);
    out.frames = Number(pack.frames || ((manifest.spec || {}).totalFrames || 0));
    out.sha256Prefix = String(pack.sha256 || '').slice(0, 12);
    return out;
  } catch (err) {
    out.reason = `检查素材时出错：${err && err.message ? err.message : err}`;
    return out;
  }
}

function readSetup(layout) {
  if (!layout.portable) return null;
  const st = readJson(layout.setupFile, null);
  return st && typeof st === 'object' ? st : null;
}

export function runtimeStatus(packageDir = DEFAULT_PACKAGE_DIR) {
  const layout = getLayout(packageDir);
  const setup = readSetup(layout);
  const active = setup && setup.active && typeof setup.active === 'object' ? setup.active : null;
  const assets = assetsStatus(layout);
  const pythonOk = layout.portable ? Boolean(active && active.verified && active.venvPython && fs.existsSync(active.venvPython)) : fs.existsSync(layout.packageDir);
  const progress = layout.portable ? readJson(layout.progressFile, null) : null;
  const lastError = setup && setup.lastError ? setup.lastError : null;
  return { layout, setup, active, assets, pythonOk, ready: Boolean(pythonOk && assets.ready), progress, lastError };
}

function sitePackagesFor(layout, active) {
  if (!layout.portable || !active) return '';
  const venvDir = String(active.venvDir || '');
  if (!venvDir) return '';
  const win = path.join(venvDir, 'Lib', 'site-packages');
  if (fs.existsSync(win)) return win;
  try {
    const lib = path.join(venvDir, 'lib');
    for (const name of fs.readdirSync(lib)) {
      const p = path.join(lib, name, 'site-packages');
      if (fs.existsSync(p)) return p;
    }
  } catch { /* ignore */ }
  return '';
}

export function pythonInfo(packageDir = DEFAULT_PACKAGE_DIR) {
  const layout = getLayout(packageDir);
  if (!layout.portable) {
    return { portable: false, python: '', pythonw: '', pythonEnv: {}, ready: true, reason: 'legacy' };
  }
  const st = runtimeStatus(packageDir);
  if (!st.pythonOk) {
    return { portable: true, python: '', pythonw: '', pythonEnv: {}, ready: false, reason: !st.active ? '运行环境尚未安装（首次运行会自动安装，或运行 installer/cli.mjs install）' : '当前运行环境的 Python 解释器不存在，请运行修复/重新安装' };
  }
  const active = st.active;
  let base = String(active.basePython || '');
  if (!base || !fs.existsSync(base)) base = String(active.venvPython);
  const site = sitePackagesFor(layout, active);
  const env = { VIRTUAL_ENV: String(active.venvDir || '') };
  if (site) env.PYTHONPATH = site + (process.env.PYTHONPATH ? path.delimiter + process.env.PYTHONPATH : '');
  let pythonw = base;
  if (process.platform === 'win32') {
    const w = path.join(path.dirname(base), 'pythonw.exe');
    if (fs.existsSync(w)) pythonw = w;
  }
  return { portable: true, python: base, pythonw, pythonEnv: env, ready: true, reason: '', venvPython: String(active.venvPython), sitePackages: site, venvId: String(active.venvId || '') };
}

export function portableAssetManifestStatus(packageDir = DEFAULT_PACKAGE_DIR) {
  const layout = getLayout(packageDir);
  const assets = assetsStatus(layout);
  return { portable: layout.portable, homeDir: layout.homeDir, assets };
}

/** 启动后台自动安装（仅便携模式、尚未就绪、且允许自动安装时）。返回 {started, reason}。 */
export function maybeAutoSetup(packageDir = DEFAULT_PACKAGE_DIR, opts = {}) {
  const layout = getLayout(packageDir);
  if (!layout.portable) return { started: false, reason: 'legacy' };
  try { ensurePortableLayout(packageDir); } catch { /* 状态文件会记录 */ }
  if (String(process.env.WHALE_PET_AUTO_SETUP || '') === '0') return { started: false, reason: 'disabled' };
  const st = runtimeStatus(packageDir);
  if (st.ready) return { started: false, reason: 'ready' };
  try {
    fs.mkdirSync(layout.stateDir, { recursive: true });
    if (fs.existsSync(layout.lockFile)) {
      const age = Date.now() - fs.statSync(layout.lockFile).mtimeMs;
      if (age < 3600 * 1000) return { started: false, reason: 'already-installing' };
    }
    const err = readJson(path.join(layout.stateDir, 'last-error.json'), null);
    if (err && err.at && Date.now() - Date.parse(err.at) < 10 * 60 * 1000 && !opts.force) {
      return { started: false, reason: 'recent-error' };
    }
    const marker = path.join(layout.stateDir, 'auto-setup.json');
    const last = readJson(marker, null);
    if (last && last.at && Date.now() - Number(last.at) < 60 * 1000 && !opts.force) return { started: false, reason: 'recently-started' };
    const cli = path.join(packageDir, 'installer', 'cli.mjs');
    if (!fs.existsSync(cli)) return { started: false, reason: 'cli-missing' };
    const logFile = path.join(layout.logsDir, `auto-setup-${new Date().toISOString().replace(/[:.]/g, '-')}.log`);
    fs.mkdirSync(layout.logsDir, { recursive: true });
    const out = fs.openSync(logFile, 'a');
    const env = { ...process.env, ELECTRON_RUN_AS_NODE: '1', WHALE_PET_HOME: layout.homeDir };
    const child = spawn(process.execPath, [cli, 'install', '--auto'], { cwd: packageDir, env, detached: true, stdio: ['ignore', out, out], windowsHide: true });
    child.on('error', () => {});
    child.unref();
    writeJsonAtomic(marker, { at: Date.now(), pid: child.pid || null, logFile, statusAtStart: st.ready });
    return { started: true, logFile };
  } catch (err) {
    return { started: false, reason: `spawn-failed: ${err && err.message ? err.message : err}` };
  }
}

export function writeAutoSetupMarker(layout, info) {
  try { writeJsonAtomic(path.join(layout.stateDir, 'auto-setup.json'), info); } catch { /* ignore */ }
}
