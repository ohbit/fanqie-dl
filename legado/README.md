# 在「开源阅读」(Legado) 里读番茄

不用改 App 源码——Legado 的书源机制就是为这种集成准备的。但番茄正文接口现在是
**5 签名 + 每设备 AES 密钥**，在书源的 JS 里手写 gorgon/helios/medusa/khronos 基本不现实，
所以走「本地中转」：把已跑通的 `server.py` 当后端，书源只写几个简单的 JSON 取值。

```
阅读 App ──HTTP──> server.py（本机/Termux/树莓派）
                      └─ 5 签名 + 设备池 ──> 番茄接口
```

## 1. 起中转

电脑上：

```bash
python3 server.py --port 8787
# 若本机 DNS 把 log5-applog-lq.fqnovel.com 拉黑（AdGuard 等），补上真实 IP：
FANQIE_REG_IP=98.96.242.53 python3 server.py --port 8787
```

手机上（推荐，省得开电脑）：Termux 里

```bash
pkg install python
python server.py --port 8787
```

自检：`curl http://127.0.0.1:8787/ping` → `{"ok": true, ...}`

## 2. 导入书源

把 `fanqie-bridge.json` 里的 `bookSourceUrl` 改成中转地址：

- 手机自己跑：`http://127.0.0.1:8787`
- 电脑跑、手机读：`http://<电脑局域网IP>:8787`

然后在 阅读 → 我的 → 书源管理 → 右上角 → 本地导入，选这个 json。

## 3. 接口

| 路径 | 说明 |
|---|---|
| `/search?kw=关键词&limit=10` | 搜索，返回 `{"books":[...]}` |
| `/book?id=<bid>` | 详情 |
| `/toc?bid=<bid>` | 目录，章节自带 `url` |
| `/content?bid=<bid>&cid=<cid>` | 正文纯文本 |

## 限制

- 付费/锁定章节拿不到，阅读里会显示为空或报错，属正常。
- 番茄限流时 `/content` 可能返回 500（设备池冷却中），阅读里重试即可，服务端会自动补注册设备。
- 正文请求在服务端是串行的（设备池非线程安全），批量缓存整本会慢一些。
