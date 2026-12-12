# 在「开源阅读」(Legado) 里读番茄

不用改 App 源码——Legado 的书源机制就是为这种集成准备的。但番茄正文接口现在是
**5 签名 + 每设备 AES 密钥**，在书源的 JS 里手写 gorgon/helios/medusa/khronos 基本不现实，
所以走「自建网关」：把已跑通的 `server.py` 当后端，书源只写几个简单的 JSON 取值。

```
阅读 App ──HTTP──> server.py（本机 / 局域网 / Termux）
                      └─ 设备注册 + 5 签名 + AES 解密 ──> 番茄接口
```

好处是反爬逻辑只有一份：上游再改签名，只更新网关，书源和 App 都不用动。

## 1. 起网关

电脑上（只用标准库，无第三方包）：

```bash
python3 server.py --port 8770
```

手机上（省得开电脑，Termux 里同样能跑）：

```bash
pkg install python
python3 server.py --port 8770
```

装成开机自启（Linux，用户级服务，本机已在用这种）：

```bash
cp legado/fanqie-gateway.service ~/.config/systemd/user/   # 先改里面的路径
systemctl --user daemon-reload && systemctl --user enable --now fanqie-gateway
loginctl enable-linger $USER    # 不登录也随开机启动
```

自检：浏览器打开 `http://<网关IP>:8770/`，能看到设备池数量就是通了；
或者 `curl http://127.0.0.1:8770/health`。

## 2. 导入书源

**一条链接搞定**：Legado → 我的 → 书源管理 → 右上角 ⋮ → **网络导入** → 粘贴

```
http://<网关IP>:8770/source.json
```

网关会把这个地址自动写进书源的 `bookSourceUrl`，不用手改 IP。

也可以本地导入 `legado/fanqie.json`，导入后把里面的 `bookSourceUrl` 改成网关地址。

## 3. 接口

| 路径 | 说明 |
|---|---|
| `/search?query=关键词` | 搜索，`{"data":{"books":[...]}}`（上游硬限制 10 条，忽略分页） |
| `/book?book_id=<bid>` | 详情（签名版 multi-detail） |
| `/toc?book_id=<bid>` | 目录，每章自带绝对 `url`，10 分钟缓存 |
| `/content?book_id=<bid>&item_id=<iid>` | 正文，`{"content":"..."}`，内存缓存最近 400 章 |
| `/source.json` | 书源 JSON，`bookSourceUrl` 自动填当前访问地址 |
| `/health` | 设备数 / 运行时长 / 请求计数 |

## 4. 设备注册域名被拦怎么办

注册只打一个域名 `log5-applog-lq.fqnovel.com`，它经常被去广告规则
（AdGuard 的 `-applog*.fqnovel.com`）解析成 `0.0.0.0`，表现是注册一直失败、`device_id=0`。

网关启动时会自己用 DoH 取一次真实 A 记录，**在进程内把该域名钉住**，不改系统 DNS、
不改路由器。想手动指定就加 `--reg-ip <ip>`（或环境变量 `FANQIE_REG_IP`），
想完全关闭这个行为就设 `FANQIE_NO_DNS_PIN=1`。

## 限制

- 付费 / 锁定章节拿不到（目录里标 🔒），阅读里表现为该章正文报错，属正常。
- 番茄限流时 `/content` 会稍慢（设备池在换设备 / 补注册），阅读里重试即可。
- 正文在服务端串行取（设备池非线程安全），整本缓存会慢一些，实测单章 0.7~1.5 秒。
- 封面是 `.heic`（番茄 CDN 不给 jpeg），Android 8+ 可解，个别旧机型可能空白。

## 5. 外网访问（不在家也能读）

先要接受一个事实：家宽没有公网 IPv4（光猫/NAT 后面，再叠一层旁路由），也没有全局 IPv6，
所以**端口映射这条路走不通**，只能靠「反向隧道」——由家里的机器主动连出去。

