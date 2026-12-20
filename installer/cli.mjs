#!/usr/bin/env node
/**
 * dsh-whale-pet 自检 / 安装 / 回滚命令行（零 npm 依赖）
 *   node installer/cli.mjs doctor [--json] [--offline]
 *   node installer/cli.mjs install [--with-voice] [--no-assets] [--auto]
 *   node installer/cli.mjs status [--json]
 *   node installer/cli.mjs repair
 *   node installer/cli.mjs rollback
 *   node installer/cli.mjs verify [--json]
 *   node installer/cli.mjs config-info
 */
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { getLayout, ensurePortableLayout, runtimeStatus, assetsStatus, readJson, pythonInfo } from './whale_runtime.mjs';

const INSTALLER_DIR = path.dirname(fileURLToPath(import.meta.url));
const PACKAGE_DIR = path.resolve(INSTALLER_DIR, '..');
const SETUP_PY = path.join(PACKAGE_DIR, 'tools', 'whale_setup.py');
const argv = process.argv.slice(2);
const cmd = argv[0] || 'status';
const flags = new Set(argv.slice(1).filter((a) => a.startsWith('--')));
const has = (f) => flags.has(f);

function loadManifest() {
  return readJson(path.join(PACKAGE_DIR, 'installer', 'dependencies.json'), {}) || {};
}
function pkg() {
  return readJson(path.join(PACKAGE_DIR, 'package.json'), {}) || {};
}

