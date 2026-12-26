# 鲸鲸 · dsh-whale-pet

> 一只住在 [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness) 里的蓝发鲸鱼女仆桌宠：真实 3D 抽帧动画、会陪你写代码、记日记、有一个电子小房间，也能装进手机里；还能接上你本机的 **LlamaFactory**，帮你做**大模型训练 / 微调 / 评测 / 导出 / 启动本地服务**，长任务有值班员盯着并在完成后语音/冒泡汇报。

[![DeepSeek Harness plugin](https://img.shields.io/badge/DSH%20plugin-0.2.2--rc.3%20~%200.3.x-245b7a)](https://github.com/MengXingXiaoMing/dsh-whale-pet/releases)
![license](https://img.shields.io/badge/license-MIT-5b8c7b)

**当前版本：1.4.0** · 已验证宿主：DSH **0.3.0-rc.4**（`engines.dsh: >=0.2.2-rc.3 <0.4.0-0`）· Node.js ≥ 20 · Python 3.10–3.13

![鲸鲸 icon](assets/store/icon-512.png)

## 可用功能展示

> 截图来自真实运行的界面与真实动画帧；为保护隐私，界面使用虚构演示数据（不含真实聊天、屏幕、账号或本机路径）。更多说明、可直接对她说的话与模型工厂动作见 [docs/SHOWCASE.md](docs/SHOWCASE.md)。

![鲸鲸的 3D 状态与情绪动画](docs/showcase/animations.jpg)

<table>
<tr>
<td width="58%"><img src="docs/showcase/hub-today.jpg" alt="鲸鲸的小书桌今天页：模式、三个安静/播报开关、日记与动静"></td>
<td width="42%"><img src="docs/showcase/pocket-showcase.jpg" alt="口袋鲸鲸手机端：今天页与提醒设置"></td>
</tr>
<tr>
<td align="center">小书桌「今天」：状态、模式、主动交互 / 夜间自动安静 / DSH 任务完成语音播报开关、日记与动静</td>
<td align="center">口袋鲸鲸 PWA：配对一次自动连接；手机里也能聊天、切模式、玩伴、小屋与提醒设置</td>
</tr>
</table>

**能做的事情一眼看：**

- 🐋 **桌面宠物 + 小书桌 + 手机 PWA**：69 轨真实 3D 动画跟随 DSH 状态，还能自己玩、记日记、逛小屋。
- 🐋 **DSH 左侧「鲸鲸小书桌」**：DSH 左边栏多一个鲸鲸图标入口，点开就是和网页版一样的「今天」页，还能在面板顶部直接切换 **她的动静 / 同桌鲸鲸 / 鲸鲸模式 / 一起玩 / 日记周报 / 鲸鲸小屋**——看账本、让她看屏幕答题、切模式/计时/做会议小记、一起动一动/英语角、写日记/搜回忆/周报/教约定、照顾小屋并买家具，不用每次都跳浏览器。
- 🧪 **大模型训练 / 微调 / 评测 / 导出**（可选本机 LlamaFactory 集成）：查环境、选/校验 YAML 配置、起训练或微调、盯进度、评测、导出权重、起本地 API / WebUI / WebChat，训练等长任务由值班员汇报；详见下文与 [docs/SHOWCASE.md](docs/SHOWCASE.md)。
- 🎙️ **语音陪伴与提醒**：语音唤醒「欧鲸鲸」、语音输入与朗读；DSH 任务完成可语音播报；「主动交互」总开关与「夜间自动安静」保护睡眠。
- 👀 **具身感官与生活陪伴**：摄像头（电脑 / 机器狗 / Home Assistant）是她的眼睛，麦克风是她的耳朵；专注/厨房/睡前/看家等模式、一起玩、陪看会议小记、成长记录、创作工坊。

## 安装

**方式一：插件市场 / DSH 插件管理器**

在 DSH 的插件市场搜索 **鲸鲸** / `dsh-whale-pet`，或使用：

```bash
dsh plugin add dsh-whale-pet
```

> 刚发布的版本如果市场/npm 暂时取不到最新版，可直接从 GitHub Release 安装：
> `dsh plugin add https://github.com/MengXingXiaoMing/dsh-whale-pet/releases/download/v1.4.0/dsh-whale-pet-1.4.0.tgz`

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
- 🐋 **小书桌里的其它房间（v1.4.0）**：顶部一排暖纸胶囊标签在面板内切换：**她的动静**（6 类筛选、搜索、加载更早记录、今日各分类计数）；**同桌鲸鲸**（此刻观察/她说的话/小建议、主动共视与主动搭话开关、让她看一眼屏幕、看着屏幕问答、看屏账本与最近屏幕片段，隐私/关闭时不显示旧摘要）；**鲸鲸模式**（日常/专注/厨房/电影/睡前/看家六张模式卡、专注倒计时与「再等10分钟」、小计时器增删/快捷 3/5/10 分钟、看家小报告、陪看/会议小记开始→记要点→结束整理→查看历史）；**一起玩**（一起动一动：真实 3D 鲸鲸带头按动作倒计时、暂停/跳过/结束、完成领小鱼干；英语角：看释义拼单词、即时对错反馈、进度/得分/再来一局；你画我猜仍可跳转完整书桌）；**日记周报**（写今天的日记、最近日记与完整正文、搜回忆、生成本周小报、周反思、新增/忘掉「她记住的约定」、教技能卡）；**鲸鲸小屋**（真实 3D 鲸鲸与心情/成长条、摸摸头/投喂/每日签到、10 件小家具的购买/摆出/收起、小屋动静）。全部走宿主同源白名单 RPC，只接受回环请求，不暴露配对码/任意本地接口；支持中英双语文案、键盘焦点与响应式布局。
- 🐋 **DSH 左侧「鲸鲸小书桌」**：在 DSH 左边栏（技能市场与 Maya 绑定工坊之间）点开 **鲸鲸小书桌**，主区域就是网页版小书桌的「今天」页原生复刻：**暖纸底色 + 深海蓝 + 珊瑚色点缀 + 宋体标题 + 浅蓝圆角舞台**；舞台里是会跟着 DSH 状态换动作的 3D 鲸鲸动画、她此刻的气泡与心情；右侧 `DEEP-SEA COMPANION` 文案、值班员/同桌屏幕/登录态三个小胶囊，以及「对鲸鲸说句话」输入框（Enter 发送，「说给她听」按钮、长任务等待计时与取消、回复/错误提示）。下方依次是 **主动交互 / 夜间自动安静 / DSH 任务完成语音播报** 三行真实开关、四栏状态条（当前模式/任务值班员/同桌屏幕/鲸鲸小屋）、双栏「鲸鲸今天的小日记」纸卡与「最近发生的小事」列表 + 四个圆角快捷入口（和鲸鲸玩一局/去鲸鲸的小屋/问问同桌鲸鲸/带她去手机里）；页尾还保留了显示/隐藏桌宠、刷新与「在浏览器打开完整小书桌」。面板是原生 React 页面（不嵌网页），用网页版同一套品牌视觉与中英双语；数据经 DSH 宿主同源路由读取本机桌宠服务（只接受回环请求），不会上传云端。桌面版点房间/日记/完整小书桌会用系统默认浏览器打开 Hub 对应页面并在页面内提示结果。
- 📓 **小书桌 Hub**：`/hub/` 今天/她的动静/同桌鲸鲸/模式/一起玩/日记周报/小屋/创作工坊/口袋鲸鲸，一页一个小世界；还有 OBS 透明挂件 `/hub/overlay.html`。**桌宠右键菜单最上方**与**系统托盘右键菜单**都可直接「打开鲸鲸的小书桌」，不用再让鲸鲸代开。
- 🗂️ **她的动静账本**：小书桌「她的动静」页实时显示她此刻在忙什么、屏幕与值班员近况，并按时间记下她主动说的每句话、冒过的泡、朗读文本、聊天回复、提醒事件与生活操作；没播报的提醒会写明原因（冷却/安静模式/忙碌/隐藏等）。真正主动说的话同时写入对话历史（桌面聊天窗口可见并自动刷新）和独立回忆；手机「口袋鲸鲸 → 聊聊」也会同步。记录保存在本机 `runtime/activity/`（SQLite + 每日文本日志），自动过滤密钥字段与图片数据，不存原始截图/音频，保留最近 45 天；记录过多时先清理最旧的小气泡/朗读留痕，不挤掉主动消息与聊天。
- 🎮 **一起玩**：一起动一动（完成奖励小鱼干）、你画我猜、英语角。
- 🌙 **鲸鲸模式**：日常 / 专注 / 厨房 / 电影 / 睡前 / 看家，计时器与贴心提醒（只提醒，不自动操作家电）。
- 🎬 **陪看 / 会议小记**：纯本地规则整理环境语音片段 + 手动要点为 Markdown。
- 📖 **日记 / 周报 / 回忆**：每晚 22:30 自动写第一人称日记，周报可打印，可按关键词回忆。
- 🧪 **模型工厂（可选本机 LlamaFactory 集成）**：查看训练环境、列出/校验示例配置、启动训练或微调、盯进度/停止、评测模型、导出权重、启动本地 API / WebUI / WebChat 或直接对话。训练、导出等高风险动作走 DSH 审批；长任务由值班员主动汇报。LlamaFactory 与模型权重不随本插件分发，配置方式见下文与 [docs/SHOWCASE.md](docs/SHOWCASE.md)。
- 🖥️ **帮你打开本机桌面软件（Windows）**：对小书桌或手机里的鲸鲸说“打开我的 Steam / 微信 / 浏览器 / 记事本…”，她会用随插件分发的 `open-windows-app` 辅助脚本解析程序路径、设置正确的工作目录、经常驻桌宠服务代为启动，并等待核实**真的出现可见窗口**后才回复已打开；若进程闪退、只弹错误窗口或没看到界面会如实说没打开，不编造“已在登录界面等你”。
- 🌱 **成长记录（不训练模型权重）**：偏好约定写入长期记忆、成功流程固化成技能卡、写日/周反思；这里的“成长”是记忆与习惯，模型训练/微调/评测/导出走上面的可选 LlamaFactory 集成，两者不是一回事。
- 🎨 **创作工坊**：真实帧生成表情包 PNG/GIF、四格小漫画、鲸鲸电台 MP3。
- 🏠 **鲸鲸的小屋**：签到、投喂、摸摸、10 件小家具，桌面和手机同一份数据。
- 📱 **口袋鲸鲸 PWA**：手机浏览器可安装到主屏幕；**配对码填一次就记在这台手机上，下次打开自动连接**（断网/电脑离线时自动重试），不再使用时到页面右上角「⚙ 设置 → 移除本机配对记录」里清除即可，家里电脑的配对不受影响。远程中转默认关闭，需要你自己部署 HTTPS 中转（仓库带 `remote/pocket_relay.mjs`，部署步骤见 [`remote/README.md`](remote/README.md)）。
- 🖥️ **屏幕共视 / 语音聊天 / 眼睛耳朵**：默认关闭，可在小书桌或配置里自行开启；屏幕共视遇到登录/支付/密码窗口自动跳过、不存截图原图。
- 🌙 **主动交互总开关 + 夜间自动安静**：睡前可在桌宠/托盘右键、小书桌「今天」或手机「口袋鲸鲸 → 设置 → 睡前安静」关闭主动说话/冒泡（值班员、模式/计时器、感官搭话全部静音）；你直接找她仍会正常回应，开关跨重启记住。还有独立的「夜间自动安静」（默认 23:00–07:30）：总开关开着到点也会自动静音、到点自动恢复，不用每天记着关。
- 🔔 **DSH 任务完成语音播报（可开关）**：主 DSH 会话里的任务跑完（默认耗时 ≥12 秒）后，鲸鲸会用语音说一句，例如“刚才那个任务忙了 1 分 20 秒，已经完成啦～”。这是独立于「自动朗读」的开关：开启时即使自动朗读关着也会朗读这一条，关闭时只冒泡不朗读；仍遵守「主动交互」总开关和「夜间自动安静」。可在小书桌「今天」卡片、桌宠/托盘右键或手机「口袋鲸鲸 → 设置 → 睡前安静 · 提醒与声音」单独开关，状态跨重启记住。
- 🎙️ **语音输入 / 常驻唤醒「欧鲸鲸」**：说「欧鲸鲸」即可唤醒并多轮对话；转写自动补逗号、问号和句号；说话后多等一会儿再转文字，允许思考停顿（停在“然后/因为…”会自动接着听并合并成一句）；她提问或以问句结尾等你回复时都会自动继续开麦，给 60 秒思考时间，只有你真正开口并说完才转成回答，一直没说话就安静回到待命。

## 模型工厂：训练 / 微调 / 评测 / 导出

如果你本机有 [LlamaFactory](https://github.com/hiyouga/LLaMA-Factory)（可选集成，不随插件分发），鲸鲸可以通过 `whale_llm_factory` 把大模型微调流程串起来。直接对她说人话即可，例如：

> “用 `whale_llm_factory` 看看训练环境准备得怎么样，再帮我找一个适合 LoRA 微调的示例配置，校验没问题就开始训练，跑完语音告诉我。”

| 动作 | 工具 action | 作用 |
|---|---|---|
| 环境探测 | `environment` | 检查本机训练 Python、PyTorch/CUDA/GPU 与 LlamaFactory / peft / transformers / trl 版本 |
| 配置示例 | `list_examples` | 按关键词列出本机 LlamaFactory 的 YAML 示例配置 |
| 校验配置 | `validate_config` | 启动前检查 YAML 能否解析及关键字段 |
| 训练 / 微调 | `train` | 调用本机 LlamaFactory 训练环境启动任务（真实占用 GPU/时间，需审批确认） |
| 查进度 / 停止 | `job_status` / `stop_job` | 读取运行状态、日志尾部或停止任务；值班员也会盯着长任务并汇报耗时/结果 |
| 评测 | `eval` | 按配置在本地评测模型 |
| 导出 | `export` | 导出训练好的权重（如合并 LoRA）为可部署模型 |
| 服务 / 对话 | `api` / `webui` / `webchat` / `chat` | 启动本地 API、WebUI、WebChat 服务，或按配置对话 |

接上你自己的 LlamaFactory：

1. 本机已经装好 LlamaFactory 源码与带训练依赖（PyTorch / CUDA / peft 等）的独立 Python 环境。
2. 用环境变量指定位置：`WHALE_LLAMAFACTORY_DIR`（源码目录）、`WHALE_LLAMA_PYTHON`（训练用 Python）；不设置时按默认工作区约定查找。
3. 配置必须是 LlamaFactory 目录内的 `.yaml` / `.yml` 文件；工具不会修改 LlamaFactory 源码，训练/导出等高风险动作需走 DSH 审批确认。
4. **模型权重、数据集和 LlamaFactory 本身都不随本插件分发**，也不会自动下载；没有安装时对应工具会如实提示不可用，不影响桌宠和其他功能。

完整流程示例、可复制的话术与截图见 [docs/SHOWCASE.md](docs/SHOWCASE.md)。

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

Home Assistant、机器狗、LlamaFactory 模型工厂、瓦力 AI 是可选的本机其它项目，**不随本插件分发、也不会自动安装**；没检测到对应项目时相关工具会如实报错，不影响桌宠、小书桌、小屋、日记、创作工坊和玩伴。其中接上本机 LlamaFactory 后可以训练 / 微调 / 评测 / 导出模型与启动本地服务（见上节，用 `WHALE_LLAMAFACTORY_DIR`、`WHALE_LLAMA_PYTHON` 配置路径）；Home Assistant 可读取环境与经审批控制设备；机器狗是她的“小身体”和摄像头；瓦力 AI 只做只读问答。屏幕共视与你画我猜需要你在自己的 DSH 视觉配置里提供可用的视觉模型；手机远程需要你自己部署 HTTPS 中转（`remote/pocket_relay.mjs` + 任意有证书的反向代理，详见 [`remote/README.md`](remote/README.md)）。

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

*English summary: Jingjing is a 3D-animated whale-maid desktop companion for DeepSeek Harness, with a local companion hub, mini-games, modes, diary, growth notes, creator studio, a virtual room, voice wake-word/chat, an optional mobile PWA, night quiet hours, DSH task-completion voice announcements, and an optional local LlamaFactory integration for LLM training / fine-tuning / evaluation / export and local API/WebUI serving (long jobs are watched and reported by the built-in watchman; risky actions require DSH approval). See [docs/showcase](docs/showcase/) and [docs/SHOWCASE.md](docs/SHOWCASE.md) for screenshots and examples. Install from the DSH plugin market or the release tarball. On first run, a zero-dependency self-check installer creates an isolated Python venv under your user data directory, installs prebuilt PyPI wheels only, downloads the animation asset pack from GitHub Releases with SHA-256 verification, and refuses to install when requirements are unmet. User data is stored outside the plugin package so updates never wipe it; rollback is supported.*
