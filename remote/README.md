# 口袋鲸鲸 · 自己部署手机远程中转

「口袋鲸鲸」手机远程是可选功能，默认关闭。公开仓库只提供中转脚本，不提供任何人的服务器、域名、证书或部署凭据——请用你自己的服务器 / 云主机 / 内网穿透 + HTTPS 证书来部署。

## 它是怎么工作的

- 家里的鲸鲸（本机 `127.0.0.1:8793`）主动向中转发出长轮询请求，所以**家里不需要公网 IP，也不用在路由器开放入站端口**。
- 手机 PWA 通过 HTTPS 访问中转，中转只转发 `/api/pocket/*` 白名单内的请求；不保存聊天内容或配对码。
- 手机 PWA 的接口地址由页面自身路径推导：如果 PWA 挂在 `https://你的域名/whale-pocket/`，它会请求 `https://你的域名/whale-pocket/api/phone/*`。

## 需要准备什么

1. 一台能运行 Node.js ≥ 20 的小服务器（或可公网访问的容器 / 内网穿透），带一个属于你的域名和有效 HTTPS 证书。
2. 反向代理（Caddy / Nginx 任选）负责 HTTPS 证书与转发。
3. 把本仓库的 `pocket/` 目录作为静态站点发布；把 `remote/pocket_relay.mjs` 运行起来。

## 第一步：运行中转

在服务器上准备好 `remote/pocket_relay.mjs`（零第三方依赖，只需要 Node.js）：

```bash
# 默认监听 127.0.0.1:8790；可用环境变量修改
POCKET_RELAY_HOST=127.0.0.1 POCKET_RELAY_PORT=8790 node remote/pocket_relay.mjs

# 如果系统有 systemd，可自行写一个服务单元让它常驻；
# 健康检查：curl http://127.0.0.1:8790/api/health
```

> 只让反向代理访问中转端口，不要把 `8790` 明文端口直接暴露到公网。

## 第二步：用 HTTPS 反向代理发布 PWA + 中转

下面用占位域名 `relay.example.com`，请全部替换成你自己的域名。

### Caddy 示例

```caddyfile
relay.example.com {
    # 手机 PWA 静态文件（把仓库里的 pocket/ 目录复制到 /srv/whale-pocket/）
    handle /whale-pocket/* {
        root * /srv
        try_files {path} {path}/ /whale-pocket/index.html
        file_server
    }

    # PWA 会请求 /whale-pocket/api/phone/*；去掉 /whale-pocket 前缀后转给中转
    handle /whale-pocket/api/* {
        uri strip_prefix /whale-pocket
        reverse_proxy 127.0.0.1:8790
    }

    # 可选：让用户直接访问中转根路径的健康检查
    handle /api/health {
        reverse_proxy 127.0.0.1:8790
    }
}
```

### Nginx 示例

```nginx
server {
    listen 443 ssl;
    server_name relay.example.com;
    ssl_certificate     /path/to/your/fullchain.pem;
    ssl_certificate_key /path/to/your/privkey.pem;

    # 手机 PWA 静态文件（root 指向包含 whale-pocket/ 的目录）
    root /srv;
    location = /whale-pocket { return 301 /whale-pocket/; }
    location /whale-pocket/ {
        try_files $uri $uri/ /whale-pocket/index.html;
    }

    # /whale-pocket/api/phone/* -> 中转 /api/phone/*
    location /whale-pocket/api/ {
        proxy_pass http://127.0.0.1:8790/api/;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 120s;
    }

    # 缓存策略：PWA 入口与资源用 no-cache，Service Worker 用 no-store，避免手机拿到旧页面
    location = /whale-pocket/sw.js {
        add_header Cache-Control "no-store" always;
    }
    location ~* ^/whale-pocket/(index\.html|app\.js|style\.css|manifest\.webmanifest)$ {
        add_header Cache-Control "no-cache" always;
    }
}
```

> 请确认你的反向代理会把 `/whale-pocket/api/...` 的路径前缀去掉后转发到中转的 `/api/...`；否则中转会返回 404。中转的 `GET /api/health` 能用来快速确认服务已启动。

## 第三步：让家里电脑连上你的中转

在家里电脑上，把中转地址填进鲸鲸的用户配置 `config.json`（Windows 默认在 `%LOCALAPPDATA%\WhalePet\config.json`；macOS 在 `~/Library/Application Support/WhalePet/config.json`；Linux 在 `~/.local/share/whale-pet/config.json`；也可通过环境变量 `WHALE_PET_HOME` 指定）：

```json
{
  "pocket": {
    "enabled": true,
    "serverUrl": "https://relay.example.com/whale-pocket"
  }
}
```

或者启动鲸鲸前设置环境变量：

```bash
# PowerShell 示例
$env:WHALE_POCKET_RELAY_URL = "https://relay.example.com/whale-pocket"
```

然后重启鲸鲸（或桌宠与聊天服务）。打开本机小书桌 `http://127.0.0.1:8793/hub/#pocket`，当状态显示已连接时，就可以用「配对链接 / 配对码」在自己的手机浏览器里打开 PWA 并完成配对。配对码只保存在你的电脑和手机本地，请不要发到公开群里。

- `pocket.enabled` 为 `false` 时不会主动外连；
- `pocket.serverUrl` 必须是带有效 HTTPS 证书的地址；
- 如果只想用本机浏览器，不部署中转也可以；远程入口保持默认关闭即可。

## 可选：自己的安卓 App 壳

公开仓库不提供带任何个人服务器地址的 APK，也不包含密钥库。需要原生 App 时，你可以自己写一个最小的 Android WebView 壳，把加载地址设为你的 PWA 地址（`https://relay.example.com/whale-pocket/`），使用自己的包名与签名证书构建安装。PWA 本身已经支持「添加到主屏幕」和自动重连，不装 App 也能用。

如果小书桌「口袋鲸鲸」页需要「下载安卓 App」卡片，可把你自己的 APK 上传到反向代理静态目录的 `/whale-pocket/download/whale-pocket.apk`；卡片会根据配对链接的域名自动拼出下载地址。没有放 APK 时卡片会自动隐藏，不影响其它功能。
