/* 口袋鲸鲸 Service Worker：只缓存应用外壳和少量动画素材，绝不缓存 /api/ 或配对码。
 * v9：设置新增「DSH 任务完成语音播报」独立开关（仍遵守主动交互/夜间安静）。
 * v8：新增「夜间自动安静」时段开关；延续自建 HTTPS 中转文案、主动交互开关与 HTML/JS/CSS/manifest“网络优先、离线回退缓存”。
 * v7：中转文案改为使用者自建 HTTPS 中转；
 * v6：新增“主动交互”开关 UI；
 * 图片/动画素材走缓存优先；预缓存强制绕过 HTTP 缓存（cache: 'reload'）。
 */
const CACHE = 'whale-pocket-shell-v9';
const CORE = [
  './', './index.html', './style.css?v=9', './app.js?v=9', './manifest.webmanifest?v=9',
  './icons/icon-192.png', './icons/icon-512.png', './icons/maskable-512.png', './icons/apple-touch-icon.png', './icons/favicon.png',
  './assets/idle_breathe.webp', './assets/wave_hello.webp', './assets/happy.webp', './assets/giggle.webp', './assets/sleep_breathe.webp',
  './assets/stretch.webp', './assets/dance_spin.webp', './assets/jump_high.webp', './assets/yawn.webp', './assets/proud.webp', './assets/sleepy.webp', './assets/celebrate.webp'
];
const NETWORK_FIRST_RE = /(?:^|\/)(?:index\.html|app\.js|style\.css|manifest\.webmanifest|sw\.js)$/;
self.addEventListener('install', (event) => {
  event.waitUntil((async () => {
    try {
      const cache = await caches.open(CACHE);
      await Promise.all(CORE.map(async (url) => {
        try {
          const req = new Request(url, { cache: 'reload' });
          const res = await fetch(req);
          if (res && res.ok) await cache.put(url, res.clone());
        } catch (e) { /* 单个素材失败不阻塞整体安装，离线时用到再从缓存/网络取 */ }
      }));
    } catch (e) {}
    await self.skipWaiting();
  })());
});
self.addEventListener('activate', (event) => {
  event.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  // 绝不让 Service Worker 碰中转 API 或配对数据
  if (url.pathname.includes('/api/')) return;
  const isShell = req.mode === 'navigate' || NETWORK_FIRST_RE.test(url.pathname);
  if (isShell) {
    // 页面/外壳资源：优先拿最新的（no-cache 校验），成功就顺便更新缓存；断网再回退缓存
    event.respondWith((async () => {
      try {
        const res = await fetch(req, { cache: 'no-cache' });
        if (res && res.ok && res.type === 'basic') {
          try {
            const cache = await caches.open(CACHE);
            await cache.put(req, res.clone());
            if (req.mode === 'navigate') await cache.put('./index.html', res.clone());
          } catch (e) {}
        }
        return res;
      } catch (e) {
        const cached = await caches.match(req, { ignoreSearch: true });
        if (cached) return cached;
        if (req.mode === 'navigate') {
          const home = await caches.match('./index.html');
          if (home) return home;
        }
        return Response.error();
      }
    })());
    return;
  }
  event.respondWith(caches.match(req).then((cached) => {
    if (cached) return cached;
    return fetch(req).then((res) => {
      if (res && res.ok && res.type === 'basic') { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(req, copy)).catch(() => {}); }
      return res;
    }).catch(() => cached);
  }));
});
