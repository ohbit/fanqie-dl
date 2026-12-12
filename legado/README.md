# 在「开源阅读」(Legado) 里读番茄

不用改 App 源码——Legado 的书源机制就是为这种集成准备的。但番茄正文接口现在是
**5 签名（x-gorgon / x-helios / x-medusa / x-khronos / x-argus+ladon）+ 每设备 AES 密钥**，
在书源的 Rhino JS 里手写这套签名不现实，所以走「本地网关」：

```
阅读 App ──HTTP──> server.py（旁路由 / 电脑 / 手机 Termux）
                      └─ 设备池 + 5 签名 + 正文解密 ──> 番茄接口
```

读 App 只当阅读器，番茄的反爬集中在网关一处：上游一改签名，只更新网关，书源不用动。

---

## 0. 跑在哪（先选这个）

| 跑在哪 | 24h 在线 | 外网 | 适合 |
|---|---|---|---|
| **旁路由 / 软路由（Docker）** | ✓ 本来就常开 | 隧道一起跑，断电除外 | **推荐**，全屋设备共用一份 |
| 手机 Termux | ✗ 杀后台/省电就断 | 不需要（同机即本地） | 只想这台手机能看 |
| 电脑 systemd | ✗ 关机就断 | 需要额外隧道 | 临时/调试 |
| NAS / 树莓派 / 旧笔记本 | ✓ | 同上 | 有闲置设备 |
| 旧手机常开当服务器 | ✓（插电） | 同上 | 不想动路由器 |

### 0.1 旁路由 Docker（当前这套就是这么跑的）

网关是 iStoreOS 24.10.8（aarch64，2G 内存，Docker 27.3.1），直接用官方
`python:3.12-alpine` 跑，不污染系统、不吃 opkg 空间：

```bash
# 电脑上，一条命令：传代码 + 装/重启容器 + 打印导入地址
./deploy/gateway-sync.sh              # 只重启网关容器，隧道地址不变
./deploy/gateway-sync.sh --tunnel     # 连隧道一起重启（会换公网域名）
./deploy/gateway-sync.sh --url        # 只看当前公网地址
```

实测：网关 aarch64 上搜索 1.5s、取一章正文 2.5s，容器常驻内存约 60MB。

容器只用两个：

| 容器 | 作用 |
|---|---|
| `fanqie-gateway` | `python3 server.py --port 8787`，宿主 8787 直连 |
| `fanqie-tunnel` | `cloudflared tunnel --protocol http2 --url 127.0.0.1:8787`（host 网络，才能命中网关 passwall2 里给 CF 网段开的 bypass） |

> 网关重启 / 升级后两个容器会自己起来（`--restart=always`）；只有隧道容器重启才会换域名。

---

## 1. 起网关（电脑 / 手机）

电脑（systemd 用户服务，开机自启）：

```bash
systemctl --user start fanqie-bridge     # 本地 8787
systemctl --user start fanqie-tunnel     # 公网隧道（可选）
```

不想装服务就直接跑（会自动生成 `.bridge-env` 口令）：

```bash
./serve.sh            # 本地 + 公网隧道
./serve.sh --local    # 只本地
./serve.sh --stop
```

手机上（Termux，最省事的内网方案）：

```bash
pkg install python
FANQIE_TOKEN=your-token python3 server.py --port 8787
```

> 设备注册域名 `log5-applog-lq.fqnovel.com` 常被 AdGuard/本地 DNS 拦成 0.0.0.0，
> 启动时补 `FANQIE_REG_IP=98.96.242.53` 可绕过（服务端也会自动 DoH 解析兜底）。

## 2. 导入书源（一条地址搞定）

阅读 → 我的 → 书源管理 → 右上角 → **网络导入**，填：

```
http://<电脑IP>:8787/t/<口令>/source.json      家里 WiFi
https://<隧道域名>/t/<口令>/source.json        内外网通用
```

`/source.json` 返回的书源里地址已按**当前请求地址**填好，口令直接写进 URL（`/t/<口令>/`）：

- `searchUrl` = `https://<域名>/t/<口令>/search?query={{key}}`（绝对地址）
- `bookUrl` / `tocUrl` / 章节 `url` 也全部是自带口令的绝对地址
- 同时仍会写 `header: X-FQ-Token: <口令>`，仅作兼容

> ⚠️ **为什么不能靠相对路径 + header**：阅读会把以 `/` 开头的规则地址解析到**域名根**
> （`/t/<口令>/` 前缀被丢掉），而 `header` 字段在部分阅读版本上并不生效。
> 两者同时失效就是"手机搜不到任何书"。改版后 token 全在 URL 里，不带 header 也能用。

**升级过网关的话必须重新导入一次**（旧书源还停在旧规则上）：书源管理里删掉旧的
「番茄小说（自建网关）」，再网络导入上面的地址。

