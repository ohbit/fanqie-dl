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
