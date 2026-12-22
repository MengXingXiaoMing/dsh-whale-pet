# 鲸鲸 · dsh-whale-pet

> 一只住在 [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness) 里的蓝发鲸鱼女仆桌宠：真实 3D 抽帧动画、会陪你写代码、记日记、有一个电子小房间，也能装进手机里。

[![DeepSeek Harness plugin](https://img.shields.io/badge/DSH%20plugin-0.2.2--rc.3%20~%200.3.x-245b7a)](https://github.com/MengXingXiaoMing/dsh-whale-pet/releases)
![license](https://img.shields.io/badge/license-MIT-5b8c7b)

**当前版本：1.1.0** · 已验证宿主：DSH **0.3.0-rc.4**（`engines.dsh: >=0.2.2-rc.3 <0.4.0-0`）· Node.js ≥ 20 · Python 3.10–3.13

![鲸鲸 icon](assets/store/icon-512.png)

## 安装

**方式一：插件市场 / DSH 插件管理器**

在 DSH 的插件市场搜索 **鲸鲸** / `dsh-whale-pet`，或使用：

```bash
dsh plugin add dsh-whale-pet
```

> 刚发布的版本如果市场/npm 暂时取不到最新版，可直接从 GitHub Release 安装：
> `dsh plugin add https://github.com/MengXingXiaoMing/dsh-whale-pet/releases/download/v1.1.0/dsh-whale-pet-1.1.0.tgz`

**方式二：从 GitHub Release 的预构建包安装**（不需要本地编译，也没有 npm 依赖）

**方式三：让 DSH 帮你装**：把这个仓库地址发给它，或让它读取 `docs/DETAIL.md` 中的自检说明。

安装本身 **不执行任何 npm 安装脚本**，不需要管理员权限，不会改写系统 Python。

## 首次运行

第一次加载后，鲸鲸会在后台自动做**自检 → 安装**（约几分钟，取决于网络）：

1. 检查 Node / DSH 兼容范围 / Python 3.10–3.13 / 磁盘剩余空间 / 内存 / 网络；
2. 在用户数据目录创建隔离的 Python 虚拟环境，只安装官方 PyPI 的预编译 wheel；
3. 从 GitHub Release 下载动画素材包（约 500 MB），校验大小与固定 SHA-256 后才解压；
4. 逐项验证模块与 69 条动画轨 / 7903 帧，通过后才启动桌宠；
5. 任何必需条件不满足都会**停下并说明原因**，不会硬装；已安装的旧版本保持可用。

安装期间可以对鲸鲸说“用 `whale_selfcheck` 看下安装进度”或“自检一下”。也可以在该插件包目录打开终端：

```bash
node installer/cli.mjs doctor      # 只检查，不改任何东西
node installer/cli.mjs status      # 看安装进度/是否就绪
node installer/cli.mjs install     # 手动安装核心环境 + 动画素材包
node installer/cli.mjs install --with-voice   # 另装可选本地语音识别扩展
node installer/cli.mjs rollback    # 更新出问题时回滚到上一版环境/素材
node installer/cli.mjs config-info # 查看所有依赖来源链接
```

就绪后打开 **鲸鲸的小书桌**：<http://127.0.0.1:8793/hub/>

## 功能

- 🐋 **桌面鲸鲸**：69 轨 / 7903 帧真实动画，跟随 DSH 思考、工具调用、写作、等待、成功、出错切换；空闲时自己玩耍、打瞌睡。
- 📓 **小书桌 Hub**：`/hub/` 今天/她的动静/同桌鲸鲸/模式/一起玩/日记周报/小屋/创作工坊/口袋鲸鲸，一页一个小世界；还有 OBS 透明挂件 `/hub/overlay.html`。
- 🗂️ **她的动静账本**：小书桌「她的动静」页实时显示她此刻在忙什么、屏幕与值班员近况，并按时间记下她主动说的每句话、冒过的泡、朗读文本、聊天回复、提醒事件与生活操作；没播报的提醒会写明原因（冷却/安静模式/忙碌/隐藏等）。真正主动说的话同时写入对话历史（桌面聊天窗口可见并自动刷新）和独立回忆；手机「口袋鲸鲸 → 聊聊」也会同步。记录保存在本机 `runtime/activity/`（SQLite + 每日文本日志），自动过滤密钥字段与图片数据，不存原始截图/音频，保留最近 45 天；记录过多时先清理最旧的小气泡/朗读留痕，不挤掉主动消息与聊天。
- 🎮 **一起玩**：一起动一动（完成奖励小鱼干）、你画我猜、英语角。
- 🌙 **鲸鲸模式**：日常 / 专注 / 厨房 / 电影 / 睡前 / 看家，计时器与贴心提醒（只提醒，不自动操作家电）。
- 🎬 **陪看 / 会议小记**：纯本地规则整理环境语音片段 + 手动要点为 Markdown。
- 📖 **日记 / 周报 / 回忆**：每晚 22:30 自动写第一人称日记，周报可打印，可按关键词回忆。
- 🌱 **无训练成长**：偏好约定写入长期记忆、成功流程固化成技能卡、写日/周反思（**不做模型自训练**）。
- 🎨 **创作工坊**：真实帧生成表情包 PNG/GIF、四格小漫画、鲸鲸电台 MP3。
- 🏠 **鲸鲸的小屋**：签到、投喂、摸摸、10 件小家具，桌面和手机同一份数据。
- 📱 **口袋鲸鲸 PWA**：手机浏览器可安装到主屏幕；**配对码填一次就记在这台手机上，下次打开自动连接**（断网/电脑离线时自动重试），不再使用时到页面右上角「⚙ 设置 → 移除本机配对记录」里清除即可，家里电脑的配对不受影响。远程中转默认关闭，需要你自己部署 HTTPS 中转（仓库带 `remote/pocket_relay.mjs`，部署步骤见 [`remote/README.md`](remote/README.md)）。
- 🖥️ **屏幕共视 / 语音聊天 / 眼睛耳朵**：默认关闭，可在小书桌或配置里自行开启；屏幕共视遇到登录/支付/密码窗口自动跳过、不存截图原图。
- 🌙 **主动交互总开关 + 夜间自动安静**：睡前可在桌宠/托盘右键、小书桌「今天」或手机「口袋鲸鲸 → 设置 → 睡前安静」关闭主动说话/冒泡（值班员、模式/计时器、感官搭话全部静音）；你直接找她仍会正常回应，开关跨重启记住。还有独立的「夜间自动安静」（默认 23:00–07:30）：总开关开着到点也会自动静音、到点自动恢复，不用每天记着关。
- 🔔 **DSH 任务完成语音播报（可开关）**：主 DSH 会话里的任务跑完（默认耗时 ≥12 秒）后，鲸鲸会用语音说一句，例如“刚才那个任务忙了 1 分 20 秒，已经完成啦～”。这是独立于「自动朗读」的开关：开启时即使自动朗读关着也会朗读这一条，关闭时只冒泡不朗读；仍遵守「主动交互」总开关和「夜间自动安静」。可在小书桌「今天」卡片、桌宠/托盘右键或手机「口袋鲸鲸 → 设置 → 睡前安静 · 提醒与声音」单独开关，状态跨重启记住。
- 🎙️ **语音输入 / 常驻唤醒「欧鲸鲸」**：说「欧鲸鲸」即可唤醒并多轮对话；转写自动补逗号、问号和句号；说话后多等一会儿再转文字，允许思考停顿（停在“然后/因为…”会自动接着听并合并成一句）；她提问或以问句结尾等你回复时都会自动继续开麦，给 60 秒思考时间，只有你真正开口并说完才转成回答，一直没说话就安静回到待命。

## 依赖与来源（自检式安装）

完整清单在 [`installer/dependencies.json`](installer/dependencies.json)。核心 Python 依赖全部来自官方 PyPI 的预编译 wheel：

| 包 | 用途 | 上游 / 来源 |
|---|---|---|
| PyQt6 | 桌面窗口、托盘、语音播放 | <https://pypi.org/project/PyQt6/> |
| Pillow | 动画帧、表情包、小漫画、截图 | <https://github.com/python-pillow/Pillow> |
| requests | HTTP 客户端 | <https://github.com/psf/requests> |
| numpy | 图像与信号处理 | <https://github.com/numpy/numpy> |
| PyYAML | 配置读取 | <https://github.com/yaml/pyyaml> |
| edge-tts | 电台与中文朗读 | <https://github.com/rany2/edge-tts> |

可选语音扩展（`--with-voice`）：[faster-whisper](https://github.com/SYSTRAN/faster-whisper)（首次识别时上游会从 [Hugging Face](https://huggingface.co/Systran/faster-whisper-small) 下载模型权重，不随插件分发）、[onnxruntime](https://github.com/microsoft/onnxruntime)、[pypinyin](https://github.com/mozillazg/python-pinyin)。

动画素材包从本仓库 GitHub Release 下载并强制校验大小 + SHA-256；安装器拒绝路径穿越、链接/设备文件、异常大小与重复条目，不执行压缩包里的任何脚本。**安全边界与隐私说明见 [`docs/DETAIL.md`](docs/DETAIL.md)。**

## 数据、更新与回滚

- 用户数据默认在：
  - Windows：`%LOCALAPPDATA%\WhalePet`
  - macOS：`~/Library/Application Support/WhalePet`
  - Linux：`~/.local/share/whale-pet`
  - 可用环境变量 `WHALE_PET_HOME` 改路径。
- 插件代码在 `node_modules/dsh-whale-pet`（或市场缓存目录），与用户数据完全分离；插件目录里的 `runtime/` 和动画轨目录只是指向数据目录的链接。**更新/重装插件不会删除聊天记录、日记、小屋、小鱼干和配置。**
- 配置升级只补新默认项，改动前备份到 `backups/`；用户显式改过的值不会被覆盖。
- Python 依赖装在带时间戳的版本化 venv 里，新环境导入验证通过才切换；旧环境保留一版可用 `rollback` 切回；素材包替换前旧版放 `assets.prev`，校验失败不会动旧版。

## 关于可选的「本机集成」

Home Assistant、机器狗、LlamaFactory 模型工厂、瓦力 AI 是原作者电脑上的其它项目，**不随本插件分发、也不会自动安装**；没检测到对应项目时相关工具会如实报错，不影响桌宠、小书桌、小屋、日记、创作工坊和玩伴。屏幕共视与你画我猜需要你在自己的 DSH 视觉配置里提供可用的视觉模型；手机远程需要你自己部署 HTTPS 中转（`remote/pocket_relay.mjs` + 任意有证书的反向代理，详见 [`remote/README.md`](remote/README.md)）。

## 开发与验证

```bash
node installer/cli.mjs doctor --offline   # 本机自检
npm pack --dry-run                         # 查看实际打包文件清单
```

- 公开仓库只包含运行所需代码、干净默认配置与公开文档；不包含任何个人数据、本机路径、服务器地址、部署凭据、登录凭据、会话、缓存或账号密钥。手机远程中转由使用者自行部署。
- 本机完整测试套与发布校验脚本在开发仓库中；发布前已验证 `npm pack` 产物可在干净 DSH profile 中安装、首次自检安装并启动。
- 角色与动画素材版权归原作者所有，仅授权随本插件运行使用；代码以 MIT 许可发布，详见 [`LICENSE`](LICENSE) 与 [`assets/LICENSE.md`](assets/LICENSE.md)。

## 链接

- 仓库：<https://github.com/MengXingXiaoMing/dsh-whale-pet>
- 问题反馈：<https://github.com/MengXingXiaoMing/dsh-whale-pet/issues>
- 发布包：<https://github.com/MengXingXiaoMing/dsh-whale-pet/releases>
- DeepSeek Harness：<https://github.com/deepseek-ai/deepseek-harness>

---

*English summary: Jingjing is a 3D-animated whale-maid desktop companion for DeepSeek Harness, with a local companion hub, mini-games, modes, diary, growth notes, creator studio, a virtual room, and an optional mobile PWA. Install from the DSH plugin market or the release tarball. On first run, a zero-dependency self-check installer creates an isolated Python venv under your user data directory, installs prebuilt PyPI wheels only, downloads the animation asset pack from GitHub Releases with SHA-256 verification, and refuses to install when requirements are unmet. User data is stored outside the plugin package so updates never wipe it; rollback is supported.*
