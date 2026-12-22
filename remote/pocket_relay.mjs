#!/usr/bin/env node
/**
 * 口袋鲸鲸 · 自建 HTTPS 中转（纯 Node 内置模块，零依赖）
 *
 * - 家里电脑主动 POST /api/agent/register + /api/agent/poll 长轮询拉取手机请求，不需要家庭公网 IP/端口映射；
 * - 手机 PWA 用同一个高熵配对码（只存在家里电脑与手机浏览器本地）调用 /api/phone/*；
 * - 中转只在内存里短暂保存已加密传输的请求队列与回包（最长 90 秒），不写盘、不打印聊天内容/配对码；
 * - 配对码从不放在 URL 查询参数里；请求体大小、路径名、频率都有限制；真正的内容白名单由家里电脑二次校验。
 */
import http from 'node:http';
import crypto from 'node:crypto';

const PORT = Number(process.env.POCKET_RELAY_PORT || 8790);
const HOST = process.env.POCKET_RELAY_HOST || '127.0.0.1';
const MAX_BODY = 600 * 1024;
const HOME_ONLINE_MS = 25_000;
const REQUEST_TTL_MS = 90_000;
const MAX_QUEUE = 80;
const ALLOWED_PHONE_PATHS = new Set([
  '/api/pocket/ping',
  '/api/pocket/overview',
  '/api/pocket/chat',
  '/api/pocket/mode',
  '/api/pocket/timer',
  '/api/pocket/room',
  '/api/pocket/play',
  '/api/pocket/diary',
  '/api/pocket/growth',
  '/api/pocket/creator',
  '/api/pocket/events',
  '/api/pocket/messages',
  '/api/pocket/proactive',
  '/api/pocket/task-voice',
]);
const CODE_ALPHABET_RE = /^[A-Z2-9]{24}$/;

/** room -> { room, secretHash, lastSeen, registeredAt, queue: [], requests: Map, replies: Map } */
const rooms = new Map();
/** ip -> { windowStart, count } */
const rate = new Map();
/** ip -> { windowStart, failures } */
const failures = new Map();

function sha256(text) {
  return crypto.createHash('sha256').update(String(text), 'utf8').digest('hex');
}
function normalizeCode(code) {
  return String(code || '').toUpperCase().replace(/[^A-Z2-9]/g, '');
}
function roomForCode(code) {
  return sha256(normalizeCode(code)).slice(0, 20);
}
function send(res, status, obj) {
  const body = JSON.stringify(obj);
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
    'Content-Length': Buffer.byteLength(body),
    'X-Content-Type-Options': 'nosniff',
  });
  res.end(body);
}
function readJson(req) {
  return new Promise((resolve, reject) => {
    let size = 0;
    const chunks = [];
    req.on('data', (chunk) => {
      size += chunk.length;
      if (size > MAX_BODY) {
        reject(Object.assign(new Error('too_large'), { code: 413 }));
        req.destroy();
        return;
      }
      chunks.push(chunk);
    });
    req.on('end', () => {
      if (!chunks.length) { resolve({}); return; }
      try {
        const obj = JSON.parse(Buffer.concat(chunks).toString('utf8'));
        resolve(obj && typeof obj === 'object' && !Array.isArray(obj) ? obj : {});
      } catch {
        reject(Object.assign(new Error('bad_json'), { code: 400 }));
      }
    });
    req.on('error', (err) => reject(err));
  });
}
function checkRate(ip) {
  const now = Date.now();
  const entry = rate.get(ip);
  if (!entry || now - entry.windowStart > 10_000) {
    rate.set(ip, { windowStart: now, count: 1 });
    return true;
  }
  entry.count += 1;
  return entry.count <= 360;
}
function noteFailure(ip) {
  const now = Date.now();
  const entry = failures.get(ip);
  if (!entry || now - entry.windowStart > 300_000) {
    failures.set(ip, { windowStart: now, failures: 1 });
    return;
  }
  entry.failures += 1;
}
function isBlocked(ip) {
  const entry = failures.get(ip);
  if (!entry) return false;
  if (Date.now() - entry.windowStart > 300_000) { failures.delete(ip); return false; }
  return entry.failures >= 30;
}
function getAgentRoom(body) {
  const code = normalizeCode(body.code);
  const roomId = String(body.room || '');
  if (!CODE_ALPHABET_RE.test(code) || roomForCode(code) !== roomId) return null;
  const entry = rooms.get(roomId);
  if (!entry || entry.secretHash !== sha256(code)) return null;
  return entry;
}
function getPhoneRoom(codeRaw) {
  const code = normalizeCode(codeRaw);
  if (!CODE_ALPHABET_RE.test(code)) return null;
  const entry = rooms.get(roomForCode(code));
  if (!entry || entry.secretHash !== sha256(code)) return null;
  return entry;
}
function pruneRoom(entry) {
  const now = Date.now();
  for (const [id, meta] of entry.requests) {
    if (now - meta.ts > REQUEST_TTL_MS) entry.requests.delete(id);
  }
  for (const [id, rep] of entry.replies) {
    if (now > rep.expiresAt) entry.replies.delete(id);
  }
  entry.queue = entry.queue.filter((item) => now - item.ts <= REQUEST_TTL_MS);
  // 最多保留 80 条回包，超过丢最旧的
  if (entry.replies.size > 80) {
    const ids = [...entry.replies.keys()].slice(0, entry.replies.size - 80);
    for (const id of ids) entry.replies.delete(id);
  }
}
function cleanRooms() {
  const now = Date.now();
  for (const [roomId, entry] of rooms) {
    pruneRoom(entry);
    if (now - entry.lastSeen > 24 * 3600 * 1000 && entry.queue.length === 0 && entry.replies.size === 0) {
      rooms.delete(roomId);
    }
  }
}
setInterval(cleanRooms, 30_000).unref?.();

