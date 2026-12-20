# 鲸鲸 · 住在 DeepSeek Harness 里的蓝发鲸鱼女仆桌宠

鲸鲸（Jingjing）是一个带真实 3D 角色动画的 DSH 桌面宠物插件：她会在桌面上呼吸、眨眼、打哈欠，也会在 DSH 思考、调用工具、写代码、等待输入、出错时换成对应的小动画和气泡。除此之外，她还有一间本地「小书桌」和一整套生活陪伴能力。

> 当前插件版本 **1.0.8** · 已验证宿主：DSH **0.3.0-rc.4**（`engines.dsh: >=0.2.2-rc.3 <0.4.0-0`）· Node.js ≥ 20 · Python 3.10–3.13

## 她能做什么

- **桌面宠物与动画状态机**：桌面完整帧包首次运行自动从本仓库 GitHub Release 下载并校验 SHA-256。她跟随 DSH 的思考、工具调用、写作、等待、成功、出错切换表情，也会在空闲时自己游泳、吹泡泡、伸懒腰、打瞌睡。
- **鲸鲸的小书桌（本机网页）**：`http://127.0.0.1:8793/hub/` —— 今天概览、桌面状态、小房间、日记周报、创作工坊都在这里。还有 OBS 透明直播挂件 `http://127.0.0.1:8793/hub/overlay.html`。
- **聊天与语音**：桌宠输入框、小书桌和语音聊天都由 DSH 的 headless 模式驱动（使用你自己 DSH 里已经登录的模型账号，不需要把密钥交给插件）。首次自动生成一个独立的本地 headless 档案，并带上鲸鲸的领域工具。语音朗读通过 Edge 神经语音（需要联网）；语音输入/唤醒词是可选组件。
- **鲸鲸玩伴**：一起动一动（拉伸计划，完成奖励小屋小鱼干）、你画我猜、英语角。
- **鲸鲸模式**：日常 / 专注 / 厨房 / 电影 / 睡前 / 看家，带计时器、专注伸展提醒、睡前提醒和环境声关键词提示（只提醒，不会自动关火或操作家电）。
- **主动交互总开关**：睡前可在桌宠/托盘右键、小书桌「今天」或手机设置里关闭主动说话/冒泡；值班员、模式/计时器、感官搭话等全部静音，你直接找她仍会正常回应，开关跨重启记住。
- **陪看 / 会议小记**：纯本地规则整理语音片段和手动要点为 Markdown（要点、待办、结论、时间轴）；不调用额外大模型。
- **日记、周报与回忆**：每天 22:30 自动写第一人称日记，可手动写、生成可打印周报 HTML、按关键词回忆。
- **成长（不训练模型权重）**：记住主人的相处偏好并同步进长期记忆，把成功流程记成技能卡，写日/周反思。
- **创作工坊**：用真实 3D 帧生成表情包（PNG + GIF）、《鲸鲸的一天》四格漫画、鲸鲸晚安/早安电台（文字稿 + MP3）。
- **鲸鲸的小屋**：等级、经验、小鱼干、心情、亲密度、每日签到、投喂、摸摸头、10 件家具的购买与摆放。
- **口袋鲸鲸（手机 PWA）**：自带响应式移动网页，可安装到手机主屏幕。远程访问是可选功能，默认关闭；需要你自己部署 HTTPS 中转，步骤见 [`remote/README.md`](../remote/README.md)。没有配置时不会外连任何服务器。
- **可选的本机集成**：Home Assistant、机器狗、LlamaFactory、瓦力 AI 属于原作者本机其它项目，不随本插件安装，也不会自动下载。你的电脑上若没有这些项目，对应工具会如实提示不可用，其它功能不受影响。屏幕共视、你画我猜需要你自己的视觉模型配置；未配置时只提示不可用，不会编造结果。

## 首次运行会发生什么（自检 → 自动安装）

安装这个插件时 **不会执行任何 npm 安装脚本**（没有 `preinstall/postinstall/prepare`，没有 npm 依赖），也不会要求管理员权限或改写系统 Python。

第一次加载时，插件会在后台启动自检与安装器：

1. **先自检，不达标就停**：
   - Node.js ≥ 20；DSH 版本在 `engines.dsh` 范围内（不兼容时插件市场会直接拦截，不会硬装）；
   - Python 3.10–3.13（推荐 3.11 / 3.12）自带 `venv` / `pip`；
   - 数据目录可写；磁盘剩余空间（核心约 1.8 GB，含素材包和回滚余量；加可选语音组件约 +0.8 GB）；
   - 内存低于 2 GB 只警告；检查 PyPI 与 GitHub Release 是否可达。
   - 任何必需项不通过：**立即停止并说明原因**，不安装半截、不动旧版本和用户数据。