### 方案 A：Cloudflare 快速隧道（仓库已带脚本，零成本、免域名）

```bash
./serve.sh            # 起网关 + 隧道，一条命令
# 或分开：
./serve.sh --local    # 只起网关
bash tunnel.sh        # 起隧道（前台常驻）
```

拿到形如 `https://xxxx-yyyy.trycloudflare.com/t/<口令>` 的地址，书源**网络导入**
`<该地址>/source.json` 即可；`/source.json` 会自动把 `bookSourceUrl` 和请求头
（`X-FQ-Token`）写好，不用手改。

装成开机自启：

```bash
cp deploy/fanqie-bridge.service deploy/fanqie-tunnel.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now fanqie-bridge fanqie-tunnel
loginctl enable-linger $USER
```

**两个必须知道的坑**（都在脚本里处理了）：

1. **出口 IP 是共享的**。家里所有 TCP/UDP 都被旁路由 passwall2 劫持到境外节点，
   `trycloudflare.com` 按 IP 限流，会直接回 `429 Tunnelstore request failed`。
   所以要放行 Cloudflare 隧道专用网段，让隧道从家宽**直连**：
   ```bash
   scp cftunnel-bypass.sh root@<网关>:/root/ && ssh root@<网关> \
     '(crontab -l; echo "*/5 * * * * /root/cftunnel-bypass.sh >/dev/null 2>&1") | crontab -'
   ```
   `cftunnel-bypass.sh` 是幂等的：passwall2 重启会重建 nft 表，cron 每 5 分钟补回。
2. **UDP 被 tproxy 打断**。cloudflared 默认走 QUIC(7844)，经透明代理会
   `CRYPTO_ERROR ... no application protocol`；放行网段后 QUIC 可用，若仍失败就加
   `--protocol http2` 走 TCP 443。

**缺点**：快速隧道的域名每次重启都变（地址写在 `.bridge-url`），变了要把书源地址改一次。
要固定地址见方案 B / C。

### 方案 B：自有域名 + Cloudflare 命名隧道（地址固定，免费）

域名托管到 Cloudflare 后：

```bash
cloudflared tunnel login
cloudflared tunnel create fanqie
cloudflared tunnel route dns fanqie fanqie.你的域名.com
# ~/.cloudflared/config.yml
#   tunnel: <tunnel-id>
#   credentials-file: /home/<user>/.cloudflared/<tunnel-id>.json
#   ingress:
#     - hostname: fanqie.你的域名.com
#       service: http://127.0.0.1:8787
#     - service: http_status:404
systemctl --user enable --now cloudflared   # 或 cloudflared service install
```

之后书源地址永远是 `https://fanqie.你的域名.com/t/<口令>`。

### 方案 C：VPS + frp（要独立于 Cloudflare，或想给别的服务复用）

frps 放 VPS，frpc 放家里（同样需要放行 VPS IP 直连，别让 frp 走代理，
否则等于绕一圈还更慢）：

```ini
# frpc.ini
[fanqie]
type = tcp
local_ip = 127.0.0.1
local_port = 8787
remote_port = 8787
```

书源地址 `http://<VPS_IP>:8787/t/<口令>`。

### 方案 D：手机自己跑（最省事，压根不需要外网）

阅读和网关在同一台手机上时，跑 Termux 版网关，书源地址填
`http://127.0.0.1:8787/t/<口令>`——在家在外都能用，不依赖家里电脑开机，
也不受隧道地址变动影响。代价是手机要常驻一个 Python 进程（耗电、需保活）。

### 安全提醒

网关一旦对公网开放，**必须带口令**（`FANQIE_TOKEN` / `--token`）。没有口令时
任何人都能拿你的设备池刷番茄接口，风控封的是你的设备。隧道地址虽然随机，
但会出现在 Cloudflare 日志、也可能被扫到，别当密码用。