async function handle(req, res) {
  const ip = (req.socket && req.socket.remoteAddress) || 'unknown';
  const url = new URL(req.url || '/', 'http://relay.local');
  const path = url.pathname;
  if (req.method === 'GET' && path === '/api/health') {
    const now = Date.now();
    let online = 0;
    for (const entry of rooms.values()) if (now - entry.lastSeen <= HOME_ONLINE_MS) online += 1;
    send(res, 200, { ok: true, service: 'whale-pocket-relay', rooms: rooms.size, homeOnline: online, now });
    return;
  }
  if (req.method !== 'POST') {
    send(res, 404, { ok: false, error: 'not_found' });
    return;
  }
  if (!checkRate(ip)) { send(res, 429, { ok: false, error: 'rate_limited', message: '请求太频繁啦，请稍等一下～' }); return; }
  if (isBlocked(ip)) { send(res, 429, { ok: false, error: 'too_many_failures', message: '配对码错误次数太多啦，请稍后再试～' }); return; }
  let body;
  try {
    body = await readJson(req);
  } catch (err) {
    send(res, err && err.code === 413 ? 413 : 400, { ok: false, error: err && err.code === 413 ? 'too_large' : 'bad_json' });
    return;
  }
  const now = Date.now();

  // ------------------------------------------------------------- home agent API
  if (path === '/api/agent/register') {
    const code = normalizeCode(body.code);
    const roomId = String(body.room || '');
    if (!CODE_ALPHABET_RE.test(code) || roomForCode(code) !== roomId || body.room !== body.room.toLowerCase()) {
      noteFailure(ip);
      send(res, 401, { ok: false, error: 'invalid_pairing' });
      return;
    }
    let entry = rooms.get(roomId);
    if (!entry) {
      entry = { room: roomId, secretHash: sha256(code), lastSeen: now, registeredAt: now, queue: [], requests: new Map(), replies: new Map() };
      rooms.set(roomId, entry);
    } else {
      entry.secretHash = sha256(code);
      entry.lastSeen = now;
      entry.registeredAt = now;
    }
    pruneRoom(entry);
    send(res, 200, { ok: true, room: roomId, registeredAt: entry.registeredAt, serverTime: now });
    return;
  }
  if (path === '/api/agent/poll' || path === '/api/agent/reply') {
    const entry = getAgentRoom(body);
    if (!entry) {
      noteFailure(ip);
      send(res, 401, { ok: false, error: 'invalid_pairing_or_room' });
      return;
    }
    entry.lastSeen = now;
    pruneRoom(entry);
    if (path === '/api/agent/poll') {
      const requests = entry.queue.splice(0, entry.queue.length);
      send(res, 200, { ok: true, requests, serverTime: now });
      return;
    }
    const id = String(body.id || '').slice(0, 64);
    if (!id) { send(res, 400, { ok: false, error: 'missing_id' }); return; }
    const status = Number.isInteger(body.status) ? body.status : 200;
    const replyBody = body.body && typeof body.body === 'object' ? body.body : { ok: false, error: 'empty_reply' };
    entry.replies.set(id, { status, body: replyBody, expiresAt: now + REQUEST_TTL_MS });
    entry.requests.delete(id);
    send(res, 200, { ok: true, serverTime: now });
    return;
  }

  // --------------------------------------------------------------- phone API
  if (path === '/api/phone/ping' || path === '/api/phone/request' || path === '/api/phone/result') {
    const entry = getPhoneRoom(body.code);
    if (!entry) {
      noteFailure(ip);
      // 对手机始终用同一模糊错误，避免探测配对码是否存在
      send(res, 200, { ok: false, error: 'home_offline', message: '鲸鲸的电脑不在线，或配对码已经更新啦。请在电脑上打开「口袋鲸鲸」配对页重新获取链接～' });
      return;
    }
    if (path === '/api/phone/ping') {
      const homeOnline = now - entry.lastSeen <= HOME_ONLINE_MS;
      send(res, 200, { ok: true, homeOnline, serverTime: now });
      return;
    }
    if (path === '/api/phone/request') {
      if (now - entry.lastSeen > HOME_ONLINE_MS) {
        send(res, 200, { ok: false, error: 'home_offline', message: '鲸鲸的电脑现在离线（或口袋连接未开启），等一下再呼叫她吧～' });
        return;
      }
      const method = String(body.method || 'GET').toUpperCase();
      const reqPath = String(body.path || '').split('?')[0].replace(/\/+$/, '');
      if (!['GET', 'POST'].includes(method) || !ALLOWED_PHONE_PATHS.has(reqPath)) {
        send(res, 403, { ok: false, error: 'forbidden_path', message: '这个操作不能从手机远程访问哦～' });
        return;
      }
      if (entry.queue.length >= MAX_QUEUE) {
        send(res, 429, { ok: false, error: 'too_busy', message: '鲸鲸同时收到的请求有点多，请稍等几秒再试～' });
        return;
      }
      const requestBody = body.body && typeof body.body === 'object' && !Array.isArray(body.body) ? body.body : {};
      if (Buffer.byteLength(JSON.stringify(requestBody)) > 400 * 1024) {
        send(res, 413, { ok: false, error: 'too_large', message: '发送的内容太大啦，精简一点再试吧～' });
        return;
      }
      const id = crypto.randomBytes(12).toString('hex');
      entry.queue.push({ id, method, path: reqPath, body: requestBody, ts: now });
      entry.requests.set(id, { ts: now });
      send(res, 200, { ok: true, requestId: id, serverTime: now });
      return;
    }
    // result
    const id = String(body.requestId || '').slice(0, 64);
    const rep = entry.replies.get(id);
    if (rep) {
      entry.replies.delete(id);
      entry.requests.delete(id);
      send(res, 200, { ok: true, pending: false, status: rep.status, body: rep.body, serverTime: now });
      return;
    }
    const meta = entry.requests.get(id);
    if (!meta) {
      send(res, 200, { ok: false, error: 'unknown_request', message: '请求已过期或不存在，请重新发送～' });
      return;
    }
    if (now - meta.ts > REQUEST_TTL_MS) {
      entry.requests.delete(id);
      send(res, 200, { ok: false, error: 'timeout', message: '鲸鲸想得太久啦，这次请求超时了，请再试一次～' });
      return;
    }
    send(res, 200, { ok: true, pending: true, serverTime: now });
    return;
  }
  send(res, 404, { ok: false, error: 'not_found' });
}

const server = http.createServer((req, res) => {
  handle(req, res).catch((err) => {
    console.error('[whale-pocket-relay] error:', err && err.message ? err.message : String(err));
    try { if (!res.headersSent) send(res, 500, { ok: false, error: 'relay_error' }); else res.end(); } catch { /* ignore */ }
  });
});
server.requestTimeout = 30_000;
server.headersTimeout = 35_000;
server.keepAliveTimeout = 20_000;
server.listen(PORT, HOST, () => {
  console.log(`[whale-pocket-relay] listening on http://${HOST}:${PORT}`);
});
