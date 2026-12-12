# 在「开源阅读」(Legado) 里读番茄

不用改 App 源码——Legado 的书源机制就是为这种集成准备的。但番茄正文接口现在是
**5 签名（x-gorgon / x-helios / x-medusa / x-khronos / x-argus+ladon）+ 每设备 AES 密钥**，
在书源的 Rhino JS 里手写这套签名不现实，所以走「本地网关」：

```
阅读 App ──HTTP──> server.py（电脑 / Termux）
                      └─ 设备池 + 5 签名 + 正文解密 ──> 番茄接口
```

读 App 只当阅读器，番茄的反爬集中在网关一处：上游一改签名，只更新网关，书源不用动。

---

## 1. 起网关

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

`/source.json` 返回的书源里 `bookSourceUrl` 已按当前请求地址填好，**口令自动写进 `header`
（`X-FQ-Token`）**，不用手改任何规则。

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

```bash
cloudflared tunnel --url http://127.0.0.1:8787 --protocol http2
```

- 不用账号、不用域名，20 秒给出 `https://<随机名>.trycloudflare.com`。
- **地址每次重启都变**：变了在阅读里重新网络导入一次 `/source.json` 即可（书源地址是自动填的）。
- 本机出口被代理劫持时 QUIC 会不稳，务必加 `--protocol http2`（走 TCP 443）。
- 服务化：`fanqie-tunnel.service`（`Restart=always`），日志 `/tmp/cf-tunnel.log`。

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
| 快速隧道（现用） | 0 | ✗ 重启变 | 随机域名，有口令 | 先用着 |
| 命名隧道 | 0（需域名） | ✓ | 固定域名 + 可选 Access | 有域名 |
| Tailscale | 0 | ✓ | 不暴露公网 | 只自己用 |
| VPS | ~$25/年 | ✓ | 公网 IP | 想一劳永逸 |

---

## 限制

- 付费/锁定章节拿不到，阅读里显示为空或报错属正常。
- 番茄限流时 `/content` 可能返回 502（设备池冷却），阅读里重试即可，服务端会自动补注册设备。
- 正文在服务端串行取（并发容易触发风控），整本批量缓存会慢。
- 公网地址等于一枚「免费番茄代理」的钥匙，口令别外传；觉得泄露了就改 `.bridge-env` 里的
  `FANQIE_TOKEN` 并重启，然后重新导入一次书源。
