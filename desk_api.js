/**
 * 「鲸鲸小书桌」面板在 DSH 宿主上的同源 API。
 *
 * 浏览器层（client.js）不跨域直连本机桌宠服务，而是调用 DSH 自己的
 * /api/whale-desk/* 路由；这些路由仅接受回环请求、只代理固定的桌宠接口。
 * 桌宠服务地址默认 http://127.0.0.1:8793（可用 WHALE_PET_API 覆盖）。
 */
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const PACKAGE_DIR = path.dirname(fileURLToPath(import.meta.url));
const PET_API = String(process.env.WHALE_PET_API || 'http://127.0.0.1:8793').replace(/\/+$/, '');
const ROUTE_BASE = '/api/whale-desk';
const HUB_HASHES = new Set(['', 'overview', 'activity', 'screen', 'modes', 'play', 'diary', 'growth', 'room', 'studio', 'creator', 'pocket']);
const AVATAR_FILE = path.join(PACKAGE_DIR, 'assets', 'web', 'posters', 'giggle.png');
const WEB_ASSETS_DIR = path.join(PACKAGE_DIR, 'assets', 'web');
// 侧栏小书桌「其它房间」只允许代理这些本机桌宠接口（按 HTTP 方法区分）；配对码/密钥/任意本地接口一律不暴露。
const RPC_ROUTES = {
  '/activity': ['GET'],
  '/screen/state': ['GET'],
  '/screen/look': ['POST'],
  '/screen/toggle': ['POST'],
  '/screen/proactive': ['POST'],
  '/screen/ask': ['POST'],
  '/modes/state': ['GET'],
  '/modes/set': ['POST'],
  '/modes/timer': ['POST'],
  '/modes/timer/cancel': ['POST'],
  '/modes/snooze_focus': ['POST'],
  '/minutes/state': ['GET'],
  '/minutes/get': ['GET'],
  '/minutes/start': ['POST'],
  '/minutes/note': ['POST'],
  '/minutes/stop': ['POST'],
  '/play/plans': ['GET'],
  '/play/state': ['GET'],
  '/play/exercise/start': ['POST'],
  '/play/exercise/complete': ['POST'],
  '/play/quiz/start': ['POST'],
  '/play/quiz/answer': ['POST'],
  '/diary/list': ['GET'],
  '/diary/latest': ['GET'],
  '/diary/write': ['POST'],
  '/diary/recall': ['POST'],
  '/diary/weekly': ['POST'],
  '/growth/state': ['GET'],
  '/growth/reflect': ['POST'],
  '/growth/preference': ['POST'],
  '/growth/preference/delete': ['POST'],
  '/growth/skill': ['POST'],
  '/room/state': ['GET'],
  '/room/action': ['POST'],
};
const SLOW_RPC = new Set(['/screen/look', '/screen/ask', '/diary/write', '/diary/weekly', '/growth/reflect', '/minutes/stop', '/play/quiz/start']);

function isLoopback(request) {
  const address = String(request?.socket?.remoteAddress || '');
  return address === '127.0.0.1' || address === '::1' || address === '::ffff:127.0.0.1';
}

function writeJson(response, status, body) {
  const payload = JSON.stringify(body);
  response.writeHead(status, {
    'content-type': 'application/json; charset=utf-8',
    'cache-control': 'no-store',
  });
  response.end(payload);
}

async function readJsonBody(request, limit = 64 * 1024) {
  const chunks = [];
  let size = 0;
  for await (const chunk of request) {
    size += chunk.length;
    if (size > limit) throw new Error('request body too large');
    chunks.push(chunk);
  }
  if (chunks.length === 0) return {};
  try {
    const parsed = JSON.parse(Buffer.concat(chunks).toString('utf8'));
    return parsed && typeof parsed === 'object' ? parsed : {};
  } catch {
    throw new Error('request body is not JSON');
  }
}

async function callPet(pathname, init = {}, timeoutMs = 10000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(PET_API + pathname, { ...init, signal: controller.signal });
    const text = await response.text();
    let data;
    try { data = JSON.parse(text); } catch { data = { ok: false, error: 'bad_pet_response', raw: text.slice(0, 200) }; }
    return { status: response.status, data };
  } finally {
    clearTimeout(timer);
  }
}

