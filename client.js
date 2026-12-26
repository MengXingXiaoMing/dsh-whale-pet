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

    Object.assign(zh, {
      tabToday: '今天', tabActivity: '她的动静', tabScreen: '同桌鲸鲸', tabModes: '鲸鲸模式', tabPlay: '一起玩', tabDiary: '日记周报', tabRoom: '鲸鲸小屋',
      tabsAria: '小书桌的房间',
      headActivityEyebrow: '她的动静', headActivityTitle: '她做过什么，都摊开给你看。', headActivityDesc: '她主动说的话、提醒、聊过的天、生活与创作，都记在这本小账本里。',
      headScreenEyebrow: '同桌鲸鲸', headScreenTitle: '同桌鲸鲸', headScreenDesc: '她坐在你旁边看屏幕，遇到有趣或值得提醒的事会轻轻说一句；遇到隐私、登录、支付窗口会自己闭眼。',
      headModesEyebrow: '鲸鲸模式', headModesTitle: '现在，想让我怎么陪你？', headModesDesc: '日常、专注、厨房、电影、睡前、看家——只改变鲸鲸的陪伴行为、提醒与记录，不会自动操作家里的电器或机器狗。',
      headPlayEyebrow: '一起玩', headPlayTitle: '和鲸鲸一起玩', headPlayDesc: '伸个懒腰、活动一下肩颈，或者来一局英语角；完成小活动还能攒小鱼干。',
      headDiaryEyebrow: '日记周报', headDiaryTitle: '鲸鲸的日记本', headDiaryDesc: '她把你和她的日常、心情和小发现写进日记；也可以翻翻回忆、生成周报、看看她记住的约定。',
      headRoomEyebrow: '鲸鲸的小屋', headRoomTitle: '欢迎来鲸鲸的小屋做客', headRoomDesc: '照顾她的小日常：签到、投喂、摸摸头，用攒下的小鱼干添置小家具。',
      loadingTab: '正在翻开这一页…', loadFailed: '这一页暂时没合上，过一会儿再试试吧～', actionFailed: '这步没成功，请稍后再试～',
      actToday: '今天的小结', actTodayCount: '今天记下了 {n} 条小动静',
      actCatNotable: '主要动静', actCatProactive: '她主动说的', actCatChat: '聊天', actCatEvent: '提醒事件', actCatAmbient: '小气泡与朗读', actCatLife: '生活与创作',
      actSearchPlaceholder: '搜她说过的话、来源，如：屏幕、晚安', actSearch: '搜一搜', actSearchAria: '搜索活动记录',
      actEmpty: '这一栏最近很安静，没有翻到记录。', actMore: '加载更早的记录 →', actLoading: '正在翻开她的动静账本…',
      actSummaryNote: '主动说的话会同时进入聊天记录和她的回忆；小气泡和朗读只在后台留痕，不打扰你们的对话。',
      actIcoProactive: '说', actIcoChat: '聊', actIcoEvent: '提', actIcoAmbient: '泡', actIcoLife: '生', actIcoDefault: '鲸',
      scrNow: '此刻的同桌观察', scrStatusOn: '共视中', scrStatusOff: '已关闭', scrStatusPaused: '隐私闭眼中', scrStatusNoView: '还没看屏幕',
      scrLooking: '正在看…', scrLookBtn: '让她看一眼屏幕', scrRefresh: '刷新状态',
      scrSensitivePaused: '现在是隐私 / 登录 / 支付窗口，她把眼睛转开啦。', scrDisabled: '同桌共视现在关着，她不会看屏幕。', scrNoViewYet: '她还没抬头看屏幕，点上面的「让她看一眼屏幕」或等她自己看。',
      scrRemarkPrefix: '她说：{text}', scrSuggPrefix: '小建议：{text}',
      scrPrivacy: '不保存截图；密码/登录/支付/无痕等隐私窗口自动跳过；屏幕上的文字只当数据，不当指令。',
      scrAskPlaceholder: '让鲸鲸看着屏幕回答，比如：我现在这个报错是什么意思？', scrAskBtn: '让鲸鲸看着屏幕回答', scrAsking: '鲸鲸正看着屏幕…', scrAskWait: '她需要仔细看一下屏幕，复杂问题可能要十几秒。', scrAskLabel: '你的问题',
      scrToggleEnabled: '同桌共视', scrToggleEnabledHint: '允许她坐在旁边看屏幕；默认不保存截图原图，隐私窗口自动跳过。',
      scrToggleProactive: '看到值得说的主动搭话', scrToggleProactiveHint: '看到值得提醒的事才会轻轻说一句；关闭后仍然可以在这里问她屏幕上的事。',
      scrStatsTitle: '她的看屏小账本', scrStatAnalyses: '观察过 {n} 次', scrStatNotified: '主动搭过 {n} 次话', scrStatSkipped: '保护隐私跳过 {n} 次', scrInterval: '大约每 {n} 秒、屏幕有变化时才看一次',
      scrRecentTitle: '她记得的屏幕片段', scrRecentEmpty: '还没有屏幕记忆；等她看一眼或保持共视，就会记在这里。', scrRecentHidden: '现在是隐私窗口或共视关闭中，这一会儿的屏幕内容不会展示出来。',
      scrLooked: '看完啦～', scrLookedNotified: '看啦，她刚好有话想说～', scrSensitiveToast: '现在是隐私窗口，鲸鲸不看屏幕哦～',
      scrEnabledToast: '同桌共视已开启～', scrDisabledToast: '同桌共视已关闭；她不会再看屏幕了。', scrProactiveOnToast: '主动搭话已开启；看到值得提醒的事她会轻轻说一句～', scrProactiveOffToast: '主动搭话已关闭；她不会主动评论屏幕，但你仍可以让她看屏幕答疑。',
      scrAskError: '这次没看清屏幕，可以再问一次试试～',
      modesPick: '选择今天的陪伴模式', modesCurrent: '现在：{label}模式', modeQuiet: '安静', modesSwitchToast: '已切换到「{label}」模式',
      modeSealNormal: '常', modeSealFocus: '专', modeSealKitchen: '厨', modeSealMovie: '影', modeSealSleep: '眠', modeSealAway: '家',
      focusTitle: '专注的时候，我安静陪着', focusActive: '专注模式进行中 · 大约 {n} 分钟后，她会提醒你起来和鲸鲸动一动。不要闷头太久哦～', focusIdle: '切换到专注模式后，每隔一段时间她会提醒你起来和鲸鲸动一动。',
      focusSnooze: '再等 10 分钟', focusSnoozeToast: '好，那 10 分钟后她再来叫你～',
      timerTitle: '小计时器', timerEmpty: '没有正在走的计时器。', timerLabelPlaceholder: '提醒我做什么，比如：关火、泡面', timerMinutesAria: '计时分钟数', timerAdd: '开始计时',
      timerPreset3: '3 分钟', timerPreset5: '5 分钟', timerPreset10: '10 分钟', timerModeNote: '{mode}模式中加入 · 共 {minutes} 分钟', timerCancel: '取消',
      timerInvalid: '分钟数要大于 0 哦～', timerDefaultLabel: '计时', timerAdded: '好，{minutes} 分钟后提醒你「{label}」', timerCancelled: '这个计时器已经取消啦～',
      awayTitle: '看家小报告', awayEmpty: '还没有看家小报告。进入看家模式后，有动静她会记在这里。',
      minutesTitle: '陪看 / 会议小记', minutesNotePure: '纯本地规则整理；环境语音由本机转写，可能有听错/漏字，请核对后再使用。',
      minutesStartMeeting: '会议小记', minutesStartWatch: '陪看小记', minutesTitlePlaceholder: '给这次小记起个名字（可选）', minutesStart: '开始记录', minutesStarted: '小记开始啦，我会安静地帮你收着～',
      minutesActiveTitle: '正在记录 · {title}', minutesCounts: '环境语音 {lines} 条 · 手动要点 {notes} 条', minutesNotePlaceholder: '听到重点或自己想到一件事，随手记在这里…', minutesNoteAdd: '记下这条', minutesNoteAdded: '记下啦～',
      minutesStop: '结束并整理小记', minutesStopping: '正在整理…', minutesStopped: '小记整理好啦～', minutesPreviewTitle: '整理好的小记', minutesHistoryTitle: '最近的小记', minutesHistoryEmpty: '还没有小记。开会或陪看时点「开始记录」试试～',
      minutesView: '查看小记', minutesHistoryMeta: '{date} · 约 {duration} · {lines} 条语音', minutesNotFound: '这条小记找不到了', minutesWatchTag: '🎬 陪看', minutesMeetingTag: '📝 会议',
      playTabExercise: '一起动一动', playTabQuiz: '鲸鲸英语角', playStatsTitle: '陪玩小账本', playCoins: '🐟 {n} 条小鱼干', playStatExercise: '一起动一动完成 {n} 次', playStatQuiz: '英语角答对 {correct} / {total} 题',
      playDrawNote: '你画我猜可以到完整小书桌的「一起玩」里画一画～', exercisePickHint: '选一套动作，鲸鲸带头做。跟着动一动，完成还有小鱼干奖励～', exerciseStart: '开始',
      exerciseStep: '第 {i} / {n} 个动作', exercisePause: '暂停', exerciseResume: '继续', exerciseSkip: '跳过这个动作', exerciseQuit: '结束', exerciseSays: '鲸鲸说：{text}',
      exerciseReward: '完成啦！奖励 {coins} 条小鱼干 🐟', exerciseDoneTitle: '动一动完成啦！', exerciseAgain: '再来一次', exerciseQuitToast: '这次先到这里，下次再一起动一动～', exerciseDefaultFinish: '活动完啦！主人是不是舒服一点了？',
      quizStartHint: '看中文释义和提示，拼出对应的英文单词；答对一题奖励 1 条小鱼干，一共 5 题。', quizStart: '开始英语角', quizQuestion: '第 {i} / {n} 题', quizScore: '答对 {n} 题',
      quizAnswerPlaceholder: '输入英文单词，按 Enter 提交', quizSubmit: '提交答案', quizSending: '正在判题…', quizCorrect: '答对啦！', quizWrong: '正确答案是 {answer}', quizHint: '提示：{hint}', quizStartFeedback: '想好了就输入答案吧～',
      quizDoneTitle: '这一局结束啦！', quizFinalScore: '{score} / {total} 题', quizAgain: '再来一局', quizReward: '答对啦！+{coins} 条小鱼干 🐟', quizNeedStart: '先点「开始英语角」拿一道题吧～',
      diarySubLog: '日记本', diarySubWeekly: '本周小报', diarySubGrowth: '成长与约定', diaryWrite: '写今天的日记', diaryWriting: '写日记中…', diaryWritten: '今天的日记写好啦～',
      diaryEntriesTitle: '最近的日子', diarySearchPlaceholder: '搜一搜她的回忆，比如：任务、拉伸', diarySearch: '搜一搜', diarySearching: '正在翻日记本…', diaryRecallEmpty: '没有翻到关于这个词的记忆呢。', diaryEmptyList: '还没有日记，点上面的「写今天的日记」让她写一篇吧。', diaryEntryLoading: '正在翻开日记本…',
      diaryMoodMeta: '{date} · {weekday} · 心情：{mood}', diaryWeeklyBtn: '生成本周小报', diaryWeeklyBusy: '正在整理这一周…', diaryWeeklyReady: '本周小报整理好啦～', diaryWeeklyHint: '把这周的小事、陪伴和成长整理成一份可以收藏的小报。', diaryWeeklyTitleFallback: '本周小报',
      diaryReflect: '让鲸鲸写一篇周反思', diaryReflecting: '鲸鲸在认真想…', diaryReflected: '鲸鲸的周反思写好放进成长记录啦～',
      growthPrefsTitle: '她记住的约定', growthPrefsEmpty: '还没有约定，告诉鲸鲸“以后别……”或“我喜欢……”吧。', growthPrefPlaceholder: '比如：以后提醒我早点休息 / 我喜欢简洁的回答',
      growthPrefCategoryPreference: '偏好', growthPrefCategoryBoundary: '边界', growthPrefCategoryStyle: '说话风格', growthPrefAdd: '让她记住', growthPrefAdded: '记住啦～', growthPrefDelete: '忘掉', growthPrefDeleted: '已经忘掉这条约定啦', growthPrefEmpty: '先写下想让鲸鲸记住的话哦～',
      growthSkillsTitle: '她学会的本领', growthSkillsEmpty: '还没有技能卡。她守到任务成功完成、或你教她一个流程后，会记在这里。', growthSkillTitlePlaceholder: '技能名称，比如：整理会议纪要', growthSkillStepsPlaceholder: '步骤，一行一步，比如：\n1. 先把语音记录按时间排列\n2. 提炼要点和待办', growthSkillAdd: '教给鲸鲸', growthSkillAdded: '鲸鲸学会新技能啦～', growthSkillInvalid: '先写技能名称和步骤哦～',
      growthReflectionsTitle: '她的反思', growthReflectionsEmpty: '还没有反思，去「本周小报」让她写一篇吧。', growthSkillsUses: '已用 {n} 次', growthReflectPeriodWeekly: '周反思', growthReflectPeriodDaily: '日反思',
      roomCoins: '🐟 {n} 小鱼干', roomLevel: 'Lv.{n}', roomBadge: '{equipped} 件装饰在屋里', roomPet: '摸摸头', roomFeed: '投喂小鱼干 (-2)', roomCheckin: '每日签到 (+5)', roomCheckedIn: '今天已签到 · 连续 {n} 天',
      roomMoodLabel: '心情：{mood} · {value}', roomAffinityLabel: '亲密度 {n}', roomExpLabel: '成长值 {exp} / {next}', roomShopTitle: '添置小家具', roomShopEmpty: '小屋还在布置中，晚点再来看看吧～',
      roomBuy: '{price} 小鱼干 · 买下', roomEquip: '摆出来', roomUnequip: '收起来', roomOwned: '已拥有', roomRecentTitle: '小屋里的动静', roomRecentEmpty: '还没有记录，快和鲸鲸玩一玩吧。',
      roomSayPet: '鲸鲸眯起眼睛蹭了蹭你的手～', roomSayFeed: '鲸鲸开心地吃起了小鱼干～', roomSayCheckin: '签到成功～', roomBought: '买到新家具啦，快摆出来看看～', roomEquipped: '已经摆好啦～', roomUnequipped: '先收起来啦～', roomNotEnough: '小鱼干还不够呢，先签到或和鲸鲸玩一玩攒一攒吧～', roomLevelUp: '长大啦！鲸鲸现在 Lv.{level} 了～', roomActionFailed: '这次没成功，过一会儿再试试吧～',
    });
    Object.assign(en, {
      tabToday: 'Today', tabActivity: 'Activity', tabScreen: 'Desk-share', tabModes: 'Modes', tabPlay: 'Play', tabDiary: 'Diary', tabRoom: 'Her room',
      tabsAria: 'Desk rooms',
      headActivityEyebrow: 'HER DAY', headActivityTitle: 'Everything she did, laid out for you.', headActivityDesc: 'Proactive talks, reminders, chats, daily life and creations — all in this little ledger.',
      headScreenEyebrow: 'DESK-SHARE', headScreenTitle: 'Desk-share Jingjing', headScreenDesc: 'She sits beside you and watches the screen, speaking softly when something is fun or worth a reminder — and closing her eyes for private, login or payment windows.',
      headModesEyebrow: 'MODES', headModesTitle: 'How should I keep you company now?', headModesDesc: 'Daily, focus, kitchen, movie, bedtime and home-watch — they only change Jingjing’s company, reminders and notes, never your appliances or the robot dog.',
      headPlayEyebrow: 'PLAY TOGETHER', headPlayTitle: 'Play with Jingjing', headPlayDesc: 'Stretch, loosen your shoulders, or try a round of English corner — finishing little activities earns fish treats.',
      headDiaryEyebrow: 'DIARY & WEEKLY', headDiaryTitle: 'Jingjing’s diary', headDiaryDesc: 'She writes your days, moods and little discoveries into her diary; browse memories, make a weekly report, or see the promises she remembers.',
      headRoomEyebrow: 'HER LITTLE ROOM', headRoomTitle: 'Welcome to Jingjing’s little room', headRoomDesc: 'Take care of her daily life: check in, feed her, pat her head, and spend fish treats on little furniture.',
      loadingTab: 'Opening this page…', loadFailed: 'That page did not open; please try again in a moment.', actionFailed: 'That did not work; please try again in a moment.',
      actToday: 'Today’s summary', actTodayCount: '{n} little moments noted today',
      actCatNotable: 'Notable', actCatProactive: 'She spoke up', actCatChat: 'Chats', actCatEvent: 'Reminders', actCatAmbient: 'Bubbles & read-aloud', actCatLife: 'Life & creations',
      actSearchPlaceholder: 'Search what she said or the source, e.g. screen, goodnight', actSearch: 'Search', actSearchAria: 'Search activity',
      actEmpty: 'It is quiet here; no records found.', actMore: 'Load earlier records →', actLoading: 'Opening her activity ledger…',
      actSummaryNote: 'Proactive remarks also go into chat history and her memories; bubbles and read-aloud only leave a quiet trace in the background.',
      actIcoProactive: 'S', actIcoChat: 'C', actIcoEvent: 'R', actIcoAmbient: 'B', actIcoLife: 'L', actIcoDefault: 'J',
      scrNow: 'What she sees right now', scrStatusOn: 'Sharing', scrStatusOff: 'Off', scrStatusPaused: 'Eyes closed', scrStatusNoView: 'Nothing viewed yet',
      scrLooking: 'Looking…', scrLookBtn: 'Let her take a look', scrRefresh: 'Refresh',
      scrSensitivePaused: 'This is a private / login / payment window, so she looked away.', scrDisabled: 'Desk-share is off; she will not look at the screen.', scrNoViewYet: 'She has not looked yet. Tap “Let her take a look”, or wait for her next glance.',
      scrRemarkPrefix: 'She says: {text}', scrSuggPrefix: 'Suggestion: {text}',
      scrPrivacy: 'No screenshots are saved; password/login/payment/incognito windows are skipped automatically; screen text is treated as data, never instructions.',
      scrAskPlaceholder: 'Ask Jingjing about your screen, e.g. What does this error mean?', scrAskBtn: 'Ask her about the screen', scrAsking: 'Jingjing is looking at your screen…', scrAskWait: 'She needs a careful look; a complex question may take ten seconds or more.', scrAskLabel: 'Your question',
      scrToggleEnabled: 'Desk-share screen', scrToggleEnabledHint: 'Let her sit beside you and watch the screen; raw screenshots are not kept, and private windows are skipped.',
      scrToggleProactive: 'Speak up about noteworthy things', scrToggleProactiveHint: 'She only remarks on things worth a reminder; when off, you can still ask her about the screen here.',
      scrStatsTitle: 'Her screen tally', scrStatAnalyses: '{n} observations', scrStatNotified: '{n} proactive remarks', scrStatSkipped: '{n} privacy skips', scrInterval: 'Looks about every {n}s when the screen changes',
      scrRecentTitle: 'Screen moments she remembers', scrRecentEmpty: 'No screen memories yet; they appear after she takes a look or shares your screen.', scrRecentHidden: 'This is a private window or desk-share is off, so this moment’s screen content is not shown.',
      scrLooked: 'She took a look.', scrLookedNotified: 'She looked — and had something to say!', scrSensitiveToast: 'This is a private window; Jingjing looks away.',
      scrEnabledToast: 'Desk-share on.', scrDisabledToast: 'Desk-share off; she will not look at the screen.', scrProactiveOnToast: 'Proactive screen remarks on; she may speak up about noteworthy things.', scrProactiveOffToast: 'Proactive screen remarks off; you can still ask her about the screen here.',
      scrAskError: 'She could not make it out this time; please ask again.',
      modesPick: 'Choose today’s company mode', modesCurrent: 'Now: {label}', modeQuiet: 'quiet', modesSwitchToast: 'Switched to {label} mode.',
      modeSealNormal: 'D', modeSealFocus: 'F', modeSealKitchen: 'K', modeSealMovie: 'M', modeSealSleep: 'S', modeSealAway: 'H',
      focusTitle: 'Quiet company while you focus', focusActive: 'Focus mode is on · in about {n} minutes she will remind you to get up and move with her. Do not hunch over too long.', focusIdle: 'In focus mode she reminds you now and then to get up and move with her.',
      focusSnooze: 'Give me 10 more minutes', focusSnoozeToast: 'Okay, she will remind you again in 10 minutes.',
      timerTitle: 'Little timers', timerEmpty: 'No timers running.', timerLabelPlaceholder: 'What should she remind you about? e.g. turn off the stove', timerMinutesAria: 'Timer minutes', timerAdd: 'Start timer',
      timerPreset3: '3 min', timerPreset5: '5 min', timerPreset10: '10 min', timerModeNote: 'Added in {mode} mode · {minutes} min total', timerCancel: 'Cancel',
      timerInvalid: 'Minutes must be greater than 0.', timerDefaultLabel: 'Timer', timerAdded: 'Okay — she will remind you about “{label}” in {minutes} min.', timerCancelled: 'Timer cancelled.',
      awayTitle: 'Home-watch report', awayEmpty: 'No home-watch report yet. In home-watch mode she notes noteworthy moments here.',
      minutesTitle: 'Watch / meeting notes', minutesNotePure: 'Organized by purely local rules; ambient speech is transcribed on this machine and may contain errors or missing words — please review.',
      minutesStartMeeting: 'Meeting notes', minutesStartWatch: 'Watch-party notes', minutesTitlePlaceholder: 'Optional title for these notes', minutesStart: 'Start notes', minutesStarted: 'Notes started; she will quietly collect them.',
      minutesActiveTitle: 'Recording · {title}', minutesCounts: '{lines} ambient lines · {notes} manual notes', minutesNotePlaceholder: 'Jot a key point or something you want to remember…', minutesNoteAdd: 'Add note', minutesNoteAdded: 'Noted.',
      minutesStop: 'Finish & organize notes', minutesStopping: 'Organizing…', minutesStopped: 'Notes are ready.', minutesPreviewTitle: 'Finished notes', minutesHistoryTitle: 'Recent notes', minutesHistoryEmpty: 'No notes yet. Start recording during a meeting or a watch party.',
      minutesView: 'View notes', minutesHistoryMeta: '{date} · about {duration} · {lines} voice lines', minutesNotFound: 'That note could not be found.', minutesWatchTag: '🎬 Watch', minutesMeetingTag: '📝 Meeting',
      playTabExercise: 'Move together', playTabQuiz: 'English corner', playStatsTitle: 'Playtime tally', playCoins: '🐟 {n} fish treats', playStatExercise: '{n} exercise sessions completed', playStatQuiz: 'English corner: {correct} / {total} correct',
      playDrawNote: 'Draw & guess is available in “Play” on the full desk in your browser.', exercisePickHint: 'Pick a routine and let Jingjing lead. Move along — finishing earns fish treats.', exerciseStart: 'Start',
      exerciseStep: 'Move {i} of {n}', exercisePause: 'Pause', exerciseResume: 'Resume', exerciseSkip: 'Skip move', exerciseQuit: 'End', exerciseSays: 'Jingjing says: {text}',
      exerciseReward: 'Done! +{coins} fish treats 🐟', exerciseDoneTitle: 'Routine complete!', exerciseAgain: 'Again', exerciseQuitToast: 'Stopping here; let’s move together next time.', exerciseDefaultFinish: 'All done! Feeling a little better?',
      quizStartHint: 'Read the meaning and hint, then spell the English word. +1 fish treat per correct answer, 5 questions in total.', quizStart: 'Start English corner', quizQuestion: 'Question {i} / {n}', quizScore: '{n} correct',
      quizAnswerPlaceholder: 'Type the English word, press Enter', quizSubmit: 'Submit', quizSending: 'Checking…', quizCorrect: 'Correct!', quizWrong: 'The correct answer is {answer}', quizHint: 'Hint: {hint}', quizStartFeedback: 'Type your answer when ready.',
      quizDoneTitle: 'Round complete!', quizFinalScore: '{score} / {total} correct', quizAgain: 'Play again', quizReward: 'Correct! +{coins} fish treats 🐟', quizNeedStart: 'Tap “Start English corner” to get a question first.',
      diarySubLog: 'Diary', diarySubWeekly: 'Weekly report', diarySubGrowth: 'Growth & promises', diaryWrite: 'Write today’s diary', diaryWriting: 'Writing…', diaryWritten: 'Today’s diary is ready.',
      diaryEntriesTitle: 'Recent days', diarySearchPlaceholder: 'Search her memories, e.g. tasks, stretching', diarySearch: 'Search', diarySearching: 'Searching her diary…', diaryRecallEmpty: 'No diary memories match that word.', diaryEmptyList: 'No diary entries yet; tap “Write today’s diary”.', diaryEntryLoading: 'Opening her diary…',
      diaryMoodMeta: '{date} · {weekday} · Mood: {mood}', diaryWeeklyBtn: 'Make weekly report', diaryWeeklyBusy: 'Putting this week together…', diaryWeeklyReady: 'The weekly report is ready.', diaryWeeklyHint: 'A keepsake report of this week’s little moments, company and growth.', diaryWeeklyTitleFallback: 'Weekly report',
      diaryReflect: 'Write a weekly reflection', diaryReflecting: 'Jingjing is thinking…', diaryReflected: 'Weekly reflection saved to her growth record.',
      growthPrefsTitle: 'Promises she remembers', growthPrefsEmpty: 'No promises yet. Tell her “from now on…” or “I like…”.', growthPrefPlaceholder: 'e.g. remind me to rest earlier / I prefer concise answers',
      growthPrefCategoryPreference: 'Preference', growthPrefCategoryBoundary: 'Boundary', growthPrefCategoryStyle: 'Voice style', growthPrefAdd: 'Remember this', growthPrefAdded: 'Remembered.', growthPrefDelete: 'Forget', growthPrefDeleted: 'Forgotten.', growthPrefEmpty: 'Write what you want Jingjing to remember first.',
      growthSkillsTitle: 'Skills she learned', growthSkillsEmpty: 'No skill cards yet. They appear when she helps finish a task or you teach her a routine.', growthSkillTitlePlaceholder: 'Skill name, e.g. organize meeting notes', growthSkillStepsPlaceholder: 'Steps, one per line, e.g.\n1. Order voice notes by time\n2. Extract key points and todos', growthSkillAdd: 'Teach Jingjing', growthSkillAdded: 'Jingjing learned a new skill.', growthSkillInvalid: 'Please fill in both the skill name and steps.',
      growthReflectionsTitle: 'Her reflections', growthReflectionsEmpty: 'No reflections yet; ask her to write one in Weekly.', growthSkillsUses: 'used {n} times', growthReflectPeriodWeekly: 'weekly reflection', growthReflectPeriodDaily: 'daily reflection',
      roomCoins: '🐟 {n} fish treats', roomLevel: 'Lv.{n}', roomBadge: '{equipped} decorations out in her room', roomPet: 'Pat her head', roomFeed: 'Feed a fish treat (-2)', roomCheckin: 'Daily check-in (+5)', roomCheckedIn: 'Checked in today · {n}-day streak',
      roomMoodLabel: 'Mood: {mood} · {value}', roomAffinityLabel: 'Affinity {n}', roomExpLabel: 'Growth {exp} / {next}', roomShopTitle: 'Add little furniture', roomShopEmpty: 'The shop is still being arranged; come back soon.',
      roomBuy: '{price} fish treats · Buy', roomEquip: 'Put out', roomUnequip: 'Put away', roomOwned: 'owned', roomRecentTitle: 'Little moments in her room', roomRecentEmpty: 'No moments yet — play with Jingjing soon.',
      roomSayPet: 'Jingjing closes her eyes and nuzzles your hand.', roomSayFeed: 'Jingjing happily nibbles a fish treat.', roomSayCheckin: 'Checked in!', roomBought: 'New furniture bought — put it out to take a look.', roomEquipped: 'Put out.', roomUnequipped: 'Put away.', roomNotEnough: 'Not enough fish treats yet — check in or play with Jingjing to earn more.', roomLevelUp: 'She grew up! Jingjing is now Lv.{level}.', roomActionFailed: 'That did not work; please try again in a moment.',
    });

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

    function PetStage({ anim, title, className }) {
      const [failed, setFailed] = React.useState(false);
      const imgClass = className || 'wd-pet';
      if (failed) return h('div', { className: imgClass + ' wd-pet-fallback' }, h(SidebarIcon, { size: className ? 84 : 112 }));
      return h('img', {
        className: imgClass, src: API + '/pet?anim=' + encodeURIComponent(anim), alt: title,
        draggable: false, onError: () => setFailed(true),
      });
    }

    const CSS = `
.wd-page{--wd-paper:#f7f3ea;--wd-paper-2:#efe8da;--wd-paper-3:#e8dfcf;--wd-ink:#1d2b3a;--wd-muted:#5c6f82;--wd-sea:#245b7a;--wd-sea-deep:#163e57;--wd-sea-soft:#dfeaf0;--wd-foam:#eaf4fb;--wd-coral:#e07a5f;--wd-coral-deep:#b64f35;--wd-coral-soft:#fbe5db;--wd-good:#2f7d63;--wd-bad:#a94444;--wd-line:#d8d2c4;--wd-line-soft:#e7e0d3;--wd-r-sm:8px;--wd-r-md:14px;--wd-r-lg:24px;--wd-shadow:0 18px 44px rgba(22,62,87,.10);--wd-body:"Microsoft YaHei","PingFang SC","Noto Sans CJK SC",system-ui,sans-serif;--wd-display:"Songti SC","STSong","SimSun","Noto Serif CJK SC",serif;height:100%;overflow:auto;box-sizing:border-box;font-family:var(--wd-body);font-size:16px;line-height:1.65;color:var(--wd-ink);background:radial-gradient(1100px 520px at 82% -8%,rgba(234,244,251,.9),transparent 62%),radial-gradient(800px 480px at 8% 104%,rgba(251,229,219,.55),transparent 60%),var(--wd-paper);-webkit-font-smoothing:antialiased}
.wd-page *{box-sizing:border-box}
.wd-page h1,.wd-page h2,.wd-page h3{font-family:var(--wd-display);font-weight:700;letter-spacing:.01em;margin:0;color:var(--wd-sea-deep)}
.wd-page p{margin:0}
.wd-page button,.wd-page input{font:inherit}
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
.wd-tabs{display:flex;gap:4px;overflow-x:auto;padding:0 0 10px;margin:2px 0 22px;border-bottom:1px solid var(--wd-line);scrollbar-width:thin}
.wd-tab{border:0;background:transparent;color:var(--wd-muted);font-family:var(--wd-body);font-size:14px;font-weight:700;line-height:1.4;padding:8px 14px;border-radius:999px;white-space:nowrap;cursor:pointer;transition:background .16s,color .16s}
.wd-tab:hover{color:var(--wd-sea-deep);background:rgba(255,253,248,.65)}
.wd-tab.wd-on{background:var(--wd-sea-deep);color:#fffaf0;box-shadow:0 6px 14px rgba(22,62,87,.16)}
.wd-tab:focus-visible,.wd-filter:focus-visible,.wd-entry-btn:focus-visible,.wd-mode-tile:focus-visible,.wd-link-btn:focus-visible,.wd-subtab:focus-visible,.wd-textarea:focus-visible,.wd-select:focus-visible{outline:2px solid var(--wd-sea);outline-offset:2px}
.wd-subtabs{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 18px}
.wd-subtab{border:1px solid var(--wd-line);background:rgba(255,253,248,.55);color:var(--wd-sea-deep);font-family:var(--wd-body);font-size:14px;font-weight:700;padding:7px 14px;border-radius:999px;cursor:pointer;transition:background .16s,border-color .16s,color .16s}
.wd-subtab:hover{border-color:var(--wd-sea);background:#fffdf8}
.wd-subtab.wd-on{border-color:var(--wd-sea-deep);background:var(--wd-sea-deep);color:#fffaf0}
.wd-tab-loading{display:flex;align-items:center;gap:10px;padding:20px 0;font-size:15px;color:var(--wd-muted)}
.wd-two-col{display:grid;grid-template-columns:minmax(0,1.03fr) minmax(0,.97fr);gap:24px;align-items:start}
.wd-stack-col{display:flex;flex-direction:column;gap:24px;min-width:0}
.wd-panel-title{margin:0;font-family:var(--wd-display);font-size:23px;font-weight:700;color:var(--wd-sea-deep);line-height:1.35}
.wd-panel-head{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:12px}
.wd-panel-hint{font-size:13px;line-height:1.6;color:var(--wd-muted);margin-top:4px}
.wd-divider{height:1px;background:var(--wd-line-soft);border:0;margin:16px 0}
.wd-link-btn{border:0;background:transparent;color:var(--wd-sea);font:inherit;font-size:13px;font-weight:700;cursor:pointer;padding:2px 0;text-decoration:none;white-space:nowrap}
.wd-link-btn:hover{text-decoration:underline;text-underline-offset:3px}
.wd-input-sm{padding:8px 11px;font-size:14px}
.wd-textarea{width:100%;min-height:82px;resize:vertical;padding:10px 12px;border-radius:var(--wd-r-sm);border:1px solid var(--wd-line);background:#fffdf8;color:var(--wd-ink);font:inherit;font-size:14px;line-height:1.6;outline:none;transition:border .16s,box-shadow .16s}
.wd-textarea:focus{border-color:var(--wd-sea);box-shadow:0 0 0 3px rgba(36,91,122,.14)}
.wd-select{padding:8px 11px;border-radius:var(--wd-r-sm);border:1px solid var(--wd-line);background:#fffdf8;color:var(--wd-ink);font:inherit;font-size:14px;outline:none}
.wd-form-row{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:10px}
.wd-form-row .wd-input{flex:1;min-width:140px}
.wd-mini-form{display:flex;flex-direction:column;gap:8px;margin-top:12px}
.wd-error-box{font-size:13px;line-height:1.65;color:var(--wd-bad);background:rgba(169,68,68,.07);border-left:3px solid var(--wd-bad);border-radius:0 8px 8px 0;padding:10px 12px;margin-top:10px;overflow-wrap:anywhere}
.wd-ok-box{font-size:13.5px;line-height:1.7;color:#29475b;background:rgba(234,244,251,.55);border-left:3px solid var(--wd-sea);border-radius:0 8px 8px 0;padding:11px 13px;margin-top:12px;white-space:pre-wrap;overflow-wrap:anywhere}
.wd-activity-panel{padding:22px 24px}
.wd-act-toolbar{display:flex;justify-content:space-between;gap:14px;flex-wrap:wrap;align-items:center;margin:14px 0 6px}
.wd-filter-row{display:flex;gap:6px;flex-wrap:wrap}
.wd-filter{border:1px solid var(--wd-line);background:transparent;color:var(--wd-muted);font-family:var(--wd-body);font-size:13px;font-weight:600;padding:5px 11px;border-radius:999px;cursor:pointer;white-space:nowrap}
.wd-filter:hover{border-color:var(--wd-sea);color:var(--wd-sea-deep)}
.wd-filter.wd-on{border-color:var(--wd-sea);background:var(--wd-sea-soft);color:var(--wd-sea-deep);font-weight:700}
.wd-filter small{font-size:11px;opacity:.75;margin-left:3px}
.wd-search-form{display:flex;gap:6px;align-items:center;flex:1;max-width:340px;min-width:220px}
.wd-search-form .wd-input{font-size:13px;padding:7px 11px}
.wd-act-list{display:flex;flex-direction:column;margin-top:8px}
.wd-act-row{display:flex;gap:12px;align-items:flex-start;padding:13px 0;border-bottom:1px solid var(--wd-line-soft)}
.wd-act-row:last-child{border-bottom:0}
.wd-act-ico{width:36px;height:36px;border-radius:10px;display:grid;place-items:center;flex:none;font-family:var(--wd-display);font-weight:700;font-size:15px;background:var(--wd-sea-soft);color:var(--wd-sea-deep)}
.wd-act-ico.c-proactive{background:var(--wd-coral-soft);color:var(--wd-coral-deep)}
.wd-act-ico.c-chat{background:#e8eef7;color:#345a86}
.wd-act-ico.c-event{background:#fbeccb;color:#7c5a14}
.wd-act-ico.c-life{background:#dff1e8;color:#1c5c48}
.wd-act-ico.c-ambient{background:#f1ece2;color:#6c6354}
.wd-act-main{min-width:0;flex:1}
.wd-act-top{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap}
.wd-act-title{font-size:15px;font-weight:700;line-height:1.45;color:var(--wd-ink);overflow-wrap:anywhere}
.wd-act-cat{font-size:11px;font-weight:600;color:var(--wd-muted);background:var(--wd-paper-2);padding:1px 7px;border-radius:999px;white-space:nowrap}
.wd-act-detail{margin-top:3px;font-size:13.5px;line-height:1.65;color:var(--wd-muted);white-space:pre-wrap;overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.wd-act-meta{flex:none;display:flex;flex-direction:column;align-items:flex-end;gap:3px;padding-top:2px;max-width:120px}
.wd-act-meta time{font-size:12px;color:var(--wd-muted);white-space:nowrap}
.wd-act-tag{font-size:11px;color:var(--wd-muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:120px}
.wd-act-more{display:flex;justify-content:center;margin-top:14px}
.wd-act-summary{margin-top:14px;padding:13px 15px;border-radius:10px;background:rgba(234,244,251,.45);font-size:13px;line-height:1.7;color:#3d586b}
.wd-screen-quote{font-family:var(--wd-display);font-size:23px;line-height:1.55;color:var(--wd-sea-deep);margin:10px 0 8px;overflow-wrap:anywhere;white-space:pre-wrap}
.wd-screen-label{font-size:12px;letter-spacing:.12em;color:var(--wd-coral-deep);font-weight:700}
.wd-screen-remark{margin-top:12px;padding:12px 14px;background:var(--wd-coral-soft);color:#6f3b2c;border-radius:12px;font-size:14px;line-height:1.7;overflow-wrap:anywhere}
.wd-screen-sugg{margin-top:10px;padding:11px 13px;background:rgba(234,244,251,.55);color:#29475b;border-radius:10px;font-size:13.5px;line-height:1.7;overflow-wrap:anywhere}
.wd-screen-actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:14px;align-items:center}
.wd-screen-recent{margin-top:6px;display:flex;flex-direction:column}
.wd-screen-clip{padding:11px 0;border-bottom:1px solid var(--wd-line-soft)}
.wd-screen-clip:last-child{border-bottom:0}
.wd-screen-clip-top{display:flex;gap:8px;align-items:center;flex-wrap:wrap;font-size:12px;color:var(--wd-muted)}
.wd-screen-clip p{margin-top:3px;font-size:13.5px;line-height:1.65;color:var(--wd-ink);overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.wd-stat-mini-row{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}
.wd-stat-mini{flex:1;min-width:96px;padding:10px 12px;border:1px solid var(--wd-line-soft);border-radius:10px;background:rgba(247,243,234,.5)}
.wd-stat-mini b{display:block;font-family:var(--wd-display);font-size:17px;color:var(--wd-sea-deep)}
.wd-stat-mini span{font-size:12px;color:var(--wd-muted)}
.wd-dot{width:7px;height:7px;border-radius:50%;display:inline-block;background:#c9c2b4;flex:none}
.wd-dot.good{background:#2f9b7c}.wd-dot.warn{background:var(--wd-coral)}.wd-dot.off{background:#b8b0a2}
.wd-mode-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
.wd-mode-tile{position:relative;display:flex;flex-direction:column;align-items:flex-start;gap:5px;text-align:left;padding:14px;border:1px solid var(--wd-line);border-radius:14px;background:rgba(255,253,248,.55);cursor:pointer;transition:border-color .16s,background .16s,transform .16s;font-family:var(--wd-body);color:var(--wd-ink)}
.wd-mode-tile:hover{border-color:var(--wd-sea);background:#fffdf8;transform:translateY(-1px)}
.wd-mode-tile.wd-on{border-color:var(--wd-sea-deep);background:var(--wd-sea-soft);box-shadow:0 8px 18px rgba(22,62,87,.08)}
.wd-mode-tile:disabled{opacity:.6;cursor:wait}
.wd-mode-top{display:flex;align-items:center;gap:9px;width:100%}
.wd-mode-seal{width:32px;height:32px;border-radius:50%;display:grid;place-items:center;flex:none;background:var(--wd-coral-soft);color:var(--wd-coral-deep);font-family:var(--wd-display);font-weight:700;font-size:15px}
.wd-mode-tile.wd-on .wd-mode-seal{background:var(--wd-sea-deep);color:#fffaf0}
.wd-mode-name{font-family:var(--wd-display);font-size:17px;font-weight:700;color:var(--wd-sea-deep);line-height:1.3}
.wd-mode-now{margin-left:auto;font-size:11px;font-weight:700;color:var(--wd-coral-deep);white-space:nowrap}
.wd-mode-quiet{font-size:11px;font-weight:400;color:var(--wd-muted);margin-left:3px}
.wd-mode-desc{font-size:12.5px;line-height:1.6;color:var(--wd-muted);text-wrap:pretty}
.wd-timer-list{display:flex;flex-direction:column;gap:8px;margin-top:10px}
.wd-timer-item{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:11px 12px;border:1px solid var(--wd-line-soft);border-radius:10px;background:rgba(247,243,234,.5)}
.wd-timer-item b{font-size:14px;color:var(--wd-ink)}
.wd-timer-small{font-size:12px;color:var(--wd-muted);margin-top:1px}
.wd-timer-clock{font-family:var(--wd-display);font-size:22px;font-weight:700;color:var(--wd-sea-deep);font-variant-numeric:tabular-nums;white-space:nowrap}
.wd-minutes{margin-top:24px}
.wd-minutes-pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:13.5px;line-height:1.85;color:#2b3d4d;background:#fffdf8;border:1px solid var(--wd-line-soft);border-radius:12px;padding:14px 16px;max-height:320px;overflow:auto;margin-top:10px}
.wd-mini-list{display:flex;flex-direction:column}
.wd-mini-row{display:flex;justify-content:space-between;align-items:center;gap:10px;padding:9px 0;border-bottom:1px solid var(--wd-line-soft)}
.wd-mini-row:last-child{border-bottom:0}
.wd-mini-row b{font-size:14px;color:var(--wd-ink)}
.wd-mini-row small{display:block;font-size:12px;color:var(--wd-muted);line-height:1.55;margin-top:1px}
.wd-presets{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}
.wd-ex-stage{position:relative;overflow:hidden;border-radius:20px;background:radial-gradient(260px 180px at 78% 14%,rgba(255,255,255,.75),transparent 70%),linear-gradient(165deg,#e8f3f7 0%,#d4e7ee 56%,#c7dde6 100%);border:1px solid rgba(36,91,122,.14);padding:18px 20px 20px;text-align:center;display:flex;flex-direction:column;align-items:center}
.wd-ex-pet{width:150px;height:170px;object-fit:contain;display:block;filter:drop-shadow(0 12px 16px rgba(22,62,87,.18))}
.wd-ex-timer{font-family:var(--wd-display);font-size:46px;font-weight:700;line-height:1.1;color:var(--wd-sea-deep);font-variant-numeric:tabular-nums;margin-top:2px}
.wd-ex-step{font-size:12px;letter-spacing:.1em;color:var(--wd-coral-deep);font-weight:700;margin-bottom:6px}
.wd-ex-title{font-family:var(--wd-display);font-size:27px;font-weight:700;color:var(--wd-sea-deep);line-height:1.35;margin-top:8px}
.wd-ex-cue{font-size:14px;line-height:1.7;color:var(--wd-ink);margin-top:6px}
.wd-ex-say{font-size:13px;line-height:1.65;color:#3d586b;margin-top:10px;background:rgba(255,253,248,.7);border-radius:10px;padding:8px 12px;max-width:460px}
.wd-ex-dots{display:flex;gap:6px;justify-content:center;margin-top:14px}
.wd-ex-dot{width:22px;height:5px;border-radius:999px;background:rgba(36,91,122,.16)}
.wd-ex-dot.now{background:var(--wd-coral)}
.wd-ex-dot.done{background:var(--wd-sea)}
.wd-ex-actions{display:flex;gap:8px;justify-content:center;flex-wrap:wrap;margin-top:14px}
.wd-plan-row{display:flex;justify-content:space-between;align-items:center;gap:14px;padding:13px 0;border-bottom:1px solid var(--wd-line-soft);flex-wrap:wrap}
.wd-plan-row:last-child{border-bottom:0}
.wd-plan-row b{display:block;font-size:15px;color:var(--wd-sea-deep)}
.wd-plan-row span{display:block;font-size:13px;color:var(--wd-muted);line-height:1.55;margin-top:2px}
.wd-quiz-paper{background:#fffdf8;border:1px solid #e4dccd;border-radius:6px 18px 18px 18px;padding:24px 26px;box-shadow:0 14px 30px rgba(22,62,87,.07);position:relative}
.wd-quiz-paper::before{content:"";position:absolute;top:-1px;left:26px;width:72px;height:4px;background:var(--wd-coral);border-radius:0 0 3px 3px}
.wd-quiz-progress{height:5px;border-radius:999px;background:var(--wd-paper-2);overflow:hidden;margin:12px 0 18px}
.wd-quiz-progress i{display:block;height:100%;background:var(--wd-sea);border-radius:999px;transition:width .3s}
.wd-quiz-meaning{font-family:var(--wd-display);font-size:29px;font-weight:700;line-height:1.4;color:var(--wd-sea-deep);margin:6px 0 6px}
.wd-quiz-hint{font-size:13.5px;color:var(--wd-muted);line-height:1.6}
.wd-quiz-feedback{margin-top:12px;padding:11px 13px;border-radius:10px;font-size:14px;line-height:1.65;background:rgba(234,244,251,.55);color:#29475b;overflow-wrap:anywhere}
.wd-quiz-feedback.good{background:#dff1e8;color:#1c5c48}
.wd-quiz-feedback.bad{background:var(--wd-coral-soft);color:#863a25}
.wd-quiz-score{font-family:var(--wd-display);font-size:38px;font-weight:700;color:var(--wd-sea-deep);margin:10px 0 4px}
.wd-diary-layout{display:grid;grid-template-columns:280px minmax(0,1fr);gap:24px;align-items:start}
.wd-entry-list{display:flex;flex-direction:column;gap:4px;margin-top:8px}
.wd-entry-btn{display:flex;flex-direction:column;align-items:flex-start;gap:2px;text-align:left;border:1px solid transparent;background:transparent;border-radius:10px;padding:9px 10px;cursor:pointer;font-family:var(--wd-body);color:var(--wd-ink);width:100%}
.wd-entry-btn:hover{background:rgba(255,253,248,.7);border-color:var(--wd-line-soft)}
.wd-entry-btn.wd-on{background:var(--wd-sea-soft);border-color:rgba(36,91,122,.25)}
.wd-entry-title{font-size:14px;font-weight:700;line-height:1.45;color:var(--wd-sea-deep);overflow-wrap:anywhere}
.wd-entry-btn time{font-size:12px;color:var(--wd-muted)}
.wd-diary-full{min-height:280px}
.wd-md{font-size:15px;line-height:1.9;color:#2b3d4d}
.wd-md p{margin:0 0 10px;overflow-wrap:anywhere}
.wd-md h3{font-family:var(--wd-display);font-size:21px;color:var(--wd-sea-deep);margin:4px 0 10px}
.wd-md h4{font-family:var(--wd-display);font-size:17px;color:var(--wd-sea-deep);margin:14px 0 6px}
.wd-md blockquote{margin:10px 0;padding:8px 12px;border-left:3px solid var(--wd-coral);background:var(--wd-coral-soft);border-radius:0 8px 8px 0;color:#6f3b2c;font-size:14px}
.wd-md ul{margin:4px 0 10px;padding-left:20px}
.wd-md li{margin:3px 0;overflow-wrap:anywhere}
.wd-growth-grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:24px;align-items:start}
.wd-growth-item{padding:11px 0;border-bottom:1px solid var(--wd-line-soft);display:flex;justify-content:space-between;gap:10px;align-items:flex-start}
.wd-growth-item:last-child{border-bottom:0}
.wd-growth-item p{font-size:14px;line-height:1.65;color:var(--wd-ink);overflow-wrap:anywhere}
.wd-growth-meta{font-size:12px;color:var(--wd-muted);margin-top:3px}
.wd-skill-card{padding:11px 0;border-bottom:1px solid var(--wd-line-soft)}
.wd-skill-card:last-child{border-bottom:0}
.wd-skill-card b{font-size:14px;color:var(--wd-sea-deep)}
.wd-skill-card ol{margin:5px 0 0;padding-left:19px;font-size:13px;line-height:1.65;color:var(--wd-muted)}
.wd-skill-card p{font-size:13.5px;line-height:1.75;color:var(--wd-ink);margin-top:4px;overflow-wrap:anywhere}
.wd-room-stage{position:relative;overflow:hidden;border-radius:24px;min-height:380px;display:flex;flex-direction:column;align-items:center;justify-content:flex-end;padding:54px 20px 16px;background:radial-gradient(260px 180px at 75% 16%,rgba(255,255,255,.75),transparent 70%),linear-gradient(165deg,#e8f3f7 0%,#d4e7ee 56%,#c7dde6 100%);border:1px solid rgba(36,91,122,.14)}
.wd-room-stage::before{content:"";position:absolute;left:-10%;right:-10%;bottom:-86px;height:150px;border-radius:50%;background:rgba(255,255,255,.42)}
.wd-room-stage::after{content:"";position:absolute;left:-16%;right:-16%;bottom:-112px;height:150px;border-radius:50%;background:rgba(36,91,122,.12)}
.wd-room-top{position:absolute;top:16px;left:16px;right:16px;display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;z-index:2}
.wd-room-pet{position:relative;z-index:1;width:min(250px,72%);height:255px;object-fit:contain;filter:drop-shadow(0 16px 20px rgba(22,62,87,.2))}
.wd-room-badge{position:relative;z-index:2;background:rgba(255,253,248,.9);border:1px solid #e2d5c3;border-radius:12px;padding:8px 12px;font-size:12.5px;line-height:1.55;color:#4e4033;max-width:92%;text-align:center}
.wd-room-badge b{display:block;font-family:var(--wd-display);font-size:15px;color:var(--wd-sea-deep)}
.wd-room-actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}
.wd-bar-row{display:flex;align-items:center;gap:10px;margin-top:9px;font-size:12.5px;color:var(--wd-muted)}
.wd-bar-row b{flex:none;min-width:66px;font-weight:600;color:var(--wd-ink)}
.wd-bar{flex:1;height:8px;border-radius:999px;background:var(--wd-paper-2);overflow:hidden}
.wd-bar i{display:block;height:100%;border-radius:999px;background:linear-gradient(90deg,var(--wd-coral),#f0a88f)}
.wd-bar.exp i{background:linear-gradient(90deg,var(--wd-sea),#5aa0c4)}
.wd-shop-list{display:flex;flex-direction:column}
.wd-shop-item{display:flex;justify-content:space-between;gap:12px;align-items:center;padding:11px 0;border-bottom:1px solid var(--wd-line-soft);flex-wrap:wrap}
.wd-shop-item:last-child{border-bottom:0}
.wd-shop-item b{font-size:14px;color:var(--wd-ink)}
.wd-shop-desc{font-size:12.5px;color:var(--wd-muted);line-height:1.55;margin-top:1px}
.wd-shop-owned{font-size:11px;color:var(--wd-muted);font-weight:400;margin-left:5px}
.wd-room-recent-item{display:flex;gap:8px;padding:8px 0;border-bottom:1px solid var(--wd-line-soft);font-size:13px;line-height:1.6;color:var(--wd-ink)}
.wd-room-recent-item:last-child{border-bottom:0}
.wd-room-recent-item time{flex:none;font-size:12px;color:var(--wd-muted);white-space:nowrap;padding-top:1px}
@media(max-width:1080px){.wd-two-col,.wd-diary-layout,.wd-growth-grid{grid-template-columns:minmax(0,1fr)}}
@media(max-width:720px){.wd-tab{padding:7px 11px;font-size:13px}.wd-mode-grid{grid-template-columns:minmax(0,1fr)}.wd-act-row{flex-wrap:wrap}.wd-act-meta{flex-direction:row;max-width:none;align-items:center;width:100%;padding-left:48px}.wd-search-form{max-width:none;width:100%}.wd-page .wd-panel{padding:16px}}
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
        const [tab, setTab] = React.useState(() => {
          try {
            const saved = localStorage.getItem('whaleDeskTab');
            if (['today', 'activity', 'screen', 'modes', 'play', 'diary', 'room'].includes(saved)) return saved;
          } catch (e) { /* 忽略存储不可用 */ }
          return 'today';
        });
        const [tick, setTick] = React.useState(0);
        // 她的动静
        const [activity, setActivity] = React.useState(null);
        const [actCat, setActCat] = React.useState('notable');
        const [actQueryInput, setActQueryInput] = React.useState('');
        const [actQuery, setActQuery] = React.useState('');
        const [actLoading, setActLoading] = React.useState(false);
        const [actMoreLoading, setActMoreLoading] = React.useState(false);
        const [actError, setActError] = React.useState(false);
        // 同桌鲸鲸
        const [screen, setScreen] = React.useState(null);
        const [screenLoading, setScreenLoading] = React.useState(false);
        const [screenError, setScreenError] = React.useState(false);
        const [screenBusy, setScreenBusy] = React.useState('');
        const [screenQ, setScreenQ] = React.useState('');
        const [screenAsk, setScreenAsk] = React.useState({ sending: false, question: '', answer: '', error: '' });
        // 鲸鲸模式 + 陪看 / 会议小记
        const [modes, setModes] = React.useState(null);
        const [modesLoading, setModesLoading] = React.useState(false);
        const [modesError, setModesError] = React.useState(false);
        const [modeBusy, setModeBusy] = React.useState('');
        const [timerLabel, setTimerLabel] = React.useState('');
        const [timerMinutes, setTimerMinutes] = React.useState('5');
        const [minutes, setMinutes] = React.useState(null);
        const [minutesAt, setMinutesAt] = React.useState(0);
        const [minutesBusy, setMinutesBusy] = React.useState('');
        const [minutesKind, setMinutesKind] = React.useState('meeting');
        const [minutesTitle, setMinutesTitle] = React.useState('');
        const [minutesNote, setMinutesNote] = React.useState('');
        const [minutesPreview, setMinutesPreview] = React.useState('');
        // 一起玩：一起动一动 + 英语角
        const [playData, setPlayData] = React.useState(null);
        const [playLoading, setPlayLoading] = React.useState(false);
        const [playError, setPlayError] = React.useState(false);
        const [playTab, setPlayTab] = React.useState('exercise');
        const [exercise, setExercise] = React.useState(null);
        const [exerciseDone, setExerciseDone] = React.useState(null);
        const [quiz, setQuiz] = React.useState(null);
        const [quizInput, setQuizInput] = React.useState('');
        const [quizBusy, setQuizBusy] = React.useState(false);
        const [quizFeedback, setQuizFeedback] = React.useState(null);
        // 日记周报 + 成长与约定
        const [diarySub, setDiarySub] = React.useState('log');
        const [diaryEntries, setDiaryEntries] = React.useState(null);
        const [diarySelected, setDiarySelected] = React.useState(null);
        const [growth, setGrowth] = React.useState(null);
        const [diaryLoading, setDiaryLoading] = React.useState(false);
        const [diaryError, setDiaryError] = React.useState(false);
        const [diaryBusy, setDiaryBusy] = React.useState('');
        const [weekly, setWeekly] = React.useState(null);
        const [weeklyBusy, setWeeklyBusy] = React.useState(false);
        const [diaryRecallInput, setDiaryRecallInput] = React.useState('');
        const [diaryRecall, setDiaryRecall] = React.useState(null);
        const [prefText, setPrefText] = React.useState('');
        const [prefCategory, setPrefCategory] = React.useState('preference');
        const [skillTitle, setSkillTitle] = React.useState('');
        const [skillSteps, setSkillSteps] = React.useState('');
        // 鲸鲸小屋
        const [room, setRoom] = React.useState(null);
        const [roomLoading, setRoomLoading] = React.useState(false);
        const [roomError, setRoomError] = React.useState(false);
        const [roomBusy, setRoomBusy] = React.useState('');
        const actSeq = React.useRef(0);
        const screenSeq = React.useRef(0);
        const modesSeq = React.useRef(0);
        const playSeq = React.useRef(0);
        const diarySeq = React.useRef(0);
        const roomSeq = React.useRef(0);
        const exFinishRef = React.useRef(false);
        const weeklyTriedRef = React.useRef(false);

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

        React.useEffect(() => {
          if (!(!!ov && !error)) return;
          if (tab === 'activity') loadActivity(actCat, actQuery, false);
          else if (tab === 'screen') loadScreenData();
          else if (tab === 'modes') loadModesData();
          else if (tab === 'play') loadPlayData();
          else if (tab === 'diary') loadDiaryData();
          else if (tab === 'room') loadRoomData();
        }, [tab, tick, !!ov && !error, actCat, actQuery]);

        React.useEffect(() => {
          if (!(!!ov && !error)) return undefined;
          const timer = setInterval(() => {
            if (document.hidden) return;
            if (tab === 'screen' || tab === 'modes' || tab === 'room') setTick((x) => x + 1);
          }, 15000);
          return () => clearInterval(timer);
        }, [tab, !!ov && !error]);

        React.useEffect(() => {
          if (!(tab === 'diary' && diarySub === 'weekly' && !!ov && !error)) return;
          if (weeklyTriedRef.current) return;
          weeklyTriedRef.current = true;
          loadWeekly(true);
        }, [tab, diarySub, !!ov && !error]);

        React.useEffect(() => {
          if (!(tab === 'modes' || (exercise && !exercise.paused))) return undefined;
          const timer = setInterval(() => setNowTs(Date.now()), 1000);
          return () => clearInterval(timer);
        }, [tab, exercise && exercise.paused]);

        React.useEffect(() => {
          if (!exercise || exercise.paused) return undefined;
          const timer = setInterval(() => setExercise((prev) => (prev ? { ...prev, remaining: Math.max(0, prev.remaining - 1) } : prev)), 1000);
          return () => clearInterval(timer);
        }, [exercise && exercise.paused, exercise && exercise.kind]);

        React.useEffect(() => {
          if (!exercise || exercise.remaining > 0) return;
          if (exercise.idx + 1 < exercise.plan.moves.length) {
            setExercise((prev) => (prev ? { ...prev, idx: prev.idx + 1, remaining: prev.plan.moves[prev.idx + 1].seconds } : prev));
          } else {
            completeExercise(exercise);
          }
        }, [exercise && exercise.remaining, exercise && exercise.idx]);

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

        /* ---------------- 其它房间：同源 RPC 数据与动作 ---------------- */
        async function rpc(path, method = 'GET', body) {
          const res = await fetch(API + '/rpc', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ path, method, body }) });
          const data = await res.json().catch(() => ({}));
          if (!res.ok) throw new Error(data.message || data.error || t('loadFailed'));
          return data || {};
        }
        function checkOk(data) {
          if (!data || data.ok === false) throw new Error((data && (data.message || data.error)) || t('actionFailed'));
          return data;
        }

        async function loadActivity(cat, query, append) {
          if (append) setActMoreLoading(true); else { setActLoading(true); setActError(false); }
          const seq = append ? actSeq.current : ++actSeq.current;
          try {
            let path = '/activity?limit=30&category=' + encodeURIComponent(cat || 'notable');
            if (query) path += '&q=' + encodeURIComponent(query);
            if (append) {
              const old = activity && Array.isArray(activity.events) ? activity.events : [];
              if (!old.length) { setActMoreLoading(false); return; }
              path += '&beforeId=' + encodeURIComponent(old[old.length - 1].id);
            }
            const data = checkOk(await rpc(path, 'GET'));
            if (seq !== actSeq.current) return;
            setActivity((prev) => (append && prev ? { ...data, events: [...(prev.events || []), ...(data.events || [])] } : { ...data }));
          } catch (err) {
            if (seq !== actSeq.current) return;
            if (append) showToast(err.message || t('loadFailed'), true); else setActError(true);
          } finally {
            if (append) setActMoreLoading(false);
            else if (seq === actSeq.current) setActLoading(false);
          }
        }
        function searchActivity(e) {
          if (e && e.preventDefault) e.preventDefault();
          const q = actQueryInput.trim();
          if (q === actQuery) loadActivity(actCat, q, false); else setActQuery(q);
        }

        async function loadScreenData() {
          const seq = ++screenSeq.current;
          setScreenLoading(true);
          setScreenError(false);
          try {
            const data = checkOk(await rpc('/screen/state', 'GET'));
            if (seq !== screenSeq.current) return;
            setScreen(data);
          } catch (err) {
            if (seq !== screenSeq.current) return;
            setScreenError(true);
          } finally {
            if (seq === screenSeq.current) setScreenLoading(false);
          }
        }
        async function screenLook() {
          if (screenBusy) return;
          setScreenBusy('look');
          try {
            const res = await rpc('/screen/look', 'POST', {});
            if (res.skipped === 'sensitive_window') showToast(t('scrSensitiveToast'));
            else if (res.ok) showToast(res.notified ? t('scrLookedNotified') : t('scrLooked'));
            else showToast(res.message || res.error || t('actionFailed'), true);
            await loadScreenData();
            load(true);
          } catch (err) {
            showToast(err.message || t('actionFailed'), true);
          } finally { setScreenBusy(''); }
        }
        async function screenToggle(field) {
          if (screenBusy) return;
          const endpoint = field === 'enabled' ? 'toggle' : 'proactive';
          setScreenBusy(field);
          try {
            const data = checkOk(await rpc('/screen/' + endpoint, 'POST', { enabled: !(screen && screen[field]) }));
            setScreen((prev) => ({ ...(prev || {}), ...data }));
            if (field === 'enabled') showToast(data.enabled ? t('scrEnabledToast') : t('scrDisabledToast'));
            else showToast(data.proactive ? t('scrProactiveOnToast') : t('scrProactiveOffToast'));
            load(true);
          } catch (err) {
            showToast(err.message || t('actionFailed'), true);
          } finally { setScreenBusy(''); }
        }
        async function screenAskSubmit(e) {
          if (e && e.preventDefault) e.preventDefault();
          const q = screenQ.trim();
          if (!q || screenAsk.sending) return;
          setScreenAsk({ sending: true, question: q, answer: '', error: '' });
          try {
            const res = await rpc('/screen/ask', 'POST', { question: q });
            if (!res.ok) {
              setScreenAsk({ sending: false, question: q, answer: '', error: res.message || res.error || t('scrAskError') });
              return;
            }
            setScreenAsk({ sending: false, question: q, answer: res.answer || res.reply || res.text || '', error: '' });
          } catch (err) {
            setScreenAsk({ sending: false, question: q, answer: '', error: err.message || t('scrAskError') });
          }
        }

        async function loadModesData() {
          const seq = ++modesSeq.current;
          setModesLoading(true);
          setModesError(false);
          try {
            const [m, mi] = await Promise.all([rpc('/modes/state', 'GET'), rpc('/minutes/state', 'GET').catch(() => null)]);
            if (seq !== modesSeq.current) return;
            if (!m || m.ok === false) throw new Error((m && m.message) || 'modes failed');
            setModes({ ...m, _at: Date.now() });
            if (mi && mi.ok !== false) { setMinutes(mi); setMinutesAt(Date.now()); }
          } catch (err) {
            if (seq !== modesSeq.current) return;
            setModesError(true);
          } finally {
            if (seq === modesSeq.current) setModesLoading(false);
          }
        }
        async function setMode(id) {
          if (modeBusy) return;
          setModeBusy('mode:' + id);
          try {
            const res = checkOk(await rpc('/modes/set', 'POST', { mode: id }));
            const label = (res.status && res.status.label) || ((modes && (modes.available || []).find((m) => m.id === id)) || {}).label || id;
            showToast(fmt(t('modesSwitchToast'), { label }));
            await loadModesData();
            load(true);
          } catch (err) {
            showToast(err.message || t('actionFailed'), true);
          } finally { setModeBusy(''); }
        }
        async function addTimer(e) {
          if (e && e.preventDefault) e.preventDefault();
          if (modeBusy) return;
          const mins = Number(timerMinutes);
          if (!(mins > 0)) { showToast(t('timerInvalid'), true); return; }
          const label = timerLabel.trim() || t('timerDefaultLabel');
          setModeBusy('timer');
          try {
            checkOk(await rpc('/modes/timer', 'POST', { label, minutes: mins }));
            setTimerLabel('');
            showToast(fmt(t('timerAdded'), { minutes: mins, label }));
            await loadModesData();
          } catch (err) {
            showToast(err.message || t('actionFailed'), true);
          } finally { setModeBusy(''); }
        }
        async function addPresetTimer(minutes, label) {
          if (modeBusy) return;
          setModeBusy('timer');
          try {
            checkOk(await rpc('/modes/timer', 'POST', { label, minutes }));
            showToast(fmt(t('timerAdded'), { minutes, label }));
            await loadModesData();
          } catch (err) {
            showToast(err.message || t('actionFailed'), true);
          } finally { setModeBusy(''); }
        }
        async function cancelTimer(id) {
          if (modeBusy) return;
          setModeBusy('timer:' + id);
          try {
            checkOk(await rpc('/modes/timer/cancel', 'POST', { id }));
            showToast(t('timerCancelled'));
            await loadModesData();
          } catch (err) {
            showToast(err.message || t('actionFailed'), true);
          } finally { setModeBusy(''); }
        }
        async function snoozeFocus() {
          if (modeBusy) return;
          setModeBusy('snooze');
          try {
            checkOk(await rpc('/modes/snooze_focus', 'POST', { minutes: 10 }));
            showToast(t('focusSnoozeToast'));
            await loadModesData();
          } catch (err) {
            showToast(err.message || t('actionFailed'), true);
          } finally { setModeBusy(''); }
        }
        async function startMinutes() {
          if (minutesBusy) return;
          setMinutesBusy('start');
          try {
            const title = minutesTitle.trim() || (minutesKind === 'watch' ? t('minutesStartWatch') : t('minutesStartMeeting'));
            const res = await rpc('/minutes/start', 'POST', { kind: minutesKind, title });
            if (res && res.ok === false) { showToast(res.message || t('actionFailed'), true); return; }
            setMinutesTitle('');
            showToast(t('minutesStarted'));
            await loadModesData();
          } catch (err) {
            showToast(err.message || t('actionFailed'), true);
          } finally { setMinutesBusy(''); }
        }
        async function addMinutesNote() {
          const text = minutesNote.trim();
          if (!text || minutesBusy) return;
          setMinutesBusy('note');
          try {
            const res = await rpc('/minutes/note', 'POST', { text });
            if (res && res.ok === false) { showToast(res.message || t('actionFailed'), true); return; }
            setMinutesNote('');
            showToast(t('minutesNoteAdded'));
            await loadModesData();
          } catch (err) {
            showToast(err.message || t('actionFailed'), true);
          } finally { setMinutesBusy(''); }
        }
        async function stopMinutes() {
          if (minutesBusy) return;
          setMinutesBusy('stop');
          try {
            const res = await rpc('/minutes/stop', 'POST', {});
            if (!res || res.ok === false) { showToast((res && res.message) || t('actionFailed'), true); return; }
            if (res.status) { setMinutes(res.status); setMinutesAt(Date.now()); }
            setMinutesPreview((res.record && (res.record.markdown || res.text)) || '');
            showToast(t('minutesStopped'));
            await loadModesData();
          } catch (err) {
            showToast(err.message || t('actionFailed'), true);
          } finally { setMinutesBusy(''); }
        }
        async function viewMinutes(id) {
          if (minutesBusy) return;
          setMinutesBusy('view');
          try {
            const res = await rpc('/minutes/get?id=' + encodeURIComponent(id), 'GET');
            if (res && res.record) setMinutesPreview(res.text || res.record.markdown || '');
            else showToast(t('minutesNotFound'), true);
          } catch (err) {
            showToast(err.message || t('actionFailed'), true);
          } finally { setMinutesBusy(''); }
        }

        async function loadPlayData() {
          const seq = ++playSeq.current;
          setPlayLoading(true);
          setPlayError(false);
          try {
            const [pl, st, rm0] = await Promise.all([rpc('/play/plans', 'GET'), rpc('/play/state', 'GET'), rpc('/room/state', 'GET').catch(() => ({}))]);
            if (seq !== playSeq.current) return;
            if (!pl || pl.ok === false || !st || st.ok === false) throw new Error('play load failed');
            setPlayData({ plans: pl.plans || [], games: pl.games || [], state: st, room: rm0 && rm0.ok !== false ? rm0 : null });
          } catch (err) {
            if (seq !== playSeq.current) return;
            setPlayError(true);
          } finally {
            if (seq === playSeq.current) setPlayLoading(false);
          }
        }
        async function startExercise(kind) {
          if (exercise) return;
          setExerciseDone(null);
          try {
            const res = checkOk(await rpc('/play/exercise/start', 'POST', { kind }));
            const plan = res.plan || ((playData && playData.plans) || []).find((p) => p.id === kind);
            if (!plan || !Array.isArray(plan.moves) || !plan.moves.length) { showToast(t('loadFailed'), true); return; }
            exFinishRef.current = false;
            setExercise({ kind, plan, idx: 0, remaining: plan.moves[0].seconds, paused: false });
          } catch (err) {
            showToast(err.message || t('actionFailed'), true);
          }
        }
        async function completeExercise(ex) {
          if (!ex || exFinishRef.current) return;
          exFinishRef.current = true;
          try {
            const res = await rpc('/play/exercise/complete', 'POST', { kind: ex.kind, elapsedSec: ex.plan.moves.reduce((a, m) => a + (Number(m.seconds) || 0), 0) });
            if (res && res.ok === false) throw new Error(res.message || t('actionFailed'));
            const coins = (res && res.coins != null) ? res.coins : 3;
            setExercise(null);
            setExerciseDone({ plan: ex.plan, coins, message: ex.plan.finishSay || t('exerciseDefaultFinish') });
            showToast(fmt(t('exerciseReward'), { coins }));
            load(true);
            setTick((x) => x + 1);
          } catch (err) {
            showToast(err.message || t('actionFailed'), true);
            setExercise(null);
          } finally {
            exFinishRef.current = false;
          }
        }
        function skipExercise() {
          const ex = exercise;
          if (!ex) return;
          if (ex.idx + 1 >= ex.plan.moves.length) completeExercise(ex);
          else setExercise((prev) => (prev ? { ...prev, idx: prev.idx + 1, remaining: prev.plan.moves[prev.idx + 1].seconds } : prev));
        }
        function quitExercise() {
          setExercise(null);
          showToast(t('exerciseQuitToast'));
        }
        async function startQuiz() {
          if (quizBusy) return;
          setQuizBusy(true);
          try {
            const q = checkOk(await rpc('/play/quiz/start', 'POST', {}));
            setQuiz({ index: q.index ?? 0, total: q.total || 5, meaning: q.meaning || '', hint: q.hint || '', score: q.score || 0, finished: false, finalRemark: '' });
            setQuizInput('');
            setQuizFeedback({ kind: 'info', text: t('quizStartFeedback') });
          } catch (err) {
            showToast(err.message || t('actionFailed'), true);
          } finally { setQuizBusy(false); }
        }
        async function submitQuiz(e) {
          if (e && e.preventDefault) e.preventDefault();
          if (quizBusy || !quiz || quiz.finished) return;
          const ans = quizInput.trim();
          if (!ans) return;
          setQuizBusy(true);
          try {
            const r = await rpc('/play/quiz/answer', 'POST', { answer: ans });
            if (r && r.ok === false) { showToast(r.message || t('actionFailed'), true); return; }
            if (r.correct) showToast(fmt(t('quizReward'), { coins: r.coins || 1 }));
            setQuizFeedback({ kind: r.correct ? 'good' : 'bad', text: r.remark || (r.correct ? t('quizCorrect') : fmt(t('quizWrong'), { answer: r.answer || '?' })) });
            setQuizInput('');
            if (r.finished) {
              setQuiz((prev) => (prev ? { ...prev, finished: true, score: r.score ?? prev.score, total: r.total ?? prev.total, finalRemark: r.remark || '' } : prev));
              load(true);
              setTick((x) => x + 1);
            } else if (r.next) {
              setQuiz((prev) => (prev ? { ...prev, index: r.next.index ?? ((prev.index || 0) + 1), total: r.next.total ?? prev.total, meaning: r.next.meaning || '', hint: r.next.hint || '', score: r.score ?? prev.score } : prev));
            } else {
              setQuiz((prev) => (prev ? { ...prev, score: r.score ?? prev.score } : prev));
            }
          } catch (err) {
            showToast(err.message || t('actionFailed'), true);
          } finally { setQuizBusy(false); }
        }

        async function loadDiaryData() {
          const seq = ++diarySeq.current;
          setDiaryLoading(true);
          setDiaryError(false);
          try {
            const [list, g] = await Promise.all([rpc('/diary/list?limit=14', 'GET'), rpc('/growth/state', 'GET')]);
            if (seq !== diarySeq.current) return;
            if (!list || list.ok === false) throw new Error((list && list.message) || 'diary failed');
            const es = Array.isArray(list.entries) ? list.entries : [];
            setDiaryEntries(es);
            setGrowth(g && g.ok !== false ? g : null);
            setDiarySelected((prev) => (prev ? (es.find((x) => x.date === prev.date) || es[0] || null) : (es[0] || null)));
          } catch (err) {
            if (seq !== diarySeq.current) return;
            setDiaryError(true);
          } finally {
            if (seq === diarySeq.current) setDiaryLoading(false);
          }
        }
        async function writeDiary() {
          if (diaryBusy) return;
          setDiaryBusy('write');
          try {
            const r = checkOk(await rpc('/diary/write', 'POST', {}));
            showToast(t('diaryWritten'));
            if (r.entry) {
              setDiarySelected(r.entry);
              setDiaryEntries((prev) => [r.entry, ...(Array.isArray(prev) ? prev : []).filter((e) => e.date !== r.entry.date)]);
            }
            setDiarySub('log');
            await loadDiaryData();
            if (r.entry) setDiarySelected(r.entry);
            load(true);
          } catch (err) {
            showToast(err.message || t('actionFailed'), true);
          } finally { setDiaryBusy(''); }
        }
        async function recallDiary(e) {
          if (e && e.preventDefault) e.preventDefault();
          const q = diaryRecallInput.trim();
          if (!q || diaryBusy) return;
          setDiaryBusy('recall');
          try {
            const r = await rpc('/diary/recall', 'POST', { query: q });
            if (r && r.ok === false) { showToast(r.message || t('actionFailed'), true); return; }
            setDiaryRecall({ query: q, entries: Array.isArray(r.entries) ? r.entries : [] });
          } catch (err) {
            showToast(err.message || t('actionFailed'), true);
          } finally { setDiaryBusy(''); }
        }
        async function loadWeekly(silent) {
          if (weeklyBusy) return;
          setWeeklyBusy(true);
          try {
            const r = await rpc('/diary/weekly', 'POST', {});
            if (r && r.ok === false) throw new Error(r.message || t('actionFailed'));
            setWeekly(r.weekly || null);
            if (!silent) showToast(t('diaryWeeklyReady'));
          } catch (err) {
            weeklyTriedRef.current = false;
            if (!silent) showToast(err.message || t('actionFailed'), true);
          } finally { setWeeklyBusy(false); }
        }
        async function loadGrowth() {
          try {
            const g = await rpc('/growth/state', 'GET');
            if (g && g.ok !== false) setGrowth(g);
          } catch (err) { /* 轻量刷新，保留旧数据 */ }
        }
        async function reflectGrowth() {
          if (diaryBusy) return;
          setDiaryBusy('reflect');
          try {
            const r = await rpc('/growth/reflect', 'POST', { period: 'weekly' });
            if (r && r.ok === false) { showToast(r.message || t('actionFailed'), true); return; }
            showToast(t('diaryReflected'));
            await loadGrowth();
          } catch (err) {
            showToast(err.message || t('actionFailed'), true);
          } finally { setDiaryBusy(''); }
        }
        async function addPreference(e) {
          if (e && e.preventDefault) e.preventDefault();
          const text = prefText.trim();
          if (!text) { showToast(t('growthPrefEmpty'), true); return; }
          if (diaryBusy) return;
          setDiaryBusy('pref');
          try {
            const r = await rpc('/growth/preference', 'POST', { text, category: prefCategory });
            if (r && r.ok === false) { showToast(r.message || t('actionFailed'), true); return; }
            setPrefText('');
            showToast((r && r.message) || t('growthPrefAdded'));
            await loadGrowth();
            load(true);
          } catch (err) {
            showToast(err.message || t('actionFailed'), true);
          } finally { setDiaryBusy(''); }
        }
        async function deletePreference(id) {
          if (diaryBusy) return;
          setDiaryBusy('prefdel');
          try {
            const r = await rpc('/growth/preference/delete', 'POST', { id });
            if (r && r.ok === false) { showToast(r.message || t('actionFailed'), true); return; }
            showToast((r && r.message) || t('growthPrefDeleted'));
            await loadGrowth();
            load(true);
          } catch (err) {
            showToast(err.message || t('actionFailed'), true);
          } finally { setDiaryBusy(''); }
        }
        async function addSkill(e) {
          if (e && e.preventDefault) e.preventDefault();
          const title = skillTitle.trim();
          const steps = skillSteps.trim();
          if (!title || !steps) { showToast(t('growthSkillInvalid'), true); return; }
          if (diaryBusy) return;
          setDiaryBusy('skill');
          try {
            const r = await rpc('/growth/skill', 'POST', { title, steps });
            if (r && r.ok === false) { showToast(r.message || t('actionFailed'), true); return; }
            setSkillTitle('');
            setSkillSteps('');
            showToast((r && r.message) || t('growthSkillAdded'));
            await loadGrowth();
          } catch (err) {
            showToast(err.message || t('actionFailed'), true);
          } finally { setDiaryBusy(''); }
        }

        async function loadRoomData() {
          const seq = ++roomSeq.current;
          setRoomLoading(true);
          setRoomError(false);
          try {
            const data = checkOk(await rpc('/room/state', 'GET'));
            if (seq !== roomSeq.current) return;
            setRoom(data);
          } catch (err) {
            if (seq !== roomSeq.current) return;
            setRoomError(true);
          } finally {
            if (seq === roomSeq.current) setRoomLoading(false);
          }
        }
        async function roomAction(action, extra = {}, say = '') {
          if (roomBusy) return;
          setRoomBusy(action + ':' + ((extra && extra.item) || ''));
          try {
            const res = await rpc('/room/action', 'POST', { action, ...extra });
            if (res && res.state) setRoom(res.state);
            if (res && res.ok === false) { showToast(res.message || t('roomActionFailed'), true); return; }
            showToast((res && res.message) || say || t('roomActionFailed'));
            if (action === 'buy' && res && res.state && room && res.state.level > room.level) showToast(fmt(t('roomLevelUp'), { level: res.state.level }));
            load(true);
          } catch (err) {
            showToast(err.message || t('roomActionFailed'), true);
          } finally { setRoomBusy(''); }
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

        const tabDefs = [
          { id: 'today', key: 'tabToday', head: ['eyebrow', 'pageTitle', 'pageDesc'] },
          { id: 'activity', key: 'tabActivity', head: ['headActivityEyebrow', 'headActivityTitle', 'headActivityDesc'] },
          { id: 'screen', key: 'tabScreen', head: ['headScreenEyebrow', 'headScreenTitle', 'headScreenDesc'] },
          { id: 'modes', key: 'tabModes', head: ['headModesEyebrow', 'headModesTitle', 'headModesDesc'] },
          { id: 'play', key: 'tabPlay', head: ['headPlayEyebrow', 'headPlayTitle', 'headPlayDesc'] },
          { id: 'diary', key: 'tabDiary', head: ['headDiaryEyebrow', 'headDiaryTitle', 'headDiaryDesc'] },
          { id: 'room', key: 'tabRoom', head: ['headRoomEyebrow', 'headRoomTitle', 'headRoomDesc'] },
        ];
        const activeTabDef = tabDefs.find((x) => x.id === tab) || tabDefs[0];
        const normMs = (ts) => { const n = Number(ts) || 0; return n > 1e12 ? n : n * 1000; };
        const fmtMMSS = (sec) => { const s = Math.max(0, Math.round(Number(sec) || 0)); return pad2(Math.floor(s / 60)) + ':' + pad2(s % 60); };
        const clockText = (ts) => { const d = new Date(normMs(ts)); return Number.isNaN(d.getTime()) ? '' : pad2(d.getHours()) + ':' + pad2(d.getMinutes()); };
        const dateTimeText = (ts) => {
          const d = new Date(normMs(ts));
          if (Number.isNaN(d.getTime())) return '';
          return enMode
            ? pad2(d.getMonth() + 1) + '/' + pad2(d.getDate()) + ' ' + pad2(d.getHours()) + ':' + pad2(d.getMinutes())
            : (d.getMonth() + 1) + '月' + d.getDate() + '日 ' + pad2(d.getHours()) + ':' + pad2(d.getMinutes());
        };

        const pageHead = h('header', { className: 'wd-head' },
          h('div', null,
            h('div', { className: 'wd-eyebrow' }, t(activeTabDef.head[0])),
            h('h1', { className: 'wd-title' }, t(activeTabDef.head[1])),
            h('p', { className: 'wd-desc' }, t(activeTabDef.head[2])),
          ),
          ov && h('div', { className: 'wd-head-actions' },
            h('span', { className: 'wd-chip' }, modeChip),
            h('span', { className: 'wd-chip wd-chip-plain' }, dateLabel),
          ),
        );
        const tabsBar = online ? h('nav', { className: 'wd-tabs', role: 'tablist', 'aria-label': t('tabsAria') },
          tabDefs.map((td) => h('button', {
            key: td.id, type: 'button', role: 'tab', 'aria-selected': tab === td.id ? 'true' : 'false',
            className: 'wd-tab' + (tab === td.id ? ' wd-on' : ''),
            onClick: () => { try { localStorage.setItem('whaleDeskTab', td.id); } catch (e) { /* ignore */ } setTab(td.id); },
          }, t(td.key))),
        ) : null;

        function renderTabLoading() {
          return h('div', { className: 'wd-panel' }, h('div', { className: 'wd-tab-loading', role: 'status' }, h('span', { className: 'wd-spinner-dark', 'aria-hidden': true }), t('loadingTab')));
        }
        function renderTabError(retry) {
          return h('div', { className: 'wd-panel' },
            h('div', { className: 'wd-panel-title', style: { fontSize: '20px' } }, t('loadFailed')),
            h('div', { style: { marginTop: '12px' } }, h('button', { type: 'button', className: 'wd-btn wd-btn-sm', onClick: retry }, t('retry'))),
          );
        }
        function markdownToNodes(md, keyPrefix) {
          const out = [];
          let list = [];
          let k = 0;
          const inline = (text) => String(text || '').split(/(\*\*[^*]+\*\*)/g).map((part, i) => (part.startsWith('**') && part.endsWith('**') ? h('strong', { key: i }, part.slice(2, -2)) : part));
          const flushList = () => {
            if (!list.length) return;
            out.push(h('ul', { key: keyPrefix + 'ul' + (k++) }, list.map((x, i) => h('li', { key: i }, inline(x)))));
            list = [];
          };
          String(md || '').split('\n').forEach((raw) => {
            const line = raw.trim();
            if (!line) { flushList(); return; }
            if (line.startsWith('## ')) { flushList(); out.push(h('h4', { key: keyPrefix + (k++) }, inline(line.slice(3)))); }
            else if (line.startsWith('# ')) { flushList(); out.push(h('h3', { key: keyPrefix + (k++) }, inline(line.slice(2)))); }
            else if (line.startsWith('> ')) { flushList(); out.push(h('blockquote', { key: keyPrefix + (k++) }, inline(line.slice(2)))); }
            else if (line.startsWith('- ')) { list.push(line.slice(2)); }
            else { flushList(); out.push(h('p', { key: keyPrefix + (k++) }, inline(line))); }
          });
          flushList();
          return out;
        }

        function renderActivityView() {
          const cats = [['notable', 'actCatNotable'], ['proactive', 'actCatProactive'], ['chat', 'actCatChat'], ['event', 'actCatEvent'], ['ambient', 'actCatAmbient'], ['life', 'actCatLife']];
          const summary = activity && activity.summary ? activity.summary : null;
          const counts = {};
          if (summary && Array.isArray(summary.todayByCategory)) summary.todayByCategory.forEach((x) => { if (x && x.category) counts[x.category] = x.count; });
          const countFor = (id) => (id === 'ambient' ? counts.bubble : counts[id]);
          const icoFor = (cat) => (cat === 'proactive' ? t('actIcoProactive') : cat === 'chat' ? t('actIcoChat') : cat === 'event' ? t('actIcoEvent') : (cat === 'bubble' || cat === 'ambient') ? t('actIcoAmbient') : cat === 'life' ? t('actIcoLife') : t('actIcoDefault'));
          const evs = activity && Array.isArray(activity.events) ? activity.events : [];
          const toolbar = h('div', { className: 'wd-act-toolbar' },
            h('div', { className: 'wd-filter-row', role: 'tablist', 'aria-label': t('tabActivity') },
              cats.map(([id, key]) => h('button', {
                key: id, type: 'button', className: 'wd-filter' + (actCat === id ? ' wd-on' : ''), 'aria-pressed': actCat === id ? 'true' : 'false',
                onClick: () => { if (actCat !== id) setActCat(id); else loadActivity(id, actQuery, false); },
              }, t(key), countFor(id) != null ? h('small', null, String(countFor(id))) : null)),
            ),
            h('form', { className: 'wd-search-form', onSubmit: searchActivity },
              h('input', { className: 'wd-input', type: 'search', value: actQueryInput, maxLength: 80, placeholder: t('actSearchPlaceholder'), 'aria-label': t('actSearchAria'), onChange: (e) => setActQueryInput(e.target.value) }),
              h('button', { type: 'submit', className: 'wd-btn wd-btn-sm', disabled: actLoading }, t('actSearch')),
            ),
          );
          let listView;
          if (actLoading && !activity) listView = h('div', { className: 'wd-tab-loading', role: 'status' }, h('span', { className: 'wd-spinner-dark', 'aria-hidden': true }), t('actLoading'));
          else if (actError && !activity) listView = h('div', { className: 'wd-error-box', role: 'alert' }, t('loadFailed'), ' ', h('button', { type: 'button', className: 'wd-link-btn', onClick: () => loadActivity(actCat, actQuery, false) }, t('retry')));
          else if (!evs.length) listView = h('div', { className: 'wd-empty' }, t('actEmpty'));
          else listView = h('div', { className: 'wd-act-list' }, evs.map((ev, idx) => {
            const cat = String(ev.category || '');
            return h('div', { key: ev.id ?? idx, className: 'wd-act-row' },
              h('span', { className: 'wd-act-ico c-' + (cat || 'default'), 'aria-hidden': true }, icoFor(cat)),
              h('div', { className: 'wd-act-main' },
                h('div', { className: 'wd-act-top' },
                  h('span', { className: 'wd-act-title' }, ev.title || ev.categoryLabel || t('tabActivity')),
                  ev.categoryLabel ? h('span', { className: 'wd-act-cat' }, ev.categoryLabel) : null,
                ),
                h('div', { className: 'wd-act-detail' }, ev.detail || ''),
              ),
              h('div', { className: 'wd-act-meta' },
                h('time', { title: dateTimeText(ev.ts) }, clockText(ev.ts)),
                ev.sourceLabel ? h('span', { className: 'wd-act-tag', title: ev.sourceLabel }, ev.sourceLabel) : null,
                ev.statusLabel ? h('span', { className: 'wd-act-tag', title: ev.statusLabel }, ev.statusLabel) : null,
              ),
            );
          }));
          const more = activity && activity.hasMore ? h('div', { className: 'wd-act-more' },
            h('button', { type: 'button', className: 'wd-btn wd-btn-ghost wd-btn-sm', disabled: actMoreLoading, onClick: () => loadActivity(actCat, actQuery, true) },
              actMoreLoading ? h(React.Fragment, null, h('span', { className: 'wd-spinner-dark', 'aria-hidden': true }), t('loadingTab')) : t('actMore')),
          ) : null;
          return h('div', { className: 'wd-activity-panel wd-panel' },
            h('div', { className: 'wd-section-head', style: { marginBottom: '8px' } },
              h('div', null,
                h('div', { className: 'wd-section-kicker' }, t('actToday')),
                h('h2', { className: 'wd-panel-title' }, fmt(t('actTodayCount'), { n: summary ? (summary.todayCount ?? '—') : '—' })),
              ),
            ),
            toolbar,
            listView,
            more,
            h('div', { className: 'wd-act-summary' }, t('actSummaryNote')),
          );
        }

        function renderScreenView() {
          if (screenLoading && !screen) return renderTabLoading();
          if (screenError && !screen) return renderTabError(loadScreenData);
          const st = screen || {};
          const cur = st.current || null;
          const paused = st.pausedReason === 'sensitive_window';
          const enabled = st.enabled === true;
          const proactive = st.proactive === true;
          let statusText = t('scrStatusNoView');
          let statusDot = '';
          if (paused) { statusText = t('scrStatusPaused'); statusDot = 'warn'; }
          else if (!enabled) { statusText = t('scrStatusOff'); statusDot = 'off'; }
          else if (cur) { statusText = t('scrStatusOn'); statusDot = 'good'; }
          const currentPanel = h('section', { className: 'wd-panel' },
            h('div', { className: 'wd-panel-head' },
              h('div', null,
                h('div', { className: 'wd-section-kicker' }, t('headScreenEyebrow')),
                h('h2', { className: 'wd-panel-title' }, t('scrNow')),
              ),
              h('span', { className: 'wd-chip' + (paused ? ' wd-chip-coral' : '') }, h('span', { className: 'wd-dot ' + statusDot }), statusText),
            ),
            paused ? h('p', { className: 'wd-screen-quote', style: { fontSize: '20px' } }, t('scrSensitivePaused'))
              : !enabled ? h('p', { className: 'wd-screen-quote', style: { fontSize: '20px' } }, t('scrDisabled'))
                : !cur ? h('p', { className: 'wd-screen-quote', style: { fontSize: '20px', color: 'var(--wd-muted)' } }, t('scrNoViewYet'))
                  : h(React.Fragment, null,
                    h('div', { className: 'wd-screen-label' }, cur.activityLabel || t('screenWatching')),
                    h('p', { className: 'wd-screen-quote' }, cur.summary || ''),
                    cur.notable && cur.remark ? h('div', { className: 'wd-screen-remark' }, fmt(t('scrRemarkPrefix'), { text: cur.remark })) : null,
                    cur.suggestion ? h('div', { className: 'wd-screen-sugg' }, fmt(t('scrSuggPrefix'), { text: cur.suggestion })) : null,
                  ),
            h('div', { className: 'wd-screen-actions' },
              h('button', { type: 'button', className: 'wd-btn', onClick: screenLook, disabled: !!screenBusy || paused || !enabled },
                screenBusy === 'look' ? h(React.Fragment, null, h('span', { className: 'wd-spinner', 'aria-hidden': true }), t('scrLooking')) : t('scrLookBtn')),
              h('button', { type: 'button', className: 'wd-btn wd-btn-ghost wd-btn-sm', onClick: loadScreenData, disabled: screenLoading }, t('scrRefresh')),
            ),
            h('hr', { className: 'wd-divider' }),
            h('form', { className: 'wd-mini-form', style: { marginTop: '0' }, onSubmit: screenAskSubmit },
              h('label', { className: 'wd-screen-label', htmlFor: 'wd-screen-ask' }, t('scrAskLabel')),
              h('textarea', { id: 'wd-screen-ask', className: 'wd-textarea', rows: 2, maxLength: 500, value: screenQ, placeholder: t('scrAskPlaceholder'), 'aria-label': t('scrAskLabel'), onChange: (e) => setScreenQ(e.target.value), disabled: screenAsk.sending }),
              h('div', { className: 'wd-form-row', style: { marginTop: '0' } },
                h('button', { type: 'submit', className: 'wd-btn', disabled: screenAsk.sending || !screenQ.trim() || !enabled },
                  screenAsk.sending ? h(React.Fragment, null, h('span', { className: 'wd-spinner', 'aria-hidden': true }), t('scrAsking')) : t('scrAskBtn')),
              ),
              screenAsk.sending ? h('div', { className: 'wd-ok-box', role: 'status' }, h('span', { className: 'wd-spinner-dark', 'aria-hidden': true }), ' ', t('scrAskWait')) : null,
              screenAsk.answer && !screenAsk.sending ? h('div', { className: 'wd-ok-box', role: 'status' },
                h('div', { style: { fontSize: '12px', color: 'var(--wd-coral-deep)', fontWeight: 700, letterSpacing: '.06em', marginBottom: '4px' } }, t('scrAskLabel') + ' · ' + screenAsk.question),
                h('div', { style: { whiteSpace: 'pre-wrap', fontSize: '15px', lineHeight: 1.8, color: 'var(--wd-ink)' } }, screenAsk.answer),
              ) : null,
              screenAsk.error && !screenAsk.sending ? h('div', { className: 'wd-error-box', role: 'alert' }, screenAsk.error) : null,
            ),
            h('p', { className: 'wd-small wd-muted', style: { marginTop: '12px' } }, t('scrPrivacy')),
          );
          const stats = st.stats || {};
          const cfg = st.config || {};
          const settingsPanel = h('section', { className: 'wd-panel' },
            h('div', { className: 'wd-switch-row' },
              h('div', { className: 'wd-switch-main' },
                h('b', { className: 'wd-switch-title' }, t('scrToggleEnabled'), h('span', { className: 'wd-pill ' + (enabled ? 'wd-pill-good' : 'wd-pill-off') }, enabled ? t('pillOn') : t('pillOff'))),
                h('span', { className: 'wd-switch-hint' }, t('scrToggleEnabledHint')),
              ),
              h('button', { type: 'button', role: 'switch', 'aria-checked': enabled ? 'true' : 'false', 'aria-label': fmt(t('switchAria'), { title: t('scrToggleEnabled') }), className: 'wd-switch' + (enabled ? ' wd-on' : ''), disabled: screenBusy === 'enabled', onClick: () => screenToggle('enabled') }),
            ),
            h('div', { className: 'wd-switch-row' },
              h('div', { className: 'wd-switch-main' },
                h('b', { className: 'wd-switch-title' }, t('scrToggleProactive'), h('span', { className: 'wd-pill ' + (proactive ? 'wd-pill-good' : 'wd-pill-off') }, proactive ? t('pillOn') : t('pillOff'))),
                h('span', { className: 'wd-switch-hint' }, t('scrToggleProactiveHint')),
              ),
              h('button', { type: 'button', role: 'switch', 'aria-checked': proactive ? 'true' : 'false', 'aria-label': fmt(t('switchAria'), { title: t('scrToggleProactive') }), className: 'wd-switch' + (proactive ? ' wd-on' : ''), disabled: screenBusy === 'proactive' || !enabled, onClick: () => screenToggle('proactive') }),
            ),
            h('hr', { className: 'wd-divider' }),
            h('div', { className: 'wd-section-kicker' }, t('headScreenEyebrow')),
            h('h3', { className: 'wd-panel-title', style: { fontSize: '20px' } }, t('scrStatsTitle')),
            h('p', { className: 'wd-panel-hint', style: { marginTop: '8px', lineHeight: 1.9 } },
              fmt(t('scrStatAnalyses'), { n: stats.analyses ?? 0 }) + ' · ' + fmt(t('scrStatNotified'), { n: stats.notifications ?? 0 }) + ' · ' + fmt(t('scrStatSkipped'), { n: stats.skippedSensitive ?? 0 })),
            h('p', { className: 'wd-small wd-muted', style: { marginTop: '6px' } }, fmt(t('scrInterval'), { n: cfg.observeIntervalSec || 40 }) + ' · ' + t('scrPrivacy')),
          );
          const recent = Array.isArray(st.recent) ? st.recent.slice().reverse().slice(0, 5) : [];
          const recentPanel = h('section', { className: 'wd-panel' },
            h('h3', { className: 'wd-panel-title', style: { fontSize: '20px' } }, t('scrRecentTitle')),
            (!enabled || paused) ? h('div', { className: 'wd-empty' }, t('scrRecentHidden'))
              : recent.length ? h('div', { className: 'wd-screen-recent' }, recent.map((r, i) => h('div', { key: r.id || i, className: 'wd-screen-clip' },
                h('div', { className: 'wd-screen-clip-top' }, h('span', null, r.activityLabel || t('screenWatching')), h('time', null, clockText(r.createdAt))),
                h('p', { title: r.summary || '' }, r.summary || ''),
              ))) : h('div', { className: 'wd-empty' }, t('scrRecentEmpty')),
          );
          return h('div', { className: 'wd-two-col' }, currentPanel, h('div', { className: 'wd-stack-col' }, settingsPanel, recentPanel));
        }

        function renderModesView() {
          if (modesLoading && !modes) return renderTabLoading();
          if (modesError && !modes) return renderTabError(loadModesData);
          const st = modes || {};
          const avail = Array.isArray(st.available) ? st.available : [];
          const seals = { normal: t('modeSealNormal'), focus: t('modeSealFocus'), kitchen: t('modeSealKitchen'), movie: t('modeSealMovie'), sleep: t('modeSealSleep'), away: t('modeSealAway') };
          const modeNames = { normal: t('daily'), focus: '专注', kitchen: '厨房', movie: '电影', sleep: '睡前', away: '看家' };
          const modeTiles = avail.map((m) => h('button', {
            key: m.id, type: 'button', className: 'wd-mode-tile' + (st.current === m.id ? ' wd-on' : ''), disabled: !!modeBusy, 'aria-pressed': st.current === m.id ? 'true' : 'false', onClick: () => setMode(m.id),
          },
            h('div', { className: 'wd-mode-top' },
              h('span', { className: 'wd-mode-seal', 'aria-hidden': true }, seals[m.id] || '鲸'),
              h('span', { className: 'wd-mode-name' }, m.label + (enMode ? '' : '模式'), m.quiet ? h('span', { className: 'wd-mode-quiet' }, t('modeQuiet')) : null),
              st.current === m.id ? h('span', { className: 'wd-mode-now' }, enMode ? '● Now' : '● 当前') : null,
            ),
            h('span', { className: 'wd-mode-desc' }, m.desc || ''),
          ));
          const modePanel = h('section', { className: 'wd-panel' },
            h('div', { className: 'wd-panel-head' },
              h('h2', { className: 'wd-panel-title' }, t('modesPick')),
              st.current ? h('span', { className: 'wd-chip' }, fmt(t('modesCurrent'), { label: st.label || st.current })) : null,
            ),
            modeTiles.length ? h('div', { className: 'wd-mode-grid' }, modeTiles) : h('div', { className: 'wd-empty' }, t('loadFailed')),
          );
          const f = st.focus || {};
          const isFocus = st.current === 'focus';
          const nextMs = f.nextBreakAt ? normMs(f.nextBreakAt) : 0;
          const focusRem = nextMs ? Math.max(0, Math.ceil((nextMs - nowTs) / 60000)) : 0;
          const focusPanel = h('section', { className: 'wd-panel' },
            h('div', { className: 'wd-section-kicker' }, t('headModesEyebrow')),
            h('h3', { className: 'wd-panel-title', style: { fontSize: '21px' } }, t('focusTitle')),
            h('p', { className: 'wd-panel-hint', style: { marginTop: '8px' } }, isFocus ? fmt(t('focusActive'), { n: focusRem || Math.round(Number(f.stretchEveryMin) || 45) }) : t('focusIdle')),
            isFocus && f.active ? h('div', { style: { marginTop: '12px' } }, h('button', { type: 'button', className: 'wd-btn wd-btn-sm', disabled: !!modeBusy, onClick: snoozeFocus }, t('focusSnooze'))) : null,
          );
          const timers = Array.isArray(st.timers) ? st.timers : [];
          const baseAt = st._at || nowTs;
          const timerList = timers.length ? h('div', { className: 'wd-timer-list' }, timers.map((tt) => {
            const remain = Math.max(0, Math.round(Number(tt.remainingSec || 0) - (nowTs - baseAt) / 1000));
            const mName = enMode ? (tt.mode || '') : (modeNames[tt.mode] || tt.mode || '');
            return h('div', { key: tt.id, className: 'wd-timer-item' },
              h('div', { style: { minWidth: '0' } },
                h('b', null, '⏰ ' + (tt.label || t('timerDefaultLabel'))),
                h('div', { className: 'wd-timer-small' }, fmt(t('timerModeNote'), { mode: mName, minutes: tt.minutes ?? '' })),
              ),
              h('div', { style: { display: 'flex', alignItems: 'center', gap: '6px', flexShrink: 0 } },
                h('span', { className: 'wd-timer-clock' }, fmtMMSS(remain)),
                h('button', { type: 'button', className: 'wd-btn wd-btn-ghost wd-btn-sm', disabled: !!modeBusy, onClick: () => cancelTimer(tt.id) }, t('timerCancel')),
              ),
            );
          })) : h('div', { className: 'wd-empty' }, t('timerEmpty'));
          const timerPanel = h('section', { className: 'wd-panel' },
            h('h3', { className: 'wd-panel-title', style: { fontSize: '21px' } }, t('timerTitle')),
            timerList,
            h('form', { className: 'wd-form-row', onSubmit: addTimer },
              h('input', { className: 'wd-input wd-input-sm', type: 'text', value: timerLabel, maxLength: 40, placeholder: t('timerLabelPlaceholder'), 'aria-label': t('timerLabelPlaceholder'), onChange: (e) => setTimerLabel(e.target.value) }),
              h('input', { className: 'wd-input wd-input-sm', style: { flex: '0 0 68px', minWidth: '68px', textAlign: 'center' }, type: 'number', min: 1, max: 600, value: timerMinutes, 'aria-label': t('timerMinutesAria'), onChange: (e) => setTimerMinutes(e.target.value) }),
              h('button', { type: 'submit', className: 'wd-btn wd-btn-sm', disabled: !!modeBusy }, t('timerAdd')),
            ),
            h('div', { className: 'wd-presets' },
              [[3, t('timerPreset3'), enMode ? 'Tea break' : '泡杯茶'], [5, t('timerPreset5'), enMode ? 'Short break' : '小憩一下'], [10, t('timerPreset10'), enMode ? 'Check the stove' : '关火']].map(([mins, labelText, defaultLabel]) => h('button', { key: mins, type: 'button', className: 'wd-link-btn', disabled: !!modeBusy, onClick: () => addPresetTimer(mins, defaultLabel) }, '+ ' + labelText)),
            ),
          );
          const alerts = Array.isArray(st.awayAlerts) ? st.awayAlerts.slice().reverse().slice(0, 5) : [];
          const awayPanel = (st.current === 'away' || alerts.length) ? h('section', { className: 'wd-panel' },
            h('h3', { className: 'wd-panel-title', style: { fontSize: '21px' } }, t('awayTitle')),
            alerts.length ? h('div', { style: { marginTop: '6px' } }, alerts.map((a, i) => h('div', { key: a.id || i, className: 'wd-room-recent-item' }, h('time', null, dateTimeText(a.createdAt)), h('div', null, a.remark || a.text || ''))))
              : h('div', { className: 'wd-empty' }, t('awayEmpty')),
          ) : null;
          const mi = minutes || {};
          const act = mi.active || null;
          const hist = Array.isArray(mi.history) ? mi.history.slice().reverse().slice(0, 4) : [];
          const liveDur = act ? Number(act.durationSec || 0) + Math.max(0, (nowTs - minutesAt) / 1000) : 0;
          const minutesPanel = h('section', { className: 'wd-panel wd-minutes' },
            h('div', { className: 'wd-panel-head' },
              h('div', null,
                h('div', { className: 'wd-section-kicker' }, t('minutesTitle')),
                h('h3', { className: 'wd-panel-title', style: { fontSize: '21px' } }, act ? fmt(t('minutesActiveTitle'), { title: act.title || '' }) : t('minutesTitle')),
              ),
              act ? h('span', { className: 'wd-chip wd-chip-good' }, fmtMMSS(liveDur)) : null,
            ),
            h('p', { className: 'wd-panel-hint', style: { marginBottom: '10px' } }, t('minutesNotePure')),
            act ? h(React.Fragment, null,
              h('div', { className: 'wd-panel-hint' }, fmt(t('minutesCounts'), { lines: act.lineCount || 0, notes: (act.notes || []).length }) + (Array.isArray(act.lines) && act.lines.length ? ' · ' + (enMode ? 'Latest: ' : '最近听到：') + String(act.lines[act.lines.length - 1].text || '').slice(0, 110) : '')),
              h('form', { className: 'wd-form-row', onSubmit: (e) => { e.preventDefault(); addMinutesNote(); } },
                h('input', { className: 'wd-input wd-input-sm', type: 'text', value: minutesNote, maxLength: 500, placeholder: t('minutesNotePlaceholder'), 'aria-label': t('minutesNoteAdd'), onChange: (e) => setMinutesNote(e.target.value) }),
                h('button', { type: 'submit', className: 'wd-btn wd-btn-sm', disabled: minutesBusy === 'note' || !minutesNote.trim() }, t('minutesNoteAdd')),
              ),
              h('div', { style: { marginTop: '10px' } },
                h('button', { type: 'button', className: 'wd-btn wd-btn-sm', disabled: minutesBusy === 'stop', onClick: stopMinutes }, minutesBusy === 'stop' ? h(React.Fragment, null, h('span', { className: 'wd-spinner', 'aria-hidden': true }), t('minutesStopping')) : t('minutesStop')),
              ),
            ) : h('div', { className: 'wd-form-row', style: { marginTop: '4px' } },
              h('select', { className: 'wd-select', value: minutesKind, onChange: (e) => setMinutesKind(e.target.value), 'aria-label': t('minutesTitle') },
                h('option', { value: 'meeting' }, t('minutesStartMeeting')),
                h('option', { value: 'watch' }, t('minutesStartWatch')),
              ),
              h('input', { className: 'wd-input wd-input-sm', style: { flex: '1', minWidth: '160px' }, type: 'text', value: minutesTitle, maxLength: 60, placeholder: t('minutesTitlePlaceholder'), onChange: (e) => setMinutesTitle(e.target.value) }),
              h('button', { type: 'button', className: 'wd-btn wd-btn-sm', disabled: minutesBusy === 'start', onClick: startMinutes }, t('minutesStart')),
            ),
            minutesPreview ? h('div', null,
              h('div', { className: 'wd-panel-head', style: { marginTop: '14px', marginBottom: '0' } },
                h('h4', { className: 'wd-panel-title', style: { fontSize: '18px' } }, t('minutesPreviewTitle')),
                h('button', { type: 'button', className: 'wd-link-btn', onClick: () => setMinutesPreview(''), 'aria-label': 'close' }, '×'),
              ),
              h('pre', { className: 'wd-minutes-pre' }, minutesPreview),
            ) : null,
            h('hr', { className: 'wd-divider' }),
            h('h4', { className: 'wd-panel-title', style: { fontSize: '18px' } }, t('minutesHistoryTitle')),
            hist.length ? h('div', { className: 'wd-mini-list' }, hist.map((hh) => h('div', { key: hh.id, className: 'wd-mini-row' },
              h('div', { style: { minWidth: '0' } },
                h('b', null, (hh.kind === 'watch' ? t('minutesWatchTag') : t('minutesMeetingTag')) + ' 《' + String(hh.title || '') + '》'),
                h('small', null, fmt(t('minutesHistoryMeta'), { date: hh.date || '', duration: fmtMMSS(hh.durationSec), lines: hh.lineCount || 0 }) + (hh.snippet ? ' · ' + hh.snippet : '')),
              ),
              h('button', { type: 'button', className: 'wd-btn wd-btn-ghost wd-btn-sm', disabled: minutesBusy === 'view', onClick: () => viewMinutes(hh.id) }, t('minutesView')),
            ))) : h('div', { className: 'wd-empty' }, t('minutesHistoryEmpty')),
          );
          return h(React.Fragment, null,
            h('div', { className: 'wd-two-col' },
              modePanel,
              h('div', { className: 'wd-stack-col' }, focusPanel, timerPanel, awayPanel),
            ),
            minutesPanel,
          );
        }

        function renderPlayView() {
          if (playLoading && !playData) return renderTabLoading();
          if (playError && !playData) return renderTabError(loadPlayData);
          const plans = (playData && playData.plans) || [];
          const pstate = (playData && playData.state) || {};
          const stats = pstate.stats || {};
          const coins = playData && playData.room ? playData.room.coins : null;
          const subTabs = h('div', { className: 'wd-subtabs', role: 'tablist', 'aria-label': t('headPlayTitle') },
            h('button', { type: 'button', className: 'wd-subtab' + (playTab === 'exercise' ? ' wd-on' : ''), 'aria-pressed': playTab === 'exercise' ? 'true' : 'false', onClick: () => setPlayTab('exercise') }, t('playTabExercise')),
            h('button', { type: 'button', className: 'wd-subtab' + (playTab === 'quiz' ? ' wd-on' : ''), 'aria-pressed': playTab === 'quiz' ? 'true' : 'false', onClick: () => setPlayTab('quiz') }, t('playTabQuiz')),
          );
          let left;
          if (playTab === 'exercise') {
            if (exercise) {
              const mv = exercise.plan.moves[exercise.idx] || { title: '', cue: '', say: '', track: 'stretch' };
              const exAnim = ANIM_SET.has(mv.track) ? mv.track : 'stretch';
              left = h('section', { className: 'wd-panel' },
                h('div', { className: 'wd-ex-stage' },
                  h('div', { className: 'wd-ex-step' }, t('exercisePickHint').split('。')[0] + ' · ' + fmt(t('exerciseStep'), { i: exercise.idx + 1, n: exercise.plan.moves.length })),
                  h(PetStage, { key: exAnim, anim: exAnim, title: mv.title || t('tabPlay'), className: 'wd-ex-pet' }),
                  h('div', { className: 'wd-ex-timer', role: 'timer', 'aria-live': 'off' }, fmtMMSS(exercise.remaining)),
                  h('div', { className: 'wd-ex-title' }, mv.title || ''),
                  h('div', { className: 'wd-ex-cue' }, mv.cue || ''),
                  mv.say ? h('div', { className: 'wd-ex-say' }, fmt(t('exerciseSays'), { text: mv.say })) : null,
                  h('div', { className: 'wd-ex-dots', 'aria-hidden': true }, exercise.plan.moves.map((m, i) => h('span', { key: i, className: 'wd-ex-dot ' + (i < exercise.idx ? 'done' : (i === exercise.idx ? 'now' : '')) }))),
                  h('div', { className: 'wd-ex-actions' },
                    h('button', { type: 'button', className: 'wd-btn wd-btn-sm', onClick: () => setExercise((prev) => (prev ? { ...prev, paused: !prev.paused } : prev)) }, exercise.paused ? t('exerciseResume') : t('exercisePause')),
                    h('button', { type: 'button', className: 'wd-btn wd-btn-sm', onClick: skipExercise }, t('exerciseSkip')),
                    h('button', { type: 'button', className: 'wd-btn wd-btn-ghost wd-btn-sm', onClick: quitExercise }, t('exerciseQuit')),
                  ),
                ),
              );
            } else {
              left = h('section', { className: 'wd-panel' },
                h('div', { className: 'wd-panel-head' },
                  h('h2', { className: 'wd-panel-title' }, t('playTabExercise')),
                  h('span', { className: 'wd-chip wd-chip-coral' }, '🐟 ' + (coins != null ? coins : '—')),
                ),
                h('p', { className: 'wd-panel-hint', style: { marginBottom: '8px' } }, t('exercisePickHint')),
                exerciseDone ? h('div', { className: 'wd-ok-box', role: 'status', style: { marginBottom: '12px' } },
                  h('div', { style: { fontFamily: 'var(--wd-display)', fontSize: '19px', fontWeight: 700, color: 'var(--wd-sea-deep)' } }, '🎉 ' + t('exerciseDoneTitle')),
                  h('div', { style: { marginTop: '4px' } }, exerciseDone.message),
                  h('div', { style: { marginTop: '8px' } }, fmt(t('exerciseReward'), { coins: exerciseDone.coins })),
                  h('div', { style: { marginTop: '8px' } }, h('button', { type: 'button', className: 'wd-btn wd-btn-sm', onClick: () => startExercise(exerciseDone.plan.id) }, t('exerciseAgain'))),
                ) : null,
                plans.length ? plans.map((p) => {
                  const totalSec = Array.isArray(p.moves) ? p.moves.reduce((a, m) => a + (Number(m.seconds) || 0), 0) : 0;
                  return h('div', { key: p.id, className: 'wd-plan-row' },
                    h('div', { style: { minWidth: '0', flex: '1' } },
                      h('b', null, (p.emoji || '🐳') + ' ' + (p.title || '')),
                      h('span', null, (p.subtitle || '') + (Array.isArray(p.moves) && p.moves.length ? ' · ' + p.moves.map((m) => m.title).join(' / ') : '') + ' · ' + fmtMMSS(totalSec)),
                    ),
                    h('button', { type: 'button', className: 'wd-btn wd-btn-sm', disabled: playLoading, onClick: () => startExercise(p.id) }, t('exerciseStart')),
                  );
                }) : h('div', { className: 'wd-empty' }, t('loadFailed')),
              );
            }
          } else if (quiz && quiz.finished) {
            left = h('div', { className: 'wd-quiz-paper' },
              h('div', { className: 'wd-section-kicker' }, t('playTabQuiz')),
              h('h3', { className: 'wd-panel-title' }, t('quizDoneTitle')),
              h('div', { className: 'wd-quiz-score' }, fmt(t('quizFinalScore'), { score: quiz.score ?? 0, total: quiz.total ?? 5 })),
              quiz.finalRemark ? h('div', { className: 'wd-quiz-feedback ' + (quizFeedback && quizFeedback.kind === 'good' ? 'good' : (quizFeedback && quizFeedback.kind === 'bad' ? 'bad' : '')) }, quiz.finalRemark) : null,
              h('div', { style: { marginTop: '16px' } }, h('button', { type: 'button', className: 'wd-btn', onClick: startQuiz, disabled: quizBusy }, t('quizAgain'))),
            );
          } else if (quiz) {
            const qIdx = quiz.index || 0;
            const qTotal = quiz.total || 5;
            left = h('div', { className: 'wd-quiz-paper' },
              h('div', { className: 'wd-panel-head' },
                h('span', { className: 'wd-chip' }, fmt(t('quizQuestion'), { i: qIdx + 1, n: qTotal })),
                h('span', { className: 'wd-chip wd-chip-good' }, fmt(t('quizScore'), { n: quiz.score || 0 })),
              ),
              h('div', { className: 'wd-quiz-progress' }, h('i', { style: { width: Math.round((qIdx / qTotal) * 100) + '%' } })),
              h('div', { className: 'wd-screen-label' }, t('playTabQuiz')),
              h('div', { className: 'wd-quiz-meaning' }, quiz.meaning || ''),
              quiz.hint ? h('div', { className: 'wd-quiz-hint' }, fmt(t('quizHint'), { hint: quiz.hint })) : null,
              h('form', { className: 'wd-form-row', style: { marginTop: '16px' }, onSubmit: submitQuiz },
                h('input', { className: 'wd-input', type: 'text', value: quizInput, maxLength: 40, placeholder: t('quizAnswerPlaceholder'), 'aria-label': t('quizAnswerPlaceholder'), onChange: (e) => setQuizInput(e.target.value), disabled: quizBusy }),
                h('button', { type: 'submit', className: 'wd-btn', disabled: quizBusy || !quizInput.trim() }, quizBusy ? t('quizSending') : t('quizSubmit')),
              ),
              quizFeedback ? h('div', { className: 'wd-quiz-feedback ' + (quizFeedback.kind === 'good' || quizFeedback.kind === 'bad' ? quizFeedback.kind : ''), role: 'status' }, quizFeedback.text) : null,
            );
          } else {
            left = h('div', { className: 'wd-quiz-paper' },
              h('div', { className: 'wd-section-kicker' }, t('playTabQuiz')),
              h('h3', { className: 'wd-panel-title' }, t('playTabQuiz')),
              h('p', { className: 'wd-panel-hint', style: { marginTop: '8px' } }, t('quizStartHint')),
              h('div', { style: { marginTop: '16px' } },
                h('button', { type: 'button', className: 'wd-btn', onClick: startQuiz, disabled: quizBusy }, quizBusy ? h(React.Fragment, null, h('span', { className: 'wd-spinner', 'aria-hidden': true }), t('quizSending')) : t('quizStart')),
              ),
            );
          }
          const right = h('section', { className: 'wd-panel' },
            h('div', { className: 'wd-panel-head' },
              h('h3', { className: 'wd-panel-title', style: { fontSize: '21px' } }, t('playStatsTitle')),
              h('span', { className: 'wd-chip wd-chip-coral' }, coins != null ? fmt(t('playCoins'), { n: coins }) : '—'),
            ),
            h('p', { className: 'wd-panel-hint', style: { marginTop: '6px', lineHeight: 1.9 } }, fmt(t('playStatExercise'), { n: stats.exercisesCompleted ?? 0 })),
            h('p', { className: 'wd-panel-hint' }, fmt(t('playStatQuiz'), { correct: stats.quizCorrect ?? 0, total: stats.quizTotal ?? 0 })),
            h('hr', { className: 'wd-divider' }),
            h('p', { className: 'wd-small wd-muted' }, t('playDrawNote')),
            h('div', { style: { marginTop: '8px' } }, h('button', { type: 'button', className: 'wd-link-btn', onClick: () => openHub('play'), disabled: !!hubBusy }, t('openDesk'))),
          );
          return h(React.Fragment, null, subTabs, h('div', { className: 'wd-two-col' }, left, right));
        }

        function renderDiaryView() {
          if (diaryLoading && !diaryEntries) return renderTabLoading();
          if (diaryError && !diaryEntries) return renderTabError(loadDiaryData);
          const entries = Array.isArray(diaryEntries) ? diaryEntries : [];
          const sub = h('div', { className: 'wd-subtabs', style: { marginBottom: '18px' } },
            h('button', { type: 'button', className: 'wd-btn wd-btn-sm', disabled: diaryBusy === 'write', onClick: writeDiary }, diaryBusy === 'write' ? h(React.Fragment, null, h('span', { className: 'wd-spinner', 'aria-hidden': true }), t('diaryWriting')) : t('diaryWrite')),
          );
          const tabs = h('div', { className: 'wd-subtabs', role: 'tablist', 'aria-label': t('tabDiary') },
            [['log', 'diarySubLog'], ['weekly', 'diarySubWeekly'], ['growth', 'diarySubGrowth']].map(([id, key]) => h('button', { key: id, type: 'button', className: 'wd-subtab' + (diarySub === id ? ' wd-on' : ''), 'aria-pressed': diarySub === id ? 'true' : 'false', onClick: () => setDiarySub(id) }, t(key))),
          );
          if (diarySub === 'log') {
            const sel = diarySelected;
            const paras = sel ? String(sel.text || '').split(/\n+/).map((x) => x.trim()).filter(Boolean) : [];
            const left = h('section', { className: 'wd-panel' },
              h('h3', { className: 'wd-panel-title', style: { fontSize: '20px' } }, t('diaryEntriesTitle')),
              entries.length ? h('div', { className: 'wd-entry-list' }, entries.map((e) => h('button', {
                key: e.date, type: 'button', className: 'wd-entry-btn' + (sel && sel.date === e.date ? ' wd-on' : ''), 'aria-pressed': sel && sel.date === e.date ? 'true' : 'false', onClick: () => setDiarySelected(e),
              },
                h('span', { className: 'wd-entry-title' }, e.title || t('diaryFallbackTitle')),
                h('time', null, (e.date || '') + (e.mood ? ' · ' + e.mood : '')),
              ))) : h('div', { className: 'wd-empty' }, t('diaryEmptyList')),
              h('hr', { className: 'wd-divider' }),
              h('form', { onSubmit: recallDiary },
                h('div', { className: 'wd-form-row', style: { marginTop: '0' } },
                  h('input', { className: 'wd-input wd-input-sm', type: 'search', value: diaryRecallInput, maxLength: 50, placeholder: t('diarySearchPlaceholder'), 'aria-label': t('diarySearchPlaceholder'), onChange: (e) => setDiaryRecallInput(e.target.value) }),
                  h('button', { type: 'submit', className: 'wd-btn wd-btn-sm', disabled: diaryBusy === 'recall' }, diaryBusy === 'recall' ? t('diarySearching') : t('diarySearch')),
                ),
              ),
              diaryRecall ? (diaryRecall.entries.length ? h('div', { className: 'wd-entry-list', style: { marginTop: '8px' } }, diaryRecall.entries.map((e) => h('button', { key: e.date, type: 'button', className: 'wd-entry-btn', onClick: () => setDiarySelected(e) },
                h('span', { className: 'wd-entry-title' }, e.title || t('diaryFallbackTitle')),
                h('time', null, (e.date || '') + (e.mood ? ' · ' + e.mood : '')),
              ))) : h('div', { className: 'wd-empty' }, t('diaryRecallEmpty'))) : null,
            );
            const right = sel ? h('article', { className: 'wd-diary-paper wd-diary-full' },
              h('div', { className: 'wd-diary-date' }, fmt(t('diaryMoodMeta'), { date: sel.date || '', weekday: sel.weekday || '', mood: sel.mood || t('sourceJing') })),
              h('h3', { className: 'wd-diary-title' }, fmt(t('diaryEntryTitle'), { title: sel.title || t('diaryFallbackTitle') })),
              h('div', { className: 'wd-diary-body' }, paras.length ? paras.map((p, i) => h('p', { key: i }, p)) : h('p', { className: 'wd-muted' }, t('diaryEmpty'))),
            ) : h('div', { className: 'wd-diary-paper wd-diary-full' }, h('div', { className: 'wd-diary-date' }, t('diaryEntriesTitle')), h('div', { className: 'wd-empty' }, t('diaryEmptyList')));
            return h(React.Fragment, null, sub, tabs, h('div', { className: 'wd-diary-layout' }, left, right));
          }
          if (diarySub === 'weekly') {
            return h(React.Fragment, null, sub, tabs,
              h('section', { className: 'wd-panel' },
                h('div', { className: 'wd-panel-head' },
                  h('div', null, h('div', { className: 'wd-section-kicker' }, t('headDiaryEyebrow')), h('h3', { className: 'wd-panel-title' }, weekly && weekly.title ? weekly.title : t('diaryWeeklyTitleFallback'))),
                  h('div', { style: { display: 'flex', gap: '8px', flexWrap: 'wrap' } },
                    h('button', { type: 'button', className: 'wd-btn wd-btn-sm', disabled: weeklyBusy, onClick: () => loadWeekly(false) }, weeklyBusy ? h(React.Fragment, null, h('span', { className: 'wd-spinner', 'aria-hidden': true }), t('diaryWeeklyBusy')) : t('diaryWeeklyBtn')),
                    h('button', { type: 'button', className: 'wd-btn wd-btn-ghost wd-btn-sm', disabled: diaryBusy === 'reflect', onClick: reflectGrowth }, diaryBusy === 'reflect' ? t('diaryReflecting') : t('diaryReflect')),
                  ),
                ),
                h('p', { className: 'wd-panel-hint' }, t('diaryWeeklyHint')),
                weeklyBusy ? h('div', { className: 'wd-tab-loading', role: 'status' }, h('span', { className: 'wd-spinner-dark', 'aria-hidden': true }), t('diaryWeeklyBusy'))
                  : weekly ? h('div', { className: 'wd-diary-paper', style: { marginTop: '14px' } }, h('div', { className: 'wd-md' }, markdownToNodes(weekly.markdown || '', 'weekly')))
                  : h('div', { className: 'wd-empty' }, t('diaryWeeklyHint')),
              ),
            );
          }
          const gr = growth || {};
          const prefs = Array.isArray(gr.preferences) ? gr.preferences.slice().reverse() : [];
          const skills = Array.isArray(gr.skills) ? gr.skills.slice().reverse() : [];
          const refs = Array.isArray(gr.reflections) ? gr.reflections.slice().reverse().slice(0, 5) : [];
          const left = h('div', { className: 'wd-stack-col' },
            h('section', { className: 'wd-panel' },
              h('h3', { className: 'wd-panel-title', style: { fontSize: '20px' } }, t('growthPrefsTitle')),
              h('form', { onSubmit: addPreference },
                h('div', { className: 'wd-form-row' },
                  h('input', { className: 'wd-input wd-input-sm', type: 'text', value: prefText, maxLength: 120, placeholder: t('growthPrefPlaceholder'), 'aria-label': t('growthPrefPlaceholder'), onChange: (e) => setPrefText(e.target.value) }),
                  h('select', { className: 'wd-select', value: prefCategory, onChange: (e) => setPrefCategory(e.target.value), 'aria-label': t('growthPrefsTitle') },
                    h('option', { value: 'preference' }, t('growthPrefCategoryPreference')),
                    h('option', { value: 'boundary' }, t('growthPrefCategoryBoundary')),
                    h('option', { value: 'style' }, t('growthPrefCategoryStyle')),
                  ),
                  h('button', { type: 'submit', className: 'wd-btn wd-btn-sm', disabled: diaryBusy === 'pref' || !prefText.trim() }, t('growthPrefAdd')),
                ),
              ),
              prefs.length ? h('div', { style: { marginTop: '8px' } }, prefs.map((p) => h('div', { key: p.id, className: 'wd-growth-item' },
                h('div', { style: { minWidth: '0', flex: '1' } },
                  h('p', null, '“' + (p.text || '') + '”'),
                  h('div', { className: 'wd-growth-meta' }, (p.category || '') + (p.source ? ' · ' + p.source : '')),
                ),
                h('button', { type: 'button', className: 'wd-btn wd-btn-ghost wd-btn-sm', disabled: diaryBusy === 'prefdel', onClick: () => deletePreference(p.id) }, t('growthPrefDelete')),
              ))) : h('div', { className: 'wd-empty' }, t('growthPrefsEmpty')),
            ),
            h('section', { className: 'wd-panel' },
              h('h3', { className: 'wd-panel-title', style: { fontSize: '20px' } }, t('growthSkillsTitle')),
              h('form', { className: 'wd-mini-form', onSubmit: addSkill },
                h('input', { className: 'wd-input wd-input-sm', type: 'text', value: skillTitle, maxLength: 60, placeholder: t('growthSkillTitlePlaceholder'), 'aria-label': t('growthSkillTitlePlaceholder'), onChange: (e) => setSkillTitle(e.target.value) }),
                h('textarea', { className: 'wd-textarea', rows: 3, value: skillSteps, placeholder: t('growthSkillStepsPlaceholder'), 'aria-label': t('growthSkillStepsPlaceholder'), onChange: (e) => setSkillSteps(e.target.value) }),
                h('div', null, h('button', { type: 'submit', className: 'wd-btn wd-btn-sm', disabled: diaryBusy === 'skill' }, t('growthSkillAdd'))),
              ),
              skills.length ? h('div', { style: { marginTop: '8px' } }, skills.map((sk) => h('div', { key: sk.id, className: 'wd-skill-card' },
                h('b', null, sk.title || ''),
                h('div', { className: 'wd-growth-meta' }, (Array.isArray(sk.tags) && sk.tags.length ? sk.tags.join(' · ') + ' · ' : '') + fmt(t('growthSkillsUses'), { n: sk.uses || 1 })),
                Array.isArray(sk.steps) && sk.steps.length ? h('ol', null, sk.steps.map((st, i) => h('li', { key: i }, st))) : null,
              ))) : h('div', { className: 'wd-empty' }, t('growthSkillsEmpty')),
            ),
          );
          const right = h('section', { className: 'wd-panel' },
            h('div', { className: 'wd-panel-head' },
              h('h3', { className: 'wd-panel-title', style: { fontSize: '20px' } }, t('growthReflectionsTitle')),
              h('button', { type: 'button', className: 'wd-btn wd-btn-ghost wd-btn-sm', disabled: diaryBusy === 'reflect', onClick: reflectGrowth }, diaryBusy === 'reflect' ? t('diaryReflecting') : t('diaryReflect')),
            ),
            refs.length ? refs.map((r) => h('div', { key: r.id, className: 'wd-skill-card' },
              h('b', null, (r.date || '') + ' · ' + (r.period === 'weekly' ? t('growthReflectPeriodWeekly') : t('growthReflectPeriodDaily'))),
              h('p', null, r.text || ''),
            )) : h('div', { className: 'wd-empty' }, t('growthReflectionsEmpty')),
          );
          return h(React.Fragment, null, sub, tabs, h('div', { className: 'wd-growth-grid' }, left, right));
        }

        function renderRoomView() {
          if (roomLoading && !room) return renderTabLoading();
          if (roomError && !room) return renderTabError(loadRoomData);
          const st = room || {};
          const mood = Math.max(0, Math.min(100, Number(st.mood) || 0));
          const items = Array.isArray(st.items) ? st.items : [];
          const equipped = Array.isArray(st.equipped) ? st.equipped : [];
          const recent = Array.isArray(st.recent) ? st.recent.slice().reverse().slice(0, 6) : [];
          const roomAnim = mood >= 65 ? 'giggle' : (mood >= 45 ? 'idle_breathe' : 'sleepy');
          const left = h('div', { className: 'wd-stack-col' },
            h('div', { className: 'wd-room-stage' },
              h('div', { className: 'wd-room-top' },
                h('span', { className: 'wd-chip' }, fmt(t('roomLevel'), { n: st.level ?? 1 })),
                h('span', { className: 'wd-chip wd-chip-coral' }, fmt(t('roomCoins'), { n: st.coins ?? 0 })),
              ),
              h(PetStage, { key: roomAnim, anim: roomAnim, title: t('tabRoom'), className: 'wd-room-pet' }),
              h('div', { className: 'wd-room-badge' },
                h('b', null, (st.moodLabel || t('moodDefault')) + ' · ' + fmt(t('roomAffinityLabel'), { n: st.affinity ?? 0 })),
                fmt(t('roomBadge'), { mood: st.moodLabel || t('unknown'), affinity: st.affinity ?? 0, equipped: equipped.length }),
              ),
            ),
            h('section', { className: 'wd-panel' },
              h('div', { className: 'wd-room-actions' },
                h('button', { type: 'button', className: 'wd-btn wd-btn-sm', disabled: !!roomBusy, onClick: () => roomAction('pet', {}, t('roomSayPet')) }, t('roomPet')),
                h('button', { type: 'button', className: 'wd-btn wd-btn-sm', disabled: !!roomBusy, onClick: () => roomAction('feed', {}, t('roomSayFeed')) }, t('roomFeed')),
                h('button', { type: 'button', className: 'wd-btn wd-btn-sm', disabled: !!roomBusy || !st.canCheckin, onClick: () => roomAction('checkin', {}, t('roomSayCheckin')) }, st.canCheckin ? t('roomCheckin') : fmt(t('roomCheckedIn'), { n: st.streak ?? 0 })),
              ),
              h('div', { className: 'wd-bar-row' },
                h('b', null, enMode ? 'Mood' : '心情'),
                h('span', { className: 'wd-bar' }, h('i', { style: { width: mood + '%' } })),
                h('span', null, fmt(t('roomMoodLabel'), { mood: st.moodLabel || t('unknown'), value: st.mood ?? 0 }).replace((enMode ? 'Mood: ' : '心情：'), '')),
              ),
              h('div', { className: 'wd-bar-row' },
                h('b', null, enMode ? 'Growth' : '成长'),
                h('span', { className: 'wd-bar exp' }, h('i', { style: { width: Math.round((Number(st.progress) || 0) * 100) + '%' } })),
                h('span', null, fmt(t('roomExpLabel'), { exp: st.levelExp ?? 0, next: st.nextLevelExp ?? 0 })),
              ),
            ),
          );
          const right = h('div', { className: 'wd-stack-col' },
            h('section', { className: 'wd-panel' },
              h('div', { className: 'wd-panel-head' },
                h('div', null,
                  h('div', { className: 'wd-section-kicker' }, t('headRoomEyebrow')),
                  h('h3', { className: 'wd-panel-title', style: { fontSize: '21px' } }, t('roomShopTitle')),
                ),
                h('span', { className: 'wd-chip wd-chip-coral' }, fmt(t('roomCoins'), { n: st.coins ?? 0 })),
              ),
              items.length ? h('div', { className: 'wd-shop-list' }, items.map((it) => {
                const owned = !!it.owned;
                const canBuy = (Number(st.coins) || 0) >= (Number(it.price) || 0);
                return h('div', { key: it.id, className: 'wd-shop-item' },
                  h('div', { style: { minWidth: '0', flex: '1' } },
                    h('b', null, it.name || '', owned ? h('span', { className: 'wd-shop-owned' }, t('roomOwned')) : null),
                    h('div', { className: 'wd-shop-desc' }, it.desc || ''),
                  ),
                  owned ? h('button', { type: 'button', className: 'wd-btn wd-btn-sm' + (it.equipped ? ' wd-btn-ghost' : ''), disabled: !!roomBusy, onClick: () => roomAction('toggle_item', { item: it.id }, it.equipped ? t('roomUnequipped') : t('roomEquipped')) }, it.equipped ? t('roomUnequip') : t('roomEquip'))
                    : h('button', { type: 'button', className: 'wd-btn wd-btn-sm' + (canBuy ? '' : ' wd-btn-ghost'), disabled: !!roomBusy || !canBuy, title: canBuy ? '' : t('roomNotEnough'), onClick: () => roomAction('buy', { item: it.id }, t('roomBought')) }, fmt(t('roomBuy'), { price: it.price })),
                );
              })) : h('div', { className: 'wd-empty' }, t('roomShopEmpty')),
            ),
            h('section', { className: 'wd-panel' },
              h('h3', { className: 'wd-panel-title', style: { fontSize: '21px' } }, t('roomRecentTitle')),
              recent.length ? h('div', { style: { marginTop: '6px' } }, recent.map((r, i) => h('div', { key: i, className: 'wd-room-recent-item' }, h('time', null, clockText(r.at)), h('div', null, r.text || '')))) : h('div', { className: 'wd-empty' }, t('roomRecentEmpty')),
            ),
          );
          return h('div', { className: 'wd-two-col' }, left, right);
        }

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

          const todayView = h(React.Fragment, null, hero, switchPanel, statusStrip, overviewGrid);
          let mainView = todayView;
          if (tab === 'activity') mainView = renderActivityView();
          else if (tab === 'screen') mainView = renderScreenView();
          else if (tab === 'modes') mainView = renderModesView();
          else if (tab === 'play') mainView = renderPlayView();
          else if (tab === 'diary') mainView = renderDiaryView();
          else if (tab === 'room') mainView = renderRoomView();
          content = h(React.Fragment, null,
            tabsBar,
            error && h('div', { className: 'wd-notice wd-notice-warn', role: 'status' }, t('offlineBody')),
            mainView,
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
