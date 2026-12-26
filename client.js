/* 鲸鲸 · DSH 左侧「鲸鲸小书桌」入口与主面板。
 * 视觉与网页版小书桌（/hub/ 的「今天」页）保持一致：暖纸底色、深海蓝与珊瑚色点缀、宋体标题、
 * 浅蓝舞台上的 3D 鲸鲸、状态条、日记纸与最近小事。由 whale-pet bundle 的 client 入口加载；
 * 只通过 slots 注册 React 组件，不操作宿主 DOM，不嵌外部页面；数据经宿主同源 /api/whale-desk/* 代理。
 */
window.__ModuleLoader__.load({
  id: 'dsh-whale-pet',
  factory(require) {
    const React = require('react');
    const h = React.createElement;
    const PANEL = 'whale-desk';
    const PET = 'http://127.0.0.1:8793';
    const API = '/api/whale-desk';
    const ANIM_SET = new Set(['idle_breathe', 'happy', 'excited', 'love', 'proud', 'giggle', 'wave_hello', 'stretch', 'dance_spin', 'jump_high', 'yawn', 'sleep_breathe', 'sleepy', 'sing_song', 'celebrate', 'wink', 'surprised', 'sad', 'angry', 'thinking', 'working_type', 'working_tool', 'working_browser', 'writing', 'error_curl', 'nod_yes', 'bow_thanks']);

    const zh = {
      title: '鲸鲸小书桌',
      eyebrow: '今日值班 · 和鲸鲸一起',
      pageTitle: '今天，鲸鲸也在。',
      pageDesc: '她一直住在你的电脑里，有眼睛、有耳朵、有自己的小脑袋和小情绪。这里是你和她共同的小书桌。',
      dateLocale: 'zh-CN',
      online: '鲸鲸在线',
      night: '夜已深',
      daily: '日常',
      modeChip: '{mode}模式',
      quietCompanion: '安静陪伴',
      unknown: '—',
      loading: '正在翻开鲸鲸的小书桌…',
      offlineTitle: '暂时没连上鲸鲸的小书桌',
      offlineBody: '本机桌宠服务没有响应。可能是桌宠还没启动；启动后再点一次重试就好。',
      dataErrorTitle: '鲸鲸的回应有点不完整',
      dataErrorBody: '本机桌宠服务有响应，但这次读到的状态不完整；请稍后重试。',
      offlineHint: '也可以右键桌宠打开小书桌，或在插件里让鲸鲸启动起来。',
      retry: '再试一次',
      refreshing: '刷新中…',
      tabDesk: '桌面搭子',
      moodChip: '小屋心情 · {mood}',
      moodDefault: '心情不错',
      defaultBubble: '主人，今天也一起好好过吧～',
      companionKicker: 'DEEP-SEA COMPANION',
      ledeA: '一只会',
      ledeEm: '看屏幕',
      ledeB: '、会听声音、会陪你写代码、也会在任务跑完后跑来邀功的小鲸鱼女仆。',
      watchChipOn: '值班员在线',
      watchChipN: '值班员 · 盯着 {n} 件事',
      watchChipOff: '值班员休息中',
      screenChipOn: '同桌鲸鲸在陪',
      screenChipPrivate: '同桌看到隐私窗口 · 闭眼中',
      screenChipOff: '同桌鲸鲸休息中',
      loginChipOk: '登录态已持久化',
      loginChipCheck: '登录提醒待检查',
      chatPlaceholder: '对鲸鲸说句话，比如：今天辛苦了，休息一下吧',
      chatAria: '对鲸鲸说话',
      chatSend: '说给她听',
      chatSending: '鲸鲸正在听…',
      chatElapsed: '已等 {n} 秒',
      chatCancel: '取消',
      chatCancelling: '正在取消…',
      chatWaitHint: '复杂任务可能要几分钟；可以点取消，或先别离开这一页（离开后这次回复不会留在这里）。',
      chatCancelled: '已取消这次请求。',
      chatCancelFailed: '取消没成功，鲸鲸可能还在处理。',
      chatOffline: '没连上鲸鲸的本地服务，先看看她是不是还没启动。',
      chatBusy: '鲸鲸正在忙另一件事，等一会儿再和她说吧～',
      chatError: '她刚才走神了，再说一次好吗？',
      emptyReply: '嗯嗯，我在听～',
      chatHint: '她的声音会在电脑上轻轻响起；完整对话也可以在桌宠输入框里继续。',
      proactiveTitle: '主动交互',
      pillOn: '已开启',
      pillOff: '已关闭',
      pillQuietNow: '夜间安静中',
      pillVoiceNoProactive: '已开启 · 暂不会出声',
      pillVoiceQuiet: '已开启 · 夜间安静中',
      proactiveHintOn: '已开启 · 她会主动说话、冒泡提醒；你找她时也会正常回应。',
      proactiveHintOff: '已关闭 · 她不会主动说话或冒泡（值班员、模式/计时器、感官搭话都会安静）；你找她时仍会正常回应。',
      proactiveHintQuiet: '已开启 · 现在是夜间自动安静时段（{window}），她不会主动说话/冒泡；你直接找她仍会正常回应。',
      quietHoursTitle: '夜间自动安静',
      quietHintOn: '已开启 · 每天 {window} 自动不主动说话/冒泡；你直接找她仍会正常回应。',
      quietHintOff: '已关闭 · 夜间也会按主动交互总开关执行。',
      voiceTitle: 'DSH 任务完成语音播报',
      voiceHintOn: '已开启 · DSH 任务完成后她会用语音说一句（独立于自动朗读，仍遵守主动交互/夜间安静）。',
      voiceHintOff: '已关闭 · DSH 任务完成后她只冒泡提示，不播报语音。',
      voiceHintNoProactive: '已开启 · 但主动交互总开关现在是关闭的，暂时不会出声；打开上面的主动交互后生效。',
      voiceHintQuiet: '已开启 · 现在是夜间自动安静时段（{window}），安静结束后的 DSH 任务完成会语音播报。',
      switchAria: '开关{title}',
      statMode: '当前模式',
      statWatch: '任务值班员',
      statScreen: '同桌屏幕',
      statRoom: '鲸鲸小屋',
      watchIdle: '安静待命',
      watchN: '盯着 {n} 个任务',
      watchStats: '成功 {ok} · 失败 {failed} 次',
      screenPrivateShort: '闭眼中',
      screenClosed: '已关闭',
      screenWatching: '在看屏幕',
      screenNotYet: '还没看屏幕',
      screenPrivateSub: '看到隐私窗口，她把眼睛转开啦',
      screenOffSub: '遇到隐私窗口会自己闭眼',
      screenNotYetSub: '遇到隐私窗口会自己闭眼',
      roomValue: 'Lv.{level} · {coins} 小鱼干',
      roomSub: '心情：{mood} · 亲密度 {affinity}',
      diaryKicker: "TODAY'S DIARY",
      diaryTitle: '鲸鲸今天的小日记',
      diaryOpen: '翻开日记本 →',
      diaryDate: '{date} · {mood} · 她的小日记',
      diaryToday: '今天',
      diaryEntryTitle: '《{title}》',
      diaryFallbackTitle: '她的小日记',
      diaryEmpty: '今天还没有写下日记，点「翻开日记本」看看她的回忆吧。',
      eventsKicker: 'LITTLE THINGS',
      eventsTitle: '最近发生的小事',
      eventsMore: '她说过什么、在忙什么 →',
      eventsEmpty: '最近很安静，鲸鲸在乖乖陪着你。',
      justNow: '刚刚',
      minutesAgo: '{n} 分钟前',
      hoursAgo: '{n} 小时前',
      daysAgo: '{n} 天前',
      quickPlay: '和鲸鲸玩一局',
      quickPlaySub: '你画我猜、一起动一动、英语角',
      quickRoom: '去鲸鲸的小屋',
      quickRoomSub: '投喂、签到、添置小家具',
      quickScreen: '问问同桌鲸鲸',
      quickScreenSub: '她看到了什么，想对你说什么',
      quickPocket: '带她去手机里',
      quickPocketSub: '配对「口袋鲸鲸」远程陪伴',
      showPet: '显示桌宠',
      hidePet: '隐藏桌宠',
      checkingPet: '正在看桌宠…',
      openDesk: '在浏览器打开完整小书桌 ↗',
      opening: '正在打开…',
      updatedAt: '更新于 {time}',
      refresh: '刷新',
      ariaRefresh: '刷新鲸鲸的状态',
      hubOpened: '已交给默认浏览器打开：{url}（没弹出的话，把这个地址复制到浏览器也可以）',
      hubOpenErr: '没能自动打开浏览器，可以把这个地址复制到浏览器：{url}',
      petShown: '已唤出桌宠',
      petHidden: '已收起桌宠',
      windowErr: '桌宠窗口没有响应；她可能没在运行。',
      toggleFailed: '切换没成功，请稍后再试～',
      toastProactiveOff: '主动交互已关闭：睡觉时不会主动说话/冒泡，你找她仍会回应～',
      toastProactiveQuiet: '主动交互已开启；现在是夜间自动安静时段，她会保持安静到点自动恢复～',
      toastProactiveOn: '主动交互已开启：她会主动说话、冒泡提醒啦～',
      toastQuietOn: '夜间自动安静已开启：每天 {window} 她会自动安静，不主动打搅～',
      toastQuietOff: '夜间自动安静已关闭：晚上按主动交互总开关执行～',
      toastVoiceOff: 'DSH 任务完成语音播报已关闭：以后只冒泡不朗读～',
      toastVoiceNoProactive: 'DSH 任务播报已开启；但主动交互总开关现在关着，暂时不会出声，把上面的主动交互打开就会生效～',
      toastVoiceQuiet: 'DSH 任务播报已开启；现在夜间自动安静中，{window} 后会恢复～',
      toastVoiceOn: 'DSH 任务完成语音播报已开启：任务结束后她会用语音告诉你～',
      sourceWatchman: '值',
      sourceLogin: '钥',
      sourceSenses: '感',
      sourceAway: '家',
      sourceJing: '鲸',
      sourcePlay: '玩',
    };

    const en = {
      title: "Jingjing's desk",
      eyebrow: 'ON DUTY TODAY · TOGETHER WITH JINGJING',
      pageTitle: 'Today, Jingjing is here too.',
      pageDesc: 'She lives in your computer with eyes, ears, her own little mind and moods. This is the desk you share.',
      dateLocale: 'en-US',
      online: 'Jingjing online',
      night: 'Late night',
      daily: 'Daily',
      modeChip: '{mode} mode',
      quietCompanion: 'quiet company',
      unknown: '—',
      loading: 'Opening Jingjing’s desk…',
      offlineTitle: "Can't reach Jingjing's desk right now",
      offlineBody: 'The local pet service is not responding. She may not be running yet; start her and try again.',
      dataErrorTitle: "Jingjing's response is incomplete",
      dataErrorBody: 'The local pet service answered, but the status returned was incomplete. Please try again.',
      offlineHint: 'You can also open the desk from the pet right-click menu, or start Jingjing from her plugin.',
      retry: 'Try again',
      refreshing: 'Refreshing…',
      tabDesk: 'Desk buddy',
      moodChip: 'Mood · {mood}',
      moodDefault: 'Feeling good',
      defaultBubble: 'Let’s have a good day together again today.',
      companionKicker: 'DEEP-SEA COMPANION',
      ledeA: 'A little whale maid who ',
      ledeEm: 'reads your screen',
      ledeB: ', listens to sounds, codes beside you, and comes to show off when your tasks finish.',
      watchChipOn: 'Watchman online',
      watchChipN: 'Watchman · {n} task(s)',
      watchChipOff: 'Watchman resting',
      screenChipOn: 'Desk-share companion is here',
      screenChipPrivate: 'Private window spotted · eyes closed',
      screenChipOff: 'Desk-share companion is resting',
      loginChipOk: 'Login state persisted',
      loginChipCheck: 'Login reminder to check',
      chatPlaceholder: 'Say something to Jingjing, e.g. “Thanks for today — take a little rest.”',
      chatAria: 'Speak to Jingjing',
      chatSend: 'Tell her',
      chatSending: 'Jingjing is listening…',
      chatElapsed: '{n}s elapsed',
      chatCancel: 'Cancel',
      chatCancelling: 'Cancelling…',
      chatWaitHint: 'Complex tasks may take minutes. You can cancel, or keep this panel open (leaving means the reply stays behind).',
      chatCancelled: 'Cancelled this request.',
      chatCancelFailed: 'Could not cancel; Jingjing may still be working on it.',
      chatOffline: 'Cannot reach the local pet service; check whether she has started.',
      chatBusy: 'Jingjing is busy with another task. Try again in a moment.',
      chatError: 'She zoned out for a second — try saying that again.',
      emptyReply: 'Mm-hm, I am listening.',
      chatHint: 'Her voice plays softly on the computer; you can continue the conversation in the pet input box too.',
      proactiveTitle: 'Proactive interaction',
      pillOn: 'On',
      pillOff: 'Off',
      pillQuietNow: 'Quiet at night',
      pillVoiceNoProactive: 'On · stays silent for now',
      pillVoiceQuiet: 'On · quiet at night',
      proactiveHintOn: 'On · she may speak up and bubble reminders; she still replies when you talk to her.',
      proactiveHintOff: 'Off · she will not start conversations or bubble reminders; she still replies when you talk to her.',
      proactiveHintQuiet: 'On · it is night quiet hours ({window}) now, so she stays quiet until it ends; she still replies when you talk to her.',
      quietHoursTitle: 'Automatic night quiet hours',
      quietHintOn: 'On · every day {window} she stays quiet automatically; she still replies when you talk to her.',
      quietHintOff: 'Off · at night she follows the proactive interaction master switch.',
      voiceTitle: 'Voice announcement on DSH task completion',
      voiceHintOn: 'On · she speaks one sentence when a DSH task finishes (separate from read-aloud; still follows proactive and night quiet rules).',
      voiceHintOff: 'Off · she only bubbles a notice when a DSH task finishes, without speaking.',
      voiceHintNoProactive: 'On · but the proactive master switch is off, so she stays silent; turn on proactive interaction above to enable it.',
      voiceHintQuiet: 'On · it is night quiet hours ({window}) now; announcements resume for DSH task completions after quiet hours.',
      switchAria: 'Toggle {title}',
      statMode: 'Current mode',
      statWatch: 'Task watchman',
      statScreen: 'Desk-share screen',
      statRoom: 'Whale room',
      watchIdle: 'Quietly on standby',
      watchN: 'Watching {n} task(s)',
      watchStats: 'Succeeded {ok} · failed {failed}',
      screenPrivateShort: 'Eyes closed',
      screenClosed: 'Off',
      screenWatching: 'Reading your screen',
      screenNotYet: 'Nothing viewed yet',
      screenPrivateSub: 'Saw a private window and looked away',
      screenOffSub: 'Looks away from private windows by itself',
      screenNotYetSub: 'Looks away from private windows by itself',
      roomValue: 'Lv.{level} · {coins} fish treats',
      roomSub: 'Mood: {mood} · Affinity {affinity}',
      diaryKicker: "TODAY'S DIARY",
      diaryTitle: "Jingjing's diary for today",
      diaryOpen: 'Open the diary →',
      diaryDate: '{date} · {mood} · Her little diary',
      diaryToday: 'Today',
      diaryEntryTitle: '“{title}”',
      diaryFallbackTitle: 'Her little diary',
      diaryEmpty: 'No diary entry yet today. Open the diary to read her memories.',
      eventsKicker: 'LITTLE THINGS',
      eventsTitle: 'Little things lately',
      eventsMore: 'What she said and did →',
      eventsEmpty: 'It has been quiet lately; Jingjing is keeping you company.',
      justNow: 'just now',
      minutesAgo: '{n} min ago',
      hoursAgo: '{n} h ago',
      daysAgo: '{n} d ago',
      quickPlay: 'Play with Jingjing',
      quickPlaySub: 'Draw & guess, stretch together, English corner',
      quickRoom: 'Visit her whale room',
      quickRoomSub: 'Feed, check in, add furniture',
      quickScreen: 'Ask desk-share Jingjing',
      quickScreenSub: 'What she saw and wants to tell you',
      quickPocket: 'Take her to your phone',
      quickPocketSub: 'Pair Pocket Whale for remote company',
      showPet: 'Show pet',
      hidePet: 'Hide pet',
      checkingPet: 'Checking pet…',
      openDesk: 'Open full desk in browser ↗',
      opening: 'Opening…',
      updatedAt: 'Updated {time}',
      refresh: 'Refresh',
      ariaRefresh: "Refresh Jingjing's status",
      hubOpened: 'Handed to your default browser: {url} (if no tab appeared, copy this address into a browser)',
      hubOpenErr: 'Could not open the browser automatically. Copy this address into a browser: {url}',
      petShown: 'Pet is now visible',
      petHidden: 'Pet is hidden',
      windowErr: 'The pet window did not answer; she may not be running.',
      toggleFailed: 'That did not switch; please try again in a moment.',
      toastProactiveOff: 'Proactive interaction off: no spontaneous bubbles until you talk to her.',
      toastProactiveQuiet: 'Proactive interaction on; it is night quiet hours now, so she stays quiet until it ends.',
      toastProactiveOn: 'Proactive interaction on: she can now speak up and bubble reminders.',
      toastQuietOn: 'Night quiet hours on: she stays quiet every day {window}.',
      toastQuietOff: 'Night quiet hours off: night behavior follows the proactive master switch.',
      toastVoiceOff: 'Task-completion voice is off: she will only bubble a notice.',
      toastVoiceNoProactive: 'Task voice is on, but the proactive master switch is off, so it stays silent until you turn proactive on.',
      toastVoiceQuiet: 'Task voice is on; night quiet hours are active now and it resumes after {window}.',
      toastVoiceOn: 'Task-completion voice is on: she will tell you aloud when a DSH task finishes.',
      sourceWatchman: 'W',
      sourceLogin: 'K',
      sourceSenses: 'S',
      sourceAway: 'H',
      sourceJing: 'J',
      sourcePlay: 'P',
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

    function pad2(n) { return String(n).padStart(2, '0'); }

    function animFor(ov) {
      if (!ov) return 'idle_breathe';
      const host = ov.host || {};
      const mode = (ov.mode || {}).current;
      if (mode === 'sleep' && !host.sessionActive) return 'sleep_breathe';
      if (host.sessionActive && host.hostTrack && ANIM_SET.has(host.hostTrack)) return host.hostTrack;
      if (host.emotion && ANIM_SET.has(host.emotion)) return host.emotion;
      return 'idle_breathe';
    }

    /* 左侧栏图标：线性小鲸鱼女仆，跟随宿主侧栏 currentColor。 */
    function SidebarIcon({ size = 18 }) {
      return h('svg', { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.65, strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true, style: { display: 'block', flex: 'none' } },
        h('path', { d: 'M12 3.2c.2 1.05-.3 1.75-1.2 2.35' }),
        h('path', { d: 'M4.4 14.1c0-4.55 3.15-7.35 7.6-7.35s7.6 2.8 7.6 7.35c0 3.55-3.05 6.15-7.6 6.15S4.4 17.65 4.4 14.1Z' }),
        h('path', { d: 'M4.7 12.3c-1.65-.8-2.65-.25-3.25.75.9.3 1.5.8 1.95 1.55' }),
        h('path', { d: 'M19.3 12.3c1.65-.8 2.65-.25 3.25.75-.9.3-1.5.8-1.95 1.55' }),
        h('path', { d: 'M8.2 7.5c1.05-.9 2.3-1.35 3.8-1.35s2.75.45 3.8 1.35' }),
        h('circle', { cx: 9.1, cy: 13.8, r: 0.95, fill: 'currentColor', stroke: 'none' }),
        h('circle', { cx: 14.9, cy: 13.8, r: 0.95, fill: 'currentColor', stroke: 'none' }),
        h('path', { d: 'M10.4 17.1c1 .65 2.2 .65 3.2 0' }),
      );
    }

    function PetStage({ anim, title }) {
      const [failed, setFailed] = React.useState(false);
      if (failed) return h('div', { className: 'wd-pet-fallback' }, h(SidebarIcon, { size: 112 }));
      return h('img', {
        className: 'wd-pet', src: API + '/pet?anim=' + encodeURIComponent(anim), alt: title,
        draggable: false, onError: () => setFailed(true),
      });
    }

    const CSS = `
.wd-page{--wd-paper:#f7f3ea;--wd-paper-2:#efe8da;--wd-paper-3:#e8dfcf;--wd-ink:#1d2b3a;--wd-muted:#5c6f82;--wd-sea:#245b7a;--wd-sea-deep:#163e57;--wd-sea-soft:#dfeaf0;--wd-foam:#eaf4fb;--wd-coral:#e07a5f;--wd-coral-deep:#b64f35;--wd-coral-soft:#fbe5db;--wd-good:#2f7d63;--wd-bad:#a94444;--wd-line:#d8d2c4;--wd-line-soft:#e7e0d3;--wd-r-sm:8px;--wd-r-md:14px;--wd-r-lg:24px;--wd-shadow:0 18px 44px rgba(22,62,87,.10);--wd-body:"Microsoft YaHei","PingFang SC","Noto Sans CJK SC",system-ui,sans-serif;--wd-display:"Songti SC","STSong","SimSun","Noto Serif CJK SC",serif;height:100%;overflow:auto;box-sizing:border-box;font-family:var(--wd-body);font-size:16px;line-height:1.65;color:var(--wd-ink);background:radial-gradient(1100px 520px at 82% -8%,rgba(234,244,251,.9),transparent 62%),radial-gradient(800px 480px at 8% 104%,rgba(251,229,219,.55),transparent 60%),var(--wd-paper);-webkit-font-smoothing:antialiased}
.wd-page *{box-sizing:border-box}
.wd-page h1,.wd-page h2,.wd-page h3{font-family:var(--wd-display);font-weight:700;letter-spacing:.01em;margin:0;color:var(--wd-sea-deep)}
.wd-page p{margin:0}
.wd-page button,.wd-page input{font:inherit;color:inherit}
.wd-page button{cursor:pointer}
.wd-page ::selection{background:var(--wd-coral-soft)}
.wd-main{max-width:1220px;width:100%;margin:0 auto;padding:34px 44px 64px}
.wd-head{display:flex;align-items:flex-end;justify-content:space-between;gap:24px;margin-bottom:26px;flex-wrap:wrap}
.wd-eyebrow{font-size:12px;letter-spacing:.18em;color:var(--wd-coral-deep);font-weight:700;margin-bottom:8px;line-height:1.5}
.wd-title{font-size:36px;line-height:1.2;color:var(--wd-sea-deep)}
.wd-desc{color:var(--wd-muted);max-width:60ch;margin-top:8px;font-size:15px;line-height:1.7}
.wd-head-actions{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
.wd-chip{display:inline-flex;align-items:center;gap:6px;padding:4px 11px;border-radius:999px;background:var(--wd-sea-soft);color:var(--wd-sea-deep);font-size:13px;font-weight:700;white-space:nowrap;line-height:1.6}
.wd-chip-coral{background:var(--wd-coral-soft);color:#863a25}
.wd-chip-good{background:#dff1e8;color:#1c5c48}
.wd-chip-plain{background:transparent;border:1px solid var(--wd-line);color:var(--wd-muted);font-weight:400}
.wd-hero{display:grid;grid-template-columns:minmax(280px,.92fr) minmax(0,1.08fr);gap:38px;align-items:center;margin-bottom:34px}
.wd-stage{position:relative;border-radius:var(--wd-r-lg);overflow:hidden;padding:58px 20px 12px;min-height:430px;display:flex;flex-direction:column;align-items:center;justify-content:flex-end;background:radial-gradient(260px 180px at 75% 16%,rgba(255,255,255,.75),transparent 70%),linear-gradient(165deg,#e8f3f7 0%,#d4e7ee 56%,#c7dde6 100%);border:1px solid rgba(36,91,122,.14)}
.wd-stage::before{content:"";position:absolute;left:-10%;right:-10%;bottom:-86px;height:150px;border-radius:50%;background:rgba(255,255,255,.42)}
.wd-stage::after{content:"";position:absolute;left:-16%;right:-16%;bottom:-112px;height:150px;border-radius:50%;background:rgba(36,91,122,.12)}
.wd-stage-badge{position:absolute;top:16px;left:16px;z-index:2;display:flex;gap:6px;align-items:center;flex-wrap:wrap}
.wd-stage-time{position:absolute;top:20px;right:18px;z-index:3;color:#31576d;font-size:13px;letter-spacing:.04em;font-family:var(--wd-display)}
.wd-pet{position:relative;z-index:1;width:min(300px,78%);height:318px;object-fit:contain;filter:drop-shadow(0 16px 20px rgba(22,62,87,.2))}
.wd-pet-fallback{position:relative;z-index:1;height:318px;display:grid;place-items:center;color:var(--wd-sea-deep);opacity:.7}
.wd-bubble{position:relative;z-index:2;margin:-6px 0 8px;max-width:94%;background:#fffdf8;border:1px solid #e2dacb;border-radius:14px;padding:9px 14px;font-size:14px;line-height:1.55;color:var(--wd-ink);box-shadow:0 8px 18px rgba(22,62,87,.08);text-align:center;overflow-wrap:anywhere}
.wd-bubble::after{content:"";position:absolute;left:50%;bottom:-6px;width:10px;height:10px;background:#fffdf8;border-right:1px solid #e2dacb;border-bottom:1px solid #e2dacb;transform:translateX(-50%) rotate(45deg)}
.wd-lede{font-family:var(--wd-display);font-size:25px;line-height:1.5;color:var(--wd-ink);margin:6px 0 14px;overflow-wrap:anywhere}
.wd-lede em{font-style:normal;color:var(--wd-coral-deep);background:linear-gradient(transparent 68%,rgba(224,122,95,.25) 0);padding:0 2px}
.wd-row{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.wd-chat-bar{display:flex;gap:8px;margin:18px 0 16px}
.wd-input{width:100%;flex:1;min-width:0;padding:10px 12px;border-radius:var(--wd-r-sm);border:1px solid var(--wd-line);background:#fffdf8;color:var(--wd-ink);font-size:15px;line-height:1.5;outline:none;transition:border .16s,box-shadow .16s}
.wd-input::placeholder{color:var(--wd-muted);opacity:.82}
.wd-input:focus{border-color:var(--wd-sea);box-shadow:0 0 0 3px rgba(36,91,122,.14)}
.wd-btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;padding:10px 18px;border-radius:var(--wd-r-sm);border:1px solid transparent;background:var(--wd-sea-deep);color:#fffaf0;font-size:15px;font-weight:700;line-height:1.4;white-space:nowrap;transition:transform .16s ease-out,background .16s ease-out,box-shadow .16s ease-out,opacity .16s ease-out}
.wd-btn:hover{background:var(--wd-sea);transform:translateY(-1px);box-shadow:0 8px 18px rgba(22,62,87,.16)}
.wd-btn:active{transform:translateY(0)}
.wd-btn:disabled{opacity:.5;cursor:not-allowed;transform:none;box-shadow:none}
.wd-btn:focus-visible,.wd-quick-link:focus-visible,.wd-switch:focus-visible{outline:2px solid var(--wd-sea);outline-offset:2px}
.wd-btn-ghost{background:transparent;color:var(--wd-sea);padding-left:4px;padding-right:4px}
.wd-btn-ghost:hover{box-shadow:none;text-decoration:underline;text-underline-offset:4px;background:transparent}
.wd-btn-sm{padding:6px 12px;font-size:13px}
.wd-btn-ghost.wd-btn-sm{padding-left:4px;padding-right:4px}
.wd-btn-ghost:disabled{opacity:.5}
.wd-spinner{width:16px;height:16px;border-radius:50%;border:2px solid rgba(255,250,240,.35);border-top-color:#fffaf0;animation:wd-spin .8s linear infinite;display:inline-block;vertical-align:-3px}
.wd-spinner-dark{width:14px;height:14px;border-radius:50%;border:2px solid rgba(36,91,122,.22);border-top-color:var(--wd-sea);animation:wd-spin .8s linear infinite;display:inline-block;vertical-align:-2px}
@keyframes wd-spin{to{transform:rotate(360deg)}}
.wd-reply-note{font-size:14px;background:#fffdf8;border:1px solid var(--wd-line-soft);border-radius:12px;padding:12px 14px;margin-top:10px;line-height:1.75;white-space:pre-wrap;max-height:240px;overflow:auto;overflow-wrap:anywhere}
.wd-reply-wait{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
.wd-reply-note .wd-btn{padding:2px 8px;min-height:26px}
.wd-muted{color:var(--wd-muted)}
.wd-small{font-size:13px}
.wd-panel{background:#fffdf8;border:1px solid #e4dccd;border-radius:16px;padding:22px 24px;box-shadow:0 10px 26px rgba(22,62,87,.05)}
.wd-switch-panel{margin-bottom:16px;padding:7px 18px}
.wd-switch-row{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:10px 0;border-bottom:1px solid var(--wd-line-soft)}
.wd-switch-row:last-child{border-bottom:0}
.wd-switch-main{min-width:0;flex:1}
.wd-switch-title{font-size:15px;font-weight:700;line-height:1.5;color:var(--wd-ink)}
.wd-pill{display:inline-block;margin-left:6px;padding:1px 8px;border-radius:999px;font-size:11px;font-weight:600;vertical-align:1px;line-height:1.55}
.wd-pill-good{background:#e4f6ee;color:#176e59}
.wd-pill-warn{background:#fff0de;color:#9a5718}
.wd-pill-off{background:#f1ece2;color:#6c6354}
.wd-pill-sea{background:var(--wd-sea-soft);color:var(--wd-sea-deep)}
.wd-switch-hint{display:block;font-size:13px;color:var(--wd-muted);margin-top:1px;line-height:1.55}
.wd-switch{position:relative;width:46px;height:26px;border-radius:999px;background:#c9c2b4;border:0;flex:none;transition:background .18s;padding:0}
.wd-switch::after{content:"";position:absolute;top:3px;left:3px;width:20px;height:20px;border-radius:50%;background:#fffdf8;transition:transform .18s ease-out;box-shadow:0 2px 5px rgba(0,0,0,.16)}
.wd-switch.wd-on{background:var(--wd-sea)}
.wd-switch.wd-on::after{transform:translateX(20px)}
.wd-switch:disabled{opacity:.6;cursor:wait}
.wd-status-strip{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:0;border-top:1px solid var(--wd-line);border-bottom:1px solid var(--wd-line);margin:28px 0 30px}
.wd-status-item{padding:14px 16px 14px 0;min-width:0}
.wd-status-item+.wd-status-item{padding-left:16px;border-left:1px solid var(--wd-line-soft)}
.wd-status-k{font-size:13px;color:var(--wd-muted);letter-spacing:.08em;margin-bottom:4px;line-height:1.4}
.wd-status-v{font-family:var(--wd-display);font-size:19px;font-weight:700;color:var(--wd-sea-deep);line-height:1.35;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.wd-status-s{font-size:13px;color:var(--wd-muted);margin-top:2px;white-space:normal;overflow-wrap:anywhere;line-height:1.5;text-wrap:pretty}
.wd-overview-grid{display:grid;grid-template-columns:1.15fr .85fr;gap:34px;align-items:start}
.wd-section-head{display:flex;align-items:baseline;justify-content:space-between;gap:16px;margin-bottom:16px;flex-wrap:wrap}
.wd-section-title{font-size:25px;color:var(--wd-sea-deep);line-height:1.3}
.wd-section-kicker{font-size:12px;letter-spacing:.14em;color:var(--wd-coral-deep);font-weight:700;margin-bottom:5px;line-height:1.4}
.wd-diary-paper{background:#fffdf8;border:1px solid #e4dccd;border-radius:6px 18px 18px 18px;padding:24px 26px;box-shadow:0 14px 30px rgba(22,62,87,.07);position:relative}
.wd-diary-paper::before{content:"";position:absolute;top:-1px;left:26px;width:72px;height:4px;background:var(--wd-coral);border-radius:0 0 3px 3px}
.wd-diary-date{font-size:13px;letter-spacing:.08em;color:var(--wd-muted);margin-bottom:6px;line-height:1.5}
.wd-diary-title{font-family:var(--wd-display);font-size:23px;color:var(--wd-sea-deep);margin-bottom:12px;line-height:1.4;overflow-wrap:anywhere}
.wd-diary-body p{margin:0 0 10px;line-height:1.9;font-size:15px;color:#2b3d4d;overflow-wrap:anywhere}
.wd-diary-body p:last-child{margin-bottom:0}
.wd-side-list{display:flex;flex-direction:column;gap:0}
.wd-side-row{display:flex;gap:12px;align-items:flex-start;padding:12px 0;border-bottom:1px solid var(--wd-line-soft)}
.wd-side-row:last-child{border-bottom:0}
.wd-side-icon{width:34px;height:34px;border-radius:9px;background:var(--wd-sea-soft);color:var(--wd-sea-deep);display:grid;place-items:center;flex:none;font-family:var(--wd-display);font-weight:700;font-size:15px}
.wd-side-main{min-width:0;flex:1}
.wd-side-title{font-size:15px;font-weight:700;line-height:1.45;color:var(--wd-ink);overflow-wrap:anywhere}
.wd-side-sub{font-size:13px;color:var(--wd-muted);line-height:1.55;margin-top:1px;overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.wd-side-row time{font-size:12px;color:var(--wd-muted);white-space:nowrap;padding-top:2px;line-height:1.5}
.wd-empty{color:var(--wd-muted);font-size:14px;padding:14px 0}
.wd-quick-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin-top:18px}
.wd-quick-link{display:flex;align-items:center;gap:12px;padding:13px 14px;border:1px solid var(--wd-line);border-radius:12px;background:rgba(255,253,248,.55);text-align:left;transition:border .16s,background .16s,transform .16s;min-width:0}
.wd-quick-link:hover{border-color:var(--wd-sea);background:#fffdf8;transform:translateY(-1px)}
.wd-quick-link:disabled{opacity:.55;cursor:wait;transform:none}
.wd-quick-ico{width:36px;height:36px;border-radius:50%;background:var(--wd-coral-soft);display:grid;place-items:center;font-size:17px;flex:none}
.wd-quick-text{min-width:0;display:block}
.wd-quick-link b{display:block;font-size:15px;color:var(--wd-sea-deep);line-height:1.4}
.wd-quick-text span{display:block;font-size:13px;color:var(--wd-muted);line-height:1.5;margin-top:2px;text-wrap:pretty}
.wd-dsh-links{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;margin-top:26px;padding-top:12px;border-top:1px dashed var(--wd-line);font-size:13px;color:var(--wd-muted)}
.wd-dsh-actions{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.wd-notice{margin-top:12px;padding:12px 14px;border-left:3px solid var(--wd-sea);background:rgba(234,244,251,.55);color:#29475b;font-size:13.5px;line-height:1.65;border-radius:0 var(--wd-r-sm) var(--wd-r-sm) 0;overflow-wrap:anywhere}
.wd-notice-warn{border-left-color:var(--wd-coral);background:rgba(251,229,219,.55);color:#6f3b2c}
.wd-toast-wrap{position:fixed;right:24px;bottom:24px;z-index:90;display:flex;flex-direction:column;gap:8px;align-items:flex-end;pointer-events:none}
.wd-toast{background:var(--wd-sea-deep);color:#fffaf0;padding:10px 16px;border-radius:10px;font-size:14px;line-height:1.55;box-shadow:var(--wd-shadow);animation:wd-toast-in .22s ease-out;max-width:min(360px,calc(100vw - 48px))}
.wd-toast-bad{background:var(--wd-bad)}
@keyframes wd-toast-in{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
.wd-open-card{margin-top:8px;background:#fffdf8;border:1px solid #e4dccd;border-radius:18px;padding:28px;box-shadow:0 10px 26px rgba(22,62,87,.05);display:flex;gap:18px;align-items:flex-start}
.wd-open-icon{width:52px;height:52px;flex:none;border-radius:50%;background:var(--wd-sea-soft);color:var(--wd-sea-deep);display:grid;place-items:center}
.wd-open-card h2{margin:0;font-size:23px;line-height:1.35}
.wd-open-card p{margin-top:8px;font-size:14px;line-height:1.75;color:var(--wd-muted)}
.wd-open-actions{margin-top:16px;display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.wd-loading-line{display:flex;align-items:center;gap:10px;font-size:15px;color:var(--wd-muted);line-height:1.6}
@media(max-width:1080px){.wd-main{padding:28px 26px 56px}.wd-hero{grid-template-columns:1fr;gap:24px}.wd-stage{min-height:360px}.wd-pet{height:272px}.wd-overview-grid{grid-template-columns:1fr;gap:30px}}
@media(max-width:720px){.wd-main{padding:22px 16px 48px}.wd-title{font-size:28px}.wd-status-strip{grid-template-columns:repeat(2,minmax(0,1fr))}.wd-status-item:nth-child(3){border-left:0;padding-left:0}.wd-status-item:nth-child(n+3){border-top:1px solid var(--wd-line-soft)}.wd-quick-grid{grid-template-columns:1fr}.wd-head-actions{gap:8px}.wd-switch-panel{padding:7px 14px}.wd-panel{padding:18px}.wd-diary-paper{padding:20px 18px}.wd-toast-wrap{left:16px;right:16px;bottom:16px;align-items:stretch}.wd-toast{max-width:none}}
@media(prefers-reduced-motion:reduce){.wd-page *,.wd-page *::before,.wd-page *::after{animation-duration:.001ms!important;animation-iteration-count:1!important;transition-duration:.001ms!important}}
`;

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
        const [nowTs, setNowTs] = React.useState(Date.now());
        const [toggling, setToggling] = React.useState('');
        const [toast, setToast] = React.useState(null);
        const [petVisible, setPetVisible] = React.useState(null);
        const [winBusy, setWinBusy] = React.useState(false);
        const [hubBusy, setHubBusy] = React.useState('');
        const [hubNote, setHubNote] = React.useState('');
        const [hubError, setHubError] = React.useState('');
        const [draft, setDraft] = React.useState('');
        const [chat, setChat] = React.useState({ sending: false, reply: '', error: '', notice: '' });
        const [elapsed, setElapsed] = React.useState(0);
        const [cancelling, setCancelling] = React.useState(false);
        const chatReqId = React.useRef(0);
        const loadSeq = React.useRef(0);
        const inputRef = React.useRef(null);

        const isEn = () => t('title') === en.title;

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
          } catch (err) { /* 离线时由主状态提示 */ }
        }, []);

        React.useEffect(() => {
          load(false);
          loadPetState();
          const refreshTimer = setInterval(() => { if (!document.hidden) load(true); }, 15000);
          const clockTimer = setInterval(() => setNowTs(Date.now()), 30000);
          const onFocus = () => { if (!document.hidden) load(true); };
          window.addEventListener('focus', onFocus);
          return () => {
            loadSeq.current += 1;
            clearInterval(refreshTimer);
            clearInterval(clockTimer);
            window.removeEventListener('focus', onFocus);
          };
        }, [load, loadPetState]);

        React.useEffect(() => {
          if (!toast) return undefined;
          const timer = setTimeout(() => setToast(null), 3600);
          return () => clearTimeout(timer);
        }, [toast]);

        React.useEffect(() => {
          if (!chat.sending) { setElapsed(0); return undefined; }
          const started = Date.now();
          setElapsed(0);
          const timer = setInterval(() => setElapsed(Math.max(0, Math.floor((Date.now() - started) / 1000))), 1000);
          return () => clearInterval(timer);
        }, [chat.sending]);

        function showToast(text, bad = false) { setToast({ text: String(text || ''), bad: !!bad }); }

        async function toggleSetting(key, endpoint, enabled) {
          if (toggling) return;
          setToggling(key);
          try {
            const res = await fetch(API + endpoint, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ enabled }) });
            const data = await res.json().catch(() => ({}));
            if (!res.ok || !data || data.ok === false) throw new Error(data.message || data.error || t('toggleFailed'));
            if (key === 'proactive') {
              setOv((prev) => (prev ? { ...prev, proactive: { ...(prev.proactive || {}), ...data } } : prev));
              if (!data.enabled) showToast(t('toastProactiveOff'));
              else if (data.quietNow) showToast(t('toastProactiveQuiet'));
              else showToast(t('toastProactiveOn'));
            } else if (key === 'quiet') {
              setOv((prev) => (prev ? { ...prev, proactive: { ...(prev.proactive || {}), ...data } } : prev));
              const qh = data.quietHours || {};
              const win = `${qh.start || '23:00'}–${qh.end || '07:30'}`;
              showToast(qh.enabled !== false ? fmt(t('toastQuietOn'), { window: win }) : t('toastQuietOff'));
            } else if (key === 'voice') {
              setOv((prev) => (prev ? { ...prev, taskVoice: { ...(prev.taskVoice || {}), ...data } } : prev));
              if (!data.dshVoiceEnabled) showToast(t('toastVoiceOff'));
              else if (!ov || !(ov.proactive || {}).enabled) showToast(t('toastVoiceNoProactive'));
              else if ((ov.proactive || {}).quietNow) {
                const qh = (ov.proactive || {}).quietHours || {};
                showToast(fmt(t('toastVoiceQuiet'), { window: `${qh.start || '23:00'}–${qh.end || '07:30'}` }));
              } else showToast(t('toastVoiceOn'));
            }
            load(true);
          } catch (err) {
            showToast(isEn() ? t('toggleFailed') : (err && err.message ? err.message : t('toggleFailed')), true);
          } finally {
            setToggling('');
          }
        }

        async function sendChat(event) {
          if (event && event.preventDefault) event.preventDefault();
          const text = draft.trim();
          if (!text) { if (inputRef.current) inputRef.current.focus(); return; }
          if (chat.sending) return;
          const reqId = ++chatReqId.current;
          setChat({ sending: true, reply: '', error: '', notice: '' });
          try {
            const res = await fetch(API + '/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text }) });
            const data = await res.json().catch(() => ({}));
            if (reqId !== chatReqId.current) return;
            if (res.status === 409 || data.error === 'busy') {
              setChat({ sending: false, reply: '', error: t('chatBusy'), notice: '' });
              return;
            }
            if (!res.ok || data.ok === false) {
              const offline = data.error === 'pet_offline';
              setChat({ sending: false, reply: '', error: offline ? t('chatOffline') : (isEn() ? t('chatError') : (data.message || t('chatError'))), notice: '' });
              return;
            }
            setChat({ sending: false, reply: data.reply || data.replyText || t('emptyReply'), error: '', notice: '' });
            setDraft('');
            load(true);
          } catch (err) {
            if (reqId !== chatReqId.current) return;
            setChat({ sending: false, reply: '', error: t('chatOffline'), notice: '' });
          }
        }

        async function cancelChat() {
          if (!chat.sending || cancelling) return;
          setCancelling(true);
          try {
            const res = await fetch(API + '/chat/cancel', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
            const data = await res.json().catch(() => ({}));
            if (res.ok && data.ok) {
              chatReqId.current += 1;
              setChat({ sending: false, reply: '', error: '', notice: t('chatCancelled') });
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

        async function togglePetWindow() {
          if (winBusy) return;
          const action = petVisible ? 'hide' : 'show';
          setWinBusy(true);
          try {
            const res = await fetch(API + '/pet-window', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action }) });
            const data = await res.json().catch(() => ({}));
            if (!res.ok || !data.ok) throw new Error(data.message || data.error || 'failed');
            if (data.state && typeof data.state.visible === 'boolean') setPetVisible(data.state.visible);
            else setPetVisible(action === 'show');
            showToast(action === 'show' ? t('petShown') : t('petHidden'));
          } catch (err) {
            showToast(t('windowErr'), true);
          } finally {
            setWinBusy(false);
          }
        }

        function onChatKeyDown(event) {
          if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent?.isComposing) {
            event.preventDefault();
            sendChat();
          }
        }

        const enMode = t('title') === en.title;
        const localeCode = enMode ? 'en-US' : 'zh-CN';
        const online = !!ov && !error;
        const host = (ov && ov.host) || {};
        const mode = (ov && ov.mode) || {};
        const wm = (ov && ov.watchman) || {};
        const sc = (ov && ov.screen) || {};
        const rm = (ov && ov.room) || {};
        const env = (ov && ov.environment) || {};
        const diary = (ov && ov.diary && ov.diary.latest) || {};
        const pr = (ov && ov.proactive) || {};
        const tv = (ov && ov.taskVoice) || {};
        const lg = (ov && ov.login) || {};
        const events = Array.isArray(ov && ov.events) ? ov.events.slice(0, 6) : [];

        const proactiveOn = pr.enabled === true;
        const qh = pr.quietHours || {};
        const quietHoursOn = qh.enabled !== false;
        const quietWindow = `${qh.start || '23:00'}–${qh.end || '07:30'}`;
        const quietNow = pr.quietNow === true;
        const dshVoiceOn = tv.dshVoiceEnabled === true;

        const wmActive = Array.isArray(wm.activeJobs) ? wm.activeJobs.length : 0;
        const anim = animFor(ov);
        const stageNow = new Date(nowTs);
        const stageTime = `${pad2(stageNow.getHours())}:${pad2(stageNow.getMinutes())} · ${env.night ? t('night') : t('online')}`;
        const dateLabel = stageNow.toLocaleDateString(localeCode, { month: enMode ? 'short' : 'long', day: 'numeric', weekday: 'long' });
        const modeLabelPlain = mode.label || mode.current || t('daily');
        const modeChip = fmt(t('modeChip'), { mode: modeLabelPlain }) + (mode.quiet ? ' · ' + t('quietCompanion') : '');
        const bubbleText = clip(host.bubble || t('defaultBubble'), 62);
        const moodChip = rm.moodLabel ? fmt(t('moodChip'), { mood: rm.moodLabel }) : t('moodDefault');
        const watchChip = wm.enabled === true ? (wmActive ? fmt(t('watchChipN'), { n: wmActive }) : t('watchChipOn')) : (wm.enabled === false ? t('watchChipOff') : t('unknown'));
        const sensitive = sc.pausedReason === 'sensitive_window';
        const screenChip = sc.enabled === true ? (sensitive ? t('screenChipPrivate') : t('screenChipOn')) : (sc.enabled === false ? t('screenChipOff') : t('unknown'));
        const loginChip = lg.cookiesPersist ? t('loginChipOk') : t('loginChipCheck');
        const privacySafe = sc.enabled === true && !sc.pausedReason;
        const statusWatchValue = wmActive ? fmt(t('watchN'), { n: wmActive }) : t('watchIdle');
        const statusWatchSub = fmt(t('watchStats'), { ok: wm.stats?.jobsFinished ?? 0, failed: wm.stats?.jobsFailed ?? 0 });
        const statusScreenValue = sensitive ? t('screenPrivateShort') : (sc.enabled === false ? t('screenClosed') : (sc.current ? (sc.current.activityLabel || t('screenWatching')) : t('screenNotYet')));
        const statusScreenSub = sensitive ? t('screenPrivateSub') : (sc.enabled === false ? t('screenOffSub') : (privacySafe && sc.current && sc.current.summary ? clip(sc.current.summary, 30) : t('screenNotYetSub')));
        const statusRoomValue = fmt(t('roomValue'), { level: rm.level ?? 1, coins: rm.coins ?? 0 });
        const statusRoomSub = fmt(t('roomSub'), { mood: rm.moodLabel || t('unknown'), affinity: rm.affinity ?? 1 });

        const proactivePill = !proactiveOn ? [t('pillOff'), 'wd-pill-off'] : quietNow ? [t('pillQuietNow'), 'wd-pill-warn'] : [t('pillOn'), 'wd-pill-good'];
        const proactiveHint = !proactiveOn ? t('proactiveHintOff') : quietNow ? fmt(t('proactiveHintQuiet'), { window: quietWindow }) : t('proactiveHintOn');
        const quietHint = quietHoursOn ? fmt(t('quietHintOn'), { window: quietWindow }) : t('quietHintOff');
        const voicePill = !dshVoiceOn ? [t('pillOff'), 'wd-pill-off'] : !proactiveOn ? [t('pillVoiceNoProactive'), 'wd-pill-warn'] : quietNow ? [t('pillVoiceQuiet'), 'wd-pill-warn'] : [t('pillOn'), 'wd-pill-good'];
        const voiceHint = !dshVoiceOn ? t('voiceHintOff') : !proactiveOn ? t('voiceHintNoProactive') : quietNow ? fmt(t('voiceHintQuiet'), { window: quietWindow }) : t('voiceHintOn');

        const updatedText = updatedAt ? fmt(t('updatedAt'), { time: new Date(updatedAt).toLocaleTimeString(localeCode, { hour: '2-digit', minute: '2-digit' }) }) : '';
        const diaryParagraphs = String(diary.text || '').split(/\n+/).map((s) => s.trim()).filter(Boolean);
        const agoText = (ts) => {
          const sec = Math.max(0, Math.floor((nowTs - Number(ts) * 1000) / 1000));
          if (sec < 60) return t('justNow');
          if (sec < 3600) return fmt(t('minutesAgo'), { n: Math.floor(sec / 60) });
          if (sec < 86400) return fmt(t('hoursAgo'), { n: Math.floor(sec / 3600) });
          return fmt(t('daysAgo'), { n: Math.floor(sec / 86400) });
        };
        const sourceIcon = (source) => ({ watchman: t('sourceWatchman'), login: t('sourceLogin'), senses: t('sourceSenses'), away: t('sourceAway'), play: t('sourcePlay') }[source] || t('sourceJing'));
        const quickLinks = [
          { hash: 'play', icon: '🎨', title: t('quickPlay'), sub: t('quickPlaySub') },
          { hash: 'room', icon: '🐟', title: t('quickRoom'), sub: t('quickRoomSub') },
          { hash: 'screen', icon: '🖥️', title: t('quickScreen'), sub: t('quickScreenSub') },
          { hash: 'pocket', icon: '📱', title: t('quickPocket'), sub: t('quickPocketSub') },
        ];

        const pageHead = h('header', { className: 'wd-head' },
          h('div', null,
            h('div', { className: 'wd-eyebrow' }, t('eyebrow')),
            h('h1', { className: 'wd-title' }, t('pageTitle')),
            h('p', { className: 'wd-desc' }, t('pageDesc')),
          ),
          ov && h('div', { className: 'wd-head-actions' },
            h('span', { className: 'wd-chip' }, modeChip),
            h('span', { className: 'wd-chip wd-chip-plain' }, dateLabel),
          ),
        );

        let content;
        if (!ov && loading) {
          content = h('div', { className: 'wd-panel' },
            h('div', { className: 'wd-loading-line', role: 'status' }, h('span', { className: 'wd-spinner-dark', 'aria-hidden': true }), h('span', null, t('loading'))),
          );
        } else if (!ov && error) {
          const dataError = error === 'data';
          content = h('section', { className: 'wd-open-card', role: 'alert' },
            h('div', { className: 'wd-open-icon' }, h(SidebarIcon, { size: 28 })),
            h('div', null,
              h('h2', null, dataError ? t('dataErrorTitle') : t('offlineTitle')),
              h('p', null, dataError ? t('dataErrorBody') : t('offlineBody')),
              !dataError && h('p', { className: 'wd-small' }, t('offlineHint')),
              h('div', { className: 'wd-open-actions' },
                h('button', { type: 'button', className: 'wd-btn', onClick: () => load(false), disabled: loading },
                  loading ? h(React.Fragment, null, h('span', { className: 'wd-spinner', 'aria-hidden': true }), t('refreshing')) : t('retry')),
              ),
            ),
          );
        } else {
          const switchRow = (key, title, pill, pillClass, hint, on) => h('div', { className: 'wd-switch-row' },
            h('div', { className: 'wd-switch-main' },
              h('b', { className: 'wd-switch-title' }, title, h('span', { className: 'wd-pill ' + pillClass }, pill)),
              h('span', { className: 'wd-switch-hint' }, hint),
            ),
            h('button', {
              type: 'button', role: 'switch', 'aria-checked': on ? 'true' : 'false', 'aria-label': fmt(t('switchAria'), { title }),
              className: 'wd-switch' + (on ? ' wd-on' : ''), disabled: toggling === key,
              onClick: () => key === 'proactive' ? toggleSetting('proactive', '/proactive/toggle', !proactiveOn)
                : key === 'quiet' ? toggleSetting('quiet', '/proactive/quiet_hours', !quietHoursOn)
                  : toggleSetting('voice', '/task-voice/toggle', !dshVoiceOn),
            }),
          );

          const switchPanel = h('section', { className: 'wd-panel wd-switch-panel', 'aria-label': t('proactiveTitle') },
            switchRow('proactive', t('proactiveTitle'), proactivePill[0], proactivePill[1], proactiveHint, proactiveOn),
            switchRow('quiet', t('quietHoursTitle'), quietWindow, 'wd-pill-sea', quietHint, quietHoursOn),
            switchRow('voice', t('voiceTitle'), voicePill[0], voicePill[1], voiceHint, dshVoiceOn),
          );

          const statusStrip = h('div', { className: 'wd-status-strip' },
            h('div', { className: 'wd-status-item' }, h('div', { className: 'wd-status-k' }, t('statMode')), h('div', { className: 'wd-status-v' }, modeLabelPlain), h('div', { className: 'wd-status-s', title: mode.desc || '' }, mode.desc || '')),
            h('div', { className: 'wd-status-item' }, h('div', { className: 'wd-status-k' }, t('statWatch')), h('div', { className: 'wd-status-v' }, statusWatchValue), h('div', { className: 'wd-status-s' }, statusWatchSub)),
            h('div', { className: 'wd-status-item' }, h('div', { className: 'wd-status-k' }, t('statScreen')), h('div', { className: 'wd-status-v' }, statusScreenValue), h('div', { className: 'wd-status-s', title: statusScreenSub }, statusScreenSub)),
            h('div', { className: 'wd-status-item' }, h('div', { className: 'wd-status-k' }, t('statRoom')), h('div', { className: 'wd-status-v' }, statusRoomValue), h('div', { className: 'wd-status-s' }, statusRoomSub)),
          );

          const hero = h('div', { className: 'wd-hero' },
            h('div', { className: 'wd-stage' },
              h('div', { className: 'wd-stage-badge' },
                h('span', { className: 'wd-chip wd-chip-coral' }, t('tabDesk')),
                h('span', { className: 'wd-chip wd-chip-plain' }, moodChip),
              ),
              h('div', { className: 'wd-stage-time' }, stageTime),
              h('div', { className: 'wd-bubble', title: host.bubble || t('defaultBubble') }, bubbleText),
              h(PetStage, { key: anim, anim, title: t('title') }),
            ),
            h('div', { className: 'wd-hero-copy' },
              h('div', { className: 'wd-eyebrow' }, t('companionKicker')),
              h('div', { className: 'wd-lede' }, t('ledeA'), h('em', null, t('ledeEm')), t('ledeB')),
              h('div', { className: 'wd-row' },
                h('span', { className: 'wd-chip wd-chip-good' }, watchChip),
                h('span', { className: 'wd-chip' }, screenChip),
                h('span', { className: 'wd-chip' }, loginChip),
              ),
              h('form', { className: 'wd-chat-bar', onSubmit: sendChat },
                h('input', {
                  ref: inputRef,
                  className: 'wd-input', type: 'text', value: draft, maxLength: 1000,
                  placeholder: t('chatPlaceholder'), 'aria-label': t('chatAria'),
                  onChange: (e) => setDraft(e.target.value), onKeyDown: onChatKeyDown,
                  disabled: chat.sending,
                }),
                h('button', { type: 'submit', className: 'wd-btn', disabled: chat.sending },
                  chat.sending ? h(React.Fragment, null, h('span', { className: 'wd-spinner', 'aria-hidden': true }), t('chatSending')) : t('chatSend'),
                ),
              ),
              chat.sending && h('div', { className: 'wd-reply-note', role: 'status' },
                h('div', { className: 'wd-reply-wait' },
                  h('span', null, t('chatSending') + (elapsed > 0 ? ' · ' + fmt(t('chatElapsed'), { n: elapsed }) : '')),
                  h('button', { type: 'button', className: 'wd-btn wd-btn-ghost', onClick: cancelChat, disabled: cancelling }, cancelling ? t('chatCancelling') : t('chatCancel')),
                ),
                h('p', { className: 'wd-small wd-muted', style: { marginTop: '6px' } }, t('chatWaitHint')),
              ),
              chat.error && h('div', { className: 'wd-reply-note', role: 'alert' }, h('span', { style: { color: 'var(--wd-bad)' } }, chat.error)),
              chat.notice && h('div', { className: 'wd-reply-note', role: 'status' }, chat.notice),
              chat.reply && h('div', { className: 'wd-reply-note', role: 'status', tabIndex: 0 }, chat.reply),
              h('p', { className: 'wd-small wd-muted', style: { marginTop: '12px' } }, t('chatHint')),
            ),
          );

          const diaryCard = h('div', { className: 'wd-diary-paper' },
            h('div', { className: 'wd-diary-date' }, diary.date ? fmt(t('diaryDate'), { date: diary.date, mood: diary.mood || t('sourceJing') }) : t('diaryToday')),
            h('div', { className: 'wd-diary-title' }, diary.title ? fmt(t('diaryEntryTitle'), { title: diary.title }) : t('diaryFallbackTitle')),
            h('div', { className: 'wd-diary-body' }, diaryParagraphs.length
              ? diaryParagraphs.map((p, i) => h('p', { key: i }, p))
              : h('p', { className: 'wd-muted' }, t('diaryEmpty'))),
          );

          const eventsList = events.length
            ? events.map((ev) => h('div', { key: ev.id || `${ev.createdAt}-${ev.label}`, className: 'wd-side-row' },
              h('div', { className: 'wd-side-icon' }, sourceIcon(ev.source)),
              h('div', { className: 'wd-side-main' },
                h('div', { className: 'wd-side-title' }, ev.label || t('sourceJing')),
                h('div', { className: 'wd-side-sub', title: ev.remark || ev.text || '' }, ev.remark || ev.text || '…'),
              ),
              h('time', null, agoText(ev.createdAt)),
            ))
            : h('div', { className: 'wd-empty' }, t('eventsEmpty'));

          const quickGrid = h('div', { className: 'wd-quick-grid' }, quickLinks.map((q) => h('button', {
            key: q.hash, type: 'button', className: 'wd-quick-link', onClick: () => openHub(q.hash), disabled: !!hubBusy,
          },
            h('span', { className: 'wd-quick-ico', 'aria-hidden': true }, q.icon),
            h('span', { className: 'wd-quick-text' }, h('b', null, q.title), h('span', null, q.sub)),
          )));

          const overviewGrid = h('div', { className: 'wd-overview-grid' },
            h('div', null,
              h('div', { className: 'wd-section-head' },
                h('div', null, h('div', { className: 'wd-section-kicker' }, t('diaryKicker')), h('h2', { className: 'wd-section-title' }, t('diaryTitle'))),
                h('button', { type: 'button', className: 'wd-btn wd-btn-ghost wd-btn-sm', onClick: () => openHub('diary'), disabled: !!hubBusy }, t('diaryOpen')),
              ),
              diaryCard,
            ),
            h('div', null,
              h('div', { className: 'wd-section-head' },
                h('div', null, h('div', { className: 'wd-section-kicker' }, t('eventsKicker')), h('h2', { className: 'wd-section-title' }, t('eventsTitle'))),
                h('button', { type: 'button', className: 'wd-btn wd-btn-ghost wd-btn-sm', onClick: () => openHub('activity'), disabled: !!hubBusy }, t('eventsMore')),
              ),
              h('div', { className: 'wd-side-list' }, eventsList),
              quickGrid,
            ),
          );

          const footer = h('div', { className: 'wd-dsh-links' },
            h('div', { className: 'wd-dsh-actions' },
              h('span', null, updatedText),
              h('button', { type: 'button', className: 'wd-btn wd-btn-ghost wd-btn-sm', onClick: () => load(false), disabled: loading, 'aria-label': t('ariaRefresh') }, loading ? t('refreshing') : t('refresh')),
            ),
            h('div', { className: 'wd-dsh-actions' },
              h('button', { type: 'button', className: 'wd-btn wd-btn-ghost wd-btn-sm', onClick: togglePetWindow, disabled: winBusy, 'aria-pressed': petVisible === true }, petVisible === null ? t('checkingPet') : (petVisible ? t('hidePet') : t('showPet'))),
              h('button', { type: 'button', className: 'wd-btn wd-btn-ghost wd-btn-sm', onClick: () => openHub(''), disabled: !!hubBusy }, hubBusy ? t('opening') : t('openDesk')),
            ),
          );

          content = h(React.Fragment, null,
            error && h('div', { className: 'wd-notice wd-notice-warn', role: 'status' }, t('offlineBody')),
            hero,
            switchPanel,
            statusStrip,
            overviewGrid,
            hubError && h('div', { className: 'wd-notice wd-notice-warn', role: 'alert' }, hubError),
            hubNote && h('div', { className: 'wd-notice', role: 'status' }, hubNote),
            footer,
          );
        }

        return h('div', { className: 'wd-page' },
          h('style', null, CSS),
          h('div', { className: 'wd-main' }, pageHead, content),
          toast && h('div', { className: 'wd-toast-wrap', 'aria-live': 'polite' },
            h('div', { className: 'wd-toast' + (toast.bad ? ' wd-toast-bad' : ''), role: toast.bad ? 'alert' : 'status' }, toast.text),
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