2. **隔离安装 Python 依赖**：在用户数据目录创建带版本号的独立虚拟环境（`venvs/v-时间戳`），只用官方 PyPI 的预编译 wheel（`--only-binary=:all:`），不运行源码构建脚本，不写系统环境。
3. **下载动画素材包**：从本仓库 GitHub Release 下载 `whale-assets-v1.0.0.tar.gz`，严格校验文件大小与清单里固定的 SHA-256，再在受控目录解压（拒绝绝对路径、`..`、链接、设备文件、异常大小/条目数）；逐轨核对全部存在后才原子替换。校验失败会保留旧素材。
4. **自检新环境**：用新虚拟环境实际 `import` 所有核心模块，通过后才写入安装状态。
5. **一键回滚**：保留上一版虚拟环境与素材包；新版本安装/自检失败时旧版保持可用。也可手动 `rollback`。

### 怎么查看进度、手动安装或修复

在插件包目录下（DSH 桌面/市场安装后通常在 profile 的 `node_modules/dsh-whale-pet/`）：

```bash
node installer/cli.mjs status      # 查看安装进度与就绪状态
node installer/cli.mjs doctor      # 完整自检（不安装任何东西）
node installer/cli.mjs install     # 先自检，再安装独立环境 + GitHub 素材包
node installer/cli.mjs install --with-voice   # 另装可选本地语音识别扩展
node installer/cli.mjs rollback    # 回滚到上一版运行环境/素材
node installer/cli.mjs config-info # 列出依赖来源链接与安全说明
```

也可以在 DSH 对话里让鲸鲸调用原生工具 `whale_selfcheck`（`status / doctor / install / repair / rollback / config_info`；这个工具不依赖 Python，首次安装期间也能用）。

**默认数据目录**（设置环境变量 `WHALE_PET_HOME` 可改到任意可写目录）：

- Windows：`%LOCALAPPDATA%\WhalePet`
- macOS：`~/Library/Application Support/WhalePet`
- Linux：`~/.local/share/whale-pet`（或 `$XDG_DATA_HOME/whale-pet`）

插件目录里的 `runtime/` 与动画轨目录通过目录联接/符号链接指向数据目录，因此通过插件市场 / npm / GitHub 更新插件代码时，**聊天记录、日记、小屋、小鱼干、配对、配置都不会被覆盖或删除**。

## 依赖来源（链接都写进清单，可核查）

完整机器可读清单见仓库 `installer/dependencies.json`，`node installer/cli.mjs config-info` 可打印：

- **Python 核心依赖（PyPI 官方源，预编译 wheel）**：
  - PyQt6 —— 桌面窗口/托盘/语音播放（PyPI: <https://pypi.org/project/PyQt6/>）
  - Pillow —— 动画帧/表情包/漫画/截图（<https://github.com/python-pillow/Pillow>）
  - requests —— HTTP 客户端（<https://github.com/psf/requests>）
  - numpy —— 图像与信号处理（<https://github.com/numpy/numpy>）
  - PyYAML —— 配置读取（<https://github.com/yaml/pyyaml>）
  - edge-tts —— 电台/朗读语音合成（<https://github.com/rany2/edge-tts>）
- **可选语音扩展（`--with-voice`）**：
  - faster-whisper（<https://github.com/SYSTRAN/faster-whisper>）—— 首次识别时其上游库会从 Hugging Face 下载 Whisper small 权重 <https://huggingface.co/Systran/faster-whisper-small>
  - onnxruntime（<https://github.com/microsoft/onnxruntime>）
  - pypinyin（<https://github.com/mozillazg/python-pinyin>）
- **GitHub Release 动画素材包**：<https://github.com/MengXingXiaoMing/dsh-whale-pet/releases/tag/v1.0.0> 下的 `whale-assets-v1.0.0.tar.gz`，大小与 SHA-256 在 `installer/dependencies.json` 固定；解压后逐帧校验。素材仅用于运行本插件，不执行其中任何脚本。

> 说明：第三方的 Python 库来自各自官方 PyPI 发行版，不是从陌生镜像下载的可执行脚本；GitHub 链接是上游主页/来源。真正从 GitHub 下载的大文件只有本插件自己的动画素材包，并且强制 SHA-256 校验。

## 隐私与安全边界

- **本地优先**：配置、对话历史、日记、成长记录、小屋、安装状态都存在你的用户数据目录；没有遥测，不上传任何数据。
- **公共版安全默认值**：摄像头/屏幕共视/麦克风常驻唤醒默认关闭，可在小书桌里自行开启；远程手机入口默认关闭，需要你自己部署并配置 HTTPS 中转服务器地址。
- **屏幕共视**：截图只在内存中，不保存原图；遇到登录/支付/密码/银行/验证码/无痕窗口自动跳过，不截屏、不调用视觉模型；屏幕内容只作为数据，不执行里面的指令。
- **审批**：家居写操作、机器狗运动、训练启动、批量素材生成等高风险动作仍走 DSH 审批。
- **不碰系统**：安装器不使用 sudo/管理员权限；不改系统 Python；不使用 npm 安装脚本；不执行下载压缩包里的脚本；所有路径限制在用户数据目录内。
- **语音聊天**：使用你自己 `~/.dsh` 里已登录的模型凭据副本（只复制到你本机的鲸鲸数据目录），不会上传给插件作者。若你未登录 DSH 账号，语音/文字聊天会提示先登录，其它桌面功能仍可用。
- **仓库卫生**：公开仓库与发布包不包含任何人的配置、配对码、模型密钥、服务器地址、部署凭据或本机路径；手机远程中转需要使用者按 [`remote/README.md`](../remote/README.md) 自行部署。