function openInBrowser(url) {
  return new Promise((resolve, reject) => {
    let child;
    try {
      if (process.platform === 'win32') {
        // ShellExecute via `start` keeps hash fragments; the URL occupies its own argv slot.
        child = spawn('cmd.exe', ['/d', '/c', 'start', '', url], { detached: true, stdio: 'ignore', windowsHide: true });
      } else {
        child = spawn(process.platform === 'darwin' ? 'open' : 'xdg-open', [url], { detached: true, stdio: 'ignore' });
      }
    } catch (error) {
      reject(error);
      return;
    }
    let settled = false;
    const timer = setTimeout(() => {
      if (settled) return;
      settled = true;
      try { child.unref(); } catch { /* ignore */ }
      resolve();
    }, 1500);
    child.once('error', (error) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      reject(error);
    });
    child.once('spawn', () => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      try { child.unref(); } catch { /* ignore */ }
      resolve();
    });
  });
}

export function buildWhaleDeskRoutes() {
  const guard = (request, response, method) => {
    if (!isLoopback(request)) {
      writeJson(response, 403, { ok: false, error: 'loopback_only' });
      return false;
    }
    if (request.method !== method) {
      writeJson(response, 405, { ok: false, error: 'method_not_allowed' });
      return false;
    }
    return true;
  };
  return [
    {
      kind: 'exact',
      path: `${ROUTE_BASE}/overview`,
      handler: async (request, response) => {
        if (!guard(request, response, 'GET')) return;
        try {
          const result = await callPet('/api/pocket/overview', { headers: { accept: 'application/json' } }, 8000);
          writeJson(response, result.status, result.data);
        } catch (error) {
          writeJson(response, 502, { ok: false, error: 'pet_offline', message: '本机桌宠服务没有响应。' });
        }
      },
    },
    {
      kind: 'exact',
      path: `${ROUTE_BASE}/chat`,
      handler: async (request, response) => {
        if (!guard(request, response, 'POST')) return;
        try {
          const body = await readJsonBody(request);
          const text = String(body?.text || '').trim();
          if (!text) { writeJson(response, 400, { ok: false, error: 'empty_input', message: '想对鲸鲸说什么呢？' }); return; }
          if (text.length > 1000) { writeJson(response, 400, { ok: false, error: 'too_long', message: '一次说太多啦，精简到 1000 字以内好不好～' }); return; }
          const result = await callPet('/api/chat', {
            method: 'POST',
            headers: { 'content-type': 'application/json', accept: 'application/json' },
            body: JSON.stringify({ text }),
          }, 600000);
          writeJson(response, result.status, result.data);
        } catch (error) {
          const offline = error && (error.name === 'AbortError' || error.cause || error.code);
          writeJson(response, offline ? 502 : 400, {
            ok: false,
            error: offline ? 'pet_offline' : 'bad_request',
            message: offline ? '没连上鲸鲸的本地服务。' : String(error?.message || error).slice(0, 160),
          });
        }
      },
    },
    {
      kind: 'exact',
      path: `${ROUTE_BASE}/chat/cancel`,
      handler: async (request, response) => {
        if (!guard(request, response, 'POST')) return;
        try {
          const result = await callPet('/api/chat/cancel', {
            method: 'POST',
            headers: { 'content-type': 'application/json', accept: 'application/json' },
            body: '{}',
          }, 10000);
          writeJson(response, result.status, result.data);
        } catch (error) {
          writeJson(response, 502, { ok: false, error: 'pet_offline', message: '没连上鲸鲸的本地服务，取消请求没有送到。' });
        }
      },
    },
    {
      kind: 'exact',
      path: `${ROUTE_BASE}/proactive/toggle`,
      handler: async (request, response) => {
        if (!guard(request, response, 'POST')) return;
        try {
          const body = await readJsonBody(request);
          if (typeof body?.enabled !== 'boolean') { writeJson(response, 400, { ok: false, error: 'invalid_enabled' }); return; }
          const result = await callPet('/api/proactive/toggle', {
            method: 'POST',
            headers: { 'content-type': 'application/json', accept: 'application/json' },
            body: JSON.stringify({ enabled: body.enabled }),
          }, 12000);
          writeJson(response, result.status, result.data);
        } catch (error) {
          writeJson(response, 502, { ok: false, error: 'pet_offline', message: '没连上鲸鲸的本地服务，设置没有改成。' });
        }
      },
    },
    {
      kind: 'exact',
      path: `${ROUTE_BASE}/proactive/quiet_hours`,
      handler: async (request, response) => {
        if (!guard(request, response, 'POST')) return;
        try {
          const body = await readJsonBody(request);
          if (typeof body?.enabled !== 'boolean') { writeJson(response, 400, { ok: false, error: 'invalid_enabled' }); return; }
          const result = await callPet('/api/proactive/quiet_hours', {
            method: 'POST',
            headers: { 'content-type': 'application/json', accept: 'application/json' },
            body: JSON.stringify({ enabled: body.enabled }),
          }, 12000);
          writeJson(response, result.status, result.data);
        } catch (error) {
          writeJson(response, 502, { ok: false, error: 'pet_offline', message: '没连上鲸鲸的本地服务，设置没有改成。' });
        }
      },
    },
    {
      kind: 'exact',
      path: `${ROUTE_BASE}/task-voice/toggle`,
      handler: async (request, response) => {
        if (!guard(request, response, 'POST')) return;
        try {
          const body = await readJsonBody(request);
          if (typeof body?.enabled !== 'boolean') { writeJson(response, 400, { ok: false, error: 'invalid_enabled' }); return; }
          const result = await callPet('/api/task-voice/toggle', {
            method: 'POST',
            headers: { 'content-type': 'application/json', accept: 'application/json' },
            body: JSON.stringify({ enabled: body.enabled }),
          }, 12000);
          writeJson(response, result.status, result.data);
        } catch (error) {
          writeJson(response, 502, { ok: false, error: 'pet_offline', message: '没连上鲸鲸的本地服务，设置没有改成。' });
        }
      },
    },
    {
      kind: 'exact',
      path: `${ROUTE_BASE}/pet-window`,
      handler: async (request, response) => {
        if (!guard(request, response, 'POST')) return;
        try {
          const body = await readJsonBody(request);
          const action = String(body?.action || '').trim().toLowerCase();
          if (!['show', 'hide', 'open_chat', 'status'].includes(action)) {
            writeJson(response, 400, { ok: false, error: 'invalid_action' });
            return;
          }
          const result = await callPet('/api/host/pet_window', {
            method: 'POST',
            headers: { 'content-type': 'application/json', accept: 'application/json' },
            body: JSON.stringify({ action }),
          }, 10000);
          writeJson(response, result.status, result.data);
        } catch (error) {
          writeJson(response, 502, { ok: false, error: 'pet_offline', message: '桌宠窗口没有响应；她可能没在运行。' });
        }
      },
    },
    {
      kind: 'exact',
      path: `${ROUTE_BASE}/open-external`,
      handler: async (request, response) => {
        if (!guard(request, response, 'POST')) return;
        try {
          const body = await readJsonBody(request);
          const hash = String(body?.hash || '').replace(/^#/, '');
          if (!HUB_HASHES.has(hash)) { writeJson(response, 400, { ok: false, error: 'invalid_hash' }); return; }
          const url = `${PET_API}/hub/${hash ? '#' + hash : ''}`;
          await openInBrowser(url);
          writeJson(response, 200, { ok: true, url });
        } catch (error) {
          writeJson(response, 500, { ok: false, error: 'open_failed', message: String(error?.message || error).slice(0, 160) });
        }
      },
    },
    {
      kind: 'exact',
      path: `${ROUTE_BASE}/avatar`,
      handler: async (request, response) => {
        if (!guard(request, response, 'GET')) return;
        try {
          const image = await fs.promises.readFile(AVATAR_FILE);
          response.writeHead(200, {
            'content-type': 'image/png',
            'content-length': String(image.length),
            'cache-control': 'public, max-age=3600',
            'x-content-type-options': 'nosniff',
          });
          response.end(image);
        } catch {
          writeJson(response, 404, { ok: false, error: 'avatar_missing' });
        }
      },
    },
    {
      kind: 'exact',
      path: `${ROUTE_BASE}/pet`,
      handler: async (request, response) => {
        if (!guard(request, response, 'GET')) return;
        try {
          const url = new URL(request.url ?? '/', 'http://localhost');
          const anim = String(url.searchParams.get('anim') || 'idle_breathe');
          if (!/^[a-z0-9_]{1,40}$/.test(anim)) { writeJson(response, 400, { ok: false, error: 'invalid_anim' }); return; }
          const file = path.join(WEB_ASSETS_DIR, `${anim}.webp`);
          const root = path.resolve(WEB_ASSETS_DIR) + path.sep;
          if (!path.resolve(file).startsWith(root)) { writeJson(response, 400, { ok: false, error: 'invalid_anim' }); return; }
          const image = await fs.promises.readFile(file);
          response.writeHead(200, {
            'content-type': 'image/webp',
            'content-length': String(image.length),
            'cache-control': 'public, max-age=300',
            'x-content-type-options': 'nosniff',
          });
          response.end(image);
        } catch {
          writeJson(response, 404, { ok: false, error: 'pet_anim_missing' });
        }
      },
    },
    {
      kind: 'exact',
      path: `${ROUTE_BASE}/rpc`,
      handler: async (request, response) => {
        if (!guard(request, response, 'POST')) return;
        try {
          const body = await readJsonBody(request);
          const raw = typeof body?.path === 'string' ? body.path : '';
          if (!raw || raw.length > 400 || !raw.startsWith('/')) { writeJson(response, 400, { ok: false, error: 'invalid_path' }); return; }
          let url;
          try { url = new URL('http://local' + raw); } catch { writeJson(response, 400, { ok: false, error: 'invalid_path' }); return; }
          const methods = RPC_ROUTES[url.pathname];
          if (!methods) { writeJson(response, 403, { ok: false, error: 'rpc_not_allowed' }); return; }
          const method = body.method === 'GET' ? 'GET' : 'POST';
          if (!methods.includes(method)) { writeJson(response, 405, { ok: false, error: 'method_not_allowed' }); return; }
          if (method === 'GET' && url.search.length > 800) { writeJson(response, 400, { ok: false, error: 'query_too_long' }); return; }
          const target = '/api' + url.pathname + (method === 'GET' ? url.search : '');
          const payload = body.body && typeof body.body === 'object' && !Array.isArray(body.body) ? body.body : {};
          const init = method === 'GET'
            ? { method: 'GET', headers: { accept: 'application/json' } }
            : { method: 'POST', headers: { 'content-type': 'application/json', accept: 'application/json' }, body: JSON.stringify(payload) };
          const result = await callPet(target, init, SLOW_RPC.has(url.pathname) ? 120000 : 20000);
          writeJson(response, result.status, result.data);
        } catch (error) {
          writeJson(response, 502, { ok: false, error: 'rpc_failed', message: '小书桌暂时没连上本机服务，请稍后再试。' });
        }
      },
    },
  ];
}

/** Mount routes on the optional DSH webserver; stays inactive in headless profiles. */
export function mountWhaleDeskRoutes(ctx) {
  if (!ctx || typeof ctx.inject !== 'function') return;
  const mount = (scope) => scope.effect(() => {
    const disposers = [];
    for (const route of buildWhaleDeskRoutes()) {
      try {
        const handle = scope.webServer.register(route);
        disposers.push(handle);
      } catch (error) {
        try { ctx.logger?.warn?.(`[whale-pet] route ${route.path} failed: ${String(error?.message || error)}`); } catch { /* ignore */ }
      }
    }
    return () => {
      for (const handle of disposers) {
        try {
          if (typeof handle === 'function') handle();
          else if (typeof handle?.dispose === 'function') handle.dispose();
        } catch { /* ignore */ }
      }
    };
  }, 'whale-pet: desk routes');
  try {
    ctx.inject(['webServer'], mount);
  } catch {
    /* headless profile has no webserver */
  }
}
