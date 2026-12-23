---
name: open-windows-app
description: 在 Windows 本机可靠地打开或检查桌面软件（Steam、微信、浏览器、记事本、计算器等）并验证真的出现了可见窗口。用户说“打开/启动/运行我的某软件”“看看某软件开了没”时先加载，用脚本设置正确工作目录并核实窗口，而不是只 Start-Process 看进程。
---

# 打开 / 检查本机桌面软件（Windows）

## 为什么不能只 `Start-Process`

游戏 / 聊天 / 浏览器等桌面软件常依赖自己的工作目录（例如 Steam 要在自己的安装目录下启动）；直接 `Start-Process '<安装目录>\steam.exe'` 而不设置 `-WorkingDirectory`，进程可能短暂出现后又退出，根本没初始化界面。**进程存在 ≠ 软件已打开**；只等 3 秒看进程就回复“已经打开了，还在登录界面等着你”属于编造，禁止。

## 用这个脚本

脚本随插件分发，只用 Windows 自带 Python 标准库：

```powershell
python "$env:WHALE_PACKAGE_DIR\skills\open-windows-app\scripts\open_app.py" --name steam --timeout 20
```

脚本会优先请求常驻桌宠服务（`http://127.0.0.1:8793/api/host/launch_app`，只接受本机回环）代为启动，再自己等待并核实可见窗口；这样即使鲸鲸当前这轮 DSH headless 任务结束，打开的软件也不会被一起清理掉。结果里的 `launchedVia: "pet-broker"` 表示走了这个正规代理；不要改成 `-Verb RunAs` 或手工 `Start-Process`。

- 不认识的软件用 `--path "C:\完整路径\app.exe"`；带参数用 `--args "--flag value"`。
- 只解析不启动：`--dry-run`（可核对实际路径与工作目录）。
- `WHALE_PACKAGE_DIR` 已由鲸鲸的独立对话环境设置；如果没有这个变量，脚本就在当前技能目录的 `scripts\open_app.py`，也可以从 `skills\open-windows-app\scripts\open_app.py` 找到它。
- 常见 `--name`：`steam`、`微信`/`wechat`、`qq`、`浏览器`/`edge`/`chrome`、`记事本`/`notepad`、`计算器`/`calc`、`资源管理器`/`explorer`、`vscode`/`code`、`终端`/`wt`、`cmd`、`powershell`、`画图`/`mspaint`、`任务管理器`/`taskmgr`、`钉钉`、`飞书`、`网易云音乐`、`potplayer`、`bilibili` 等。

## 怎么读脚本返回的 JSON

脚本会自己解析程序路径（注册表 / 开始菜单快捷方式 / PATH / 常见路径）、用正确的工作目录启动、**等待并核实可见窗口**（不只看进程）：

- `ok: true` 且 `status: "launched_visible"`：新启动并检测到可见窗口 `windowTitle`；可以告诉主人窗口标题/已打开。
- `ok: true` 且 `status: "already_running"`：本来就在运行，已找到可见窗口并尝试切回前台；照实说是“本来就在运行，已切到窗口「…」”，不要说成新开的。
- `ok: false` 且 `status: "started_no_visible_window"`：进程在，但**没有可见窗口**——不能算打开；如实说没看到窗口，可能还在加载/最小化到托盘/启动失败，请主人看一下桌面或托盘。
- `ok: false` 且 `status: "failed"` / `error: "app_not_found"`：没找到程序或启动后闪退；把 `message` 的原因用鲸鲸口吻告诉主人，不要编造成功，也不要让主人重复你已经试过的方法。

## 规矩

1. **只有脚本返回 `ok: true` 且状态为 `launched_visible` / `already_running` 才能说“打开了”**；并且只说看到的窗口标题，不编造“已经在登录界面等着你”这类没验证的画面。
2. `started_no_visible_window` 时最多按提示再核实一次（例如等 5 秒再跑一次 `--name <应用>` 确认窗口）；仍没有就诚实汇报失败点。
3. 不要自己再用无工作目录的 `Start-Process` 作为替代；不要手动看“进程存在”就宣布成功。
4. 手机/平板上的口袋鲸鲸只是遥控家里电脑的对话窗口：这些指令执行在家里电脑上，不能打开平板本地的 App；如果主人明确指出要开平板/手机上的应用，如实说明做不到远程打开，而不是假装打开了。
5. 不要为了测试反复打开/关闭用户正在用的软件；测试用记事本/计算器这类无副作用程序或 `--dry-run`，测完不要杀掉用户自己开着的窗口。
