/* 口袋鲸鲸 PWA — 原生 JS，通过自建 HTTPS 中转白名单接口访问家里的鲸鲸 */
(() => {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const pad2 = (n) => String(n).padStart(2, '0');
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const ago = (ts) => { const s = Math.max(0, Math.floor(Date.now() / 1000 - (Number(ts) || 0))); if (s < 60) return '刚刚'; if (s < 3600) return `${Math.floor(s / 60)} 分钟前`; if (s < 86400) return `${Math.floor(s / 3600)} 小时前`; return `${Math.floor(s / 86400)} 天前`; };
  const fmtClock = (ts) => { try { const d = new Date((Number(ts) || 0) * 1000); return `${pad2(d.getHours())}:${pad2(d.getMinutes())}`; } catch { return ''; } };
  const fmtRemain = (sec) => { sec = Math.max(0, Math.round(Number(sec) || 0)); return `${pad2(Math.floor(sec / 60))}:${pad2(sec % 60)}`; };
  const paragraphs = (text) => String(text || '').split(/\n+/).map((s) => s.trim()).filter(Boolean).map((s) => `<p>${esc(s)}</p>`).join('') || '<p class="muted">这里还空空的。</p>';

  const CODE_KEY = 'whalePocketCode';
  const CHAT_KEY = 'whalePocketChat';
  const SEEN_PROACTIVE_KEY = 'whalePocketSeenProactive';
  const API_ROOT = (() => { let p = location.pathname; if (p.endsWith('/')) p = p.slice(0, -1); else p = p.replace(/\/[^/]+$/, ''); return p; })() + '/api/phone';
  const normalizeCode = (s) => String(s || '').toUpperCase().replace(/[^A-Z2-9]/g, '');
  const prettyCode = (s) => normalizeCode(s).replace(/(.{4})(?=.)/g, '$1-');
  function toast(msg, bad = false) { const wrap = $('#toastWrap'); if (!wrap) return; const el = document.createElement('div'); el.className = 'toast' + (bad ? ' bad' : ''); el.textContent = msg; wrap.appendChild(el); setTimeout(() => { el.style.opacity = '0'; el.style.transition = 'opacity .2s'; setTimeout(() => el.remove(), 220); }, 3200); }
  /* 安卓 App 的原生桥：配对码写进 Android SharedPreferences（还享受系统备份），
     比 WebView 的 localStorage 更稳；浏览器里仍用 localStorage 并申请持久存储。 */
  const NATIVE = (() => { try { return (window.WhaleNative && typeof window.WhaleNative.getStoredPairingCode === 'function') ? window.WhaleNative : null; } catch { return null; } })();
  const APP_INFO = (() => { try { return JSON.parse((NATIVE && NATIVE.getAppInfo && NATIVE.getAppInfo()) || '{}') || {}; } catch { return {}; } })();
  const IS_NATIVE_APP = !!(NATIVE && APP_INFO.native);
  function nativeGetCode() {
    try { if (!NATIVE) return ''; const code = normalizeCode(NATIVE.getStoredPairingCode() || ''); return code.length === 24 ? code : ''; } catch { return ''; }
  }
  function nativeSaveCode(code) { try { if (NATIVE && NATIVE.storePairingCode) NATIVE.storePairingCode(normalizeCode(code)); } catch {} }
  function nativeClearCode() { try { if (NATIVE && NATIVE.clearPairing) NATIVE.clearPairing(); } catch {} }
  const getCode = () => {
    const native = nativeGetCode();
    let local = '';
    try { local = normalizeCode(localStorage.getItem(CODE_KEY) || ''); } catch {}
    if (native.length === 24) { try { if (local !== native) localStorage.setItem(CODE_KEY, native); } catch {} return native; }
    if (local.length === 24) { nativeSaveCode(local); return local; }
    return '';
  };
  const setCode = (c) => {
    const norm = normalizeCode(c || '');
    try { if (norm) localStorage.setItem(CODE_KEY, norm); else localStorage.removeItem(CODE_KEY); } catch {}
    try { if (norm) nativeSaveCode(norm); else nativeClearCode(); } catch {}
  };
  function ensurePersistentStorage() { try { if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(() => {}); } catch {} }

  async function rawPost(path, payload) {
    let res;
    try { res = await fetch(API_ROOT + path, { method: 'POST', headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' }, body: JSON.stringify(payload), cache: 'no-store' }); }
    catch { const e = new Error('连不上自建 HTTPS 中转，检查一下手机网络好吗？'); e.code = 'network'; throw e; }
    let data = null; try { data = await res.json(); } catch {}
    if (!res.ok || !data) { const e = new Error((data && (data.message || data.error)) || `网络开小差了（${res.status}）`); e.code = data && data.error; e.status = res.status; throw e; }
    return data;
  }
  /** 通过中转执行一个白名单内的家端请求；返回家端 JSON。 */
  async function call(path, method = 'GET', body = {}, opts = {}) {
    const code = normalizeCode((opts && opts.code) || getCode()); if (!code) { const e = new Error('还没有配对呢～先在电脑上打开配对页获取配对码吧。'); e.code = 'no_code'; throw e; }
    const req = await rawPost('/request', { code, method, path, body: body || {} });
    if (!req.ok) { const e = new Error(req.message || '家里的鲸鲸现在不在线～'); e.code = req.error || 'request_failed'; throw e; }
    const requestId = req.requestId; const timeout = opts.timeout || 28000; const start = Date.now();
    while (Date.now() - start < timeout) {
      await sleep(520);
      const res = await rawPost('/result', { code, requestId });
      if (!res.ok) { const e = new Error(res.message || '请求过期了，请再试一次～'); e.code = res.error || 'result_failed'; throw e; }
      if (!res.pending) {
        const data = res.body || {};
        if (res.status >= 400 || data.ok === false && res.status >= 400) { const e = new Error(data.message || data.error || `请求失败（${res.status}）`); e.code = data.error; e.status = res.status; e.data = data; throw e; }
        if (res.status >= 400) { const e = new Error(data.message || data.error || `请求失败（${res.status}）`); e.code = data.error; e.status = res.status; throw e; }
        setOnline(true);
        return data;
      }
    }
    const e = new Error('鲸鲸这次想得有点久，可能走神了～稍后再试一次吧。'); e.code = 'timeout'; throw e;
  }
  function setOnline(ok) { const chip = $('#todayPocketChip'); if (chip) { chip.textContent = ok ? '家端在线 · 中转加密' : '家端离线 / 网络不稳'; chip.className = 'chip ' + (ok ? 'good' : 'plain'); } }

  function handleErr(e, quiet = false) { const msg = (e && e.message) || '出了点小状况，请再试一次～'; if (!quiet) toast(msg, true); if (e && (e.code === 'home_offline' || e.code === 'network')) setOnline(false); return msg; }

  /* ================================================================== pairing */
  let pairMode = false;
  let reconnectAttempts = 0, reconnectTimer = null, connectingNow = false, connectedOnce = false, settingsOpen = false;
  function isPairingFatal(e) {
    if (!e) return false;
    return e.code === 'invalid_pairing' || e.code === 'invalid_pairing_or_room' || e.status === 401;
  }
  function showPairing(message = '') {
    $('#bootScreen').hidden = true; $('#mainApp').hidden = true; $('#pairingScreen').hidden = false; $('#bootScreen').classList.remove('reconnecting');
    const has = !!getCode(); const inp = $('#pairCodeInput'); if (has) inp.value = prettyCode(getCode());
    $('#pairError').textContent = message || '';
    $('#pairSubmitBtn').textContent = has ? '重新连接鲸鲸' : '牵鲸鲸回家';
  }
  function showMain() { $('#bootScreen').hidden = true; $('#pairingScreen').hidden = true; $('#mainApp').hidden = false; $('#bootScreen').classList.remove('reconnecting'); }
  function showReconnect(message = '正在连接家里的鲸鲸…', showRetry = true) {
    $('#bootScreen').hidden = false; $('#pairingScreen').hidden = true; $('#mainApp').hidden = true; $('#bootScreen').classList.add('reconnecting');
    const msg = $('#bootMsg'); if (msg) msg.innerHTML = '<span class="spinner"></span> ' + esc(message);
    const retry = $('#bootRetryBtn'); if (retry) retry.hidden = !showRetry;
    const settings = $('#bootSettingsBtn'); if (settings) settings.hidden = false;
  }
  function stopReconnect() { if (reconnectTimer) { clearTimeout(reconnectTimer); reconnectTimer = null; } connectingNow = false; }
  function scheduleReconnect(ms) {
    if (reconnectTimer) clearTimeout(reconnectTimer);
    reconnectTimer = setTimeout(() => { reconnectTimer = null; tryAutoConnect(); }, Math.max(1500, ms));
  }
  async function tryAutoConnect(opts = {}) {
    const manual = !!opts.manual;
    if (connectingNow) return false;
    const code = getCode();
    if (!code) { stopReconnect(); showPairing(''); return false; }
    connectingNow = true;
    if (reconnectTimer) { clearTimeout(reconnectTimer); reconnectTimer = null; }
    if (!manual || reconnectAttempts > 0) showReconnect(reconnectAttempts > 0 ? `家里电脑暂时没连上，正在自动重连…（第 ${reconnectAttempts} 次）` : '正在自动连接家里的鲸鲸…', reconnectAttempts > 0);
    try {
      const ov = await call('/api/pocket/overview', 'GET', {}, { timeout: 12000, code });
      overview = ov; connectedOnce = true; reconnectAttempts = 0; connectingNow = false;
      showMain(); setOnline(true); renderOverview(ov); setView('today'); closeSettings();
      if (manual) toast('重新连上鲸鲸啦～');
      return true;
    } catch (e) {
      connectingNow = false;
      if (isPairingFatal(e)) {
        stopReconnect();
        showPairing('这个配对码在家里已经失效或被更新了，请输入电脑小书桌「口袋鲸鲸」页的新配对码～');
        return false;
      }
      reconnectAttempts += 1;
      if (!navigator.onLine) setOnline(false);
      const reason = (e && e.code === 'home_offline') ? '电脑可能休眠、断网，或口袋连接没开' : ((e && e.message) || '网络不稳');
      const hint = reconnectAttempts >= 3 ? '如果一直连不上，可能配对码已经在电脑上更新了，可以点「设置」重新输入或移除本机配对。' : '稍后会自动重试…';
      showReconnect(`家里电脑暂时没连上（${reason}）。${hint}`, true);
      scheduleReconnect(Math.min(15000, 2500 + reconnectAttempts * 2000));
      return false;
    }
  }
  async function connectWithCode(code, btn) {
    const norm = normalizeCode(code);
    if (norm.length !== 24) { $('#pairError').textContent = '配对码应该是 24 位字母数字（分成 6 组、每组 4 位），检查一下有没有少复制一位～'; return; }
    if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> 正在连接家里的鲸鲸…'; }
    $('#pairError').textContent = '';
    try {
      const ov = await call('/api/pocket/overview', 'GET', {}, { timeout: 15000, code: norm });
      setCode(norm); overview = ov; connectedOnce = true; reconnectAttempts = 0; stopReconnect(); ensurePersistentStorage();
      showMain(); setOnline(true); renderOverview(ov); setView('today'); closeSettings();
      toast('配对成功！以后打开 App 会自动连接鲸鲸～');
    } catch (e) {
      const msg = isPairingFatal(e) ? '配对码没有对上，请对照电脑小书桌「口袋鲸鲸」页的配对码再检查一下～' : handleErr(e, true);
      showPairing(msg);
      const inp = $('#pairCodeInput'); if (inp) inp.value = prettyCode(norm);
    } finally { if (btn) { btn.disabled = false; btn.textContent = getCode() ? '重新连接鲸鲸' : '牵鲸鲸回家'; } }
  }
  $('#pairSubmitBtn')?.addEventListener('click', () => connectWithCode($('#pairCodeInput').value, $('#pairSubmitBtn')));
  $('#pairCodeInput')?.addEventListener('keydown', (e) => { if (e.key === 'Enter') connectWithCode($('#pairCodeInput').value, $('#pairSubmitBtn')); });
  $('#pairCodeInput')?.addEventListener('input', (e) => { e.target.value = prettyCode(e.target.value).slice(0, 29); });
  $('#bootRetryBtn')?.addEventListener('click', () => { if (connectingNow) return; reconnectAttempts = 0; clearTimeout(reconnectTimer); reconnectTimer = null; tryAutoConnect({ manual: true }); });

  /* ================================================================== settings */
  function hideRemoveConfirm() { const box = $('#setRemoveConfirm'); if (box) box.hidden = true; const btn = $('#setRemoveBtn'); if (btn) btn.hidden = !getCode(); }
  let proactiveEnabled = false, proactiveSwitching = false, quietHoursEnabled = true, quietNow = false, quietWindow = '23:00–07:30', dshVoiceEnabled = true;
  function applyTaskVoiceState(st) {
    if (st && typeof st === 'object' && typeof st.dshVoiceEnabled === 'boolean') dshVoiceEnabled = !!st.dshVoiceEnabled;
  }
  function applyProactiveState(st) {
    if (!st || typeof st !== 'object') return;
    if (typeof st.enabled === 'boolean') proactiveEnabled = !!st.enabled;
    const qh = st.quietHours;
    if (qh && typeof qh === 'object') {
      quietHoursEnabled = qh.enabled !== false;
      quietWindow = `${qh.start || '23:00'}–${qh.end || '07:30'}`;
    }
    if (typeof st.quietNow === 'boolean') quietNow = !!st.quietNow;
  }
  function renderProactiveUi() {
    const sw = $('#setProactiveSwitch');
    if (sw) { sw.classList.toggle('on', proactiveEnabled); sw.setAttribute('aria-checked', proactiveEnabled ? 'true' : 'false'); sw.disabled = proactiveSwitching; }
    const qsw = $('#setQuietHoursSwitch');
    if (qsw) { qsw.classList.toggle('on', quietHoursEnabled); qsw.setAttribute('aria-checked', quietHoursEnabled ? 'true' : 'false'); qsw.disabled = proactiveSwitching; }
    const hint = $('#setProactiveHint');
    if (hint) hint.textContent = !proactiveEnabled
      ? '已关闭 · 她不会主动说话或冒泡；你直接找她时仍会正常回应。'
      : quietNow
        ? `已开启 · 现在是夜间自动安静时段（${quietWindow}），她不会主动说话/冒泡；你直接找她仍会回应。`
        : '已开启 · 她会主动说话、冒泡提醒；睡前关掉可避免打搅。';
    const qwin = $('#setQuietWindow'); if (qwin) qwin.textContent = quietWindow;
    const qhint = $('#setQuietHoursHint');
    if (qhint) qhint.textContent = quietHoursEnabled
      ? `已开启 · 每天 ${quietWindow} 自动不主动说话/冒泡；你直接找她仍会回应。`
      : '已关闭 · 夜间也会按主动交互总开关执行。';
    const dshSw = $('#setDshVoiceSwitch');
    if (dshSw) { dshSw.classList.toggle('on', dshVoiceEnabled); dshSw.setAttribute('aria-checked', dshVoiceEnabled ? 'true' : 'false'); dshSw.disabled = proactiveSwitching; }
    const dshHint = $('#setDshVoiceHint');
    if (dshHint) dshHint.textContent = !dshVoiceEnabled
      ? '已关闭 · DSH 任务完成后只冒泡提示，不播报语音。'
      : !proactiveEnabled
        ? '已开启 · 但主动交互总开关现在关着，暂时不会出声；打开上面的主动交互后生效。'
        : quietNow
          ? `已开启 · 现在是夜间自动安静时段（${quietWindow}），安静结束后的任务完成会语音播报。`
          : '已开启 · DSH 任务完成后会用语音播报（独立于自动朗读，仍遵守主动交互/夜间安静）。';
  }
  async function loadProactiveState() {
    if (!getCode() || !connectedOnce) return;
    try {
      const st = await call('/api/pocket/proactive', 'GET', {}, { timeout: 15000 });
      if (st && typeof st.enabled === 'boolean') { applyProactiveState(st); renderProactiveUi(); }
    } catch { /* 网络不稳时保留上次状态，不打断设置面板 */ }
    try {
      const tv = await call('/api/pocket/task-voice', 'GET', {}, { timeout: 15000 });
      applyTaskVoiceState(tv); renderProactiveUi();
    } catch { /* 网络不稳时保留上次状态 */ }
  }
  function renderSettings() {
    const has = getCode().length === 24;
    const dot = $('#setPairDot'); if (dot) dot.className = 'status-dot ' + (has ? (connectedOnce ? 'on' : 'waiting') : 'off');
    $('#setPairStatus').textContent = has ? (connectedOnce ? '已配对 · 已记住在这台手机上' : '已记住配对码 · 等待连接') : '还没有配对';
    $('#setPairHint').textContent = has ? '下次打开 App 会自动连接家里的鲸鲸，不需要再填配对码。' : '配对一次后，这台手机会一直记住并自动连接；配对码只保存在本机。';
    for (const id of ['setReconnectBtn', 'setChangeBtn']) { const el = $('#' + id); if (el) el.disabled = !has; }
    $('#setReconnectBtn').textContent = connectedOnce ? '立即检查连接' : '立即重连';
    $('#setRemoveBtn').hidden = !has; $('#setNoPairNote').hidden = has;
    $('#setAppInfo').textContent = IS_NATIVE_APP ? `口袋鲸鲸 App · v${APP_INFO.version || '1.0.0'}（安卓）` : '浏览器版 · 可安装到手机桌面';
    renderProactiveUi();
    const install = $('#setInstallBtn'); if (install) install.hidden = IS_NATIVE_APP || !deferredPrompt;
    hideRemoveConfirm();
  }
  function openSettings() { if (!getCode() && $('#pairingScreen').hidden && $('#mainApp').hidden) return; settingsOpen = true; $('#settingsSheet').hidden = false; document.body.classList.add('sheet-open'); renderSettings(); loadProactiveState(); }
  function closeSettings() { settingsOpen = false; const sheet = $('#settingsSheet'); if (sheet) sheet.hidden = true; document.body.classList.remove('sheet-open'); hideRemoveConfirm(); }
  $('#settingsBtn')?.addEventListener('click', openSettings);
  $('#pairSettingsBtn')?.addEventListener('click', openSettings);
  $('#bootSettingsBtn')?.addEventListener('click', openSettings);
  $('#settingsCloseBtn')?.addEventListener('click', closeSettings);
  $('#settingsSheet')?.addEventListener('click', (ev) => { if (ev.target === $('#settingsSheet')) closeSettings(); });
  document.addEventListener('keydown', (ev) => { if (ev.key === 'Escape' && settingsOpen) closeSettings(); });
  $('#setReconnectBtn')?.addEventListener('click', () => { closeSettings(); if (connectingNow) return; reconnectAttempts = 0; clearTimeout(reconnectTimer); reconnectTimer = null; tryAutoConnect({ manual: true }); });
  $('#setChangeBtn')?.addEventListener('click', () => { closeSettings(); showPairing(''); const inp = $('#pairCodeInput'); if (inp) { inp.focus(); try { inp.select(); } catch {} } });
  $('#setRemoveBtn')?.addEventListener('click', () => { const box = $('#setRemoveConfirm'); if (box) { box.hidden = false; try { box.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); } catch {} } });
  $('#setRemoveCancelBtn')?.addEventListener('click', hideRemoveConfirm);
  function removeLocalPairing() {
    setCode('');
    try { sessionStorage.removeItem(CHAT_KEY); sessionStorage.removeItem(SEEN_PROACTIVE_KEY); } catch {}
    stopReconnect(); stopAllMobileTimers();
    overview = null; room = null; chatLoaded = false; chatMsgs = []; connectedOnce = false; reconnectAttempts = 0;
    try { $('#chatMessages').innerHTML = ''; } catch {}
    closeSettings();
    const inp = $('#pairCodeInput'); if (inp) inp.value = '';
    $('#pairError').textContent = '';
    showPairing('已移除本机配对记录。下次要用时，重新输入电脑小书桌上的配对码就好～');
    toast('本机配对记录已移除');
  }
  $('#setRemoveConfirmBtn')?.addEventListener('click', removeLocalPairing);
  $('#setInstallBtn')?.addEventListener('click', async () => { if (!deferredPrompt) return; try { deferredPrompt.prompt(); await deferredPrompt.userChoice; } catch {} deferredPrompt = null; const a = $('#installBtn'); if (a) a.hidden = true; const b = $('#setInstallBtn'); if (b) b.hidden = true; closeSettings(); });
  $('#setProactiveSwitch')?.addEventListener('click', async () => {
    if (proactiveSwitching || !getCode()) return;
    const next = !proactiveEnabled;
    proactiveSwitching = true; renderProactiveUi();
    try {
      const st = await call('/api/pocket/proactive', 'POST', { enabled: next }, { timeout: 18000 });
      applyProactiveState(st && typeof st === 'object' ? st : { enabled: next });
      if (overview) overview.proactive = Object.assign({}, overview.proactive || {}, st || { enabled: proactiveEnabled });
      toast(!proactiveEnabled ? '主动交互已关闭：睡觉时不会主动说话/冒泡，你找她仍会回应～'
        : quietNow ? `主动交互已开启；现在是夜间自动安静时段（${quietWindow}），她会保持安静到点自动恢复～`
        : '主动交互已开启：她会主动说话、冒泡提醒啦～');
    } catch (e) { handleErr(e); }
    finally { proactiveSwitching = false; renderProactiveUi(); }
  });
  $('#setQuietHoursSwitch')?.addEventListener('click', async () => {
    if (proactiveSwitching || !getCode()) return;
    const next = !quietHoursEnabled;
    proactiveSwitching = true; renderProactiveUi();
    try {
      const st = await call('/api/pocket/proactive', 'POST', { quietHours: { enabled: next } }, { timeout: 18000 });
      applyProactiveState(st && typeof st === 'object' ? st : { quietHours: { enabled: next } });
      if (overview) overview.proactive = Object.assign({}, overview.proactive || {}, st || {});
      toast(quietHoursEnabled ? `夜间自动安静已开启：每天 ${quietWindow} 我会自动安静，不主动打搅～` : '夜间自动安静已关闭：晚上按主动交互总开关执行～');
    } catch (e) { handleErr(e); }
    finally { proactiveSwitching = false; renderProactiveUi(); }
  });
  $('#setDshVoiceSwitch')?.addEventListener('click', async () => {
    if (proactiveSwitching || !getCode()) return;
    const next = !dshVoiceEnabled;
    proactiveSwitching = true; renderProactiveUi();
    try {
      const st = await call('/api/pocket/task-voice', 'POST', { enabled: next }, { timeout: 18000 });
      applyTaskVoiceState(st && typeof st === 'object' ? st : { dshVoiceEnabled: next });
      if (overview) overview.taskVoice = Object.assign({}, overview.taskVoice || {}, st || { dshVoiceEnabled: dshVoiceEnabled });
      toast(!dshVoiceEnabled ? 'DSH 任务完成语音播报已关闭：以后只冒泡不朗读～'
        : !proactiveEnabled ? 'DSH 任务播报已开启；但主动交互总开关现在关着，暂时不会出声，把它打开就会生效～'
        : quietNow ? `DSH 任务播报已开启；现在夜间自动安静中，${quietWindow} 后会恢复～`
        : 'DSH 任务完成语音播报已开启：任务结束后我会用语音告诉你～');
    } catch (e) { handleErr(e); }
    finally { proactiveSwitching = false; renderProactiveUi(); }
  });

  /* ================================================================== views */
  let currentView = 'today';
  const viewLoaders = { today: () => loadOverview(), chat: () => initChat(), play: () => loadPlayMobile(), room: () => loadRoomMobile(), diary: () => loadDiaryMobile() };
  function setView(view) {
    if (!document.getElementById('view-' + view)) view = 'today'; currentView = view;
    $$('.view').forEach((v) => v.classList.toggle('active', v.id === 'view-' + view));
    $$('.tab').forEach((b) => b.classList.toggle('active', b.dataset.view === view));
    window.scrollTo({ top: 0, behavior: 'auto' });
    const fn = viewLoaders[view]; if (fn) fn().catch((e) => handleErr(e));
  }
  $$('.tab').forEach((b) => b.addEventListener('click', () => setView(b.dataset.view)));
  document.addEventListener('click', (ev) => { const go = ev.target.closest('[data-goto]'); if (go) setView(go.dataset.goto); });

  /* ================================================================== today */
  let overview = null, modesData = [], skew = 0;
  const ANIMS = new Set(['idle_breathe','happy','excited','love','proud','giggle','wave_hello','stretch','dance_spin','jump_high','yawn','sleep_breathe','sleepy','sing_song','celebrate','working_type','error_sad']);
  const ANIMS_REAL = new Set(['idle_breathe','happy','excited','love','proud','giggle','wave_hello','stretch','dance_spin','jump_high','yawn','sleep_breathe','sleepy','sing_song','celebrate','thinking','working_type','working_tool','working_browser','writing','error_curl','sad','nod_yes']);
  const MODE_SEAL = { normal: '常', focus: '专', kitchen: '厨', movie: '影', sleep: '眠', away: '家' };
  function animForMobile(ov) {
    if (!ov) return 'idle_breathe'; const h = ov.host || {}, m = (ov.mode || {}).current;
    if (m === 'sleep' && !h.sessionActive) return 'sleep_breathe';
    if (h.sessionActive && h.hostTrack && ANIMS_REAL.has(h.hostTrack)) return h.hostTrack;
    if (h.emotion && ANIMS_REAL.has(h.emotion)) return h.emotion;
    return 'idle_breathe';
  }
  function modeGreeting(ov) {
    const c = (ov.mode || {}).current; const h = ov.host || {};
    if (h.bubble) return h.bubble;
    return ({ normal: '主人～不管今天忙不忙，鲸鲸都在这里陪着你哦。', focus: '主人专心做自己的事吧，我在旁边安安静静陪着你。', kitchen: '厨房里要小心火和热水哦～有计时就交给我吧！', movie: '电影开始啦？我挨着你一起看，不吵你～', sleep: '夜深啦，把手机放远一点，和鲸鲸一起慢慢呼吸吧。', away: '出门啦？放心，家里有鲸鲸帮你多留意着。' }[c] || '主人，今天也一起好好过吧～');
  }
  async function loadOverview(silent = false) {
    try {
      const ov = await call('/api/pocket/overview', 'GET', {}, { timeout: 20000 });
      overview = ov; skew = (Number(ov.serverTime) || Date.now() / 1000) - Date.now() / 1000; setOnline(true); renderOverview(ov);
    } catch (e) {
      if (!silent) handleErr(e); else setOnline(false);
      if (!overview) $('#heroBubble').textContent = '暂时没连上家里的鲸鲸，点右上角「刷新」再试试～';
    }
  }
  function renderOverview(ov) {
    if (ov && ov.proactive && typeof ov.proactive.enabled === 'boolean') {
      applyProactiveState(ov.proactive); applyTaskVoiceState(ov.taskVoice); renderProactiveUi();
    } else if (ov && ov.taskVoice) { applyTaskVoiceState(ov.taskVoice); renderProactiveUi(); }
    const h = ov.host || {}, m = ov.mode || {}, wm = ov.watchman || {}, sc = ov.screen || {}, lg = ov.login || {}, rm = ov.room || {}, en = ov.environment || {}, d = (ov.diary || {}).latest || {};
    const hr = new Date().getHours(); const greet = hr < 6 ? '夜深了，鲸鲸还醒着。' : (hr < 11 ? '早上好，今天也一起加油。' : (hr < 14 ? '中午好，记得好好吃饭。' : (hr < 18 ? '下午好，要不要起来动一动？' : '晚上好，辛苦一天啦。')));
    $('#todayGreeting').textContent = greet; $('#todaySub').textContent = `${d.date || '今天'} · ${m.label || '日常'}模式 · 她在电脑那边${h.sessionActive ? '正忙着陪你' : '安静呆着'}`;
    const chip = $('#topModeChip'); chip.textContent = `${m.label || '日常'}模式${h.sessionActive ? ' · 工作中' : ''}`;
    $('#heroModeChip').textContent = `${m.label || '日常'}模式${m.quiet ? ' · 安静陪伴' : ''}`;
    $('#heroBubble').textContent = modeGreeting(ov);
    const anim = animForMobile(ov); $('#heroPet').src = `./assets/${anim}.webp`;
    $('#todayCoinsChip').textContent = `🐟 ${rm.coins ?? '—'} 条小鱼干`;
    $('#todayDiaryChip').textContent = `日记 ${ov.diary?.entryCount ?? 0} 篇`;
    modesData = m.available || [];
    const scroll = $('#mobileModes');
    scroll.innerHTML = modesData.map((x) => `<button class="mode-pill ${x.id === m.current ? 'active' : ''}" data-mode="${esc(x.id)}"><span class="seal">${esc(MODE_SEAL[x.id] || '鲸')}</span>${esc(x.label || x.id)}</button>`).join('');
    const wmActive = (wm.activeJobs || []).length;
    const stats = [
      { k: '任务值班员', v: !wm.enabled ? '休息中' : (wmActive ? `盯着 ${wmActive} 件事` : '在线待命'), s: `成功 ${wm.stats?.jobsFinished || 0} · 失败 ${wm.stats?.jobsFailed || 0} 次` },
      { k: '同桌屏幕', v: sc.enabled ? (sc.pausedReason === 'sensitive_window' ? '隐私窗口 · 闭眼' : (sc.current ? '正在陪你' : '安静待命')) : '已关闭', s: sc.current ? String(sc.current.summary || '').slice(0, 22) : '不存截图 · 隐私窗口自动跳过' },
      { k: '登录小管家', v: lg.cookiesPersist ? '登录态已持久化' : '待检查', s: `${(lg.sites || []).length} 个常去站点关注中` },
      { k: '环境与天气', v: en.rain ? '窗外在下雨' : (en.hot ? '今天偏热' : (en.cold ? '记得保暖' : (en.night ? '夜已深' : '室内环境平稳'))), s: [en.temperatureAvailable !== false && en.temperature != null ? `${en.temperature}°C` : '', en.humidityAvailable !== false && en.humidity != null ? `湿度 ${en.humidity}%` : ''].filter(Boolean).join(' · ') || '传感器暂无数据' },
    ];
    $('#todayStats').innerHTML = stats.map((s) => `<div class="stat"><div class="k">${esc(s.k)}</div><div class="v">${esc(s.v)}</div><div class="s">${esc(s.s)}</div></div>`).join('');
    renderMobileTimers(m.timers || []);
    const evs = ov.events || [];
    $('#todayEvents').innerHTML = evs.length ? evs.slice(0, 7).map((e) => `<div class="event"><div class="ico">${esc({ watchman: '值', login: '钥', senses: '感', away: '家' }[e.source] || '鲸')}</div><div class="grow"><b>${esc(e.label || '鲸鲸')} · ${esc(ago(e.createdAt))}</b><p>${esc(e.remark || e.text || '')}</p></div></div>`).join('') : '<div class="empty">最近很安静，鲸鲸在乖乖陪着你。</div>';
    const away = ov.awayAlerts || [];
    if (away.length && !evs.some((e) => e.source === 'away')) { $('#todayEvents').insertAdjacentHTML('afterbegin', away.slice(-3).reverse().map((a) => `<div class="event"><div class="ico">家</div><div class="grow"><b>看家小报告 · ${esc(ago(a.createdAt))}</b><p>${esc(a.remark || a.text || '')}</p></div></div>`).join('')); }
  }
  let mobileTimers = [];
  function renderMobileTimers(timers) {
    mobileTimers = (timers || []).map((t) => ({ ...t, _base: Date.now() / 1000 }));
    const el = $('#mTimerList'); if (!el) return;
    el.innerHTML = mobileTimers.length ? mobileTimers.map((t) => `<div class="timer-item"><span>${esc(t.label)} <span class="tiny muted">${t.minutes || ''} 分钟</span></span><span class="row"><b data-mtimer="${esc(t.id)}">${fmtRemain(t.remainingSec)}</b><button class="btn ghost sm" data-mcancel="${esc(t.id)}">取消</button></span></div>`).join('') : '';
  }
  document.addEventListener('click', async (ev) => {
    const mode = ev.target.closest('[data-mode]'); if (mode) {
      if (!overview) return; if ((overview.mode || {}).current === mode.dataset.mode) { toast(`已经是${overview.mode.label || ''}模式啦～`); return; }
      try { const res = await call('/api/pocket/mode', 'POST', { mode: mode.dataset.mode }); toast(res.status?.remark || `已切换到${res.status?.label || ''}模式`); await loadOverview(true); } catch (e) { handleErr(e); }
      return;
    }
    const cancel = ev.target.closest('[data-mcancel]'); if (cancel) { try { await call('/api/pocket/timer', 'POST', { action: 'cancel', id: cancel.dataset.mcancel }); toast('计时器取消啦～'); await loadOverview(true); } catch (e) { handleErr(e); } }
  });
  $('#mTimerAddBtn')?.addEventListener('click', async () => {
    const label = $('#mTimerLabel').value.trim() || '计时'; const minutes = Number($('#mTimerMinutes').value || 0);
    if (!(minutes > 0)) { toast('分钟数要大于 0 哦～', true); return; }
    try { await call('/api/pocket/timer', 'POST', { label, minutes }); $('#mTimerLabel').value = ''; toast(`好，${minutes} 分钟后提醒你「${label}」`); await loadOverview(true); } catch (e) { handleErr(e); }
  });
  $('#todayRefreshBtn')?.addEventListener('click', async () => { try { await loadOverview(false); toast('刷新好啦～'); } catch {} });
  setInterval(() => { // timers local countdown
    if (!mobileTimers.length) return; const now = Date.now() / 1000;
    $$('[data-mtimer]').forEach((el) => { const t = mobileTimers.find((x) => x.id === el.dataset.mtimer); if (!t) return; const left = Math.max(0, (Number(t.remainingSec) || 0) - (now - t._base)); el.textContent = fmtRemain(left); if (left <= 0) { el.textContent = '到点啦'; } });
  }, 1000);
  setInterval(() => { if (!document.hidden && currentView === 'today' && getCode()) loadOverview(true); }, 18000);

  /* ================================================================== chat */
  let chatLoaded = false, chatBusy = false, chatMsgs = [], seenProactiveKeys = new Set();
  function loadChatMsgs() { try { const raw = sessionStorage.getItem(CHAT_KEY); if (raw) { const a = JSON.parse(raw); if (Array.isArray(a)) return a.slice(-30); } } catch {} return []; }
  function loadSeenProactive() { try { const raw = sessionStorage.getItem(SEEN_PROACTIVE_KEY); const a = raw ? JSON.parse(raw) : []; return new Set(Array.isArray(a) ? a.filter((x) => typeof x === 'string') : []); } catch { return new Set(); } }
  function saveSeenProactive() { try { sessionStorage.setItem(SEEN_PROACTIVE_KEY, JSON.stringify([...seenProactiveKeys].slice(-80))); } catch {} }
  function saveChatMsgs() { try { sessionStorage.setItem(CHAT_KEY, JSON.stringify(chatMsgs.slice(-30))); } catch {} }
  function appendMsg(role, text, typing = false, meta = '', proactive = false) {
    const wrap = $('#chatMessages'); const el = document.createElement('div'); el.className = 'msg ' + role + (proactive ? ' proactive' : '');
    if (meta) { const tag = document.createElement('div'); tag.className = 'msg-tag'; tag.textContent = meta; el.appendChild(tag); }
    if (typing) { const dots = document.createElement('span'); dots.className = 'typing'; dots.innerHTML = '<i></i><i></i><i></i>'; el.appendChild(dots); }
    else if (meta) { const body = document.createElement('div'); body.className = 'msg-body'; body.textContent = text; el.appendChild(body); }
    else el.textContent = text;
    wrap.appendChild(el); wrap.parentElement && $('#view-chat').scrollTo && window.scrollTo(0, document.body.scrollHeight); return el;
  }
  function scrollChatBottom() { window.scrollTo({ top: document.body.scrollHeight, behavior: 'smooth' }); }
  async function syncProactiveMsgs() {
    if (!getCode()) return;
    try {
      const res = await call('/api/pocket/messages', 'GET', { limit: 12 }, { timeout: 18000 });
      const msgs = Array.isArray(res && res.messages) ? res.messages : []; let added = false;
      let seenChanged = false;
      let latestTs = chatMsgs.reduce((mx, x) => Math.max(mx, Number(x && x.ts) || 0), 0);
      for (const m of msgs) {
        if (!m || !m.text) continue;
        const key = 'proactive-' + m.id;
        if (seenProactiveKeys.has(key) || chatMsgs.some((x) => x && x.key === key)) continue;
        seenProactiveKeys.add(key); seenChanged = true;
        const ts = Number(m.createdAt) || 0;
        // 已经比当前聊天里最新消息还旧的主动消息：记下已见，不再倒序插到聊天末尾
        if (latestTs > 0 && ts > 0 && ts < latestTs - 2) continue;
        const meta = '她自己主动说的 · ' + (m.sourceLabel || m.source || '鲸鲸') + (m.memoryAdded ? ' · 已记入回忆' : '');
        const item = { role: 'bot', text: String(m.text), proactive: true, key, meta, ts: ts || Date.now() / 1000 };
        chatMsgs.push(item); appendMsg('bot', item.text, false, meta, true); added = true; latestTs = Math.max(latestTs, item.ts);
      }
      if (seenChanged) saveSeenProactive();
      if (added) { chatMsgs = chatMsgs.slice(-40); saveChatMsgs(); scrollChatBottom(); }
    } catch { /* 离线或家端暂时不在时不打扰聊天，下次打开再同步 */ }
  }
  async function initChat() {
    if (chatLoaded) { const m = $('#chatMessages'); m.scrollIntoView({ block: 'end' }); setTimeout(scrollChatBottom, 50); syncProactiveMsgs(); return; }
    chatLoaded = true; chatMsgs = loadChatMsgs();
    const once = new Set();
    chatMsgs = chatMsgs.filter((m) => { if (!m || !m.text) return false; if (m.key) { if (once.has(m.key)) return false; once.add(m.key); } return true; });
    seenProactiveKeys = loadSeenProactive();
    for (const m of chatMsgs) if (m && m.key) seenProactiveKeys.add(m.key);
    const wrap = $('#chatMessages'); wrap.innerHTML = '';
    if (!chatMsgs.length) { chatMsgs.push({ role: 'bot', text: '主人～我在呢！今天过得怎么样呀？想聊什么都可以和鲸鲸说哦。' }); saveChatMsgs(); }
    chatMsgs.forEach((m) => appendMsg(m.role, m.text, false, m.meta || '', !!m.proactive));
    setTimeout(scrollChatBottom, 60);
    syncProactiveMsgs();
    try { await loadOverview(true); } catch {}
  }
  $$('#chatQuick .quick-chip').forEach((b) => b.addEventListener('click', () => { const inp = $('#chatInput'); inp.value = b.textContent; sendChat(); }));
  $('#chatSendBtn')?.addEventListener('click', sendChat);
  $('#chatInput')?.addEventListener('input', (e) => { e.target.style.height = 'auto'; e.target.style.height = Math.min(110, e.target.scrollHeight) + 'px'; });
  $('#chatInput')?.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); sendChat(); } });
  async function sendChat() {
    if (chatBusy) return; const inp = $('#chatInput'); const text = inp.value.trim(); if (!text) { inp.focus(); return; }
    chatBusy = true; const btn = $('#chatSendBtn'); btn.disabled = true; inp.value = ''; inp.style.height = 'auto';
    chatMsgs.push({ role: 'me', text, ts: Date.now() / 1000 }); appendMsg('me', text); saveChatMsgs();
    const typingEl = appendMsg('bot', '', true); scrollChatBottom(); $('#chatStatusText').textContent = '鲸鲸正在认真想…';
    try {
      const res = await call('/api/pocket/chat', 'POST', { text }, { timeout: 95000 });
      const reply = res.reply || res.replyText || '嗯嗯，我在听～'; typingEl.textContent = reply; chatMsgs.push({ role: 'bot', text: reply, ts: Date.now() / 1000 }); saveChatMsgs();
      if (res.room) { const c = $('#todayCoinsChip'); if (c) c.textContent = `🐟 ${res.room.coins} 条小鱼干`; }
    } catch (e) {
      typingEl.remove(); const msg = (e && e.code === 'busy') ? '鲸鲸正在认真处理另一件事，等一小会儿再和她说吧～' : `消息没有送到她那里：${(e && e.message) || '网络开小差了'}`;
      appendMsg('sys', msg + '（点发送可重试）'); if (inp.value === '') inp.value = text;
    } finally { chatBusy = false; btn.disabled = false; inp.focus(); $('#chatStatusText').textContent = '她在电脑那边听着呢'; scrollChatBottom(); }
  }

  /* ================================================================== play */
  let mobilePlans = null, mExSession = null, mExTick = null;
  function switchMPlayTab(tab) { $$('#view-play .seg button').forEach((b) => b.classList.toggle('active', b.dataset.mtab === tab)); $$('#view-play .pane').forEach((p) => p.classList.toggle('active', p.id === 'mp-' + tab)); if (tab === 'draw') initMobileCanvas(); }
  $$('#view-play .seg button').forEach((b) => b.addEventListener('click', () => switchMPlayTab(b.dataset.mtab)));
  async function loadPlayMobile() {
    try {
      const st = await call('/api/pocket/play', 'GET', {}, { timeout: 25000 }); mobilePlans = st.plans || [];
      const list = $('#mExPlans');
      list.innerHTML = mobilePlans.map((p) => `<div class="plan-row"><div><b>${esc(p.title)}</b><span>${esc(p.subtitle || '')}</span></div><button class="btn sm" data-mplan="${esc(p.id)}">开始</button></div>`).join('') || '<div class="empty">暂时没有动作计划。</div>';
    } catch (e) { handleErr(e); $('#mExPlans').innerHTML = '<div class="empty">动作计划暂时没加载出来，点「玩伴」再试一次～</div>'; }
  }
  document.addEventListener('click', (ev) => { const b = ev.target.closest('[data-mplan]'); if (b) startMobileExercise(b.dataset.mplan); });
  async function startMobileExercise(kind) {
    kind = kind || 'stretch';
    if (mExSession) stopMobileExercise();
    switchMPlayTab('exercise');
    try {
      const res = await call('/api/pocket/play', 'POST', { action: 'exercise_start', kind }, { timeout: 20000 });
      const plan = res.plan; if (!plan) { toast('没有找到动作计划', true); return; }
      mExSession = { kind, plan, idx: 0, remain: plan.moves[0].seconds, paused: false, finishing: false, lastTs: performance.now(), saidIdx: -1 };
      $('#mExPlanView').hidden = true; $('#mExActiveView').hidden = false; renderMobileMove();
      if (mExTick) clearInterval(mExTick); mExTick = setInterval(tickMobileExercise, 200);
    } catch (e) { handleErr(e); }
  }
  function tickMobileExercise() {
    const s = mExSession; if (!s || s.paused) { if (s) s.lastTs = performance.now(); return; }
    const now = performance.now(); const dt = Math.min(1.5, (now - s.lastTs) / 1000); s.lastTs = now; s.remain -= dt;
    if (s.remain <= 0) { nextMobileMove(); return; } $('#mExTimer').textContent = fmtRemain(Math.ceil(s.remain));
  }
  function renderMobileMove() {
    const s = mExSession; if (!s) return; const mv = s.plan.moves[s.idx];
    $('#mExStep').textContent = `${s.plan.title} · ${s.idx + 1} / ${s.plan.moves.length}`;
    $('#mExTimer').textContent = fmtRemain(Math.ceil(s.remain)); $('#mExMoveTitle').textContent = mv.title; $('#mExCue').textContent = mv.cue;
    const asset = ANIMS_REAL.has(mv.track) ? mv.track : 'stretch'; $('#mExPet').src = `./assets/${asset}.webp`;
    $('#mExDots').innerHTML = s.plan.moves.map((m, i) => `<div class="dot ${i < s.idx ? 'done' : (i === s.idx ? 'now' : '')}"></div>`).join('');
    $('#mExPauseBtn').textContent = s.paused ? '继续' : '暂停';
    if (s.saidIdx !== s.idx) { s.saidIdx = s.idx; speakMobile(`${mv.title}。${mv.cue}`); }
  }
  function nextMobileMove() { const s = mExSession; if (!s) return; s.idx += 1; if (s.idx >= s.plan.moves.length) { finishMobileExercise(); return; } s.remain = s.plan.moves[s.idx].seconds; renderMobileMove(); }
  function stopMobileExercise() { if (mExTick) { clearInterval(mExTick); mExTick = null; } mExSession = null; try { window.speechSynthesis && window.speechSynthesis.cancel(); } catch {} $('#mExPlanView').hidden = false; $('#mExActiveView').hidden = true; }
  $('#mExPauseBtn')?.addEventListener('click', () => { const s = mExSession; if (!s) return; s.paused = !s.paused; s.lastTs = performance.now(); $('#mExPauseBtn').textContent = s.paused ? '继续' : '暂停'; });
  $('#mExSkipBtn')?.addEventListener('click', () => { if (mExSession) nextMobileMove(); });
  $('#mExQuitBtn')?.addEventListener('click', () => { stopMobileExercise(); toast('这次先到这里，下次再一起动一动～'); });
  async function finishMobileExercise() {
    const s = mExSession; if (!s || s.finishing) return; s.finishing = true; if (mExTick) { clearInterval(mExTick); mExTick = null; }
    try {
      const res = await call('/api/pocket/play', 'POST', { action: 'exercise_complete', kind: s.kind, elapsedSec: s.plan.moves.reduce((a, m) => a + m.seconds, 0) }, { timeout: 25000 });
      toast(`完成啦！奖励 ${res.coins || 3} 条小鱼干 🐟`); speakMobile(s.plan.finishSay || '活动完成啦！'); mExSession = null; $('#mExPlanView').hidden = false; $('#mExActiveView').hidden = true;
      $('#mExPlans').insertAdjacentHTML('afterbegin', `<div class="notice" style="margin-bottom:10px">🎉 ${esc(s.plan.finishSay || '活动完成啦！')}</div>`); setTimeout(() => { const n = $('#mExPlans .notice'); if (n) n.remove(); }, 9000);
    } catch (e) { handleErr(e); s.finishing = false; s.paused = false; s.lastTs = performance.now(); mExTick = setInterval(tickMobileExercise, 200); }
  }
  function speakMobile(text) { try { if (!('speechSynthesis' in window)) return; const u = new SpeechSynthesisUtterance(text); u.lang = 'zh-CN'; u.rate = 1.03; u.pitch = 1.16; window.speechSynthesis.cancel(); window.speechSynthesis.speak(u); } catch {} }

  /* ----- 你画我猜（手机） */
  let pDrawInit = false, pDrawColor = '#1d2b3a', pDrawDrawing = false, pDrawLast = null, pDrawSession = null;
  function initMobileCanvas() {
    if (pDrawInit) return; pDrawInit = true; const cv = $('#pDrawCanvas'); const ctx = cv.getContext('2d'); ctx.fillStyle = '#fffdf8'; ctx.fillRect(0, 0, cv.width, cv.height); ctx.lineCap = 'round'; ctx.lineJoin = 'round';
    const pos = (e) => { const r = cv.getBoundingClientRect(); return { x: (e.clientX - r.left) * (cv.width / r.width), y: (e.clientY - r.top) * (cv.height / r.height) }; };
    cv.addEventListener('pointerdown', (e) => { if (e.button !== undefined && e.button !== 0) return; cv.setPointerCapture(e.pointerId); pDrawDrawing = true; pDrawLast = pos(e); ctx.beginPath(); ctx.fillStyle = pDrawColor === 'eraser' ? '#fffdf8' : pDrawColor; ctx.arc(pDrawLast.x, pDrawLast.y, 5.5, 0, Math.PI * 2); ctx.fill(); e.preventDefault(); });
    cv.addEventListener('pointermove', (e) => { if (!pDrawDrawing) return; const p = pos(e); ctx.strokeStyle = pDrawColor === 'eraser' ? '#fffdf8' : pDrawColor; ctx.lineWidth = pDrawColor === 'eraser' ? 22 : 11; ctx.beginPath(); ctx.moveTo(pDrawLast.x, pDrawLast.y); ctx.lineTo(p.x, p.y); ctx.stroke(); pDrawLast = p; e.preventDefault(); });
    const end = () => { pDrawDrawing = false; pDrawLast = null; }; cv.addEventListener('pointerup', end); cv.addEventListener('pointercancel', end); cv.addEventListener('pointerleave', end);
    $$('#mp-draw .swatch').forEach((b) => b.addEventListener('click', () => { $$('#mp-draw .swatch').forEach((x) => x.classList.remove('active')); b.classList.add('active'); pDrawColor = b.dataset.color; }));
    $('#pDrawClear')?.addEventListener('click', clearMobileCanvas);
  }
  function clearMobileCanvas() { const cv = $('#pDrawCanvas'); const ctx = cv.getContext('2d'); ctx.fillStyle = '#fffdf8'; ctx.fillRect(0, 0, cv.width, cv.height); }
  $('#pDrawStartBtn')?.addEventListener('click', async () => {
    initMobileCanvas(); const b = $('#pDrawStartBtn'); b.disabled = true;
    try {
      const res = await call('/api/pocket/play', 'POST', { action: 'draw_start' }, { timeout: 20000 }); pDrawSession = { gameId: res.gameId, solved: false }; clearMobileCanvas();
      $('#pDrawClue').textContent = `属于「${res.category}」，${res.hint}（${res.wordLength} 个字）`;
      const box = $('#pDrawResult'); box.className = 'guess-box'; box.textContent = '画好了就点“让鲸鲸猜猜看”～别写出答案文字哦。';
      $('#pDrawGuessBtn').disabled = false; $('#pDrawHintBtn').disabled = false;
    } catch (e) { handleErr(e); } finally { b.disabled = false; }
  });
  $('#pDrawHintBtn')?.addEventListener('click', async () => { if (!pDrawSession) return; try { const r = await call('/api/pocket/play', 'POST', { action: 'draw_hint' }, { timeout: 20000 }); if (r.ok) $('#pDrawClue').textContent = `属于「${r.category}」，${r.hint}（${r.wordLength} 个字）· 小提示：${r.extra}`; } catch (e) { handleErr(e); } });
  $('#pDrawGuessBtn')?.addEventListener('click', async () => {
    if (!pDrawSession || pDrawSession.solved) return; const b = $('#pDrawGuessBtn'); b.disabled = true; b.innerHTML = '<span class="spinner"></span> 鲸鲸正在看…'; const box = $('#pDrawResult'); box.className = 'guess-box'; box.textContent = '鲸鲸正把脸凑近画板…';
    try {
      const cv = $('#pDrawCanvas'); const dataUrl = cv.toDataURL('image/jpeg', 0.74); const res = await call('/api/pocket/play', 'POST', { action: 'draw_guess', image: dataUrl }, { timeout: 55000 });
      if (res.ok === false) { box.textContent = res.message || res.error || '鲸鲸没看清，再让她猜一次吧～'; return; }
      const guesses = res.guesses || [];
      if (res.solved) { pDrawSession.solved = true; box.className = 'guess-box success'; box.innerHTML = `🎉 猜对啦！答案是「<b>${esc(res.word)}</b>」～<br>${esc(res.reaction || '')}<br><span class="small muted">奖励 +${res.coins || 2} 条小鱼干。</span>`; toast(`你画我猜猜中啦！+${res.coins || 2} 小鱼干 🐟`); }
      else { box.innerHTML = `${guesses.length ? '鲸鲸猜：<b>' + esc(guesses.join('、')) + '</b><br>' : ''}${esc(res.reaction || '唔……再让我看看嘛～')}<br><span class="small muted">还没猜中，可以补几笔再让她猜。</span>`; }
    } catch (e) { box.textContent = (e && e.message) || '鲸鲸走神了，再试一次吧～'; } finally { b.disabled = !!pDrawSession?.solved; b.textContent = '让鲸鲸猜猜看'; }
  });

  /* ----- 英语角（手机） */
  let pQuizBusy = false, pQuiz = null;
  $('#pQuizStartBtn')?.addEventListener('click', startMobileQuiz); $('#pQuizAgainBtn')?.addEventListener('click', startMobileQuiz);
  async function startMobileQuiz() {
    if (pQuizBusy) return; pQuizBusy = true; try {
      const q = await call('/api/pocket/play', 'POST', { action: 'quiz_start' }, { timeout: 20000 }); if (!q.ok) { toast(q.message || '题目没准备好', true); return; }
      pQuiz = q; $('#pQuizStartView').hidden = true; $('#pQuizDoneView').hidden = true; $('#pQuizPlayView').hidden = false; renderMobileQuiz(q, 0); const fb = $('#pQuizFeedback'); fb.className = 'guess-box'; fb.textContent = '想好了就输入答案吧～'; $('#pQuizInput').focus();
    } catch (e) { handleErr(e); } finally { pQuizBusy = false; }
  }
  function renderMobileQuiz(q, score) { const idx = q.index ?? 0; pQuiz = q; $('#pQuizProgress').textContent = `第 ${idx + 1} / ${q.total} 题`; $('#pQuizScore').textContent = `答对 ${score ?? q.score ?? 0} 题`; $('#pQuizBar').style.width = `${Math.round((idx / q.total) * 100)}%`; $('#pQuizMeaning').textContent = q.meaning; $('#pQuizHint').textContent = q.hint; const inp = $('#pQuizInput'); inp.value = ''; inp.disabled = false; $('#pQuizSubmit').disabled = false; inp.focus(); }
  $('#pQuizSubmit')?.addEventListener('click', submitMobileQuiz); $('#pQuizInput')?.addEventListener('keydown', (e) => { if (e.key === 'Enter') submitMobileQuiz(); });
  async function submitMobileQuiz() {
    if (pQuizBusy || !pQuiz) return; const inp = $('#pQuizInput'); const ans = inp.value.trim(); if (!ans) { inp.focus(); return; } pQuizBusy = true; $('#pQuizSubmit').disabled = true;
    try {
      const r = await call('/api/pocket/play', 'POST', { action: 'quiz_answer', answer: ans }, { timeout: 20000 }); const fb = $('#pQuizFeedback'); fb.className = 'guess-box' + (r.correct ? ' success' : ''); fb.textContent = r.remark || ''; $('#pQuizScore').textContent = `答对 ${r.score} 题`;
      if (r.room) toast(`答对啦！+1 条小鱼干 🐟`); if (r.finished) { $('#pQuizPlayView').hidden = true; $('#pQuizDoneView').hidden = false; $('#pQuizFinal').textContent = `${r.score} / ${r.total}`; $('#pQuizFinalRemark').textContent = r.remark || '鲸鲸给你鼓掌～'; }
      else if (r.next) { inp.disabled = true; setTimeout(() => { if (pQuiz) { renderMobileQuiz({ index: r.next.index, total: r.next.total, meaning: r.next.meaning, hint: r.next.hint, score: r.score }, r.score); } }, 950); setTimeout(() => { $('#pQuizInput').disabled = false; $('#pQuizSubmit').disabled = false; }, 960); }
    } catch (e) { handleErr(e); $('#pQuizSubmit').disabled = false; } finally { pQuizBusy = false; }
  }

  /* ================================================================== room */
  let room = null;
  async function loadRoomMobile() {
    try { room = await call('/api/pocket/room', 'GET', {}, { timeout: 25000 }); renderRoomMobile(room); } catch (e) { handleErr(e); }
  }
  function renderRoomMobile(st) {
    if (!st || !st.ok) return;
    $('#mRoomSub').textContent = `Lv.${st.level} · 窗外${((overview && overview.environment) || {}).rain ? '在下雨' : (new Date().getHours() >= 19 || new Date().getHours() < 6 ? '是夜晚' : '天气正好')} · 亲密度 ${st.affinity}`;
    $('#mRoomCoins').textContent = `${st.coins}`; $('#mRoomMood').textContent = `${st.mood}`; $('#mRoomMoodLabel').textContent = `心情 · ${st.moodLabel}`; $('#mRoomAffinity').textContent = `${st.affinity}`; $('#mRoomLevel').textContent = `Lv.${st.level}`;
    $('#mRoomMoodBar').style.width = `${Math.max(0, Math.min(100, st.mood))}%`; $('#mRoomExpBar').style.width = `${Math.round((st.progress || 0) * 100)}%`;
    $('#mRoomBadgeText').textContent = `${st.moodLabel} · 亲密度 ${st.affinity}`;
    const scene = $('#mRoomScene'); const eq = new Set(st.equipped || []); const h = new Date().getHours(); const env = (overview && overview.environment) || {}; const night = env.night ?? (h >= 19 || h < 6);
    scene.classList.toggle('night', !!night); scene.classList.toggle('has-fairy', eq.has('fairy_lights')); scene.classList.toggle('has-plant', eq.has('shell_plant')); scene.classList.toggle('has-cat', eq.has('cat_cushion')); scene.classList.toggle('has-chest', eq.has('treasure_chest'));
    const shelf = $('.r-shelf', scene); if (shelf) shelf.style.display = (eq.has('bookshelf') || eq.has('record_player')) ? 'block' : 'none';
    $('#mRoomPet').src = `./assets/${st.mood >= 65 ? 'giggle' : (st.mood >= 45 ? 'idle_breathe' : 'sleepy')}.webp`;
    const ck = $('#mRoomCheckinBtn'); ck.disabled = !st.canCheckin; ck.textContent = st.canCheckin ? '签到 +5' : `已签到 · ${st.streak} 天`;
    $('#mRoomShop').innerHTML = (st.items || []).map((it) => { let btn = ''; if (!it.owned) btn = `<button class="btn sm ${st.coins >= it.price ? '' : 'secondary'}" data-mbuy="${esc(it.id)}" ${st.coins >= it.price ? '' : 'disabled'}>${it.price} 鱼干 · 买下</button>`; else btn = `<button class="btn sm ${it.equipped ? 'secondary' : ''}" data-mequip="${esc(it.id)}">${it.equipped ? '收起来' : '摆出来'}</button>`; return `<div class="shop-item"><b>${esc(it.name)} ${it.owned ? '<span class="tiny muted">已拥有</span>' : ''}</b><div class="desc">${esc(it.desc)}</div><div class="row">${btn}</div></div>`; }).join('');
    const recent = st.recent || []; $('#mRoomRecent').innerHTML = recent.length ? recent.slice().reverse().slice(0, 8).map((r) => `<div class="event"><div class="grow"><b class="small">${esc(ago(r.at))}</b><p>${esc(r.text)}</p></div></div>`).join('') : '<div class="empty">还没有记录，快和鲸鲸玩一玩吧。</div>';
  }
  async function roomActionMobile(action, extra = {}) {
    try {
      const res = await call('/api/pocket/room', 'POST', { action, ...extra }, { timeout: 20000 });
      if (res.state) { room = res.state; renderRoomMobile(res.state); }
      if (res.ok) { $('#mRoomSay').textContent = `“${res.message || ''}”`; if (action === 'pet') { $('#mRoomScene').classList.remove('petted'); void $('#mRoomScene').offsetWidth; $('#mRoomScene').classList.add('petted'); } if (res.coins !== undefined) toast(`获得 ${res.gain ?? res.coins} 条小鱼干～`); }
      else toast(res.message || '暂时不可以哦', true);
    } catch (e) { handleErr(e); }
  }
  $('#mRoomPetBtn')?.addEventListener('click', () => roomActionMobile('pet')); $('#mRoomFeedBtn')?.addEventListener('click', () => roomActionMobile('feed')); $('#mRoomCheckinBtn')?.addEventListener('click', () => roomActionMobile('checkin'));
  $('#mRoomShop')?.addEventListener('click', (ev) => { const b = ev.target.closest('[data-mbuy]'); if (b) { roomActionMobile('buy', { item: b.dataset.mbuy }); return; } const e = ev.target.closest('[data-mequip]'); if (e) roomActionMobile('toggle_item', { item: e.dataset.mequip }); });

  /* ================================================================== diary + growth + studio */
  let diaryCache = { latest: null, entries: [], weekly: null, activeDate: null }; let growthLoaded = false;
  function switchDTab(tab) {
    $$('#view-diary .seg button').forEach((b) => b.classList.toggle('active', b.dataset.dtab === tab));
    ['log', 'weekly', 'growth', 'studio'].forEach((t) => { const el = $('#md-' + t); if (el) el.classList.toggle('active', t === tab); });
    if (tab === 'growth') loadGrowthMobile().catch((e) => handleErr(e));
    if (tab === 'weekly' && diaryCache.weekly) renderWeeklyMobile(diaryCache.weekly);
  }
  $$('#view-diary .seg button').forEach((b) => b.addEventListener('click', () => switchDTab(b.dataset.dtab)));
  async function loadDiaryMobile() {
    try {
      const r = await call('/api/pocket/diary', 'GET', {}, { timeout: 25000 });
      diaryCache.latest = r.latest || null; diaryCache.entries = r.entries || []; diaryCache.weekly = r.weekly || null;
      if (r.latest) renderDiaryEntryMobile(r.latest);
      renderEntriesMobile(); if (diaryCache.weekly) renderWeeklyMobile(diaryCache.weekly);
    } catch (e) { handleErr(e); $('#mDiaryBody').innerHTML = '<p class="muted">日记本暂时没翻到，等下再点一下「日记」试试～</p>'; }
  }
  function renderEntriesMobile() {
    const es = diaryCache.entries || []; const el = $('#mDiaryEntries');
    el.innerHTML = es.length ? es.map((e) => `<button class="entry-btn ${e.date === (diaryCache.activeDate || diaryCache.latest?.date) ? 'active' : ''}" data-mentry="${esc(e.date)}"><span class="et">${esc(e.title || '鲸鲸的小日记')}</span><time>${esc(e.date)} · ${esc(e.mood || '')}</time></button>`).join('') : '<div class="empty">还没有日记，点下面让她写一篇吧。</div>';
  }
  function renderDiaryEntryMobile(e) {
    diaryCache.activeDate = e.date; $('#mDiaryDate').textContent = `${e.date || ''} · ${e.weekday || ''} · 心情：${e.mood || '鲸鲸'}`; $('#mDiaryTitle').textContent = `《${e.title || '鲸鲸的一天'}》`; $('#mDiaryBody').innerHTML = paragraphs(e.text || '今天还没有写下日记。'); renderEntriesMobile();
  }
  $('#mDiaryEntries')?.addEventListener('click', (ev) => { const b = ev.target.closest('[data-mentry]'); if (!b) return; const e = (diaryCache.entries || []).find((x) => x.date === b.dataset.mentry); if (e) renderDiaryEntryMobile(e); });
  $('#mDiaryWriteBtn')?.addEventListener('click', async () => { const b = $('#mDiaryWriteBtn'); b.disabled = true; b.innerHTML = '<span class="spinner"></span> 鲸鲸正在写日记…'; try { const r = await call('/api/pocket/diary', 'POST', { action: 'write' }, { timeout: 25000 }); toast('今天的日记写好啦～'); if (r.entry) { diaryCache.latest = r.entry; diaryCache.activeDate = null; renderDiaryEntryMobile(r.entry); } await loadDiaryMobile(); } catch (e) { handleErr(e); } finally { b.disabled = false; b.textContent = '让她写下今天的日记'; } });
  function mdInline(s) { return esc(s).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>'); }
  function renderWeeklyMobile(w) {
    if (!w) return; const lines = String(w.markdown || '').split('\n'); let html = ''; let inList = false;
    for (const raw of lines) { const line = raw.trim(); if (!line) { if (inList) { html += '</ul>'; inList = false; } continue; }
      if (line.startsWith('# ')) { if (inList) { html += '</ul>'; inList = false; } html += `<h1>${mdInline(line.slice(2))}</h1>`; }
      else if (line.startsWith('## ')) { if (inList) { html += '</ul>'; inList = false; } html += `<h2>${mdInline(line.slice(3))}</h2>`; }
      else if (line.startsWith('> ')) { if (inList) { html += '</ul>'; inList = false; } html += `<p class="lead">${mdInline(line.slice(2))}</p>`; }
      else if (line.startsWith('- ')) { if (!inList) { html += '<ul>'; inList = true; } html += `<li>${mdInline(line.slice(2))}</li>`; }
      else { if (inList) { html += '</ul>'; inList = false; } html += `<p>${mdInline(line)}</p>`; } }
    if (inList) html += '</ul>';
    $('#mWeeklyPaper').innerHTML = html; diaryCache.weekly = w;
  }
  $('#mWeeklyBtn')?.addEventListener('click', async () => { const b = $('#mWeeklyBtn'); b.disabled = true; b.innerHTML = '<span class="spinner"></span> 整理中…'; try { const r = await call('/api/pocket/diary', 'POST', { action: 'weekly' }, { timeout: 30000 }); renderWeeklyMobile(r.weekly); toast('本周小报整理好啦～'); } catch (e) { handleErr(e); } finally { b.disabled = false; b.textContent = '生成本周小报'; } });
  $('#mReflectBtn')?.addEventListener('click', async () => { const b = $('#mReflectBtn'); b.disabled = true; b.innerHTML = '<span class="spinner"></span> 认真想…'; try { const r = await call('/api/pocket/growth', 'POST', { action: 'reflect', period: 'weekly' }, { timeout: 30000 }); toast('鲸鲸的周反思写好啦，去「成长」看看～'); if (r.growth) renderGrowthMobile(r.growth); switchDTab('growth'); } catch (e) { handleErr(e); } finally { b.disabled = false; b.textContent = '写周反思'; } });
  async function loadGrowthMobile() {
    const g = await call('/api/pocket/growth', 'GET', {}, { timeout: 22000 }); renderGrowthMobile(g);
  }
  function renderGrowthMobile(g) {
    if (!g) return; growthLoaded = true; const prefs = g.preferences || [];
    $('#mGrowthPrefs').innerHTML = prefs.length ? prefs.slice().reverse().map((p) => `<div class="pref-item"><span class="grow">“${esc(p.text)}”</span><button class="btn ghost sm" data-mdelpref="${esc(p.id)}">忘掉</button></div>`).join('') : '<div class="empty">还没有约定，告诉鲸鲸“以后别……”吧。</div>';
    const skills = g.skills || []; $('#mGrowthSkills').innerHTML = skills.length ? skills.slice().reverse().map((s) => `<div class="skill-item"><b>${esc(s.title)}</b><div class="tiny muted">${esc((s.tags || []).join(' · '))} · 已用 ${s.uses || 1} 次</div><ol style="margin:5px 0 0;padding-left:18px;font-size:13px;line-height:1.7;color:#3b4e60">${(s.steps || []).map((x) => `<li>${esc(x)}</li>`).join('')}</ol></div>`).join('') : '<div class="empty">还没有技能卡。</div>';
    const refs = g.reflections || []; $('#mGrowthReflections').innerHTML = refs.length ? refs.slice().reverse().slice(0, 4).map((r) => `<div class="skill-item"><b>${esc(r.date)} · ${r.period === 'weekly' ? '周反思' : '日反思'}</b><p style="font-size:13.5px;line-height:1.75;margin-top:4px">${esc(r.text)}</p></div>`).join('') : '<div class="empty">还没有反思，去周报页让她写一篇吧。</div>';
  }
  $('#mGrowthPrefs')?.addEventListener('click', async (ev) => { const b = ev.target.closest('[data-mdelpref]'); if (!b) return; try { const r = await call('/api/pocket/growth', 'POST', { action: 'forget', id: b.dataset.mdelpref }, { timeout: 20000 }); toast(r.message || '忘掉啦'); if (r.growth) renderGrowthMobile(r.growth); } catch (e) { handleErr(e); } });
  $('#mPrefAddBtn')?.addEventListener('click', async () => { const inp = $('#mPrefInput'); const text = inp.value.trim(); if (!text) return; try { const r = await call('/api/pocket/growth', 'POST', { action: 'remember', text }, { timeout: 20000 }); toast(r.message || '记住啦～'); inp.value = ''; if (r.growth) renderGrowthMobile(r.growth); } catch (e) { handleErr(e); } });
  /* studio mobile */
  $('#mStickerBtn')?.addEventListener('click', async () => {
    const b = $('#mStickerBtn'); b.disabled = true; b.innerHTML = '<span class="spinner"></span> 生成中…';
    try { const r = await call('/api/pocket/creator', 'POST', { action: 'stickers', themes: ['wave_hello', 'happy', 'giggle'], mobile: true }, { timeout: 45000 }); if (r.previewDataUrl) { $('#mStudioPreview').innerHTML = `<img src="${r.previewDataUrl}" alt="鲸鲸表情包预览" style="width:180px;max-width:70%;border-radius:14px;display:block;box-shadow:var(--shadow)"><div class="small muted mt8">已生成 ${r.pack?.count || 0} 张，长按图片可以保存到相册～</div>`; toast('表情包生成好啦～'); } else toast(r.message || r.error || '没生成成功', true); } catch (e) { handleErr(e); } finally { b.disabled = false; b.textContent = '生成一张表情包'; }
  });
  $('#mComicBtn')?.addEventListener('click', async () => {
    const b = $('#mComicBtn'); b.disabled = true; b.innerHTML = '<span class="spinner"></span> 画画中…';
    try { const r = await call('/api/pocket/creator', 'POST', { action: 'comic', mobile: true }, { timeout: 45000 }); if (r.previewDataUrl) { $('#mStudioPreview').innerHTML = `<img src="${r.previewDataUrl}" alt="鲸鲸的一天四格漫画" style="width:100%;border-radius:12px;display:block;box-shadow:var(--shadow)"><div class="small muted mt8">《鲸鲸的一天》画好啦，长按图片可以保存～</div>`; toast('今日小漫画画好啦～'); } else toast(r.message || r.error || '没生成成功', true); } catch (e) { handleErr(e); } finally { b.disabled = false; b.textContent = '今日小漫画'; }
  });
  $('#mRadioBtn')?.addEventListener('click', async () => {
    const b = $('#mRadioBtn'); b.disabled = true; b.textContent = '写稿中…';
    try { const r = await call('/api/pocket/creator', 'POST', { action: 'radio', kind: $('#mRadioKind').value, generateAudio: false }, { timeout: 30000 }); if (r.radio) { $('#mRadioPreview').innerHTML = `<div class="notice"><b>${esc(r.radio.title || '鲸鲸电台')}</b><br>${esc(r.radio.script || '')}</div>`; toast('电台文字稿写好咯～'); } else toast(r.message || r.error || '生成失败', true); } catch (e) { handleErr(e); } finally { b.disabled = false; b.textContent = '写一期'; }
  });

  /* ================================================================== install + boot */
  let deferredPrompt = null;
  window.addEventListener('beforeinstallprompt', (ev) => { ev.preventDefault(); deferredPrompt = ev; const a = $('#installBtn'); if (a) a.hidden = false; const b = $('#setInstallBtn'); if (b) b.hidden = IS_NATIVE_APP; });
  $('#installBtn')?.addEventListener('click', async () => { if (!deferredPrompt) return; try { deferredPrompt.prompt(); await deferredPrompt.userChoice; } catch {} deferredPrompt = null; $('#installBtn').hidden = true; });
  window.addEventListener('appinstalled', () => { toast('「口袋鲸鲸」已装到手机桌面啦～'); $('#installBtn').hidden = true; const b = $('#setInstallBtn'); if (b) b.hidden = true; });
  window.addEventListener('beforeunload', () => { stopAllMobileTimers(); try { window.speechSynthesis && window.speechSynthesis.cancel(); } catch {} });
  function stopAllMobileTimers() { if (mExTick) { clearInterval(mExTick); mExTick = null; } mExSession = null; chatBusy = false; pQuizBusy = false; pDrawSession = null; }
  function readPairFromUrl() {
    const m = location.hash.match(/^#pair=([A-Za-z0-9-]+)/); if (!m) return '';
    const norm = normalizeCode(m[1]); if (norm.length !== 24) return '';
    try { history.replaceState(null, '', location.pathname + location.search); } catch { location.hash = ''; }
    return norm;
  }
  async function boot() {
    if ('serviceWorker' in navigator) { try { navigator.serviceWorker.register('./sw.js').catch(() => {}); } catch {} }
    ensurePersistentStorage();
    const urlCode = readPairFromUrl(); const saved = getCode();
    if (urlCode && urlCode !== saved) {
      showReconnect('正在验证配对链接…', false);
      try {
        const ov = await call('/api/pocket/overview', 'GET', {}, { timeout: 15000, code: urlCode });
        setCode(urlCode); overview = ov; connectedOnce = true; reconnectAttempts = 0; stopReconnect();
        showMain(); setOnline(true); renderOverview(ov); setView('today');
        toast('配对成功！以后打开 App 会自动连接鲸鲸～');
      } catch (e) {
        if (isPairingFatal(e)) { showPairing('这个配对码已经失效或被更新了，请重新获取电脑小书桌「口袋鲸鲸」页的配对链接～'); }
        else {
          setCode(urlCode); reconnectAttempts = 1;
          showReconnect('配对码已记在这台手机上，家里电脑暂时没连上，正在自动重试…', true);
          scheduleReconnect(3000);
        }
      }
      return;
    }
    if (!saved && !urlCode) { showPairing(''); return; }
    tryAutoConnect();
  }
  window.addEventListener('online', () => {
    if (!getCode()) return;
    if ($('#mainApp').hidden && !connectingNow) { reconnectAttempts = 0; clearTimeout(reconnectTimer); reconnectTimer = null; tryAutoConnect(); }
    else if (!$('#mainApp').hidden && currentView === 'today') { loadOverview(true).catch(() => {}); }
  });
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && getCode() && $('#mainApp').hidden && !connectingNow) { reconnectAttempts = 0; clearTimeout(reconnectTimer); reconnectTimer = null; tryAutoConnect(); }
  });
  boot();
})();