当前口令在 `.bridge-env` 里，当前地址在 `.bridge-url` 里：

```bash
cat .bridge-url        # 例：https://xxx.trycloudflare.com/t/amf679wowir4o566qx
```

## 3. 接口

全部 GET，返回 JSON，`/t/<口令>/` 前缀或 `X-FQ-Token` 头二者其一：

| 路径 | 说明 |
|---|---|
| `/search?query=关键词` | 搜索，`$.data.books[*]` |
| `/book?book_id=<id>` | 详情，`$.name` / `$.tocUrl` |
| `/toc?book_id=<id>` | 目录，章节自带绝对 `url` |
| `/content?book_id=<id>&item_id=<id>` | 正文，`$.content` |
| `/source.json` | 书源 JSON（地址自动填） |
| `/health` | 设备数 / 运行时长 / 调用统计 |

---

## 4. 外网访问（不在家里 WiFi 时）

**先说结论：端口映射这条路走不通。** 实测主路由（192.168.80.1）的 WAN 地址是
`192.168.99.2` —— 上级还有一层 NAT（光猫/小区宽带），加上全屋出口又挂了 passwall2 旁路由，
所以没有可映射的公网 IPv4，DDNS + 端口转发无从谈起。必须走「穿透」或「有公网 IP 的机器」。

### 4.1 Cloudflare 快速隧道（现在用的，零成本）

当前跑在**旁路由的 Docker 容器**里，所以电脑关机也照常在线：

```bash
docker run -d --name fanqie-tunnel --restart=always --network host \
  cloudflare/cloudflared:latest tunnel --no-autoupdate --protocol http2 \
  --url http://127.0.0.1:8787
docker logs fanqie-tunnel 2>&1 | grep trycloudflare     # 取当前域名
```

- 不用账号、不用域名，20 秒给出 `https://<随机名>.trycloudflare.com`。
- **地址每次重启都变**：变了在阅读里重新网络导入一次 `/source.json` 即可（书源地址是自动填的）。
- 出口被代理劫持时 QUIC 会不稳，务必加 `--protocol http2`（走 TCP 443）。
- 若在电脑上跑，则用 `fanqie-tunnel.service`（`Restart=always`），日志 `/tmp/cf-tunnel.log`。

### 4.2 换成固定域名（有域名就走这条，10 分钟）

前提：**有一个域名，且 NS 托管在 Cloudflare（免费套餐够）**。

```bash
cloudflared tunnel login                       # 浏览器授权，写 ~/.cloudflared/cert.pem
cloudflared tunnel create fanqie               # 生成隧道凭据 json
cloudflared tunnel route dns fanqie fanqie.你的域名.com
cat > ~/.cloudflared/config.yml <<'YML'
tunnel: fanqie
credentials-file: /home/ohbit/.cloudflared/<隧道ID>.json
ingress:
  - hostname: fanqie.你的域名.com
    service: http://127.0.0.1:8787
  - service: http_status:404
YML
cloudflared tunnel run fanqie                  # 或写成 systemd 服务
```

之后地址固定为 `https://fanqie.你的域名.com`，重启不变；还能在 Cloudflare Access 上加一层登录。

### 4.3 Tailscale / ZeroTier（不想把服务暴露到公网）

两端装客户端，手机用 `http://100.x.y.z:8787/t/<口令>/source.json`，地址永久固定、不经过公网暴露。
缺点：手机得常驻一个 VPN 客户端；国内 4G 下偶尔要靠自建 DERP 中转。

### 4.4 便宜 VPS（顺带还能干别的）

一台 $25/年 的机器上直接跑 `server.py`（或家里跑、frp 回源）。国内可达性最好、地址固定，
番茄接口从境外 IP 走也没触发风控（本机现在就是经东京出口在跑）。代价是要花钱、要维护。

| 方案 | 成本 | 地址稳定 | 暴露面 | 适合 |
|---|---|---|---|---|
| 旁路由 Docker + 快速隧道（**现用**） | 0 | ✗ 隧道重启才变 | 随机域名，有口令 | 全屋常在线 |
| 旁路由 + 命名隧道 | 0（需域名） | ✓ | 固定域名 + 可选 Access | 有域名，最省心 |
| Tailscale | 0 | ✓ | 不暴露公网 | 只自己用 |
| VPS | ~$25/年 | ✓ | 公网 IP | 想一劳永逸 |

---

## 限制

- 付费/锁定章节拿不到，阅读里显示为空或报错属正常。
- 番茄限流时 `/content` 可能返回 502（设备池冷却），阅读里重试即可，服务端会自动补注册设备。
- 正文在服务端串行取（并发容易触发风控），整本批量缓存会慢。
- 公网地址等于一枚「免费番茄代理」的钥匙，口令别外传；觉得泄露了就改 `.bridge-env` 里的
  `FANQIE_TOKEN` 并重启，然后重新导入一次书源。