function envVersion(input) {
  const m = /^(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?/.exec(String(input || '').trim());
  if (!m) return null;
  return { major: +m[1], minor: +m[2], patch: +m[3], pre: m[4] || '' };
}

/** 判断 DSH 版本是否在包声明的 engines.dsh 范围内（仅支持本包使用的简单比较符）。 */
export function dshVersionSatisfies(version, range) {
  const v = envVersion(version);
  if (!v) return { ok: false, reason: 'unknown-version' };
  // engines.dsh = ">=0.2.2-rc.3 <0.4.0-0"
  const parts = String(range || '').trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return { ok: true, reason: 'no-range' };
  const cmp = (a, b) => {
    for (const k of ['major', 'minor', 'patch']) if (a[k] !== b[k]) return a[k] < b[k] ? -1 : 1;
    if (a.pre === b.pre) return 0;
    if (!a.pre) return 1;
    if (!b.pre) return -1;
    return a.pre < b.pre ? -1 : a.pre > b.pre ? 1 : 0;
  };
  for (const part of parts) {
    const m = /^(>=|<=|>|<|=)?(.+)$/.exec(part);
    if (!m) continue;
    const op = m[1] || '=';
    const t = envVersion(m[2]);
    if (!t) continue;
    const c = cmp(v, t);
    if (op === '>=' && c < 0) return { ok: false, reason: `< ${m[2]}` };
    if (op === '>' && c <= 0) return { ok: false, reason: `<= ${m[2]}` };
    if (op === '<=' && c > 0) return { ok: false, reason: `> ${m[2]}` };
    if (op === '<' && c >= 0) return { ok: false, reason: `>= ${m[2]}` };
    if (op === '=' && c !== 0) return { ok: false, reason: `!= ${m[2]}` };
  }
  return { ok: true, reason: '' };
}

function pythonVersionOf(exe, prefixArgs = []) {
  try {
    const r = spawnSync(exe, [...prefixArgs, '-c', 'import sys,json; print(json.dumps({"v": sys.version.split()[0], "exe": sys.executable, "ver": list(sys.version_info[:3])}))'], { encoding: 'utf8', timeout: 8000, windowsHide: true });
    if (r.status !== 0) return null;
    const line = String(r.stdout || '').trim().split(/\r?\n/).filter(Boolean).pop();
    const d = JSON.parse(line);
    if (!d || !Array.isArray(d.ver)) return null;
    const ok = (d.ver[0] > 3 || (d.ver[0] === 3 && d.ver[1] >= 10)) && (d.ver[0] < 3 || (d.ver[0] === 3 && d.ver[1] < 14));
    return { version: d.v, exe: d.exe || exe, ok };
  } catch {
    return null;
  }
}

export function findSystemPython() {
  const tried = [];
  const add = (exe, args = []) => {
    if (!exe) return null;
    tried.push(exe + (args.length ? ' ' + args.join(' ') : ''));
    const r = pythonVersionOf(exe, args);
    return r ? { ...r, command: exe, prefixArgs: args, tried } : null;
  };
  const env = String(process.env.WHALE_PYTHON_FOR_SETUP || process.env.WHALE_PET_BASE_PYTHON || '').trim();
  if (env) {
    const r = add(env, []);
    if (r) return r;
  }
  if (process.platform === 'win32') {
    const r = add('py', ['-3']);
    if (r) return r;
  }
  for (const name of process.platform === 'win32' ? ['python', 'python3'] : ['python3', 'python']) {
    const r = add(name, []);
    if (r) return r;
  }
  // 常见安装位置兜底（只读检查，不修改系统）
  const guesses = process.platform === 'win32'
    ? [path.join(process.env.LOCALAPPDATA || '', 'Programs', 'Python', 'Python311', 'python.exe'), path.join(process.env.LOCALAPPDATA || '', 'Programs', 'Python', 'Python312', 'python.exe'), 'C:\\Python311\\python.exe', 'C:\\Python312\\python.exe']
    : process.platform === 'darwin' ? ['/opt/homebrew/bin/python3', '/usr/local/bin/python3', '/usr/bin/python3'] : ['/usr/bin/python3', '/usr/local/bin/python3'];
  for (const g of guesses) {
    if (g && fs.existsSync(g)) {
      const r = add(g, []);
      if (r) return r;
    }
  }
  return { missing: true, tried };
}

function jsChecks(manifest) {
  const checks = [];
  const add = (id, label, status, detail, fix = '', required = true) => checks.push({ id, label, status, detail, fix, required });
  const nodeMajor = Number(process.versions.node.split('.')[0]);
  add('node', 'Node.js 版本', nodeMajor >= 20 ? 'ok' : 'fail', `v${process.versions.node}（${process.execPath}）`, '需要 Node.js 20 或更新版本。');
  const engines = (pkg().dsh && pkg().dsh.engines) || {};
  const dshDeclared = engines.dsh || '';
  const dshCurrent = String(process.env.WHALE_DSH_VERSION || process.env.DSH_VERSION || '').trim();
  if (dshCurrent) {
    const sat = dshVersionSatisfies(dshCurrent, dshDeclared);
    add('dsh', 'DSH 宿主版本', sat.ok ? 'ok' : 'fail', `当前 ${dshCurrent}，插件声明 ${dshDeclared}` + (sat.ok ? '' : `（不满足 ${sat.reason}）`), '请更新 DSH 或安装与本机 DSH 兼容的插件版本；不要用忽略 engines 的强制安装。');
  } else {
    add('dsh', 'DSH 宿主版本', 'ok', `插件声明 ${dshDeclared || '未声明'}；由 DSH / 插件市场按 engines.dsh 校验（当前命令行环境未提供 DSH_VERSION）`);
  }
  // 包完整性
  const requiredFiles = ['index.js', 'pet_app.py', 'config.default.json', 'tools/pet_chat_server.py', 'bridge/server.py', 'hub/index.html', 'pocket/index.html', 'assets/manifest.json', 'assets/web/index.json', 'installer/dependencies.json', 'installer/cli.mjs'];
  const missing = requiredFiles.filter((f) => !fs.existsSync(path.join(PACKAGE_DIR, f)));
  add('package', '插件包完整性', missing.length ? 'fail' : 'ok', missing.length ? `缺少：${missing.join(', ')}` : `v${pkg().version || '?'} 核心文件齐全`, '请重新安装插件包，不要手工删改包内文件。');
  // 核心依赖链接/说明
  const gh = manifest.githubDependencies || [];
  const asset = gh.find((d) => d.id === 'animation-pack');
  if (asset) {
    const pinned = typeof asset.sha256 === 'string' && /^[0-9a-f]{64}$/.test(asset.sha256) && Number(asset.size) > 0;
    add('asset-manifest', '动画素材包来源固定', pinned ? 'ok' : 'warn', pinned ? `GitHub Release v${asset.version} · ${(asset.size / 1048576).toFixed(0)} MB · SHA-256 已固定` : '清单里的 SHA-256/大小尚未固定（开发版）；发布版必须固定后才能自动下载', pinned ? '' : '使用正式 Release 版本；开发版可手动放好素材或运行构建脚本重新打包。', false);
  }
  try {
    const layout = getLayout(PACKAGE_DIR);
    add('layout', '数据目录模式', 'ok', layout.portable ? `可移植模式：用户数据保存在 ${layout.homeDir}（与插件代码分离，更新不丢）` : `开发/自用模式：${path.join(PACKAGE_DIR, 'runtime')}`);
  } catch (err) {
    add('layout', '数据目录模式', 'fail', String(err && err.message ? err.message : err));
  }
  return checks;
}

function runPythonSetup(args, { inherit = false, timeoutMs = 0 } = {}) {
  const py = findSystemPython();
  const layout = getLayout(PACKAGE_DIR);
  if (py.missing) return { code: 2, json: null, missing: true, tried: py.tried };
  const env = { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8', WHALE_PET_HOME: layout.portable ? layout.homeDir : (process.env.WHALE_PET_HOME || '') };
  delete env.WHALE_PYTHON_FOR_SETUP;
  const r = spawnSync(py.exe, [SETUP_PY, ...args], { cwd: PACKAGE_DIR, env, encoding: inherit ? undefined : 'utf8', stdio: inherit ? 'inherit' : 'pipe', timeout: timeoutMs || undefined, windowsHide: true });
  let json = null;
  if (!inherit) {
    const text = `${r.stdout || ''}\n${r.stderr || ''}`.trim();
    try { json = JSON.parse(text); } catch { json = null; }
    return { code: typeof r.status === 'number' ? r.status : 1, json, text, py };
  }
  return { code: typeof r.status === 'number' ? r.status : 1, py };
}

function humanPreflight(pyRes) {
  if (pyRes.missing) {
    console.log('✗ 没有找到可用的 Python 3.10–3.13：请先安装 Python（推荐 python.org 的 3.11 或 3.12，勾选 Add to PATH），再运行 doctor。');
    console.log(`  已尝试：${(pyRes.tried || []).join(', ')}`);
    return;
  }
  const res = pyRes.json;
  if (!res) {
    console.log('✗ Python 自检没有返回可解析结果：');
    console.log(String(pyRes.text || '').slice(-1200));
    return;
  }
  const icon = { ok: '✓', warn: '!', fail: '✗' };
  console.log(`[Python 自检] Python ${res.python} · 数据目录 ${res.home}`);
  for (const c of res.checks || []) {
    console.log(`  ${icon[c.status] || '-'} ${c.label}：${c.detail}`);
    if (c.status !== 'ok' && c.fix) console.log(`      → ${c.fix}`);
  }
}

function cmdDoctor() {
  const manifest = loadManifest();
  const layout = getLayout(PACKAGE_DIR);
  if (layout.portable) {
    try { ensurePortableLayout(PACKAGE_DIR); } catch { /* 错误会在 status 中显示 */ }
  }
  const checks = jsChecks(manifest);
  const py = findSystemPython();
  let pyRes;
  if (py.missing) {
    checks.push({ id: 'python-found', label: '系统 Python 3.10–3.13', status: 'fail', detail: `未找到（尝试：${py.tried.join(', ')}）`, fix: '安装 Python 3.10–3.13（推荐 3.11/3.12，勾选 Add to PATH）后重试。', required: true });
  } else {
    const args = ['preflight', '--json', '--no-assets'];
    if (has('--with-voice')) args.push('--with-voice');
    if (manifest.githubDependencies && manifest.githubDependencies.length && !has('--no-assets') && /^[0-9a-f]{64}$/.test(String((manifest.githubDependencies.find((d) => d.id === 'animation-pack') || {}).sha256 || '')) && Number((manifest.githubDependencies.find((d) => d.id === 'animation-pack') || {}).size) > 0) args.splice(args.indexOf('--no-assets'), 1);
    if (!has('--offline')) args.push('--check-network');
    pyRes = runPythonSetup(args, { timeoutMs: 60000 });
    checks.push({ id: 'python-found', label: '系统 Python 3.10–3.13', status: 'ok', detail: `${py.version}（${py.exe}）` });
    if (pyRes.json && Array.isArray(pyRes.json.checks)) checks.push(...pyRes.json.checks);
    else checks.push({ id: 'python-preflight', label: 'Python 自检', status: 'fail', detail: String(pyRes.text || '无输出').slice(-300), required: true });
  }
  const st = runtimeStatus(PACKAGE_DIR);
  const installedDetail = !st.layout.portable
    ? '开发/自用模式：直接使用当前仓库的 Python 环境与随包素材，不需要单独安装'
    : st.ready ? `已安装 ${st.active.venvId}，素材包 v${st.assets.version}` : '尚未安装完成（首次运行插件会自动安装；也可以手动运行 node installer/cli.mjs install）';
  checks.push({ id: 'installed', label: '运行环境安装状态', status: st.ready ? 'ok' : 'warn', detail: installedDetail, fix: '运行 `node installer/cli.mjs install`（或对鲸鲸说“运行 whale_selfcheck 安装”）。', required: false });
  if (st.progress) checks.push({ id: 'progress', label: '最近进度', status: 'ok', detail: `[${st.progress.phase}] ${st.progress.percent}% ${st.progress.message}` });
  if (st.lastError) checks.push({ id: 'last-error', label: '上次错误', status: 'warn', detail: String(st.lastError.message || '').slice(0, 300), required: false });
  const manifestForAsset = manifest.githubDependencies || [];
  if (manifestForAsset.length) {
    const a = assetsStatus(st.layout);
    checks.push({ id: 'assets', label: '动画素材包', status: a.ready ? 'ok' : 'warn', detail: a.ready ? `v${a.version} · ${a.tracks} 轨 / ${a.frames} 帧` : a.reason, fix: '运行 `node installer/cli.mjs install` 下载并校验素材包。', required: false });
  }
  const fails = checks.filter((c) => c.status === 'fail' && c.required !== false);
  const warns = checks.filter((c) => c.status === 'warn');
  const out = { ok: fails.length === 0, ready: st.ready, packageVersion: pkg().version, node: process.versions.node, platform: process.platform, home: st.layout.homeDir, portable: st.layout.portable, checks, warnings: warns.length, failed: fails.length };
  if (has('--json')) {
    console.log(JSON.stringify(out, null, 2));
  } else {
    const icon = { ok: '✓', warn: '!', fail: '✗' };
    console.log(`鲸鲸自检 · dsh-whale-pet v${out.packageVersion || '?'} · Node ${process.versions.node} · ${out.portable ? '可移植模式' : '开发模式'}`);
    console.log(`数据目录：${out.home}`);
    for (const c of checks) {
      console.log(`  ${icon[c.status] || '-'} ${c.label}：${c.detail}`);
      if (c.status !== 'ok' && c.fix) console.log(`      → ${c.fix}`);
    }
    console.log(`结论：${fails.length ? `✗ ${fails.length} 项必须先解决，不会硬装。` : st.ready ? '✓ 环境和素材已就绪，可以用啦。' : '✓ 环境满足要求，但还没安装完成 → 运行 `node installer/cli.mjs install`。'}`);
    if (warns.length) console.log(`提醒：${warns.length} 项警告（不阻止核心使用）。`);
  }
  return fails.length ? 2 : 0;
}

function cmdInstall() {
  const layout = getLayout(PACKAGE_DIR);
  if (!layout.portable) {
    console.log('当前是开发/自用版（插件目录里已有真实 runtime/），不需要迁移运行环境。发布版会自动使用可移植数据目录。');
    return 0;
  }
  const py = findSystemPython();
  if (py.missing) {
    console.log('✗ 没有找到 Python 3.10–3.13，无法安装独立运行环境。不会去修改系统 Python；请先安装 Python 3.11 或 3.12。');
    console.log(`  已尝试：${py.tried.join(', ')}`);
    return 2;
  }
  try { ensurePortableLayout(PACKAGE_DIR); } catch (err) { console.log(`准备数据目录时出错：${err && err.message ? err.message : err}`); }
  const args = ['install'];
  if (has('--with-voice')) args.push('--with-voice');
  if (has('--no-assets')) args.push('--no-assets');
  if (has('--auto')) args.push('--auto');
  console.log(`→ 使用 Python ${py.version}：先自检，通过后在 ${layout.homeDir} 内安装独立环境（不会改动系统 Python 或旧版本）。`);
  const r = runPythonSetup(args, { inherit: true });
  try { ensurePortableLayout(PACKAGE_DIR); } catch { /* ignore */ }
  if (r.code !== 0) {
    console.log('安装没有完成（已保留上一版与用户数据）。可以运行 `node installer/cli.mjs doctor` 查看具体原因。');
    return r.code || 1;
  }
  const st = runtimeStatus(PACKAGE_DIR);
  if (st.ready) {
    console.log(`✓ 安装完成：环境 ${st.active.venvId}，动画素材包 v${st.assets.version}（${st.assets.tracks} 轨 / ${st.assets.frames} 帧）。`);
    if (!has('--auto')) console.log('重新加载鲸鲸插件（或重启 DSH）后，桌宠和小书桌就会启动；数据与代码分开保存，以后更新不会丢。');
    return 0;
  }
  console.log(`! 核心环境已安装（${st.active ? st.active.venvId : '?'}），但尚未全部就绪：${st.assets.reason || st.pythonOk ? '' : 'Python 环境未就绪'}`);
  return 1;
}

function cmdStatus() {
  const manifest = loadManifest();
  const layout0 = getLayout(PACKAGE_DIR);
  if (layout0.portable) {
    try { ensurePortableLayout(PACKAGE_DIR); } catch { /* 状态输出里会显示错误 */ }
  }
  const st = runtimeStatus(PACKAGE_DIR);
  const out = { ready: st.ready, portable: st.layout.portable, home: st.layout.homeDir, packageVersion: pkg().version, active: st.active ? { venvId: st.active.venvId, pythonVersion: st.active.pythonVersion, extras: st.active.extras || [], packages: st.active.packages || {} } : null, previous: st.setup && st.setup.previous ? { venvId: st.setup.previous.venvId } : null, assets: st.assets, progress: st.progress, lastError: st.lastError };
  if (has('--json')) { console.log(JSON.stringify(out, null, 2)); return st.ready ? 0 : 1; }
  console.log(`鲸鲸运行环境：${st.ready ? '✓ 就绪' : '未就绪'}（${st.layout.portable ? '可移植模式' : '开发/自用模式'}）`);
  console.log(`  数据目录：${st.layout.homeDir}`);
  if (st.active) console.log(`  运行环境：${st.active.venvId} · Python ${st.active.pythonVersion} · 额外组件：${(st.active.extras || []).join(', ') || '无'} · 已装包 ${Object.keys(st.active.packages || {}).length} 个`);
  else if (!st.layout.portable) console.log(`  运行环境：当前开发/自用 Python 环境（${pythonInfo(PACKAGE_DIR).python || '未知'}）`);
  console.log(`  动画素材：${st.assets.ready ? `✓ ${st.layout.portable ? 'v' + st.assets.version + ' · ' + st.assets.tracks + ' 轨 / ' + st.assets.frames + ' 帧' : '随仓库自带'}` : `✗ ${st.assets.reason}`}`);
  if (st.progress) console.log(`  最近进度：[${st.progress.phase}] ${st.progress.percent}% · ${st.progress.message}`);
  if (st.lastError) console.log(`  上次错误：${String(st.lastError.message || '').slice(0, 240)}`);
  return st.ready ? 0 : 1;
}

function cmdSimple(pyCmd) {
  const py = findSystemPython();
  if (py.missing) { console.log('✗ 没有找到可用的 Python 3.10–3.13。'); return 2; }
  const r = runPythonSetup([pyCmd, ...argv.slice(1).filter((a) => a === '--json')], { inherit: true });
  try { ensurePortableLayout(PACKAGE_DIR); } catch { /* ignore */ }
  return r.code || 0;
}

function cmdRepair() {
  const st = runtimeStatus(PACKAGE_DIR);
  const wasVoice = Boolean(st.active && (st.active.extras || []).includes('voice'));
  const args = ['install'];
  if (wasVoice || has('--with-voice')) args.push('--with-voice');
  if (has('--no-assets')) args.push('--no-assets');
  const py = findSystemPython();
  if (py.missing) { console.log('✗ 没有找到 Python 3.10–3.13，无法修复运行环境。'); return 2; }
  console.log(`正在修复/重装鲸鲸运行环境（保留用户数据；${wasVoice ? '包含' : '不包含'}语音可选组件）…`);
  const r = runPythonSetup(args, { inherit: true, timeoutMs: 0 });
  try { ensurePortableLayout(PACKAGE_DIR); } catch { /* ignore */ }
  return r.code || 0;
}

function cmdConfigInfo() {
  const m = loadManifest();
  console.log(`鲸鲸依赖与来源清单（${m.homepage || ''}）`);
  console.log('核心 Python 依赖（安装到用户目录独立 venv，不改系统 Python）：');
  for (const r of (m.python && m.python.core) || []) console.log(`  - ${r.name}${r.spec || ''}：${r.why || ''}\n      PyPI: ${r.source || ''}\n      上游 GitHub: ${r.upstream || ''}`);
  for (const [name, arr] of Object.entries((m.python && m.python.extras) || {})) {
    console.log(`可选扩展 [${name}]：`);
    for (const r of arr || []) console.log(`  - ${r.name}${r.spec || ''}：${r.why || ''}\n      PyPI: ${r.source || ''}\n      上游 GitHub: ${r.upstream || ''}`);
  }
  console.log('GitHub Release 依赖：');
  for (const d of m.githubDependencies || []) console.log(`  - ${d.id} v${d.version}：${d.url}\n      大小 ${d.size} 字节，SHA-256 ${d.sha256}`);
  console.log('安全与隐私说明：');
  for (const line of [...((m.python && m.python.optionalNotes) || []), ...(m.cleanup || [])]) console.log('  - ' + line);
  return 0;
}

let code = 0;
try {
  if (cmd === 'doctor') code = cmdDoctor();
  else if (cmd === 'install') code = cmdInstall();
  else if (cmd === 'repair') code = cmdRepair();
  else if (cmd === 'status') code = cmdStatus();
  else if (cmd === 'verify') code = cmdSimple('verify');
  else if (cmd === 'rollback') code = cmdSimple('rollback');
  else if (cmd === 'config-info') code = cmdConfigInfo();
  else {
    console.log('用法：node installer/cli.mjs <doctor|install|status|repair|rollback|verify|config-info> [选项]');
    code = cmd === 'help' || cmd === '--help' || cmd === '-h' ? 0 : 2;
  }
} catch (err) {
  console.error(`命令失败：${err && err.stack ? err.stack : err}`);
  code = 1;
}
process.exit(code);
