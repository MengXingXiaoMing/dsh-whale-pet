/* 鲸鲸的小书桌 — 纯原生 JS，无外部依赖 */
(() => {
  'use strict';
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const pad2 = (n) => String(n).padStart(2, '0');
  const fmtClock = (ts) => { try { const d = new Date((Number(ts) || 0) * 1000); return `${pad2(d.getHours())}:${pad2(d.getMinutes())}`; } catch { return ''; } };
  const fmtDateTime = (ts) => { try { const d = new Date((Number(ts) || 0) * 1000); return `${d.getMonth() + 1}月${d.getDate()}日 ${pad2(d.getHours())}:${pad2(d.getMinutes())}`; } catch { return ''; } };
  const ago = (ts) => { const s = Math.max(0, Math.floor(Date.now() / 1000 - (Number(ts) || 0))); if (s < 60) return '刚刚'; if (s < 3600) return `${Math.floor(s / 60)} 分钟前`; if (s < 86400) return `${Math.floor(s / 3600)} 小时前`; return `${Math.floor(s / 86400)} 天前`; };
  const toSec = (x) => { const n = Number(x); return Number.isFinite(n) ? n : 0; };

  async function api(path, opts = {}) {
    const method = opts.method || 'GET';
    const init = { method, headers: { 'Accept': 'application/json' } };
    if (opts.body !== undefined) { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opts.body); }
    let res;
    try { res = await fetch(path, init); } catch (e) { throw new Error('连不上鲸鲸的本地服务，请确认桌宠/聊天服务在运行～'); }
    let data = null;
    try { data = await res.json(); } catch { data = null; }
    if (!res.ok || (data && data.ok === false && opts.throwOnOk === true)) {
      const msg = (data && (data.message || data.error)) || `请求失败（HTTP ${res.status}）`;
      const err = new Error(msg); err.status = res.status; err.data = data; throw err;
    }
    return data || {};
  }

  function toast(msg, bad = false) {
    const wrap = $('#toastWrap'); if (!wrap) return;
    const el = document.createElement('div'); el.className = 'toast' + (bad ? ' bad' : ''); el.textContent = msg; wrap.appendChild(el);
    setTimeout(() => { el.style.opacity = '0'; el.style.transition = 'opacity 200ms'; setTimeout(() => el.remove(), 220); }, 3200);
  }
  async function copyText(text, okMsg = '已复制') {
    try { await navigator.clipboard.writeText(text); toast(okMsg); return true; }
    catch { try { const ta = document.createElement('textarea'); ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0'; document.body.appendChild(ta); ta.select(); document.execCommand('copy'); ta.remove(); toast(okMsg); return true; } catch { toast('复制失败，请手动选中复制', true); return false; } }
  }

  /* ------------------------------------------------------------ navigation */
  let currentPage = 'overview';
  const loaded = new Set();
  async function navigate(page, opts = {}) {
    if (!document.getElementById('page-' + page)) page = 'overview';
    currentPage = page;
    $$('.nav-item').forEach((b) => b.classList.toggle('active', b.dataset.go === page));
    $$('.page').forEach((p) => p.classList.toggle('active', p.id === 'page-' + page));
    if (opts.playTab) switchPlayTab(opts.playTab);
    if (opts.diaryTab) switchDiaryTab(opts.diaryTab);
    if (opts.plan) { switchPlayTab('exercise'); startExercise(opts.plan); }
    if (location.hash !== '#' + page && !opts.noHash) history.replaceState(null, '', '#' + page);
    try { await loadPage(page); loaded.add(page); } catch (e) { toast(e.message || '加载失败', true); }
  }
  document.addEventListener('click', (ev) => {
    const go = ev.target.closest('[data-go]');
    if (go) { ev.preventDefault(); const opts = {}; if (go.dataset.open) opts.plan = go.dataset.open; navigate(go.dataset.go, opts); return; }
  });

  /* --------------------------------------------------------------- overview */
  const ANIM_SET = new Set(['idle_breathe','happy','excited','love','proud','giggle','wave_hello','stretch','dance_spin','jump_high','yawn','sleep_breathe','sleepy','sing_song','celebrate','wink','surprised','sad','angry','thinking','working_type','working_tool','working_browser','writing','error_curl','nod_yes','bow_thanks']);
  let latestOverview = null;
  let proactiveOn = false, quietHoursOn = true, quietNow = false, quietWindow = '23:00–07:30', dshVoiceOn = true;
  function renderDshVoiceUi(st) {
    if (st && typeof st.dshVoiceEnabled === 'boolean') dshVoiceOn = !!st.dshVoiceEnabled;
    const sw = $('#ovDshVoiceSwitch');
    if (sw) { sw.classList.toggle('on', dshVoiceOn); sw.setAttribute('aria-checked', dshVoiceOn ? 'true' : 'false'); }
    const chip = $('#ovDshVoiceState');
    if (chip) {
      const tid = !dshVoiceOn ? ['已关闭', '#f1ece2', '#6c6354']
        : !proactiveOn ? ['已开启 · 暂不会出声', '#fff0de', '#9a5718']
        : quietNow ? ['已开启 · 夜间安静中', '#fff0de', '#9a5718']
        : ['已开启', '#e4f6ee', '#176e59'];
      chip.textContent = tid[0]; chip.style.background = tid[1]; chip.style.color = tid[2];
    }
    const hint = $('#ovDshVoiceHint');
    if (hint) hint.textContent = !dshVoiceOn
      ? '已关闭 · DSH 任务完成后她只冒泡提示，不播报语音。'
      : !proactiveOn
        ? '已开启 · 但主动交互总开关现在是关闭的，暂时不会出声；打开上面的主动交互后生效。'
        : quietNow
          ? `已开启 · 现在是夜间自动安静时段（${quietWindow}），安静结束后的 DSH 任务完成会语音播报。`
          : '已开启 · DSH 任务完成后她会用语音说一句（独立于自动朗读，仍遵守主动交互/夜间安静）。';
  }
  function renderProactiveSwitch(st) {
    if (st && typeof st === 'object') {
      proactiveOn = !!st.enabled;
      const qh = st.quietHours || {};
      quietHoursOn = qh.enabled !== false;
      quietWindow = `${qh.start || '23:00'}–${qh.end || '07:30'}`;
      quietNow = !!st.quietNow;
    } else if (typeof st === 'boolean') {
      proactiveOn = st;
    }
    const sw = $('#ovProactiveSwitch');
    if (sw) { sw.classList.toggle('on', proactiveOn); sw.setAttribute('aria-checked', proactiveOn ? 'true' : 'false'); }
    const qsw = $('#ovQuietHoursSwitch');
    if (qsw) { qsw.classList.toggle('on', quietHoursOn); qsw.setAttribute('aria-checked', quietHoursOn ? 'true' : 'false'); }
    const chip = $('#ovProactiveState');
    if (chip) {
      const tid = !proactiveOn ? ['已关闭', '#f1ece2', '#6c6354'] : quietNow ? ['夜间安静中', '#fff0de', '#9a5718'] : ['已开启', '#e4f6ee', '#176e59'];
      chip.textContent = tid[0]; chip.style.background = tid[1]; chip.style.color = tid[2];
    }
    const hint = $('#ovProactiveHint');
    if (hint) hint.textContent = !proactiveOn
      ? '已关闭 · 她不会主动说话或冒泡（值班员、模式/计时器、感官搭话都会安静）；你找她时仍会正常回应。'
      : quietNow
        ? `已开启 · 现在是夜间自动安静时段（${quietWindow}），她不会主动说话/冒泡；你直接找她仍会正常回应。`
        : '已开启 · 她会主动说话、冒泡提醒；你找她时也会正常回应。';
    const qwin = $('#ovQuietHoursWindow'); if (qwin) qwin.textContent = quietWindow;
    const qhint = $('#ovQuietHoursHint');
    if (qhint) qhint.textContent = quietHoursOn
      ? `已开启 · 每天 ${quietWindow} 自动不主动说话/冒泡；你直接找她仍会正常回应。`
      : '已关闭 · 夜间也会按主动交互总开关执行。';
    renderDshVoiceUi();
  }
  $('#ovProactiveSwitch')?.addEventListener('click', async (ev) => {
    const btn = ev.currentTarget; if (!btn || btn.disabled) return;
    const next = !btn.classList.contains('on'); btn.disabled = true;
    try {
      const st = await api('/api/proactive/toggle', { method: 'POST', body: { enabled: next } });
      renderProactiveSwitch(st);
      toast(!st.enabled ? '主动交互已关闭：睡觉时不会主动说话/冒泡，你找她仍会回应～'
        : st.quietNow ? '主动交互已开启；现在是夜间自动安静时段，她会保持安静到点自动恢复～'
        : '主动交互已开启：她会主动说话、冒泡提醒啦～');
      loadOverview(true).catch(() => {});
    } catch (e) { toast(e.message || '切换没成功，请稍后再试～', true); }
    finally { btn.disabled = false; }
  });
  $('#ovQuietHoursSwitch')?.addEventListener('click', async (ev) => {
    const btn = ev.currentTarget; if (!btn || btn.disabled) return;
    const next = !btn.classList.contains('on'); btn.disabled = true;
    try {
      const st = await api('/api/proactive/quiet_hours', { method: 'POST', body: { enabled: next } });
      renderProactiveSwitch(st);
      const qh = st.quietHours || {};
      toast(qh.enabled !== false
        ? `夜间自动安静已开启：每天 ${quietWindow} 她会自动安静，不主动打搅～`
        : '夜间自动安静已关闭：晚上按主动交互总开关执行～');
      loadOverview(true).catch(() => {});
    } catch (e) { toast(e.message || '切换没成功，请稍后再试～', true); }
    finally { btn.disabled = false; }
  });
  $('#ovDshVoiceSwitch')?.addEventListener('click', async (ev) => {
    const btn = ev.currentTarget; if (!btn || btn.disabled) return;
    const next = !btn.classList.contains('on'); btn.disabled = true;
    try {
      const st = await api('/api/task-voice/toggle', { method: 'POST', body: { enabled: next } });
      renderDshVoiceUi(st);
      if (!st.dshVoiceEnabled) toast('DSH 任务完成语音播报已关闭：以后只冒泡不朗读～');
      else if (!proactiveOn) toast('DSH 任务播报已开启；但主动交互总开关现在关着，暂时不会出声，把上面的主动交互打开就会生效～');
      else if (quietNow) toast(`DSH 任务播报已开启；现在夜间自动安静中，${quietWindow} 后会恢复～`);
      else toast('DSH 任务完成语音播报已开启：任务结束后她会用语音告诉你～');
      loadOverview(true).catch(() => {});
    } catch (e) { toast(e.message || '切换没成功，请稍后再试～', true); }
    finally { btn.disabled = false; }
  });
  function animFor(ov) {
    if (!ov) return 'idle_breathe';
    const h = ov.host || {}; const mode = (ov.mode || {}).current;
    if (mode === 'sleep' && !h.sessionActive) return 'sleep_breathe';
    if (h.sessionActive && h.hostTrack && ANIM_SET.has(h.hostTrack)) return h.hostTrack;
    if (h.emotion && ANIM_SET.has(h.emotion)) return h.emotion;
    return 'idle_breathe';
  }
  function paragraphs(text) { return String(text || '').split(/\n{1,}/).map((s) => s.trim()).filter(Boolean).map((s) => `<p>${esc(s)}</p>`).join('') || '<p class="muted">这里还空空的。</p>'; }
  function sourceIcon(source) { return ({ watchman: '值', login: '钥', senses: '感', away: '家' }[source] || '鲸'); }

  async function refreshOverview() {
    try {
      const ov = await api('/api/pocket/overview'); latestOverview = ov;
      const h = ov.host || {}, m = ov.mode || {}, wm = ov.watchman || {}, sc = ov.screen || {}, rm = ov.room || {}, en = ov.environment || {};
      $('#ovModeChip').textContent = `${m.label || m.current || '日常'}模式${m.quiet ? ' · 安静陪伴' : ''}`;
      if (ov.proactive && typeof ov.proactive.enabled === 'boolean') renderProactiveSwitch(ov.proactive);
      if (ov.taskVoice && typeof ov.taskVoice.dshVoiceEnabled === 'boolean') renderDshVoiceUi(ov.taskVoice);
      $('#ovDateChip').textContent = new Date().toLocaleDateString('zh-CN', { month: 'long', day: 'numeric', weekday: 'long' });
      $('#ovMoodChip').textContent = rm.moodLabel ? `小屋心情 · ${rm.moodLabel}` : '心情不错';
      $('#ovStageTime').textContent = `${pad2(new Date().getHours())}:${pad2(new Date().getMinutes())} · ${en.night ? '夜已深' : '鲸鲸在线'}`;
      const pet = $('#ovPet'); const anim = animFor(ov); pet.src = `/web_assets/${anim}.webp`;
      const bubble = h.bubble || '主人，今天也一起好好过吧～';
      const bEl = $('#ovBubble'); bEl.textContent = bubble.length > 62 ? bubble.slice(0, 62) + '…' : bubble;
      const wmActive = (wm.activeJobs || []).length;
      $('#ovWatchChip').textContent = wm.enabled ? (wmActive ? `值班员 · 盯着 ${wmActive} 件事` : '值班员在线') : '值班员休息中';
      $('#ovScreenChip').textContent = sc.enabled ? (sc.pausedReason === 'sensitive_window' ? '同桌看到隐私窗口 · 闭眼中' : '同桌鲸鲸在陪') : '同桌鲸鲸休息中';
      const lg = ov.login || {};
      $('#ovLoginChip').textContent = lg.cookiesPersist ? '登录态已持久化' : '登录提醒待检查';
      $('#ovStatMode').textContent = `${m.label || '日常'}`;
      $('#ovStatModeSub').textContent = m.desc || '';
      $('#ovStatWatch').textContent = wmActive ? `盯着 ${wmActive} 个任务` : '安静待命';
      $('#ovStatWatchSub').textContent = `成功 ${wm.stats?.jobsFinished || 0} · 失败 ${wm.stats?.jobsFailed || 0} 次`;
      $('#ovStatScreen').textContent = sc.current ? (sc.current.activityLabel || '在看屏幕') : (sc.enabled ? '还没看屏幕' : '已关闭');
      $('#ovStatScreenSub').textContent = sc.current ? sc.current.summary.slice(0, 26) : '遇到隐私窗口会自己闭眼';
      $('#ovStatRoom').textContent = `Lv.${rm.level || 1} · ${rm.coins ?? 0} 小鱼干`;
      $('#ovStatRoomSub').textContent = `心情：${rm.moodLabel || '—'} · 亲密度 ${rm.affinity ?? 1}`;
      const d = (ov.diary || {}).latest || {};
      $('#ovDiaryDate').textContent = d.date ? `${d.date} · ${d.mood || '鲸鲸'} · 她的小日记` : '今天';
      $('#ovDiaryTitle').textContent = d.title ? `《${d.title}》` : '她的小日记';
      $('#ovDiaryBody').innerHTML = paragraphs(d.text || '今天还没有写下日记，点「翻开日记本」看看她的回忆吧。');
      const evs = ov.events || [];
      $('#ovEvents').innerHTML = evs.length ? evs.slice(0, 6).map((e) => `<div class="side-row"><div class="side-icon">${esc(sourceIcon(e.source))}</div><div class="side-row-main"><div class="side-row-title">${esc(e.label || '鲸鲸')}</div><div class="side-row-sub">${esc(e.remark || e.text || '…')}</div></div><time>${esc(ago(e.createdAt))}</time></div>`).join('') : '<div class="empty">最近很安静，鲸鲸在乖乖陪着你。</div>';
      refreshOverviewActivity();
      $('#sideLive').textContent = `已连接 · 鲸鲸的小书桌在线`;
      const room = ov.room; if (room) $('#playCoinsChip') && (document.getElementById('playCoinsChip').textContent = `🐟 ${room.coins} 条小鱼干`);
      refreshOverviewExtras(ov);
    } catch (e) {
      $('#sideLive').textContent = '连接断开了，正在等鲸鲸回来…';
    }
  }
  let extrasOverviewAt = 0;
  function refreshOverviewExtras(ov) {
    if (currentPage !== 'overview' || Date.now() - extrasOverviewAt < 26000) return;
    extrasOverviewAt = Date.now();
    if (diaryCache.latest) renderLatestDiary(diaryCache.latest);
  }
  $('#quickChatBtn')?.addEventListener('click', sendQuickChat);
  $('#quickChatInput')?.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.isComposing) sendQuickChat(); });
  let quickChatBusy = false;
  async function sendQuickChat() {
    if (quickChatBusy) return;
    const input = $('#quickChatInput'); const text = input.value.trim(); if (!text) { input.focus(); return; }
    quickChatBusy = true; const btn = $('#quickChatBtn'); btn.disabled = true; btn.innerHTML = '<span class="spinner"></span>';
    const box = $('#quickChatReply'); box.hidden = false; box.innerHTML = '<span class="muted">鲸鲸正在听…</span>';
    try {
      const res = await api('/api/chat', { method: 'POST', body: { text } });
      box.textContent = res.reply || res.replyText || '嗯嗯，我在听～';
      input.value = ''; refreshOverview();
    } catch (e) { box.textContent = e.message || '她刚才走神了，再说一次好吗？'; }
    finally { quickChatBusy = false; btn.disabled = false; btn.textContent = '说给她听'; }
  }

  /* ---------------------------------------------------------------- screen */
  let screenState = null;
  async function loadScreen() {
    try { const st = await api('/api/screen/state'); screenState = st; renderScreen(st); } catch (e) { toast(e.message, true); }
  }
  function renderScreen(st) {
    const cur = st.current;
    const enabled = !!st.enabled;
    $('#screenEnabledChip').textContent = enabled ? '同桌共视 · 开启' : '同桌共视 · 关闭';
    $('#screenEnabledChip').className = 'chip ' + (enabled ? 'good' : 'plain');
    $('#screenTimeChip').textContent = st.pausedReason === 'sensitive_window' ? '刚刚遇到隐私窗口' : (cur ? `最近观察 ${fmtClock(cur.createdAt)}` : '还没看过');
    $('#screenSummary').textContent = st.pausedReason === 'sensitive_window' ? '现在是隐私/登录/支付窗口，她把眼睛转开啦。' : (cur ? cur.summary : (enabled ? '她还没抬头看屏幕，点右上角“让她看一眼屏幕”或等她自己看。' : '同桌共视现在关着，她不会看屏幕。'));
    $('#screenRemark').textContent = cur && cur.notable && cur.remark ? `“${cur.remark}”` : (cur && cur.suggestion ? `小建议：${cur.suggestion}` : '');
    $('#screenEnabledSwitch').classList.toggle('on', enabled);
    $('#screenProactiveSwitch').classList.toggle('on', !!st.proactive);
    const cfg = st.config || {};
    $('#screenConfigLine').textContent = `大约每 ${cfg.observeIntervalSec || 40} 秒、屏幕有变化时才看一次；隐私/登录/密码/支付/无痕窗口自动跳过。已观察 ${st.stats?.analyses || 0} 次，主动搭话 ${st.stats?.notifications || 0} 次，保护隐私跳过 ${st.stats?.skippedSensitive || 0} 次。`;
    const recent = (st.recent || []).slice().reverse();
    $('#screenRecent').innerHTML = recent.length ? recent.map((r) => `<div class="memory-item"><time>${esc(fmtClock(r.createdAt))}</time><div>${esc(r.summary)}${r.remark ? `<div class="small muted" style="margin-top:2px">“${esc(r.remark)}”</div>` : ''}</div></div>`).join('') : '<div class="empty">还没有屏幕记忆，点右上角让她看一眼吧。</div>';
    if (st.lastError) $('#screenObserve').insertAdjacentHTML('beforeend', `<div class="notice warn" style="margin-top:12px">最近一次没看成：${esc(st.lastError)}</div>`);
  }
  $('#screenLookBtn')?.addEventListener('click', async () => {
    const btn = $('#screenLookBtn'); btn.disabled = true; const old = btn.textContent; btn.innerHTML = '<span class="spinner"></span> 正在看…';
    try {
      const res = await api('/api/screen/look', { method: 'POST', body: {} });
      if (res.skipped === 'sensitive_window') toast('现在是隐私窗口，鲸鲸不看屏幕哦～'); else if (res.ok) toast(res.notified ? '看啦，她刚好有话想说～' : '看完啦～'); else toast(res.error || '没看成', true);
      await loadScreen();
    } catch (e) { toast(e.message, true); } finally { btn.disabled = false; btn.textContent = old; }
  });
  $('#screenRefreshBtn')?.addEventListener('click', loadScreen);
  $('#screenEnabledSwitch')?.addEventListener('click', async () => { try { const st = await api('/api/screen/toggle', { method: 'POST', body: { enabled: !(screenState && screenState.enabled) } }); renderScreen(st); toast(st.enabled ? '同桌共视已开启' : '同桌共视已关闭，她不会看屏幕了'); } catch (e) { toast(e.message, true); } });
  $('#screenProactiveSwitch')?.addEventListener('click', async () => { try { const st = await api('/api/screen/proactive', { method: 'POST', body: { enabled: !(screenState && screenState.proactive) } }); renderScreen(st); toast(st.proactive ? '她会适时主动搭话' : '她只安静陪着，不主动搭话'); } catch (e) { toast(e.message, true); } });
  $('#screenAskBtn')?.addEventListener('click', async () => {
    const q = $('#screenAskInput').value.trim(); if (!q) { $('#screenAskInput').focus(); return; }
    const btn = $('#screenAskBtn'); btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> 鲸鲸正看着屏幕…'; const box = $('#screenAskResult'); box.hidden = false; box.textContent = '';
    try {
      const res = await api('/api/screen/ask', { method: 'POST', body: { question: q } });
      box.textContent = res.answer || res.error || '她没看清，再问一次吧。';
      if (res.observation) await loadScreen();
    } catch (e) { box.textContent = e.message; } finally { btn.disabled = false; btn.textContent = '让鲸鲸看着屏幕回答'; }
  });

  /* ----------------------------------------------------------------- modes */
  let modesData = null;
  const MODE_SEAL = { normal: '常', focus: '专', kitchen: '厨', movie: '影', sleep: '眠', away: '家' };
  async function loadModes() {
    try { modesData = await api('/api/modes/state'); modesData._fetchedAt = Date.now() / 1000; renderModes(modesData); if (currentPage === 'modes') loadMinutes(); } catch (e) { toast(e.message, true); }
  }
  function renderModes(st) {
    if (currentPage !== 'modes' && currentPage !== 'overview') return;
    const cur = st.current;
    if ($('#modesCurrentChip')) $('#modesCurrentChip').textContent = `现在：${st.label}模式`;
    const grid = $('#modeGrid'); if (!grid) return;
    grid.innerHTML = (st.available || []).map((m) => `<button class="mode-tile ${m.id === cur ? 'active' : ''}" data-mode="${m.id}"><span class="mode-seal">${esc(MODE_SEAL[m.id] || '鲸')}</span>${m.id === cur ? '<span class="mode-now">● 当前</span>' : ''}<div class="mode-name">${esc(m.label)}模式${m.quiet ? ' <span class="tiny" style="font-weight:400;opacity:.7">安静</span>' : ''}</div><div class="mode-desc">${esc(m.desc || '')}</div></button>`).join('');
    const timers = st.timers || [];
    const tl = $('#timerList'); if (tl) tl.innerHTML = timers.length ? timers.map((t) => `<div class="timer-item"><div><b>${esc(t.label)}</b><div class="tiny muted">${esc(t.mode || '')}模式中加入 · 共 ${t.minutes} 分钟</div></div><div class="row"><b data-timer="${esc(t.id)}">${fmtRemain(t.remainingSec)}</b><button class="btn sm ghost" data-cancel-timer="${esc(t.id)}">取消</button></div></div>`).join('') : '<div class="empty">没有正在走的计时器。</div>';
    const f = st.focus || {};
    const fi = $('#focusInfo');
    if (fi) {
      if (cur === 'focus') {
        const rem = f.nextBreakAt ? Math.max(0, Math.round(f.nextBreakAt - Date.now() / 1000)) : 0;
        fi.textContent = `专注模式进行中 · 大约 ${Math.ceil(rem / 60)} 分钟后，她会提醒你起来和鲸鲸动一动。不要闷头太久哦～`;
      } else fi.textContent = '切换到专注模式后，每隔一段时间她会提醒你起来和鲸鲸动一动。';
    }
    const aw = $('#awayAlerts');
    if (aw) {
      const alerts = st.awayAlerts || [];
      aw.innerHTML = alerts.length ? alerts.slice().reverse().map((a) => `<div class="report-item"><time>${esc(fmtDateTime(a.createdAt))}</time><div>${esc(a.remark || a.text)}</div></div>`).join('') : '<div class="empty">还没有看家小报告。进入看家模式后，有动静她会记在这里。</div>';
    }
  }
  function fmtRemain(sec) { sec = Math.max(0, Math.round(toSec(sec))); return `${pad2(Math.floor(sec / 60))}:${pad2(sec % 60)}`; }
  document.addEventListener('click', async (ev) => {
    const tile = ev.target.closest('[data-mode]');
    if (tile) {
      try { const res = await api('/api/modes/set', { method: 'POST', body: { mode: tile.dataset.mode } }); toast(`已切换到「${res.status?.label || tile.dataset.mode}」模式`); await loadModes(); refreshOverview(); } catch (e) { toast(e.message, true); }
      return;
    }
    const cancel = ev.target.closest('[data-cancel-timer]'); if (cancel) { try { await api('/api/modes/timer/cancel', { method: 'POST', body: { id: cancel.dataset.cancelTimer } }); await loadModes(); } catch (e) { toast(e.message, true); } }
  });
  $('#timerAddBtn')?.addEventListener('click', addTimerFromForm);
  $('#timerLabel')?.addEventListener('keydown', (e) => { if (e.key === 'Enter') addTimerFromForm(); });
  $('#timerMinutes')?.addEventListener('keydown', (e) => { if (e.key === 'Enter') addTimerFromForm(); });
  $$('.timer-preset').forEach((b) => b.addEventListener('click', () => { $('#timerMinutes').value = b.dataset.min; if (!$('#timerLabel').value.trim()) $('#timerLabel').value = $('#timerMinutes').value === '3' ? '泡杯茶' : ($('#timerMinutes').value === '5' ? '小憩一下' : '关火'); addTimerFromForm(); }));
  async function addTimerFromForm() {
    const label = $('#timerLabel').value.trim() || '计时'; const minutes = Number($('#timerMinutes').value || 0);
    if (!(minutes > 0)) { toast('分钟数要大于 0 哦～', true); return; }
    try { await api('/api/modes/timer', { method: 'POST', body: { label, minutes } }); $('#timerLabel').value = ''; toast(`好，${minutes} 分钟后提醒你「${label}」`); await loadModes(); } catch (e) { toast(e.message, true); }
  }
  $('#focusSnoozeBtn')?.addEventListener('click', async () => { try { await api('/api/modes/snooze_focus', { method: 'POST', body: { minutes: 10 } }); toast('好，那 10 分钟后她再来叫你～'); await loadModes(); } catch (e) { toast(e.message, true); } });

  /* ----- 陪看 / 会议小记 */
  let minutesState = null;
  async function loadMinutes() {
    try { minutesState = await api('/api/minutes/state'); minutesState._at = Date.now() / 1000; renderMinutes(minutesState); } catch (e) { /* 轻量功能，静默失败 */ }
  }
  function fmtDur(sec) { sec = Math.max(0, Math.round(toSec(sec))); const m = Math.floor(sec / 60); return `${pad2(m)}:${pad2(sec % 60)}`; }
  function renderMinutes(st) {
    const act = st.active; const box = $('#minutesActive'); if (!box) return;
    box.hidden = !act;
    $('#minutesStartBtn').disabled = !!act; $('#minutesKind').disabled = !!act; $('#minutesTitle').disabled = !!act;
    if (act) {
      $('#minutesActiveTitle').textContent = `${act.kind === 'watch' ? '🎬 陪看' : '📝 会议'} · ${act.title}`;
      $('#minutesDuration').textContent = fmtDur(act.durationSec);
      $('#minutesCounts').textContent = `环境语音 ${act.lineCount || 0} 条 · 手动要点 ${(act.notes || []).length} 条`;
      const tail = (act.lines || []).slice(-3).map((ln) => ln.text).join(' / ') || '（还没听到可记录的话，或环境很安静）';
      $('#minutesActivePreview').textContent = `最近听到：${tail.slice(0, 150)}`;
    }
    const hist = st.history || [];
    const wrap = $('#minutesHistory');
    wrap.innerHTML = hist.length ? hist.slice().reverse().slice(0, 8).map((h) => `<div class="row between" style="padding:9px 0;border-bottom:1px solid var(--line-soft)"><div><div class="entry-title">${esc(h.kind === 'watch' ? '🎬' : '📝')} 《${esc(h.title)}》</div><div class="tiny muted">${esc(h.date)} · 约 ${fmtDur(h.durationSec)} · ${h.lineCount || 0} 条语音 · ${esc(h.snippet || '暂无要点')}</div></div><button class="btn sm ghost" data-minutes-view="${esc(h.id)}">查看小记</button></div>`).join('') : '<div class="empty">还没有小记。开会或陪看时点「开始记录」试试～</div>';
  }
  $('#minutesStartBtn')?.addEventListener('click', async () => {
    try { const r = await api('/api/minutes/start', { method: 'POST', body: { kind: $('#minutesKind').value, title: $('#minutesTitle').value.trim() } }); if (!r.ok) { toast(r.message || '现在不能开始', true); return; } toast('小记开始啦，我会安静地帮你收着～'); $('#minutesTitle').value = ''; await loadMinutes(); } catch (e) { toast(e.message, true); }
  });
  async function addMinutesNote() { const inp = $('#minutesNoteInput'); const text = inp.value.trim(); if (!text) { inp.focus(); return; } try { const r = await api('/api/minutes/note', { method: 'POST', body: { text } }); if (!r.ok) { toast(r.message || '没记上', true); return; } inp.value = ''; toast('记下啦～'); await loadMinutes(); } catch (e) { toast(e.message, true); } }
  $('#minutesNoteBtn')?.addEventListener('click', addMinutesNote); $('#minutesNoteInput')?.addEventListener('keydown', (e) => { if (e.key === 'Enter') addMinutesNote(); });
  $('#minutesStopBtn')?.addEventListener('click', async () => {
    const b = $('#minutesStopBtn'); b.disabled = true; b.innerHTML = '<span class="spinner"></span> 正在整理…';
    try { const r = await api('/api/minutes/stop', { method: 'POST', body: {} }); if (!r.ok) { toast(r.message || '没有进行中的小记', true); return; } toast('小记整理好啦～'); const pre = $('#minutesPreview'); pre.hidden = false; pre.textContent = (r.record && r.record.markdown) || ''; minutesState = r.status; renderMinutes(r.status); pre.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); } catch (e) { toast(e.message, true); } finally { b.disabled = false; b.textContent = '结束并整理小记'; }
  });
  $('#minutesHistory')?.addEventListener('click', async (ev) => { const b = ev.target.closest('[data-minutes-view]'); if (!b) return; try { const r = await api('/api/minutes/get?id=' + encodeURIComponent(b.dataset.minutesView)); if (r.record) { const pre = $('#minutesPreview'); pre.hidden = false; pre.textContent = r.text || r.record.markdown || ''; pre.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); } else toast('这条小记找不到了', true); } catch (e) { toast(e.message, true); } });
  setInterval(() => { if (currentPage === 'modes' && minutesState && minutesState.active) { const d = $('#minutesDuration'); if (d) d.textContent = fmtDur((Number(minutesState.active.durationSec) || 0) + (Date.now() / 1000 - (minutesState._at || Date.now() / 1000))); } }, 1000);

  /* ------------------------------------------------------------------ play */
  let playPlans = null, playStatus = null;
  let exerciseSession = null, exerciseTick = null;
  let drawSession = null, drawColor = '#1d2b3a', drawSize = 9, drawDrawing = false, drawLast = null;
  let quizBusy = false, quizState = null;
  function switchPlayTab(tab) {
    $$('.play-tab[data-play]').forEach((b) => b.classList.toggle('active', b.dataset.play === tab));
    $$('#page-play .play-pane').forEach((p) => p.classList.toggle('active', p.id === 'play-' + tab));
    if (tab === 'draw') initDrawCanvasOnce();
  }
  $$('.play-tab[data-play]').forEach((b) => b.addEventListener('click', () => switchPlayTab(b.dataset.play)));
  async function loadPlay() {
    try {
      const [plans, st, room] = await Promise.all([api('/api/play/plans'), api('/api/play/state'), api('/api/room/state')]);
      playPlans = plans; playStatus = st;
      $('#playCoinsChip').textContent = `🐟 ${room.coins} 条小鱼干`;
      const list = $('#exPlanList');
      list.innerHTML = (plans.plans || []).map((p) => `<div class="plan-row"><div><b>${esc(p.title)}</b><span>${esc(p.subtitle || '')} · ${p.moves.map((m) => m.title).join(' / ')}</span></div><button class="btn sm" data-plan="${esc(p.id)}">开始</button></div>`).join('');
    } catch (e) { toast(e.message, true); }
  }
  document.addEventListener('click', (ev) => { const b = ev.target.closest('#page-play [data-plan]'); if (b) startExercise(b.dataset.plan); });
  async function startExercise(kind) {
    kind = kind || 'stretch';
    if (exerciseSession) stopExercise(false);
    switchPlayTab('exercise');
    try {
      const res = await api('/api/play/exercise/start', { method: 'POST', body: { kind } });
      const plan = res.plan; if (!plan) { toast('没有找到这个动作计划', true); return; }
      exerciseSession = { kind, plan, idx: 0, remain: plan.moves[0].seconds, paused: false, finished: false, finishing: false, lastTs: performance.now(), saidIdx: -1 };
      $('#exPlanView').hidden = true; $('#exActiveView').hidden = false;
      $('#exActivePlan').textContent = plan.subtitle || plan.title;
      renderExerciseMove(true);
      if (exerciseTick) clearInterval(exerciseTick);
      exerciseTick = setInterval(exerciseTickFn, 200);
      refreshOverview();
    } catch (e) { toast(e.message, true); }
  }
  function exerciseTickFn() {
    const s = exerciseSession; if (!s || s.paused || s.finished) { if (s) s.lastTs = performance.now(); return; }
    const now = performance.now(); const dt = Math.min(1.5, (now - s.lastTs) / 1000); s.lastTs = now;
    s.remain -= dt;
    const mv = s.plan.moves[s.idx]; if (s.remain <= 0) { nextExerciseMove(); return; }
    $('#exTimer').textContent = fmtRemain(Math.ceil(s.remain));
  }
  function renderExerciseMove(first = false) {
    const s = exerciseSession; if (!s) return;
    const mv = s.plan.moves[s.idx]; const total = s.plan.moves.length;
    $('#exStep').textContent = `${s.plan.title} · 第 ${s.idx + 1} / ${total} 个动作`;
    $('#exMoveTitle').textContent = mv.title; $('#exMoveCue').textContent = mv.cue; $('#exTimer').textContent = fmtRemain(Math.ceil(s.remain));
    $('#exSay').textContent = `鲸鲸说：${mv.say || ''}`;
    const asset = ANIM_SET.has(mv.track) ? mv.track : 'stretch'; $('#exPet').src = `/web_assets/${asset}.webp`;
    $('#exDots').innerHTML = s.plan.moves.map((m, i) => `<div class="move-dot ${i < s.idx ? 'done' : (i === s.idx ? 'now' : '')}"></div>`).join('');
    $('#exPauseBtn').textContent = s.paused ? '继续' : '暂停';
    if (s.saidIdx !== s.idx) { s.saidIdx = s.idx; speakCue(`${mv.title}。${mv.cue}`); }
  }
  function nextExerciseMove() {
    const s = exerciseSession; if (!s || s.finished) return;
    s.idx += 1;
    if (s.idx >= s.plan.moves.length) { finishExercise(); return; }
    s.remain = s.plan.moves[s.idx].seconds; renderExerciseMove();
  }
  $('#exPauseBtn')?.addEventListener('click', () => { const s = exerciseSession; if (!s) return; s.paused = !s.paused; s.lastTs = performance.now(); $('#exPauseBtn').textContent = s.paused ? '继续' : '暂停'; if (s.paused && window.speechSynthesis) try { window.speechSynthesis.cancel(); } catch {} });
  $('#exSkipBtn')?.addEventListener('click', () => { const s = exerciseSession; if (s) nextExerciseMove(); });
  $('#exQuitBtn')?.addEventListener('click', () => { stopExercise(false); toast('这次先到这里，下次再一起动一动～'); });
  function stopExercise(finished) {
    if (exerciseTick) { clearInterval(exerciseTick); exerciseTick = null; }
    exerciseSession = null; try { window.speechSynthesis && window.speechSynthesis.cancel(); } catch {}
    $('#exPlanView').hidden = false; $('#exActiveView').hidden = true;
  }
  async function finishExercise() {
    const s = exerciseSession; if (!s || s.finishing) return; s.finishing = true; s.finished = true; s.paused = true;
    if (exerciseTick) { clearInterval(exerciseTick); exerciseTick = null; }
    try {
      const res = await api('/api/play/exercise/complete', { method: 'POST', body: { kind: s.kind, elapsedSec: s.plan.moves.reduce((a, m) => a + m.seconds, 0) } });
      toast(`完成啦！奖励 ${res.coins || 3} 条小鱼干 🐟`); speakCue(s.plan.finishSay || '活动完啦！');
      $('#exPlanView').hidden = false; $('#exActiveView').hidden = true; exerciseSession = null;
      if (res.room) $('#playCoinsChip').textContent = `🐟 ${res.room.coins} 条小鱼干`;
      const planView = $('#exPlanView'); planView.insertAdjacentHTML('beforeend', `<div class="notice" style="margin-top:14px">🎉 ${esc(s.plan.finishSay || '活动完成啦！')}</div>`);
      setTimeout(() => { const n = planView.querySelector('.notice'); if (n) n.remove(); }, 9000);
      refreshOverview();
    } catch (e) { toast(e.message, true); s.finishing = false; s.finished = false; s.paused = false; s.lastTs = performance.now(); exerciseTick = setInterval(exerciseTickFn, 200); }
  }
  function speakCue(text) {
    try { if (!('speechSynthesis' in window) || localStorage.getItem('whalePlayMuted') === '1') return; const u = new SpeechSynthesisUtterance(text); u.lang = 'zh-CN'; u.rate = 1.03; u.pitch = 1.18; window.speechSynthesis.cancel(); window.speechSynthesis.speak(u); } catch {}
  }

  /* ----- 你画我猜 */
  let drawInit = false;
  function initDrawCanvasOnce() {
    if (drawInit) return; drawInit = true;
    const cv = $('#drawCanvas'); const ctx = cv.getContext('2d');
    ctx.fillStyle = '#fffdf8'; ctx.fillRect(0, 0, cv.width, cv.height); ctx.lineCap = 'round'; ctx.lineJoin = 'round';
    const pos = (e) => { const r = cv.getBoundingClientRect(); return { x: (e.clientX - r.left) * (cv.width / r.width), y: (e.clientY - r.top) * (cv.height / r.height) }; };
    cv.addEventListener('pointerdown', (e) => { if (e.button !== undefined && e.button !== 0) return; cv.setPointerCapture(e.pointerId); drawDrawing = true; drawLast = pos(e); ctx.beginPath(); ctx.fillStyle = drawColor === 'eraser' ? '#fffdf8' : drawColor; ctx.arc(drawLast.x, drawLast.y, (drawColor === 'eraser' ? drawSize * 1.8 : drawSize) / 2, 0, Math.PI * 2); ctx.fill(); e.preventDefault(); });
    cv.addEventListener('pointermove', (e) => { if (!drawDrawing) return; const p = pos(e); ctx.strokeStyle = drawColor === 'eraser' ? '#fffdf8' : drawColor; ctx.lineWidth = drawColor === 'eraser' ? drawSize * 1.8 : drawSize; ctx.beginPath(); ctx.moveTo(drawLast.x, drawLast.y); ctx.lineTo(p.x, p.y); ctx.stroke(); drawLast = p; e.preventDefault(); });
    const end = (e) => { if (drawDrawing) { drawDrawing = false; drawLast = null; } };
    cv.addEventListener('pointerup', end); cv.addEventListener('pointercancel', end); cv.addEventListener('pointerleave', end);
    $$('.swatch').forEach((b) => b.addEventListener('click', () => { $$('.swatch').forEach((x) => x.classList.remove('active')); b.classList.add('active'); drawColor = b.dataset.color; }));
    $('#drawSize').addEventListener('input', (e) => { drawSize = Number(e.target.value || 9); });
    $('#drawClearBtn').addEventListener('click', clearCanvas);
  }
  function clearCanvas() { const cv = $('#drawCanvas'); const ctx = cv.getContext('2d'); ctx.fillStyle = '#fffdf8'; ctx.fillRect(0, 0, cv.width, cv.height); }
  $('#drawStartBtn')?.addEventListener('click', startDrawGame);
  async function startDrawGame() {
    initDrawCanvasOnce(); const btn = $('#drawStartBtn'); btn.disabled = true;
    try {
      const res = await api('/api/play/draw/start', { method: 'POST', body: {} });
      if (!res.ok) { toast(res.message || '开局失败', true); return; }
      drawSession = { gameId: res.gameId, solved: false }; clearCanvas();
      $('#drawClue').textContent = `属于「${res.category}」，${res.hint}（${res.wordLength} 个字）`;
      $('#drawResult').className = 'guess-box'; $('#drawResult').textContent = '画好了就点“让鲸鲸猜猜看”。别写出答案文字哦～';
      $('#drawStatus').textContent = ''; $('#drawHintBtn').disabled = false; $('#drawGuessBtn').disabled = false;
    } catch (e) { toast(e.message, true); } finally { btn.disabled = false; }
  }
  $('#drawHintBtn')?.addEventListener('click', async () => {
    if (!drawSession) return;
    try { const r = await api('/api/play/draw/hint', { method: 'POST', body: {} }); if (r.ok) $('#drawClue').textContent = `属于「${r.category}」，${r.hint}（${r.wordLength} 个字）· 小提示：${r.extra}`; } catch (e) { toast(e.message, true); }
  });
  $('#drawGuessBtn')?.addEventListener('click', async () => {
    if (!drawSession || drawSession.solved) return;
    initDrawCanvasOnce(); if (!drawInit) return;
    const btn = $('#drawGuessBtn'); btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> 鲸鲸正在歪头看…';
    const box = $('#drawResult'); box.className = 'guess-box'; box.textContent = '鲸鲸凑近画板，认真地看起来了…';
    try {
      const cv = $('#drawCanvas'); const dataUrl = cv.toDataURL('image/jpeg', 0.78);
      const res = await api('/api/play/draw/guess', { method: 'POST', body: { image: dataUrl } });
      if (!res.ok) { box.textContent = res.message || res.error || '鲸鲸没看清，再让她猜一次吧～'; return; }
      const guesses = res.guesses || []; const gTxt = guesses.length ? `鲸鲸的猜测：<b>${esc(guesses.join('、'))}</b>` : '鲸鲸一时没猜出来';
      if (res.solved) {
        drawSession.solved = true; box.className = 'guess-box success';
        box.innerHTML = `🎉 猜对啦！答案是「<b>${esc(res.word)}</b>」～<br>${esc(res.reaction || '')}<br><span class="small muted">奖励 +${res.coins || 2} 条小鱼干，小鱼干现在有 ${res.room?.coins ?? '很多'} 条啦。</span>`;
        $('#drawGuessBtn').disabled = true; $('#drawStatus').textContent = '猜中啦！点“换一道题”再来一局'; toast(`你画我猜猜中啦！+${res.coins || 2} 小鱼干 🐟`); refreshOverview();
      } else {
        box.innerHTML = `${gTxt}<br>${esc(res.reaction || '唔……我猜对了吗？不对的话再让我看看嘛～')}<br><span class="small muted">还没猜中，可以再画清楚一点，或给个小提示后继续猜。</span>`;
      }
    } catch (e) { box.textContent = e.message || '鲸鲸走神了，再试一次吧～'; }
    finally { btn.disabled = !!drawSession?.solved; btn.textContent = '让鲸鲸猜猜看'; }
  });

  /* ----- 英语角 */
  $('#quizStartBtn')?.addEventListener('click', startQuiz);
  $('#quizAgainBtn')?.addEventListener('click', startQuiz);
  async function startQuiz() {
    if (quizBusy) return; quizBusy = true; $('#quizStartBtn').disabled = true; $('#quizAgainBtn').disabled = true;
    try {
      const q = await api('/api/play/quiz/start', { method: 'POST', body: {} });
      if (!q.ok) { toast(q.message || '题目没准备好', true); return; }
      quizState = q; $('#quizStartView').hidden = true; $('#quizDoneView').hidden = true; $('#quizPlayView').hidden = false; renderQuizQuestion(q, 0);
      $('#quizFeedback').textContent = '想好了就输入答案吧～'; $('#quizFeedback').className = 'guess-box';
    } catch (e) { toast(e.message, true); } finally { quizBusy = false; $('#quizStartBtn').disabled = false; $('#quizAgainBtn').disabled = false; }
  }
  function renderQuizQuestion(q, score) {
    quizState = q; const idx = (q.index ?? q.next?.index ?? 0);
    $('#quizProgressChip').textContent = `第 ${idx + 1} / ${q.total} 题`; $('#quizScoreChip').textContent = `答对 ${score ?? q.score ?? 0} 题`;
    $('#quizProgressBar').style.width = `${Math.round((idx / q.total) * 100)}%`;
    $('#quizMeaning').textContent = q.meaning; $('#quizHint').textContent = q.hint; $('#quizAnswerInput').value = ''; $('#quizAnswerInput').disabled = false; $('#quizSubmitBtn').disabled = false; $('#quizAnswerInput').focus();
  }
  $('#quizSubmitBtn')?.addEventListener('click', submitQuiz); $('#quizAnswerInput')?.addEventListener('keydown', (e) => { if (e.key === 'Enter') submitQuiz(); });
  async function submitQuiz() {
    if (quizBusy || !quizState) return; const ans = $('#quizAnswerInput').value.trim(); if (!ans) { $('#quizAnswerInput').focus(); return; }
    quizBusy = true; $('#quizSubmitBtn').disabled = true;
    try {
      const r = await api('/api/play/quiz/answer', { method: 'POST', body: { answer: ans } });
      const fb = $('#quizFeedback'); fb.className = 'guess-box' + (r.correct ? ' success' : '');
      fb.textContent = r.remark || (r.correct ? '答对啦！' : `正确答案是 ${r.answer}`);
      $('#quizScoreChip').textContent = `答对 ${r.score} 题`;
      if (r.room) $('#playCoinsChip').textContent = `🐟 ${r.room.coins} 条小鱼干`;
      if (r.finished) {
        $('#quizPlayView').hidden = true; $('#quizDoneView').hidden = false;
        $('#quizFinalScore').textContent = `${r.score} / ${r.total}`; $('#quizFinalRemark').textContent = r.remark || '鲸鲸给你鼓掌～';
        refreshOverview();
      } else if (r.next) {
        const total = r.next.total; const score = r.score;
        // 保留反馈两秒左右，但允许立即继续
        setTimeout(() => { if (quizState && quizState !== null) renderQuizQuestion({ index: r.next.index, total, meaning: r.next.meaning, hint: r.next.hint, score }, score); }, 950);
        $('#quizAnswerInput').disabled = true;
        setTimeout(() => { $('#quizAnswerInput').disabled = false; }, 960);
      }
    } catch (e) { toast(e.message, true); $('#quizSubmitBtn').disabled = false; }
    finally { quizBusy = false; $('#quizSubmitBtn').disabled = false; }
  }

  /* ------------------------------------------------------------------ diary */
  const diaryCache = { entries: [], latest: null, weekly: null };
  function switchDiaryTab(tab) {
    $$('.play-tab[data-diary]').forEach((b) => b.classList.toggle('active', b.dataset.diary === tab));
    $('#diary-log').hidden = tab !== 'log'; $('#diary-weekly').hidden = tab !== 'weekly'; $('#diary-growth').hidden = tab !== 'growth';
    if (tab === 'weekly') loadWeeklyIfAny(); if (tab === 'growth') loadGrowth();
  }
  $$('.play-tab[data-diary]').forEach((b) => b.addEventListener('click', () => switchDiaryTab(b.dataset.diary)));
  async function loadDiary() {
    try {
      const [list, latest] = await Promise.all([api('/api/diary/list?limit=14'), api('/api/diary/latest')]);
      diaryCache.entries = list.entries || []; diaryCache.latest = latest.entry || null;
      renderEntryList(); if (latest.entry) renderDiaryEntry(latest.entry);
      loadWeeklyIfAny(true);
    } catch (e) { toast(e.message, true); }
  }
  function renderEntryList() {
    const el = $('#diaryEntries'); const es = diaryCache.entries || [];
    el.innerHTML = es.length ? es.map((e) => `<button class="entry-btn ${diaryCache.latest && e.date === diaryCache.latest.date ? 'active' : ''}" data-date="${esc(e.date)}"><span class="entry-title">${esc(e.title || '鲸鲸的小日记')}</span><time>${esc(e.date)} · ${esc(e.mood || '')}</time></button>`).join('') : '<div class="empty">还没有日记，点右上角让她写一篇吧。</div>';
  }
  $('#diaryEntries')?.addEventListener('click', (ev) => { const b = ev.target.closest('[data-date]'); if (!b) return; const e = (diaryCache.entries || []).find((x) => x.date === b.dataset.date); if (e) renderDiaryEntry(e); $$('#diaryEntries .entry-btn').forEach((x) => x.classList.toggle('active', x === b)); });
  function renderDiaryEntry(e) {
    $('#diaryDate').textContent = `${e.date} · ${e.weekday || ''} · 心情：${e.mood || '鲸鲸'}`;
    $('#diaryTitle').textContent = `《${e.title || '鲸鲸的一天'}》`;
    $('#diaryBody').innerHTML = paragraphs(e.text || '今天还没有写下日记。');
  }
  function renderLatestDiary(e) { if (!e) return; $('#ovDiaryDate').textContent = `${e.date || ''} · ${e.mood || '鲸鲸'} · 她的小日记`; $('#ovDiaryTitle').textContent = `《${e.title || '鲸鲸的小日记'}》`; $('#ovDiaryBody').innerHTML = paragraphs(e.text || ''); }
  $('#diaryWriteBtn')?.addEventListener('click', async () => { const b = $('#diaryWriteBtn'); b.disabled = true; b.innerHTML = '<span class="spinner"></span> 写日记中…'; try { const r = await api('/api/diary/write', { method: 'POST', body: {} }); toast('今天的日记写好啦～'); diaryCache.latest = r.entry; renderDiaryEntry(r.entry); switchDiaryTab('log'); await loadDiary(); refreshOverview(); } catch (e) { toast(e.message, true); } finally { b.disabled = false; b.textContent = '写今天的日记'; } });
  $('#diaryRecallBtn')?.addEventListener('click', async () => { const q = $('#diaryRecallInput').value.trim(); if (!q) { $('#diaryRecallInput').focus(); return; } try { const r = await api('/api/diary/recall', { method: 'POST', body: { query: q } }); const box = $('#diaryRecallResult'); const es = r.entries || []; box.innerHTML = es.length ? es.map((e) => `<button class="entry-btn" data-recall-date="${esc(e.date)}"><span class="entry-title">${esc(e.title)}</span><time>${esc(e.date)}</time></button>`).join('') : '<div class="empty">没有翻到关于这个词的记忆呢。</div>'; } catch (e) { toast(e.message, true); } });
  $('#diaryRecallResult')?.addEventListener('click', (ev) => { const b = ev.target.closest('[data-recall-date]'); if (!b) return; const e = (diaryCache.entries || []).find((x) => x.date === b.dataset.recallDate); if (!e) return; renderDiaryEntry(e); const paper = $('#diaryPaper'); paper.scrollIntoView({ behavior: 'smooth', block: 'center' }); });
  function renderMarkdownLite(md) {
    const lines = String(md || '').split('\n'); let html = ''; let inList = false;
    const inline = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    for (const raw of lines) {
      const line = raw.trim();
      if (!line) { if (inList) { html += '</ul>'; inList = false; } continue; }
      if (line.startsWith('# ')) { if (inList) { html += '</ul>'; inList = false; } html += `<h1>${inline(line.slice(2))}</h1>`; }
      else if (line.startsWith('## ')) { if (inList) { html += '</ul>'; inList = false; } html += `<h2>${inline(line.slice(3))}</h2>`; }
      else if (line.startsWith('> ')) { if (inList) { html += '</ul>'; inList = false; } html += `<p class="lead">${inline(line.slice(2))}</p>`; }
      else if (line.startsWith('- ')) { if (!inList) { html += '<ul>'; inList = true; } html += `<li>${inline(line.slice(2))}</li>`; }
      else { if (inList) { html += '</ul>'; inList = false; } html += `<p>${inline(line)}</p>`; }
    }
    if (inList) html += '</ul>';
    return html;
  }
  function renderWeekly(w) {
    if (!w) return;
    const dl = w.range?.end ? `<div class="row" style="margin-bottom:12px"><a class="btn sm secondary" href="/diary/weekly_${esc(w.range.end)}.html" target="_blank" rel="noopener">打开可打印/分享的周报</a><span class="small muted">${esc(w.title || '')}</span></div>` : '';
    $('#weeklyPaper').innerHTML = dl + renderMarkdownLite(w.markdown || '');
  }
  async function loadWeeklyIfAny(silent = false) {
    try {
      if (!silent) $('#weeklyStatus').textContent = '正在整理这一周…';
      const r = await api('/api/diary/weekly', { method: 'POST', body: {} }); diaryCache.weekly = r.weekly; renderWeekly(r.weekly); $('#weeklyStatus').textContent = ''; if (!silent) toast('本周小报整理好啦～'); loadGrowth();
    } catch (e) { $('#weeklyStatus').textContent = ''; if (!silent) toast(e.message, true); }
  }
  $('#weeklyBtn')?.addEventListener('click', () => loadWeeklyIfAny(false));
  $('#reflectBtn')?.addEventListener('click', async () => {
    const b = $('#reflectBtn'); b.disabled = true; b.innerHTML = '<span class="spinner"></span> 鲸鲸在认真想…';
    try { const r = await api('/api/growth/reflect', { method: 'POST', body: { period: 'weekly' } }); renderReflections(r.growth?.reflections || []); toast('鲸鲸的周反思写好放进成长记录啦～'); loadGrowth(); } catch (e) { toast(e.message, true); } finally { b.disabled = false; b.textContent = '让鲸鲸写一篇周反思'; }
  });
  function renderReflections(refs) { const box = $('#reflectionBox'); const list = (refs || []).slice().reverse(); box.innerHTML = list.length ? list.slice(0, 3).map((r) => `<div class="diary-paper" style="margin-top:14px"><div class="diary-date">${esc(r.date)} · 鲸鲸的${r.period === 'weekly' ? '周' : '小'}反思</div><div class="diary-title" style="font-size:19px">“这周我学到的事”</div><div class="diary-body">${paragraphs(r.text)}</div></div>`).join('') : ''; }
  async function loadGrowth() {
    try {
      const g = await api('/api/growth/state');
      const prefs = g.preferences || [];
      $('#growthPrefs').innerHTML = prefs.length ? prefs.slice().reverse().map((p) => `<div class="growth-item"><div><p>“${esc(p.text)}”</p><div class="tiny muted">${esc(p.category || '约定')} · ${esc(p.source || '')}</div></div><button class="btn sm ghost" data-del-pref="${esc(p.id)}">忘掉</button></div>`).join('') : '<div class="empty">还没有约定，告诉鲸鲸“以后别……”或“我喜欢……”吧。</div>';
      const skills = g.skills || [];
      $('#growthSkills').innerHTML = skills.length ? skills.slice().reverse().map((s) => `<div class="skill-card"><b>${esc(s.title)}</b><div class="tiny muted">${esc((s.tags || []).join(' · '))} · 已用 ${s.uses || 1} 次</div><ol>${(s.steps || []).map((x) => `<li>${esc(x)}</li>`).join('')}</ol></div>`).join('') : '<div class="empty">还没有技能卡。她守到任务成功完成、或你教她一个流程后，会记在这里。</div>';
      const refs = g.reflections || []; $('#growthReflections').innerHTML = refs.length ? refs.slice().reverse().slice(0, 5).map((r) => `<div class="skill-card"><b>${esc(r.date)} · ${r.period === 'weekly' ? '周反思' : '日反思'}</b><p style="font-size:14px;line-height:1.75;margin-top:4px">${esc(r.text)}</p></div>`).join('') : '<div class="empty">还没有反思，去周报页让她写一篇吧。</div>';
      renderReflections(refs);
    } catch (e) { toast(e.message, true); }
  }
  $('#growthPrefAddBtn')?.addEventListener('click', addPreferenceFromInput); $('#growthPrefInput')?.addEventListener('keydown', (e) => { if (e.key === 'Enter') addPreferenceFromInput(); });
  async function addPreferenceFromInput() { const text = $('#growthPrefInput').value.trim(); if (!text) return; try { const r = await api('/api/growth/preference', { method: 'POST', body: { text, category: 'preference' } }); toast(r.message || '记住啦～'); $('#growthPrefInput').value = ''; await loadGrowth(); refreshOverview(); } catch (e) { toast(e.message, true); } }
  $('#growthPrefs')?.addEventListener('click', async (ev) => { const b = ev.target.closest('[data-del-pref]'); if (!b) return; try { const r = await api('/api/growth/preference/delete', { method: 'POST', body: { id: b.dataset.delPref } }); toast(r.message || '已经忘掉这条约定啦'); await loadGrowth(); refreshOverview(); } catch (e) { toast(e.message, true); } });
  $('#skillAddBtn')?.addEventListener('click', async () => { const title = $('#skillTitleInput').value.trim(); const steps = $('#skillStepsInput').value.trim(); if (!title || !steps) { toast('先写技能名称和步骤哦～', true); return; } try { const r = await api('/api/growth/skill', { method: 'POST', body: { title, steps } }); toast(r.message || '鲸鲸学会新技能啦～'); $('#skillTitleInput').value = ''; $('#skillStepsInput').value = ''; await loadGrowth(); } catch (e) { toast(e.message, true); } });

  /* ------------------------------------------------------------------- room */
  let roomData = null;
  async function loadRoom() {
    try { roomData = await api('/api/room/state'); renderRoom(roomData); } catch (e) { toast(e.message, true); }
  }
  function renderRoom(st) {
    if (!st || !st.ok) return;
    $('#roomCoinsChip').textContent = `🐟 ${st.coins} 条小鱼干`; $('#roomLevelChip').textContent = `Lv.${st.level}`;
    $('#roomMoodBar').style.width = `${Math.max(0, Math.min(100, st.mood))}%`; $('#roomMoodText').textContent = `${st.moodLabel} · ${st.mood}`;
    $('#roomAffinity').textContent = `${st.affinity}`; $('#roomExpBar').style.width = `${Math.round((st.progress || 0) * 100)}%`; $('#roomExpText').textContent = `${st.levelExp} / ${st.nextLevelExp}`;
    $('#roomBadgeText').textContent = `${st.moodLabel} · 亲密度 ${st.affinity} · ${st.equipped.length} 件装饰在屋里`;
    const scene = $('#roomScene'); const eq = new Set(st.equipped || []);
    const env = latestOverview?.environment || {}; const h = new Date().getHours(); const night = env.night ?? (h >= 19 || h < 6); const rain = !!env.rain || /rain|雨/i.test(String(env.weather || ''));
    scene.classList.toggle('night', !!night); scene.classList.toggle('rain', !!rain); scene.classList.toggle('daylight-dim', !!night);
    scene.classList.toggle('has-fairy', eq.has('fairy_lights')); scene.classList.toggle('has-plant', eq.has('shell_plant')); scene.classList.toggle('has-cat', eq.has('cat_cushion')); scene.classList.toggle('has-chest', eq.has('treasure_chest')); scene.classList.toggle('has-rain-curtain', eq.has('rain_curtain'));
    $('.tea-set', scene).style.display = eq.has('tea_set') ? 'flex' : 'none';
    $('.shelf', scene).style.display = (eq.has('bookshelf') || eq.has('record_player')) ? 'block' : 'none';
    $('.record-player', scene).style.display = eq.has('record_player') ? 'block' : 'none';
    $('.rain-curtain-deco', scene) && ($('.rain-curtain-deco', scene).style.display = eq.has('rain_curtain') ? 'block' : 'none');
    $('#roomPet').src = `/web_assets/${st.mood >= 65 ? 'giggle' : (st.mood >= 45 ? 'idle_breathe' : 'sleepy')}.webp`;
    $('#roomCheckinBtn').disabled = !st.canCheckin;
    $('#roomCheckinBtn').innerHTML = st.canCheckin ? '每日签到 <span class="tiny">(+5)</span>' : `今天已签到 · 连续 ${st.streak} 天`;
    const shop = $('#roomShop');
    shop.innerHTML = (st.items || []).map((it) => {
      let btn = '';
      if (!it.owned) btn = `<button class="btn sm ${st.coins >= it.price ? '' : 'secondary'}" data-buy="${esc(it.id)}" ${st.coins >= it.price ? '' : 'disabled'}>${it.price} 小鱼干 · 买下</button>`;
      else btn = `<button class="btn sm ${it.equipped ? 'secondary' : ''}" data-equip="${esc(it.id)}">${it.equipped ? '收起来' : '摆出来'}</button>`;
      return `<div class="shop-item"><b>${esc(it.name)} ${it.owned ? '<span class="tiny muted">已拥有</span>' : ''}</b><div class="desc">${esc(it.desc)}</div><div class="row">${btn}</div></div>`;
    }).join('');
    const recent = st.recent || [];
    $('#roomRecent').innerHTML = recent.length ? recent.slice().reverse().slice(0, 7).map((r) => `<div class="report-item"><time>${esc(fmtDateTime(r.at))}</time><div class="small">${esc(r.text)}</div></div>`).join('') : '<div class="empty">还没有记录，快和鲸鲸玩一玩吧。</div>';
  }
  async function roomAction(action, extra = {}, say = '') {
    try {
      const before = roomData;
      const res = await api('/api/room/action', { method: 'POST', body: { action, ...extra } });
      if (res.state) { roomData = res.state; renderRoom(res.state); }
      if (say) $('#roomSay').textContent = res.ok ? `“${say}”` : `鲸鲸：${say}`;
      if (res.ok) {
        $('#roomSay').textContent = `“${res.message || say}”`;
        if (action === 'pet') { $('#roomScene').classList.remove('petted'); void $('#roomScene').offsetWidth; $('#roomScene').classList.add('petted'); }
        if (res.coins !== undefined) toast(`获得 ${res.gain ?? res.coins} 条小鱼干～`);
      } else toast(res.message || '暂时不可以哦', true);
      refreshOverview();
    } catch (e) { toast(e.message, true); }
  }
  $('#roomPetBtn')?.addEventListener('click', () => roomAction('pet'));
  $('#roomFeedBtn')?.addEventListener('click', () => roomAction('feed'));
  $('#roomCheckinBtn')?.addEventListener('click', () => roomAction('checkin'));
  $('#roomShop')?.addEventListener('click', (ev) => { const b = ev.target.closest('[data-buy]'); if (b) { const item = (roomData?.items || []).find((x) => x.id === b.dataset.buy); roomAction('buy', { item: b.dataset.buy }); return; } const e = ev.target.closest('[data-equip]'); if (e) roomAction('toggle_item', { item: e.dataset.equip }); });

  /* ----------------------------------------------------------------- studio */
  let creatorData = null; let selectedThemes = new Set(['wave_hello', 'happy', 'giggle', 'love']);
  async function loadCreator() {
    try {
      creatorData = await api('/api/creator/state'); renderCreator(creatorData);
    } catch (e) { toast(e.message, true); }
  }
  function renderCreator(st) {
    $('#studioTracksChip').textContent = `鲸鲸动画素材 · ${st.tracksAvailable || 0} 条可用`;
    const themes = st.themes || [];
    const tEl = $('#stickerThemes'); if (tEl && !tEl.dataset.ready) {
      tEl.innerHTML = themes.map((t) => `<button class="theme-chip ${selectedThemes.has(t.id) ? 'on' : ''}" data-theme="${esc(t.id)}">${esc(t.caption)}</button>`).join(''); tEl.dataset.ready = '1';
    } else if (tEl) { $$('.theme-chip', tEl).forEach((b) => b.classList.toggle('on', selectedThemes.has(b.dataset.theme))); }
    const gallery = $('#stickersGallery');
    const items = (st.items || []).filter((x) => x.kind === 'sticker');
    gallery.innerHTML = items.map((it) => `<figure><a href="/creator/${esc(it.gif || it.png)}" target="_blank" rel="noopener"><img loading="lazy" src="/creator/${esc(it.png)}" alt="${esc(it.caption)}"></a><figcaption>${esc(it.caption)} ${it.gif ? '· GIF' : ''}</figcaption></figure>`).join('');
    const comics = (st.items || []).filter((x) => x.kind === 'comic');
    if (comics.length) { const c = comics[0]; $('#comicPreview').innerHTML = `<div class="row" style="margin-top:12px"><img class="comic-preview" src="/creator/${esc(c.image)}?t=${Math.floor(Date.now() / 1000)}" alt="鲸鲸的一天四格漫画"><div class="stack"><a class="btn sm secondary" href="/creator/${esc(c.image)}" download>下载小漫画 PNG</a><a class="btn sm ghost" href="/creator/${esc(c.image)}" target="_blank" rel="noopener">打开大图</a></div></div>`; }
    const radios = (st.items || []).filter((x) => x.kind === 'radio');
    if (radios.length) { const r = radios[0]; const box = $('#radioResult'); box.innerHTML = `<div class="radio-box"><div class="row between"><b>${esc(r.title || '鲸鲸电台')}</b><span class="tiny muted">${r.audio ? '已生成音频' : '文字稿'}</span></div>${r.audio ? `<audio controls preload="metadata" src="/creator/${esc(r.audio)}?t=${Math.floor(Date.now() / 1000)}"></audio>` : `<div class="tiny muted">${esc(r.audioError || '本次只生成了文字稿')}</div>`}<div class="script" id="radioScriptText"></div></div>`; if (r.script) $('#radioScriptText').textContent = r.script; else { fetch('/creator/' + encodeURI(r.markdown)).then((x) => x.text()).then((t) => { const e = $('#radioScriptText'); if (e) e.textContent = t.replace(/^\uFEFF?#[^\n]*\n+/, '').trim(); }).catch(() => {}); } }
    $('#overlayUrlText').textContent = `${location.origin}/hub/overlay.html?preview=1`;
  }
  $('#stickerThemes')?.addEventListener('click', (ev) => { const b = ev.target.closest('[data-theme]'); if (!b) return; const id = b.dataset.theme; if (selectedThemes.has(id)) selectedThemes.delete(id); else selectedThemes.add(id); b.classList.toggle('on'); });
  async function generateStickers(themes) {
    const status = $('#stickersStatus'); status.innerHTML = '<span class="spinner"></span> 正在给表情包加字幕…';
    const btns = [$('#stickersAllBtn'), $('#stickersPickBtn')]; btns.forEach((b) => b.disabled = true);
    try {
      const res = await api('/api/creator/stickers', { method: 'POST', body: themes ? { themeIds: themes } : {} });
      const count = res.pack?.count || 0; toast(count ? `生成好啦！共 ${count} 个表情包～` : (res.error || '没生成成功', true));
      status.textContent = count ? `最新一批 ${count} 个，已经放到下面啦` : '';
      if (res.status) renderCreator(res.status);
    } catch (e) { status.textContent = ''; toast(e.message, true); } finally { btns.forEach((b) => b.disabled = false); }
  }
  $('#stickersAllBtn')?.addEventListener('click', () => generateStickers(null));
  $('#stickersPickBtn')?.addEventListener('click', () => { const pick = Array.from(selectedThemes); if (!pick.length) { toast('先点几个喜欢的梗吧～', true); return; } generateStickers(pick); });
  $('#comicBtn')?.addEventListener('click', async () => {
    const b = $('#comicBtn'); b.disabled = true; b.innerHTML = '<span class="spinner"></span> 正在画…'; $('#comicStatus').textContent = '';
    try { const res = await api('/api/creator/comic', { method: 'POST', body: {} }); if (res.ok) { toast('今日小漫画画好啦～'); if (res.status) renderCreator(res.status); $('#comicStatus').textContent = '《鲸鲸的一天》更新啦'; } else toast(res.message || res.error || '生成失败', true); } catch (e) { toast(e.message, true); } finally { b.disabled = false; b.textContent = '生成今日小漫画'; }
  });
  $('#radioBtn')?.addEventListener('click', async () => {
    const b = $('#radioBtn'); b.disabled = true; b.innerHTML = '<span class="spinner"></span> 鲸鲸正在录音…'; $('#radioStatus').textContent = '合成语音可能要几秒钟…';
    try { const kind = $('#radioKind').value; const res = await api('/api/creator/radio', { method: 'POST', body: { kind } }); if (res.ok) { toast(res.radio?.audio ? '电台录好啦～' : '文字稿写好，音频这次没合成成功'); if (res.status) renderCreator(res.status); $('#radioStatus').textContent = res.radio?.audio ? '' : (res.radio?.audioError || ''); } else toast(res.error || '生成失败', true); } catch (e) { toast(e.message, true); } finally { b.disabled = false; b.textContent = '录一期电台'; $('#radioStatus').textContent = ''; }
  });
  $('#overlayCopyBtn')?.addEventListener('click', () => copyText($('#overlayUrlText').textContent, '挂件地址已复制'));
  $('#overlayPreviewBtn')?.addEventListener('click', () => { const box = $('#overlayPreview'); box.innerHTML = `<iframe src="/hub/overlay.html?preview=1" title="鲸鲸直播挂件预览" style="width:100%;max-width:460px;height:560px;border:0;border-radius:18px;background:#f7f3ea"></iframe>`; });

  /* ------------------------------------------------------------------ pocket */
  let pocketInfo = null;
  async function loadPocket() {
    try {
      const [pairing, status] = await Promise.all([api('/api/pocket/pairing'), api('/api/pocket/status')]);
      pocketInfo = pairing;
      $('#pocketPairLink').textContent = pairing.pairLink || '—'; $('#pocketCode').textContent = pairing.code || '—';
      let apkUrl = '';
      try { if (pairing.pairLink) apkUrl = new URL('/whale-pocket/download/whale-pocket.apk', new URL(pairing.pairLink, location.href).origin).href; } catch { apkUrl = ''; }
      window.__pocketApkUrl = apkUrl;
      const apkCard = $('#pocketApkCard'); if (apkCard) apkCard.hidden = !apkUrl;
      const apkBtn = $('#pocketApkDownloadBtn'); if (apkBtn && apkUrl) apkBtn.href = apkUrl;
      $('#pocketCopyLinkBtn').style.display = pairing.pairLink ? '' : 'none'; $('#pocketOpenLinkBtn').style.display = pairing.pairLink ? '' : 'none';
      const chip = $('#pocketConnChip'); chip.textContent = !status.enabled ? '远程连接已关闭' : (status.connected ? '已连接自建 HTTPS 中转' : '中转连接中…'); chip.className = 'chip ' + (!status.enabled ? 'plain' : (status.connected ? 'good' : 'plain'));
      const line = $('#pocketStatusLine'); line.textContent = !status.enabled ? '已关闭：手机暂时无法远程访问鲸鲸。' : (status.connected ? `家端在线 · 已处理 ${status.handledRequests || 0} 个手机请求${status.lastError ? ' · 最近提示：' + status.lastError : ''}` : `正在连接中转${status.lastError ? '（' + status.lastError + '）' : ''}…`);
      $('#pocketSwitch').classList.toggle('on', !!status.enabled);
    } catch (e) { $('#pocketConnChip').textContent = '读取失败'; }
  }
  $('#pocketCopyLinkBtn')?.addEventListener('click', () => copyText(pocketInfo?.pairLink || '', '配对链接已复制，快去发给自己的手机吧'));
  $('#pocketCopyApkBtn')?.addEventListener('click', () => copyText(window.__pocketApkUrl || '', '安卓 App 下载链接已复制，发给自己手机打开就能安装'));
  $('#pocketCopyCodeBtn')?.addEventListener('click', () => copyText(pocketInfo?.code || '', '配对码已复制'));
  $('#pocketOpenLinkBtn')?.addEventListener('click', () => { if (pocketInfo?.pairLink) window.open(pocketInfo.pairLink, '_blank', 'noopener'); });
  $('#pocketResetBtn')?.addEventListener('click', async () => { if (!confirm('重置后，旧手机上保存的配对码会立刻失效，需要用新链接重新配对。要继续吗？')) return; try { pocketInfo = await api('/api/pocket/pairing/reset', { method: 'POST', body: {} }); await loadPocket(); toast('已重置配对码，旧手机需要重新配对'); } catch (e) { toast(e.message, true); } });
  $('#pocketSwitch')?.addEventListener('click', async () => { try { const st = await api('/api/pocket/toggle', { method: 'POST', body: {} }); toast(st.enabled ? '手机远程访问已开启' : '手机远程访问已关闭'); await loadPocket(); } catch (e) { toast(e.message, true); } });

  /* ------------------------------------------------------- 她的动静 · 活动账本 */
  const ACT_SEAL = { chat: '聊', proactive: '说', bubble: '泡', voice: '声', event: '事', sense: '感', modes: '模', play: '玩', room: '家', diary: '记', growth: '长', creator: '创', minutes: '录', pocket: '袋', settings: '设', system: '系', errors: '错' };
  function actSeal(ev) { if (ev.status === 'error' || ev.status === 'failed') return '错'; return ACT_SEAL[ev.category] || '鲸'; }
  function actCatClass(ev) { return (ev.status === 'error' || ev.status === 'failed') ? 'errors' : String(ev.category || 'event'); }
  function actBadgeClass(status) { if (['ok', 'spoken', 'shown', 'requested', 'delivered'].includes(status)) return 'good'; if (['error', 'failed'].includes(status)) return 'bad'; if (['skipped', 'queued'].includes(status)) return 'warn'; return ''; }
  function clipText(value, n = 700) { const s = String(value ?? ''); return s.length > n ? s.slice(0, n) + '…' : s; }
  function fmtClockSec(ts) { return new Date((Number(ts) || 0) * 1000).toLocaleTimeString('zh-CN', { hour12: false }); }
  function actMetaHtml(ev) {
    const m = ev.meta || {}; const bits = [];
    bits.push(`<span>来源：${esc(ev.sourceLabel || ev.source || '鲸鲸')}</span>`);
    if (m.reasonLabel) bits.push(`<span class="act-reason">原因：${esc(m.reasonLabel)}</span>`);
    if (m.trigger) bits.push(`<span>触发：${esc(m.trigger)}</span>`);
    if (Array.isArray(m.tools) && m.tools.length) bits.push(`<span>用了 ${m.tools.length} 个工具：${esc(m.tools.slice(0, 4).join('、'))}</span>`);
    if (m.memoryAdded) bits.push('<span class="act-note">已记入消息记录与回忆</span>');
    if (m.turnId !== undefined && m.turnId !== null && m.turnId !== '') bits.push(`<span>消息 #${esc(m.turnId)}</span>`);
    if (m.cancelled) bits.push('<span>你取消了这一轮</span>');
    return bits.join('');
  }
  function actItemHtml(ev) {
    const cls = ['act-item', 'cat-' + actCatClass(ev)]; if (ev.visibility === 'ambient') cls.push('ambient');
    const status = String(ev.status || 'ok'); const badge = ev.statusLabel || status;
    return `<article class="${cls.join(' ')}" data-act-id="${esc(ev.id)}"><time class="act-time">${esc(fmtClockSec(ev.ts))}</time><div class="act-mark" aria-hidden="true">${esc(actSeal(ev))}</div><div class="act-body"><div class="act-head"><b class="act-title">${esc(ev.title || '鲸鲸的小动静')}</b><span class="act-badge ${esc(actBadgeClass(status))}">${esc(badge)}</span></div>${ev.detail ? `<p class="act-detail">${esc(clipText(ev.detail, 760))}</p>` : ''}<div class="act-meta">${actMetaHtml(ev)}</div></div></article>`;
  }
  function actCompactHtml(ev) {
    return `<div class="side-row ov-act-row" data-go="activity" title="查看她的全部动静"><div class="side-icon">${esc(actSeal(ev))}</div><div class="side-row-main"><div class="side-row-title">${esc(ev.title || '鲸鲸的小动静')}</div><div class="side-row-sub">${esc(clipText(ev.detail || ev.statusLabel || '…', 64))}</div></div><time>${esc(ago(ev.ts))}</time></div>`;
  }
  async function refreshOverviewActivity() {
    try {
      const res = await api('/api/activity?limit=6&category=notable'); const events = res.events || [];
      const el = $('#ovEvents'); if (!el || currentPage !== 'overview') return;
      el.innerHTML = events.length ? events.map(actCompactHtml).join('') : '<div class="empty">最近很安静，鲸鲸在乖乖陪着你。</div>';
    } catch { /* 保留 overview 自带的兜底事件列表 */ }
  }
  let activityItems = [], activityHasMore = false, activityLoading = false, activityCat = 'notable', activityQ = '', activitySeq = 0, activitySignature = '', activitySearchTimer = null;
  function renderActivityNow(st, ov) {
    if (!$('#activityNow')) return;
    const m = (ov && ov.mode) || {}; const rm = (ov && ov.room) || {};
    $('#actNowMode').textContent = m.label ? `${m.label}模式` : '—';
    $('#actNowModeSub').textContent = `${m.quiet ? '安静陪伴中 · ' : ''}${m.desc || '正在读取她此刻的陪伴方式…'}`;
    const a = (st && st.activity) || {}; const busy = !!(st && st.busy);
    $('#actNowBusy').textContent = busy ? (a.label || '正在认真处理一件事') : '现在没在忙';
    $('#actNowBusySub').textContent = busy ? (a.detail || st.busyPreview || '你交给她的任务正在执行') : `记住 ${st?.memoryCount ?? '—'} 件事 · 聊过 ${st?.turns ?? '—'} 次 · 空闲时自己玩或陪你`;
    const sc = (ov && ov.screen) || {}; const cur = sc.current || {};
    $('#actNowScreen').textContent = sc.enabled ? (sc.pausedReason === 'sensitive_window' ? '看到隐私窗口，闭眼中' : (cur.activityLabel || '在陪你看屏幕')) : '同桌共视休息中';
    $('#actNowScreenSub').textContent = sc.enabled ? (cur.summary ? clipText(cur.summary, 54) : '开启着，有变化时她才会抬头看') : '她不会看屏幕；需要时可在「同桌鲸鲸」里开启';
    const wm = (ov && ov.watchman) || {}; const activeJobs = wm.activeJobs || []; const en = (ov && ov.eyes) || {};
    $('#actNowWatch').textContent = activeJobs.length ? `盯着 ${activeJobs.length} 个任务` : (wm.enabled ? '值班员在线' : '值班员休息中');
    $('#actNowWatchSub').textContent = `感官${en.enabled ? '开启' : '关闭'} · 小屋心情 ${rm.moodLabel || '—'}`;
  }
  function renderActivityFeed() {
    const el = $('#activityFeed'); if (!el) return;
    el.innerHTML = activityItems.length ? activityItems.map(actItemHtml).join('') : `<div class="empty">${activityQ ? '没有搜到相关的记录，换个词试试看～' : '这里还空空的。她下一次主动说话、冒泡、看屏幕或你和她聊天时，会立刻记在这里。'}</div>`;
    const more = $('#activityMoreBtn'); if (more) more.hidden = !activityHasMore;
    const hint = $('#activityMoreHint'); if (hint) hint.textContent = activityHasMore ? `已显示最新 ${activityItems.length} 条` : (activityItems.length ? `已经翻到底啦 · 共显示 ${activityItems.length} 条` : '');
  }
  function renderActivityAside(summary, logFile) {
    const s = summary || {};
    if ($('#actTodayCount')) $('#actTodayCount').textContent = String(s.todayCount ?? 0);
    const counts = $('#activityCounts');
    if (counts) {
      const arr = s.todayByCategory || [];
      counts.innerHTML = arr.length ? arr.slice(0, 8).map((c) => `<span class="activity-count-pill"><span>${esc(c.label)}</span><b>${esc(c.count)}</b></span>`).join('') : '<span class="small muted">今天还没有记录，她大概在安静陪你。</span>';
    }
    const pathEl = $('#activityLogPath');
    if (pathEl && logFile) pathEl.textContent = logFile;
  }
  async function loadActivity(opts = {}) {
    const silent = !!opts.silent;
    if (activityLoading) return;
    activityLoading = true; const seq = ++activitySeq;
    try {
      const qs = new URLSearchParams({ limit: '40', category: activityCat });
      if (activityQ) qs.set('q', activityQ);
      const [res, st, ov] = await Promise.all([api('/api/activity?' + qs.toString()), api('/api/status').catch(() => ({})), api('/api/pocket/overview').catch(() => ({}))]);
      if (seq !== activitySeq) return;
      const events = res.events || [];
      const sig = JSON.stringify(events);
      if (!silent || sig !== activitySignature) {
        activitySignature = sig; activityItems = events; activityHasMore = !!res.hasMore;
        if (currentPage === 'activity' || !silent) { renderActivityNow(st, ov); renderActivityFeed(); renderActivityAside(res.summary || {}, res.logFile || (res.summary || {}).logFile || ''); }
      } else if (currentPage === 'activity') {
        renderActivityNow(st, ov); renderActivityAside(res.summary || {}, res.logFile || (res.summary || {}).logFile || '');
      }
    } catch (e) {
      if (!silent) { const el = $('#activityFeed'); if (el) el.innerHTML = `<div class="empty">账本暂时翻不开：${esc(e.message || '本地服务没响应')}</div>`; }
    } finally { activityLoading = false; }
  }
  async function loadMoreActivity() {
    if (activityLoading || !activityItems.length) return;
    const lastId = activityItems[activityItems.length - 1].id; if (!lastId) return;
    activityLoading = true; const seq = ++activitySeq; const btn = $('#activityMoreBtn'); if (btn) btn.disabled = true;
    try {
      const qs = new URLSearchParams({ limit: '40', category: activityCat, beforeId: String(lastId) }); if (activityQ) qs.set('q', activityQ);
      const res = await api('/api/activity?' + qs.toString()); if (seq !== activitySeq) return;
      const older = res.events || []; activityItems = activityItems.concat(older); activityHasMore = !!res.hasMore; renderActivityFeed();
    } catch (e) { toast(e.message || '加载更早的记录失败', true); }
    finally { activityLoading = false; if (btn) btn.disabled = false; }
  }
  $$('.activity-tab').forEach((b) => b.addEventListener('click', () => {
    activityCat = b.dataset.acat || 'all';
    $$('.activity-tab').forEach((x) => { const on = x === b; x.classList.toggle('active', on); x.setAttribute('aria-selected', on ? 'true' : 'false'); });
    activityItems = []; activitySignature = ''; loadActivity({});
  }));
  $('#activitySearch')?.addEventListener('input', (e) => {
    clearTimeout(activitySearchTimer);
    const value = e.target.value.trim();
    activitySearchTimer = setTimeout(() => { activityQ = value; activityItems = []; activitySignature = ''; loadActivity({}); }, 280);
  });
  $('#activityRefreshBtn')?.addEventListener('click', () => loadActivity({}));
  $('#activityMoreBtn')?.addEventListener('click', loadMoreActivity);
  $('#activityLogCopyBtn')?.addEventListener('click', () => copyText($('#activityLogPath')?.textContent || '', '日志位置已复制'));

  /* ------------------------------------------------------------ page loading */
  const loaders = { overview: refreshOverview, activity: () => loadActivity({}), screen: loadScreen, modes: loadModes, play: loadPlay, diary: loadDiary, room: loadRoom, studio: loadCreator, pocket: loadPocket };
  async function loadPage(page) { const fn = loaders[page]; if (fn) await fn(); }
  window.addEventListener('hashchange', () => { const page = location.hash.replace(/^#/, '') || 'overview'; if (page !== currentPage) navigate(page, { noHash: true }); });
  // periodic lightweight refresh for the active page
  setInterval(() => {
    if (document.hidden) return;
    if (currentPage === 'overview') refreshOverview();
    else if (currentPage === 'activity') loadActivity({ silent: true });
    else if (currentPage === 'screen') loadScreen();
    else if (currentPage === 'modes') loadModes();
    else if (currentPage === 'room') loadRoom();
    else if (currentPage === 'pocket') loadPocket();
  }, 12000);
  setInterval(() => { if (!document.hidden && currentPage === 'activity') loadActivity({ silent: true }); }, 4000);
  setInterval(() => { // local countdown display for modes
    if (currentPage === 'modes') { $$('[data-timer]').forEach((el) => { const t = (modesData?.timers || []).find((x) => x.id === el.dataset.timer); if (!t) return; const gone = (Date.now() / 1000) - (modesData._fetchedAt || Date.now() / 1000); el.textContent = fmtRemain(Math.max(0, t.remainingSec - gone)); }); }
  }, 1000);
  window.addEventListener('beforeunload', () => { if (exerciseTick) clearInterval(exerciseTick); try { window.speechSynthesis && window.speechSynthesis.cancel(); } catch {} });
  (async function init() {
    try { await refreshOverview(); loaded.add('overview'); } catch {}
    const initial = (location.hash || '#overview').replace(/^#/, '') || 'overview';
    if (initial !== 'overview') await navigate(initial, { noHash: true });
    // preload frequently used frames
    ['idle_breathe', 'happy', 'wave_hello'].forEach((id) => { const im = new Image(); im.src = `/web_assets/${id}.webp`; });
  })();
})();