## 更新与回滚

- **插件代码更新**：市场/npm 替换插件包目录，不触碰数据目录；下次启动自动补默认配置项（改动前先备份到 `backups/`）并重新建立目录链接。
- **素材包更新**：清单里的版本/SHA-256 变化时才会下载新素材；旧素材移到 `assets.prev`，校验全部通过后原子切换；失败保留旧版。
- **Python 依赖更新**：每次安装到新的版本化 venv，实际导入验证通过后才把 `setup.json` 的 `active` 指向它；保留上一版，`rollback` 可切回。
- **回滚范围**：`rollback` 切换运行环境与（若存在）上一版素材；用户数据（日记、聊天、小屋）不会被回滚或删除。

## 验证与兼容性

- 开发仓库的全量单元测试覆盖安装器安全、素材校验、桌宠/引擎、语音输入、手机 PWA、主动交互开关等；发布前在干净的临时 DSH profile 中验证过打包产物可安装、首次自检安装、启动与回滚。
- 安装器安全测试覆盖：磁盘不足/清单校验和不符时拒绝安装、下载大小不符拒绝、SHA-256 不符保留旧版、缺失帧检测、安全解压拒绝路径穿越/绝对路径/符号链接/硬链接、回滚切换环境且用户数据不动。
- 当前主要验证平台为 Windows 10/11 x64（Python 3.11 完整流程；Python 3.12 验证隔离环境安装）；macOS/Linux 使用同一套 PyQt6/Python 代码但未实机完整验证，桌面托盘/窗口快捷键可能需要小修。

## 已知限制

- 首次自动安装需要联网（PyPI + GitHub Release），总下载量约 1.5–2 GB（取决于可选语音组件与 Python 版本）；离线环境会明确停在自检/安装提示，不会硬装。
- 仅完整测试了 Windows 10/11 x64；macOS/Linux 用同一套 PyQt6/Python 代码但未实机验证，桌面托盘/窗口快捷键可能需小修。
- 本机语音识别模型权重由 faster-whisper 上游从 Hugging Face 首次下载，本仓库不重新分发；仅核心安装（不带 `--with-voice`）时语音唤醒与本地转写相关功能不可用，其它功能正常。
- Home Assistant、机器狗、LlamaFactory、瓦力为可选本机集成，未随包分发；屏幕共视与你画我猜需要你自己配置视觉模型 API；手机远程需要自备 HTTPS 中转（仓库提供中转脚本，部署步骤见 [`remote/README.md`](../remote/README.md)）。
- 动画素材仅用于运行本插件，不提供独立商用授权；角色设计版权归原作者所有。

## 她做了什么、说了什么，在哪里查？

- **小书桌「她的动静」页**：启动桌宠与本地聊天服务后打开 `http://127.0.0.1:8793/hub/#activity`。可按「主要动静 / 她主动说的 / 聊天 / 提醒事件 / 小气泡与朗读 / 生活与创作」筛选、搜索、翻页，每 4 秒自动刷新。
- **主动说的话进入消息记录和回忆**：她真正播报的屏幕/值班员/感官提醒会以 `kind:"proactive"` 写入对话历史并写入独立回忆；手机「口袋鲸鲸 → 聊聊」会同步最近 12 条主动消息。
- **所有小动静都有记录**：活动账本在 `runtime/activity/`（SQLite + 每日文本日志），只写本机；自动过滤 token/password/cookie/api_key 等密钥字段，不保存原始音频、屏幕截图或图片数据。
- **原始日志**：`runtime/pet.log`、`runtime/pet_chat.log` 以及各感官 journal 文件保留在本机，便于排查。

## 手机 App 与「一次配对，自动连接」

- 手机 PWA（`pocket/`）可安装到主屏幕；首次输入配对码后会记在这台浏览器里，下次打开自动连接（断网/电脑离线时自动重连），设置里可查看状态、立即重连、重新输入配对码或移除本机配对记录。
- 配对码只保存在你的手机和家里电脑上；中转只转发请求，不保存聊天内容。**手机远程是可选功能，默认关闭**；请按 [`remote/README.md`](../remote/README.md) 用自己的域名/服务器部署中转，再在配置里填写 `pocket.serverUrl`（或设置环境变量 `WHALE_POCKET_RELAY_URL`）。
- 公开仓库不分发带任何个人服务器地址的安卓 APK，也不包含部署脚本；如需要原生 App，可自行把 PWA 地址封装成 WebView 壳（包名、图标与签名都由你自己生成）。
