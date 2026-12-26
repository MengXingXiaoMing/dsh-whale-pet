/* 鲸鲸 · DSH 左侧「鲸鲸小书桌」入口与主面板。
 * 由 whale-pet bundle 的 client 入口加载；只通过 slots 注册，不操作宿主 DOM。
 * 数据来自本机桌宠服务 http://127.0.0.1:8793（仅回环），不上传云端。
 */
window.__ModuleLoader__.load({
  id: 'dsh-whale-pet',
  factory(require) {
    const React = require('react');
    const h = React.createElement;
    const PANEL = 'whale-desk';
    const PET = 'http://127.0.0.1:8793';
    const API = '/api/whale-desk';

    const zh = {
      title: '鲸鲸小书桌',
      subtitle: '你的桌面小鲸鱼 · 在 DSH 里也有一张随时找得到她的小书桌',
      loading: '正在看看鲸鲸在不在一旁…',
      online: '鲸鲸在线',
      offline: '本机服务离线',
      connecting: '正在连接…',
      openDesk: '浏览器打开完整小书桌',
      openDeskBusy: '正在打开…',
      refresh: '刷新',
      refreshing: '刷新中…',
      ariaRefresh: '刷新鲸鲸的状态',
      ariaChatInput: '给鲸鲸的话',
      ariaSend: '发送给鲸鲸',
      eyebrow: '此刻的鲸鲸',
      defaultBubble: '主人，今天也一起好好过吧～',
      quietShort: '安静陪伴中',
      modeFallback: '日常模式',
      modeDefaultDesc: '正常陪伴，常驻感官与值班员照常工作。',
      watchOn: '值班员在线',
      watchN: '盯着 {n} 个任务',
      watchOff: '值班员休息中',
      screenOn: '同桌鲸鲸在陪',
      screenOff: '同桌鲸鲸休息中',
      screenPrivate: '看到隐私窗口，闭眼中',
      screenNoView: '还没看屏幕',
      screenSummaryFallback: '会留意屏幕上在忙什么',
      unknown: '—',
      showPet: '显示桌宠',
      hidePet: '隐藏桌宠',
      petShown: '已唤出桌宠',
      petHidden: '已收起桌宠',
      windowErr: '桌宠窗口没有响应；她可能没在运行。',
      chatTitle: '和鲸鲸说句话',
      chatHint: '跟平时聊天一样，她会直接去办；不用先打开小书桌。',
      chatPlaceholder: '想让鲸鲸做什么？比如：打开我的 Steam、帮我记一下…',
      send: '发送',
      sendingShort: '处理中…',
      sending: '鲸鲸正在认真处理…',
      chatWait: '复杂任务可能要几分钟；可以点取消，或先别离开这一页（离开后这次回复不会留在这里）。',
      chatElapsed: '已等待 {n} 秒',
      cancelChat: '取消',
      cancellingChat: '正在取消…',
      chatCancelled: '已取消这次请求。',
      chatCancelFailed: '取消没成功，鲸鲸可能还在处理。',
      chatHelp: 'Enter 发送 · Shift + Enter 换行',
      you: '你',
      jingjing: '鲸鲸',
      busy: '鲸鲸正在忙另一件事，等一会儿再和她说吧～',
      chatOffline: '没连上鲸鲸的本地服务，先看看她是不是还没启动。',
      emptyReply: '嗯嗯，我在听～',
      statsTitle: '此刻的她',
      statMode: '当前模式',
      statWatch: '任务值班员',
      statScreen: '同桌屏幕',
      statRoom: '鲸鲸的小屋',
      roomValue: 'Lv.{level} · {coins} 小鱼干',
      roomSub: '心情：{mood} · 亲密度 {affinity}',
      moodUnknown: '—',
      diaryTitle: '她的小日记',
      diaryOpen: '翻开日记本',
      diaryEmptyTitle: '今天还没写下日记',
      diaryEmpty: '等今晚，或者让她现在写一篇吧。',
      diaryMood: '{mood} · 她的小日记',
      roomsTitle: '去其它房间看看',
      roomsHint: '会在默认浏览器中打开完整小书桌的对应页面。',
      quickModes: '鲸鲸模式',
      quickModesDesc: '专注 / 厨房 / 睡前 / 看家',
      quickPlay: '一起玩',
      quickPlayDesc: '拉伸、你画我猜、英语角',
      quickDiary: '日记周报',
      quickDiaryDesc: '日记、周报与回忆',
      quickRoom: '鲸鲸小屋',
      quickRoomDesc: '签到、投喂、小家具',
      quickPocket: '口袋鲸鲸',
      quickPocketDesc: '手机里也能找到她',
      offlineTitle: '暂时没连上鲸鲸的小书桌',
      offlineBody: '本机桌宠服务（127.0.0.1:8793）没有响应。可能是桌宠还没启动；启动后再点一次重试就好。',
      retry: '再试一次',
      offlineHint: '也可以右键桌宠打开小书桌，或在插件里让鲸鲸启动起来。',
      dataErrorTitle: '鲸鲸的回应有点不完整',
      dataErrorBody: '本机桌宠服务有响应，但这次读到的状态不完整；请稍后重试。',
      dataErrorShort: '状态读取异常',
      hubOpened: '已交给默认浏览器打开：{url}（没弹出的话，把这个地址复制到浏览器也可以）',
      hubOpenErr: '没能自动打开浏览器，可以把这个地址复制到浏览器：{url}',
      stale: '刚才没刷新成功，下面显示的是上一次读到的内容。',
      updatedAt: '更新于 {time}',
      chipRoomMood: '小屋心情 · {mood}',
      statsOK: '成功 {ok} · 失败 {failed} 次',
      diaryQuote: '《{title}》',
      localNote: '数据来自本机桌宠服务 · 不会上传云端',
      footer: '鲸鲸的小书桌 · DSH 左侧随时找得到她',
      errorGeneric: '这步没成功，请稍后再试。',
    };

    const en = {
      title: "Jingjing's desk",
      subtitle: 'Your little desktop whale, with a desk you can always find inside DSH.',
      loading: 'Checking on Jingjing…',
      online: 'Jingjing online',
      offline: 'Local service offline',
      connecting: 'Connecting…',
      openDesk: 'Open full desk in browser',
      openDeskBusy: 'Opening…',
      refresh: 'Refresh',
      refreshing: 'Refreshing…',
      ariaRefresh: "Refresh Jingjing's status",
      ariaChatInput: 'Message for Jingjing',
      ariaSend: 'Send to Jingjing',
      eyebrow: 'Jingjing right now',
      defaultBubble: 'Let’s have a good day together again today.',
      quietShort: 'quiet company',
      modeFallback: 'Daily mode',
      modeDefaultDesc: 'Normal company; senses and the watchman stay active.',
      watchOn: 'Watchman online',
      watchN: 'Watching {n} task(s)',
      watchOff: 'Watchman resting',
      screenOn: 'Desk-share companion is here',
      screenOff: 'Desk-share companion is resting',
      screenPrivate: 'Private window spotted; looking away',
      screenNoView: 'No screen viewed yet',
      screenSummaryFallback: 'Notices what you are working on',
      unknown: '—',
      showPet: 'Show pet',
      hidePet: 'Hide pet',
      petShown: 'Pet is now visible',
      petHidden: 'Pet is hidden',
      windowErr: 'The pet window did not answer; she may not be running.',
      chatTitle: 'Say something to Jingjing',
      chatHint: 'Just chat naturally; she will go and handle it without opening the full desk.',
      chatPlaceholder: 'What should Jingjing do? e.g. open my Steam, remember something…',
      send: 'Send',
      sendingShort: 'Working…',
      sending: 'Jingjing is working on it…',
      chatWait: 'Complex tasks may take several minutes. You can cancel, or keep this panel open (leaving means this reply stays behind).',
      chatElapsed: '{n}s elapsed',
      cancelChat: 'Cancel',
      cancellingChat: 'Cancelling…',
      chatCancelled: 'Cancelled this request.',
      chatCancelFailed: 'Could not cancel; Jingjing may still be working on it.',
      chatHelp: 'Enter to send · Shift + Enter for a new line',
      you: 'You',
      jingjing: 'Jingjing',
      busy: 'Jingjing is busy with another task. Try again in a moment.',
      chatOffline: 'Cannot reach the local pet service; check whether she has started.',
      emptyReply: 'Mm-hm, I am listening.',
      statsTitle: 'Right now',
      statMode: 'Current mode',
      statWatch: 'Task watchman',
      statScreen: 'Desk share',
      statRoom: 'Whale room',
      roomValue: 'Lv.{level} · {coins} fish treats',
      roomSub: 'Mood: {mood} · Affinity {affinity}',
      moodUnknown: '—',
      diaryTitle: "Her little diary",
      diaryOpen: 'Open diary',
      diaryEmptyTitle: 'No diary entry yet today',
      diaryEmpty: 'Wait for tonight, or ask her to write one now.',
      diaryMood: '{mood} · her little diary',
      roomsTitle: 'Visit other rooms',
      roomsHint: 'Each opens its page in the full desk, in your default browser.',
      quickModes: 'Jingjing modes',
      quickModesDesc: 'Focus / kitchen / sleep / away',
      quickPlay: 'Play together',
      quickPlayDesc: 'Stretch, draw & guess, English corner',
      quickDiary: 'Diary & weekly',
      quickDiaryDesc: 'Diary, weekly report, memories',
      quickRoom: 'Whale room',
      quickRoomDesc: 'Check in, feed, furniture',
      quickPocket: 'Pocket Whale',
      quickPocketDesc: 'Find her on your phone too',
      offlineTitle: "Can't reach Jingjing's desk right now",
      offlineBody: 'The local pet service (127.0.0.1:8793) is not responding. She may not be running yet; start her and try again.',
      retry: 'Try again',
      offlineHint: 'You can also open the desk from the pet right-click menu, or start Jingjing from her plugin.',
      dataErrorTitle: "Jingjing's response is incomplete",
      dataErrorBody: 'The local pet service answered, but the status returned was incomplete. Please try again in a moment.',
      dataErrorShort: 'Bad status response',
      hubOpened: 'Handed to your default browser: {url} (if no tab appeared, copy this address into a browser)',
      hubOpenErr: 'Could not open the browser automatically. Copy this address into a browser: {url}',
      stale: 'The last refresh failed; showing the previous data below.',
      updatedAt: 'Updated {time}',
      chipRoomMood: 'Mood · {mood}',
      statsOK: 'Succeeded {ok} · failed {failed}',
      diaryQuote: '“{title}”',
      localNote: 'Data comes from the local pet service · nothing is uploaded',
      footer: "Jingjing's desk · always on the left side of DSH",
      errorGeneric: 'That did not work; please try again in a moment.',
    };

    function fmt(template, vars) {
      let s = String(template || '');
      Object.keys(vars || {}).forEach((k) => { s = s.split('{' + k + '}').join(String(vars[k])); });
      return s;
    }

    function clip(text, max) {
      const s = String(text || '').replace(/\s+/g, ' ').trim();
      return s.length > max ? s.slice(0, max - 1) + '…' : s;
    }

    /* 左侧栏图标：圆脸鲸鱼女仆 + 鳍耳 + 呆毛，使用宿主 currentColor 线性风格 */
    function SidebarIcon({ size = 18 }) {
      return h('svg', { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.65, strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true, style: { display: 'block', flex: 'none' } },
        h('path', { d: 'M12 3.2c.2 1.05-.3 1.75-1.2 2.35' }),
        h('path', { d: 'M4.4 14.1c0-4.55 3.15-7.35 7.6-7.35s7.6 2.8 7.6 7.35c0 3.55-3.05 6.15-7.6 6.15S4.4 17.65 4.4 14.1Z' }),
        h('path', { d: 'M4.7 12.3c-1.65-.8-2.65-.25-3.25.75.9.3 1.5.8 1.95 1.55' }),
        h('path', { d: 'M19.3 12.3c1.65-.8 2.65-.25 3.25.75-.9.3-1.5.8-1.95 1.55' }),
        h('path', { d: 'M8.2 7.5c1.05-.9 2.3-1.35 3.8-1.35s2.75.45 3.8 1.35' }),
        h('circle', { cx: 9.1, cy: 13.8, r: 0.95, fill: 'currentColor', stroke: 'none' }),
        h('circle', { cx: 14.9, cy: 13.8, r: 0.95, fill: 'currentColor', stroke: 'none' }),
        h('path', { d: 'M10.4 17.1c1 .65 2.2.65 3.2 0' }),
      );
    }

    function Glyph({ name, size = 16 }) {
      const common = { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true, style: { display: 'block', flex: 'none' } };
      if (name === 'refresh') return h('svg', common, h('path', { d: 'M20 11a8 8 0 0 0-14.3-4.3L4 8.5' }), h('path', { d: 'M4 4.5v4h4' }), h('path', { d: 'M4 13a8 8 0 0 0 14.3 4.3L20 15.5' }), h('path', { d: 'M20 19.5v-4h-4' }));
      if (name === 'external') return h('svg', common, h('path', { d: 'M14 4h6v6' }), h('path', { d: 'M20 4l-9 9' }), h('path', { d: 'M18 14v4.5A1.5 1.5 0 0 1 16.5 20h-11A1.5 1.5 0 0 1 4 18.5v-11A1.5 1.5 0 0 1 5.5 6H10' }));
      if (name === 'show') return h('svg', common, h('rect', { x: 3, y: 5, width: 18, height: 12, rx: 2 }), h('path', { d: 'M8 21h8M12 17v4' }), h('path', { d: 'M9 11.5c1.8-2 4.2-2 6 0' }));
      if (name === 'hide') return h('svg', common, h('path', { d: 'M3 3l18 18' }), h('path', { d: 'M10.6 5.3A9.7 9.7 0 0 1 12 5.2c5 0 8.8 4.1 9.8 6.8-.4 1.2-1.4 2.8-3 4.1' }), h('path', { d: 'M6.2 6.8C4.1 8.3 2.6 10.5 2.2 12c1 2.7 4.8 6.8 9.8 6.8 1.6 0 3-.4 4.3-1' }));
      if (name === 'send') return h('svg', common, h('path', { d: 'M4 4l16 8-16 8 3-8-3-8Z' }), h('path', { d: 'M7 12h13' }));
      if (name === 'chat') return h('svg', common, h('path', { d: 'M20 12a8 8 0 0 1-8 8H5l-2 2v-6.5A8 8 0 1 1 20 12Z' }), h('path', { d: 'M8.5 11h.01M12 11h.01M15.5 11h.01' }));
      if (name === 'book') return h('svg', common, h('path', { d: 'M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5v-15Z' }), h('path', { d: 'M4 20.5A2.5 2.5 0 0 1 6.5 18H20v3H6.5A2.5 2.5 0 0 1 4 20.5Z' }), h('path', { d: 'M8 7.5h8M8 11h5' }));
      if (name === 'mode') return h('svg', common, h('circle', { cx: 12, cy: 12, r: 8.5 }), h('path', { d: 'M12 7.5v5l3 1.8' }));
      if (name === 'watch') return h('svg', common, h('path', { d: 'M12 3l7.5 3v5.5c0 4.4-3 7.7-7.5 9.5-4.5-1.8-7.5-5.1-7.5-9.5V6L12 3Z' }), h('path', { d: 'M8.8 12l2.2 2.2 4.2-4.4' }));
      if (name === 'screen') return h('svg', common, h('rect', { x: 3, y: 4.5, width: 18, height: 12, rx: 2 }), h('path', { d: 'M8 20.5h8M12 16.5v4' }));
      if (name === 'room') return h('svg', common, h('path', { d: 'M3.5 11.5 12 4l8.5 7.5' }), h('path', { d: 'M5.5 10v9.5h13V10' }), h('path', { d: 'M9.5 19.5v-5h5v5' }));
      if (name === 'arrow') return h('svg', common, h('path', { d: 'M5 12h14M13 6l6 6-6 6' }));
      if (name === 'spark') return h('svg', common, h('path', { d: 'M12 3l1.6 4.7L18 9.3l-4.4 1.6L12 15.6l-1.6-4.7L6 9.3l4.4-1.6L12 3Z' }), h('path', { d: 'M18.5 15.5l.7 2 2 .7-2 .7-.7 2-.7-2-2-.7 2-.7.7-2Z' }));
      return h('svg', common, h('circle', { cx: 12, cy: 12, r: 3 }));
    }

    function PetImage({ large }) {
      const [failed, setFailed] = React.useState(false);
      if (failed) return h('div', { className: large ? 'wd-portrait-fallback' : 'wd-avatar-fallback' }, h(SidebarIcon, { size: large ? 64 : 28 }));
      return h('img', {
        className: large ? 'wd-pet-img' : 'wd-avatar-img',
        src: API + '/avatar',
        alt: '',
        'aria-hidden': true,
        draggable: false,
        onError: () => setFailed(true),
      });
    }

    const CSS = `.wd-page{height:100%;overflow:auto;box-sizing:border-box;background:var(--dsw-alias-bg-base);color:var(--dsw-alias-label-primary);font-family:inherit;font-size:16px;line-height:1.5;-webkit-font-smoothing:antialiased}
.wd-page *{box-sizing:border-box}
.wd-wrap{max-width:1040px;margin:0 auto;padding:28px 32px 48px}
.wd-head{display:flex;justify-content:space-between;align-items:flex-start;gap:24px;flex-wrap:wrap}
.wd-id{display:flex;align-items:center;gap:14px;min-width:0}
.wd-avatar{width:48px;height:48px;flex:none;border-radius:12px;display:grid;place-items:center;overflow:hidden;background:color-mix(in srgb,var(--dsw-alias-brand-primary) 12%,var(--dsw-alias-bg-layer-1));border:1px solid var(--dsw-alias-border-l1)}
.wd-avatar-img{width:100%;height:100%;object-fit:contain;display:block}
.wd-avatar-fallback{display:grid;place-items:center;width:100%;height:100%;color:var(--dsw-alias-label-secondary)}
.wd-title{margin:0;font-size:25px;line-height:1.25;font-weight:700;letter-spacing:-.01em}
.wd-sub{margin:4px 0 0;font-size:14px;line-height:1.5;color:var(--dsw-alias-label-secondary)}
.wd-head-actions{display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding-top:2px}
.wd-badge{display:inline-flex;align-items:center;gap:6px;font-size:13px;font-weight:600;color:var(--dsw-alias-label-secondary);padding:7px 10px;border-radius:999px;border:1px solid var(--dsw-alias-border-l1);background:var(--dsw-alias-bg-layer-1);white-space:nowrap}
.wd-dot{width:7px;height:7px;border-radius:50%;background:var(--dsw-alias-state-idle-primary);flex:none}
.wd-dot.on{background:var(--dsw-alias-state-success-primary)}
.wd-dot.warn{background:var(--dsw-alias-state-warn-primary)}
.wd-dot.err{background:var(--dsw-alias-state-error-primary)}
.wd-btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;min-height:38px;padding:0 13px;border-radius:10px;border:1px solid var(--dsw-alias-border-l2);background:var(--dsw-alias-bg-layer-1);color:var(--dsw-alias-label-primary);font:inherit;font-size:14px;font-weight:600;line-height:1;cursor:pointer;text-decoration:none;white-space:nowrap;transition:background .16s ease,border-color .16s ease,transform .16s ease}
.wd-btn:hover{background:var(--dsw-alias-bg-layer-2)}
.wd-btn:active{transform:translateY(1px)}
.wd-btn:focus-visible,.wd-room:focus-visible,.wd-chat-input:focus-visible,.wd-link:focus-visible{outline:2px solid var(--dsw-alias-brand-primary);outline-offset:2px}
.wd-btn:disabled,.wd-link:disabled{opacity:.55;cursor:not-allowed;transform:none}
.wd-btn-primary{background:var(--dsw-alias-brand-primary);border-color:var(--dsw-alias-brand-primary);color:var(--dsw-alias-bg-base)}
.wd-btn-primary:hover{background:color-mix(in srgb,var(--dsw-alias-brand-primary) 86%,var(--dsw-alias-label-primary));border-color:var(--dsw-alias-brand-primary)}
.wd-btn-ghost{background:transparent;border-color:transparent;color:var(--dsw-alias-label-secondary)}
.wd-btn-ghost:hover{background:var(--dsw-alias-bg-layer-2);color:var(--dsw-alias-label-primary)}
.wd-btn-sm{min-height:34px;padding:0 10px;font-size:13px}
.wd-banner{margin-top:16px;padding:10px 14px;border-radius:10px;border:1px solid color-mix(in srgb,var(--dsw-alias-state-warn-primary) 35%,var(--dsw-alias-border-l1));background:color-mix(in srgb,var(--dsw-alias-state-warn-primary) 8%,var(--dsw-alias-bg-layer-1));color:var(--dsw-alias-label-primary);font-size:13px;line-height:1.6;overflow-wrap:anywhere}
.wd-loading{margin-top:24px;padding:28px 24px;border:1px solid var(--dsw-alias-border-l1);border-radius:14px;background:var(--dsw-alias-bg-layer-1);display:flex;align-items:center;gap:12px;color:var(--dsw-alias-label-secondary);font-size:15px}
.wd-loading-dots{display:inline-flex;gap:4px}
.wd-loading-dots i{width:5px;height:5px;border-radius:50%;background:var(--dsw-alias-brand-primary);display:block;animation:wd-bounce 1.2s ease-in-out infinite}
.wd-loading-dots i:nth-child(2){animation-delay:.16s}
.wd-loading-dots i:nth-child(3){animation-delay:.32s}
@keyframes wd-bounce{0%,70%,100%{opacity:.3;transform:translateY(0)}35%{opacity:1;transform:translateY(-3px)}}
.wd-hero{margin-top:24px;border:1px solid var(--dsw-alias-border-l1);border-radius:14px;background:var(--dsw-alias-bg-layer-1);padding:24px;display:grid;grid-template-columns:minmax(0,1fr) 168px;gap:24px;align-items:center}
.wd-eyebrow{margin:0;font-size:13px;font-weight:700;letter-spacing:.08em;color:var(--dsw-alias-label-secondary)}
.wd-bubble{margin:8px 0 0;font-size:22px;line-height:1.48;font-weight:700;letter-spacing:-.01em;overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.wd-hero-actions{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-top:20px}
.wd-portrait{width:168px;height:168px;border-radius:50%;display:grid;place-items:center;justify-self:center;background:color-mix(in srgb,var(--dsw-alias-brand-primary) 11%,var(--dsw-alias-bg-layer-2));border:1px solid var(--dsw-alias-border-l1)}
.wd-pet-img{width:154px;height:158px;object-fit:contain;display:block}
.wd-portrait-fallback{display:grid;place-items:center;width:100%;height:100%;color:var(--dsw-alias-brand-primary)}
.wd-grid{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1fr);gap:24px;margin-top:24px;align-items:start}
.wd-stack{display:flex;flex-direction:column;gap:24px;min-width:0}
.wd-panel{border:1px solid var(--dsw-alias-border-l1);border-radius:14px;background:var(--dsw-alias-bg-layer-1);padding:20px;min-width:0}
.wd-panel-head{display:flex;align-items:flex-start;justify-content:space-between;gap:12px;margin-bottom:4px}
.wd-h2{margin:0;font-size:17px;line-height:1.35;font-weight:700}
.wd-panel-sub{margin:4px 0 0;font-size:13px;line-height:1.5;color:var(--dsw-alias-label-secondary)}
.wd-link{display:inline-flex;align-items:center;gap:4px;font:inherit;font-size:13px;font-weight:600;color:var(--dsw-alias-label-secondary);text-decoration:none;white-space:nowrap;padding:4px 0;background:transparent;border:0;cursor:pointer}
.wd-link:hover{color:var(--dsw-alias-label-primary)}
.wd-chat-form{display:flex;gap:8px;align-items:flex-end;margin-top:14px}
.wd-chat-input{flex:1;min-width:0;min-height:46px;max-height:140px;resize:vertical;border-radius:10px;border:1px solid var(--dsw-alias-border-l2);background:var(--dsw-alias-bg-base);color:var(--dsw-alias-label-primary);font:inherit;font-size:16px;line-height:1.45;padding:10px 12px}
.wd-chat-input::placeholder{color:var(--dsw-alias-label-secondary);opacity:.85}
.wd-chat-help{display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-top:8px;font-size:13px;color:var(--dsw-alias-label-secondary)}
.wd-chat-wait{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-top:10px;font-size:13px;color:var(--dsw-alias-label-secondary)}
.wd-chat-log{margin-top:16px;padding-top:14px;border-top:1px solid var(--dsw-alias-border-l1);display:flex;flex-direction:column;gap:12px}
.wd-msg-label{font-size:13px;font-weight:700;color:var(--dsw-alias-label-secondary);margin-bottom:3px}
.wd-msg-user{margin:0;font-size:14px;line-height:1.55;color:var(--dsw-alias-label-secondary);white-space:pre-wrap;overflow-wrap:anywhere}
.wd-msg-reply{margin:0;font-size:15px;line-height:1.68;white-space:pre-wrap;overflow-wrap:anywhere;max-height:240px;overflow:auto}
.wd-error{margin:8px 0 0;font-size:13px;line-height:1.5;color:var(--dsw-alias-state-error-primary)}
.wd-note{margin:8px 0 0;font-size:13px;line-height:1.5;color:var(--dsw-alias-label-secondary)}
.wd-rows{display:flex;flex-direction:column;margin-top:8px}
.wd-row{display:flex;align-items:flex-start;gap:12px;padding:12px 0;border-top:1px solid var(--dsw-alias-border-l1)}
.wd-row:first-child{border-top:0;padding-top:4px}
.wd-row-icon{flex:none;width:30px;height:30px;border-radius:10px;display:grid;place-items:center;background:var(--dsw-alias-bg-layer-2);color:var(--dsw-alias-label-secondary);margin-top:1px}
.wd-row-main{min-width:0;flex:1}
.wd-row-k{font-size:13px;line-height:1.3;color:var(--dsw-alias-label-secondary)}
.wd-row-v{font-size:15px;font-weight:700;line-height:1.4;margin-top:2px;overflow-wrap:anywhere}
.wd-row-d{font-size:13px;line-height:1.5;margin-top:2px;color:var(--dsw-alias-label-secondary);display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.wd-diary-meta{margin:0;font-size:13px;font-weight:600;color:var(--dsw-alias-label-secondary)}
.wd-diary-title{margin:4px 0 8px;font-size:19px;line-height:1.4;font-weight:700;overflow-wrap:anywhere}
.wd-diary-text{margin:0;font-size:15px;line-height:1.75;color:var(--dsw-alias-label-primary);white-space:pre-wrap;display:-webkit-box;-webkit-line-clamp:6;-webkit-box-orient:vertical;overflow:hidden}
.wd-rooms{margin-top:24px}
.wd-rooms-grid{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px;margin-top:12px}
.wd-room{display:flex;flex-direction:column;gap:4px;width:100%;min-height:84px;padding:12px;border:1px solid var(--dsw-alias-border-l1);border-radius:12px;background:var(--dsw-alias-bg-layer-1);color:var(--dsw-alias-label-primary);font:inherit;text-align:left;text-decoration:none;cursor:pointer;transition:border-color .16s ease,background .16s ease}
.wd-room:hover{border-color:var(--dsw-alias-brand-primary);background:var(--dsw-alias-bg-layer-2)}
.wd-room:disabled{opacity:.58;cursor:wait}
.wd-room-top{display:flex;align-items:center;justify-content:space-between;gap:6px;font-size:14px;font-weight:700;line-height:1.35}
.wd-room-desc{font-size:13px;line-height:1.45;color:var(--dsw-alias-label-secondary)}
.wd-offline{margin-top:24px;border:1px solid var(--dsw-alias-border-l1);border-radius:14px;background:var(--dsw-alias-bg-layer-1);padding:28px;display:flex;gap:20px;align-items:flex-start}
.wd-offline-icon{width:52px;height:52px;flex:none;border-radius:12px;display:grid;place-items:center;background:var(--dsw-alias-bg-layer-2);color:var(--dsw-alias-label-secondary)}
.wd-offline h2{margin:0;font-size:19px;line-height:1.35;font-weight:700}
.wd-offline p{margin:8px 0 0;font-size:14px;line-height:1.65;color:var(--dsw-alias-label-secondary)}
.wd-offline-actions{display:flex;flex-wrap:wrap;gap:8px;margin-top:16px}
.wd-foot{margin-top:28px;display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;font-size:13px;color:var(--dsw-alias-label-secondary)}
@media(max-width:900px){.wd-wrap{padding:24px}.wd-grid{grid-template-columns:minmax(0,1fr)}.wd-rooms-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:620px){.wd-wrap{padding:18px 16px 32px}.wd-hero{grid-template-columns:minmax(0,1fr);padding:20px}.wd-portrait{width:132px;height:132px;justify-self:start}.wd-pet-img{width:122px;height:124px}.wd-head-actions{width:100%}.wd-bubble{font-size:20px}.wd-chat-form{flex-direction:column;align-items:stretch}.wd-chat-form .wd-btn{width:100%}.wd-offline{padding:20px;flex-direction:column;gap:12px}.wd-rooms-grid{grid-template-columns:minmax(0,1fr)}}
@media(prefers-reduced-motion:reduce){.wd-page *{transition:none!important;animation:none!important}}`;

    function makePage(ctx) {
      const locale = ctx.locale;
      const t = locale.bind(PANEL);
      const subscribe = (listener) => locale.subscribe(listener);
      const readLocale = () => locale.getSnapshot();
      return function Page() {
        React.useSyncExternalStore(subscribe, readLocale, readLocale);

        const [ov, setOv] = React.useState(null);
        const [loading, setLoading] = React.useState(true);
        const [error, setError] = React.useState('');
        const [updatedAt, setUpdatedAt] = React.useState(0);
        const [winBusy, setWinBusy] = React.useState('');
        const [winNote, setWinNote] = React.useState('');
        const [petVisible, setPetVisible] = React.useState(null);
        const [hubBusy, setHubBusy] = React.useState('');
        const [hubError, setHubError] = React.useState('');
        const [hubNote, setHubNote] = React.useState('');
        const [draft, setDraft] = React.useState('');
        const [chat, setChat] = React.useState({ sending: false, sent: '', reply: '', error: '', notice: '' });
        const [elapsed, setElapsed] = React.useState(0);
        const [cancelling, setCancelling] = React.useState(false);
        const chatReqId = React.useRef(0);
        const loadSeq = React.useRef(0);

        const load = React.useCallback(async (silent) => {
          const seq = ++loadSeq.current;
          if (!silent) setLoading(true);
          try {
            const res = await fetch(API + '/overview', { cache: 'no-store' });
            let data = null;
            try { data = await res.json(); } catch (e) { data = null; }
            if (seq !== loadSeq.current) return;
            if (!res.ok) {
              setError(res.status >= 500 ? 'offline' : 'data');
              return;
            }
            if (!data || typeof data !== 'object' || data.ok === false || !data.host || !data.mode || !data.room) {
              setError('data');
              return;
            }
            setOv(data);
            setUpdatedAt(Date.now());
            setError('');
          } catch (err) {
            if (seq !== loadSeq.current) return;
            setError('offline');
          } finally {
            if (seq === loadSeq.current && !silent) setLoading(false);
          }
        }, []);

        const loadPetState = React.useCallback(async () => {
          try {
            const res = await fetch(API + '/pet-window', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'status' }) });
            const data = await res.json().catch(() => ({}));
            if (res.ok && data.ok && data.state && typeof data.state.visible === 'boolean') setPetVisible(data.state.visible);
          } catch (err) { /* 离线时由主状态区提示 */ }
        }, []);

        React.useEffect(() => {
          const run = (silent) => { load(silent); };
          run(false);
          loadPetState();
          const timer = setInterval(() => { if (!document.hidden) run(true); }, 15000);
          const onFocus = () => { if (!document.hidden) run(true); };
          window.addEventListener('focus', onFocus);
          return () => {
            loadSeq.current += 1;
            clearInterval(timer);
            window.removeEventListener('focus', onFocus);
          };
        }, [load, loadPetState]);

        React.useEffect(() => {
          if (!chat.sending) { setElapsed(0); return undefined; }
          const started = Date.now();
          setElapsed(0);
          const timer = setInterval(() => setElapsed(Math.max(0, Math.floor((Date.now() - started) / 1000))), 1000);
          return () => clearInterval(timer);
        }, [chat.sending]);

        async function windowAction(action) {
          if (winBusy) return;
          setWinBusy(action);
          setWinNote('');
          try {
            const res = await fetch(API + '/pet-window', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action }) });
            const data = await res.json().catch(() => ({}));
            if (!res.ok || !data.ok) throw new Error(data.message || data.error || 'failed');
            if (data.state && typeof data.state.visible === 'boolean') setPetVisible(data.state.visible);
            else if (action === 'show') setPetVisible(true);
            else if (action === 'hide') setPetVisible(false);
            setWinNote(action === 'show' ? t('petShown') : t('petHidden'));
            load(true);
          } catch (err) {
            setWinNote(t('windowErr'));
          } finally {
            setWinBusy('');
          }
        }

        async function sendChat(event) {
          if (event && event.preventDefault) event.preventDefault();
          const text = draft.trim();
          if (!text || chat.sending) return;
          const reqId = ++chatReqId.current;
          setChat({ sending: true, sent: text, reply: '', error: '', notice: '' });
          setDraft('');
          try {
            const res = await fetch(API + '/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text }) });
            const data = await res.json().catch(() => ({}));
            if (reqId !== chatReqId.current) return;
            if (res.status === 409 || data.error === 'busy') {
              setChat({ sending: false, sent: text, reply: '', error: t('busy'), notice: '' });
              setDraft((prev) => (prev.trim() ? prev : text));
              return;
            }
            if (!res.ok || data.ok === false) {
              const offline = data.error === 'pet_offline';
              const isEn = t('title') === en.title;
              setChat({ sending: false, sent: text, reply: '', error: offline ? t('chatOffline') : (isEn ? t('errorGeneric') : (data.message || t('errorGeneric'))), notice: '' });
              setDraft((prev) => (prev.trim() ? prev : text));
              return;
            }
            const reply = data.reply || data.replyText || t('emptyReply');
            setChat({ sending: false, sent: text, reply, error: '', notice: '' });
            load(true);
          } catch (err) {
            if (reqId !== chatReqId.current) return;
            setChat({ sending: false, sent: text, reply: '', error: t('chatOffline'), notice: '' });
            setDraft((prev) => (prev.trim() ? prev : text));
          }
        }

        async function cancelChat() {
          if (!chat.sending || cancelling) return;
          setCancelling(true);
          const sent = chat.sent;
          try {
            const res = await fetch(API + '/chat/cancel', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
            const data = await res.json().catch(() => ({}));
            if (res.ok && data.ok) {
              chatReqId.current += 1;
              setChat({ sending: false, sent, reply: '', error: '', notice: t('chatCancelled') });
            } else {
              setChat((prev) => ({ ...prev, error: data.error === 'pet_offline' ? t('chatOffline') : t('chatCancelFailed') }));
            }
          } catch (err) {
            setChat((prev) => ({ ...prev, error: t('chatCancelFailed') }));
          } finally {
            setCancelling(false);
          }
        }

        async function openHub(hash) {
          const key = String(hash || '');
          if (hubBusy) return;
          setHubBusy(key || 'overview');
          setHubError('');
          setHubNote('');
          let fallbackUrl = PET + '/hub/' + (key ? '#' + key : '');
          try {
            const res = await fetch(API + '/open-external', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ hash: key }) });
            const data = await res.json().catch(() => ({}));
            if (data && data.url) fallbackUrl = data.url;
            if (!res.ok || !data.ok) throw new Error('open_failed');
            setHubNote(fmt(t('hubOpened'), { url: data.url || fallbackUrl }));
          } catch (err) {
            let opened = null;
            try { opened = window.open(fallbackUrl, '_blank'); } catch (e) { opened = null; }
            if (!opened) setHubError(fmt(t('hubOpenErr'), { url: fallbackUrl }));
          } finally {
            setHubBusy('');
          }
        }

        function onChatKeyDown(event) {
          if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent?.isComposing) {
            event.preventDefault();
            sendChat();
          }
        }

        const online = !!ov && !error;
        const host = (ov && ov.host) || {};
        const mode = (ov && ov.mode) || {};
        const room = (ov && ov.room) || {};
        const wm = (ov && ov.watchman) || {};
        const sc = (ov && ov.screen) || {};
        const diary = (ov && ov.diary && ov.diary.latest) || {};
        const activeJobs = Array.isArray(wm.activeJobs) ? wm.activeJobs.length : 0;
        const unknown = t('unknown');
        const modeLabel = mode.label ? ((mode.label || t('modeFallback')) + (mode.quiet ? ' · ' + t('quietShort') : '')) : unknown;
        const modeDesc = mode.desc || '';
        const watchLabel = wm.enabled === true ? (activeJobs ? fmt(t('watchN'), { n: activeJobs }) : t('watchOn')) : (wm.enabled === false ? t('watchOff') : unknown);
        const hasWatchStats = !!(wm.stats && ((wm.stats.jobsFinished ?? 0) > 0 || (wm.stats.jobsFailed ?? 0) > 0));
        const watchDesc = (activeJobs > 0 || hasWatchStats) ? fmt(t('statsOK'), { ok: wm.stats?.jobsFinished ?? 0, failed: wm.stats?.jobsFailed ?? 0 }) : '';
        const screenLabel = sc.enabled === false ? t('screenOff') : (sc.enabled !== true ? unknown : (sc.pausedReason === 'sensitive_window' ? t('screenPrivate') : (sc.current && sc.current.activityLabel ? sc.current.activityLabel : t('screenOn'))));
        const screenSafe = sc.enabled === true && !sc.pausedReason;
        const screenDesc = (screenSafe && sc.current && sc.current.summary) ? sc.current.summary : t('screenSummaryFallback');
        const roomValue = (room.level != null && room.coins != null) ? fmt(t('roomValue'), { level: room.level, coins: room.coins }) : unknown;
        const roomSub = (room.moodLabel || room.affinity != null) ? fmt(t('roomSub'), { mood: room.moodLabel || unknown, affinity: room.affinity ?? unknown }) : '';
        const isEn = t('title') === en.title;
        const updatedText = updatedAt ? fmt(t('updatedAt'), { time: new Date(updatedAt).toLocaleTimeString(isEn ? 'en-US' : 'zh-CN', { hour: '2-digit', minute: '2-digit' }) }) : '';
        const rooms = [
          { hash: 'modes', title: t('quickModes'), desc: t('quickModesDesc') },
          { hash: 'play', title: t('quickPlay'), desc: t('quickPlayDesc') },
          { hash: 'diary', title: t('quickDiary'), desc: t('quickDiaryDesc') },
          { hash: 'room', title: t('quickRoom'), desc: t('quickRoomDesc') },
          { hash: 'pocket', title: t('quickPocket'), desc: t('quickPocketDesc') },
        ];
        const bubbleText = host.bubble || t('defaultBubble');

        const header = h('header', { className: 'wd-head' },
          h('div', { className: 'wd-id' },
            h('div', { className: 'wd-avatar' }, h(PetImage, { large: false })),
            h('div', null,
              h('h1', { className: 'wd-title' }, t('title')),
              h('p', { className: 'wd-sub' }, t('subtitle')),
            ),
          ),
          h('div', { className: 'wd-head-actions' },
            h('span', { className: 'wd-badge', role: 'status' },
              h('span', { className: 'wd-dot ' + (online ? 'on' : (loading && !ov ? '' : (error === 'data' ? 'warn' : 'err'))) }),
              online ? t('online') : (loading && !ov ? t('connecting') : (error === 'data' ? t('dataErrorShort') : t('offline'))),
            ),
            h('button', { type: 'button', className: 'wd-btn wd-btn-ghost', onClick: () => load(false), disabled: loading, 'aria-label': t('ariaRefresh'), title: t('ariaRefresh') }, h(Glyph, { name: 'refresh', size: 15 }), loading ? t('refreshing') : t('refresh')),
            h('button', { type: 'button', className: 'wd-btn', onClick: () => openHub(''), disabled: !!hubBusy }, h(Glyph, { name: 'external', size: 15 }), hubBusy ? t('openDeskBusy') : t('openDesk')),
          ),
        );

        const banner = (hubError || hubNote || (error && ov)) ? h(React.Fragment, null,
          hubError && h('div', { className: 'wd-banner', role: 'alert' }, hubError),
          hubNote && h('div', { className: 'wd-banner', role: 'status' }, hubNote),
          (error && ov) && h('div', { className: 'wd-banner', role: 'status' }, t('stale')),
        ) : null;

        let body;
        if (!ov && loading) {
          body = h('div', { className: 'wd-loading', role: 'status' }, h('span', null, t('loading')), h('span', { className: 'wd-loading-dots', 'aria-hidden': true }, h('i', null), h('i', null), h('i', null)));
        } else if (!ov && error) {
          body = h('section', { className: 'wd-offline', role: 'alert' },
            h('div', { className: 'wd-offline-icon' }, h(SidebarIcon, { size: 28 })),
            h('div', null,
              h('h2', null, error === 'data' ? t('dataErrorTitle') : t('offlineTitle')),
              h('p', null, error === 'data' ? t('dataErrorBody') : t('offlineBody')),
              h('p', { className: 'wd-note' }, t('offlineHint')),
              h('div', { className: 'wd-offline-actions' },
                h('button', { type: 'button', className: 'wd-btn wd-btn-primary', onClick: () => load(false), disabled: loading }, h(Glyph, { name: 'refresh', size: 15 }), loading ? t('refreshing') : t('retry')),
              ),
            ),
          );
        } else {
          const petLabel = winBusy ? t('sendingShort') : (petVisible ? t('hidePet') : t('showPet'));
          body = h(React.Fragment, null,
            h('section', { className: 'wd-hero', 'aria-label': t('eyebrow') },
              h('div', { className: 'wd-hero-main' },
                h('p', { className: 'wd-eyebrow' }, t('eyebrow')),
                h('p', { className: 'wd-bubble', title: bubbleText }, bubbleText),
                h('div', { className: 'wd-hero-actions' },
                  h('button', { type: 'button', className: 'wd-btn', onClick: () => windowAction(petVisible ? 'hide' : 'show'), disabled: !!winBusy, 'aria-pressed': petVisible === true }, h(Glyph, { name: petVisible ? 'hide' : 'show', size: 15 }), petLabel),
                ),
                winNote && h('p', { className: 'wd-note', role: 'status' }, winNote),
              ),
              h('div', { className: 'wd-portrait' }, h(PetImage, { large: true })),
            ),
            h('div', { className: 'wd-grid' },
              h('div', { className: 'wd-stack' },
                h('section', { className: 'wd-panel', 'aria-label': t('chatTitle') },
                  h('div', { className: 'wd-panel-head' },
                    h('div', null,
                      h('h2', { className: 'wd-h2' }, t('chatTitle')),
                      h('p', { className: 'wd-panel-sub' }, t('chatHint')),
                    ),
                  ),
                  h('form', { className: 'wd-chat-form', onSubmit: sendChat },
                    h('textarea', {
                      className: 'wd-chat-input', value: draft, rows: 2, maxLength: 1000,
                      placeholder: t('chatPlaceholder'), 'aria-label': t('ariaChatInput'),
                      onChange: (e) => setDraft(e.target.value), onKeyDown: onChatKeyDown,
                    }),
                    h('button', { type: 'submit', className: 'wd-btn wd-btn-primary', disabled: chat.sending || !draft.trim(), 'aria-label': t('ariaSend') }, h(Glyph, { name: 'send', size: 15 }), chat.sending ? t('sendingShort') : t('send')),
                  ),
                  h('div', { className: 'wd-chat-help' }, h('span', null, t('chatHelp'))),
                  chat.sending && h('div', { className: 'wd-chat-wait', role: 'status' },
                    h('span', null, t('sending') + (elapsed > 0 ? ' · ' + fmt(t('chatElapsed'), { n: elapsed }) : '')),
                    h('button', { type: 'button', className: 'wd-btn wd-btn-sm', onClick: cancelChat, disabled: cancelling }, cancelling ? t('cancellingChat') : t('cancelChat')),
                  ),
                  chat.sending && h('p', { className: 'wd-note' }, t('chatWait')),
                  chat.error && h('p', { className: 'wd-error', role: 'alert' }, chat.error),
                  chat.notice && h('p', { className: 'wd-note', role: 'status' }, chat.notice),
                  (chat.sent || chat.reply) && h('div', { className: 'wd-chat-log', 'aria-live': 'polite' },
                    chat.sent && h('div', null, h('div', { className: 'wd-msg-label' }, t('you')), h('p', { className: 'wd-msg-user' }, chat.sent)),
                    chat.reply && h('div', null, h('div', { className: 'wd-msg-label' }, t('jingjing')), h('p', { className: 'wd-msg-reply', tabIndex: 0 }, chat.reply)),
                  ),
                ),
                h('section', { className: 'wd-panel', 'aria-label': t('diaryTitle') },
                  h('div', { className: 'wd-panel-head' },
                    h('h2', { className: 'wd-h2' }, t('diaryTitle')),
                    h('button', { type: 'button', className: 'wd-link', onClick: () => openHub('diary'), disabled: !!hubBusy }, t('diaryOpen'), h(Glyph, { name: 'external', size: 13 })),
                  ),
                  diary.title ? h(React.Fragment, null,
                    h('p', { className: 'wd-diary-meta' }, (diary.date ? diary.date + ' · ' : '') + fmt(t('diaryMood'), { mood: diary.mood || unknown })),
                    h('h3', { className: 'wd-diary-title' }, fmt(t('diaryQuote'), { title: diary.title })),
                    h('p', { className: 'wd-diary-text', title: diary.text || '' }, diary.text || ''),
                  ) : h(React.Fragment, null,
                    h('h3', { className: 'wd-diary-title' }, t('diaryEmptyTitle')),
                    h('p', { className: 'wd-diary-text' }, t('diaryEmpty')),
                  ),
                ),
              ),
              h('div', { className: 'wd-stack' },
                h('section', { className: 'wd-panel', 'aria-label': t('statsTitle') },
                  h('div', { className: 'wd-panel-head' },
                    h('div', null,
                      h('h2', { className: 'wd-h2' }, t('statsTitle')),
                      updatedText && h('p', { className: 'wd-panel-sub' }, updatedText),
                    ),
                  ),
                  h('div', { className: 'wd-rows' },
                    h('div', { className: 'wd-row' }, h('span', { className: 'wd-row-icon' }, h(Glyph, { name: 'mode', size: 16 })), h('div', { className: 'wd-row-main' }, h('div', { className: 'wd-row-k' }, t('statMode')), h('div', { className: 'wd-row-v' }, modeLabel), modeDesc ? h('div', { className: 'wd-row-d', title: modeDesc }, modeDesc) : null)),
                    h('div', { className: 'wd-row' }, h('span', { className: 'wd-row-icon' }, h(Glyph, { name: 'watch', size: 16 })), h('div', { className: 'wd-row-main' }, h('div', { className: 'wd-row-k' }, t('statWatch')), h('div', { className: 'wd-row-v' }, watchLabel), watchDesc ? h('div', { className: 'wd-row-d', title: watchDesc }, watchDesc) : null)),
                    h('div', { className: 'wd-row' }, h('span', { className: 'wd-row-icon' }, h(Glyph, { name: 'screen', size: 16 })), h('div', { className: 'wd-row-main' }, h('div', { className: 'wd-row-k' }, t('statScreen')), h('div', { className: 'wd-row-v' }, screenLabel), h('div', { className: 'wd-row-d', title: screenDesc }, screenDesc))),
                    h('div', { className: 'wd-row' }, h('span', { className: 'wd-row-icon' }, h(Glyph, { name: 'room', size: 16 })), h('div', { className: 'wd-row-main' }, h('div', { className: 'wd-row-k' }, t('statRoom')), h('div', { className: 'wd-row-v' }, roomValue), roomSub ? h('div', { className: 'wd-row-d', title: roomSub }, roomSub) : null)),
                  ),
                ),
              ),
            ),
            h('section', { className: 'wd-rooms', 'aria-label': t('roomsTitle') },
              h('h2', { className: 'wd-h2' }, t('roomsTitle')),
              h('p', { className: 'wd-panel-sub' }, t('roomsHint')),
              h('div', { className: 'wd-rooms-grid' }, rooms.map((r) => h('button', { key: r.hash, type: 'button', className: 'wd-room', onClick: () => openHub(r.hash), disabled: !!hubBusy },
                h('span', { className: 'wd-room-top' }, h('span', null, r.title), h(Glyph, { name: 'external', size: 13 })),
                h('span', { className: 'wd-room-desc' }, r.desc),
              ))),
            ),
          );
        }

        return h('div', { className: 'wd-page' },
          h('style', null, CSS),
          h('div', { className: 'wd-wrap' },
            header,
            banner,
            body,
            h('footer', { className: 'wd-foot' },
              h('span', null, t('localNote')),
              h('span', null, t('footer')),
            ),
          ),
        );
      };
    }
    return {
      inject: ['slots', 'layout', 'locale'],
      apply(ctx) {
        const locale = ctx.locale;
        const t = locale.bind(PANEL);
        ctx.effect(() => locale.register(PANEL, { zh, 'zh-CN': zh, en }));
        const Page = makePage(ctx);
        ctx.slots.inject('sidebar.panellist', () => ctx.slots.register({ name: 'sidebar.panellist', id: PANEL, order: 35, label: () => t('title') }, SidebarIcon));
        ctx.slots.inject('main', () => ctx.slots.register({ name: 'main', key: PANEL }, Page));
      },
    };
  },
});
