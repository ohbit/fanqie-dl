# 番茄小说下载器（修复版 · 自建打包）

> 上游 `POf-L/Fanqie-novel-Downloader` 从 2026.12.9-809 起全线报
> `所有内容接口均不可用：provider=app … circuit_open / code=110`
> （issue [#563](https://github.com/POf-L/Fanqie-novel-Downloader/issues/563)），
> 原因是番茄章节接口的请求签名从 2 个换成 5 个，旧实现一律被拒。
> 官方修复版截至 2026-12-12 仍未发布（两次重发构建都卡在 `verify` 的 `node-test`，
> `finalize` 被跳过，草稿 Release 也被清理），且**官方源码在私有仓库**，
> 无法 fork 后自行编译。

本项目就是这条路的替代：拿**已经适配 5 签名的社区实现**
[`Daniel4871695/-`](https://github.com/Daniel4871695/-) 的 `fanqie_all.py`（Apache-2.0）作为核心，
补一层 tkinter 图形界面，用 GitHub Actions 矩阵打包成各平台可执行文件。

## 打包产物

每个平台产出两个可执行文件：

| 平台 | 文件 | 用法 |
|---|---|---|
| Windows x64 | `FanqieDL-gui-windows-x64.exe` | 双击开界面 |
| Windows x64 | `FanqieDL-cli-windows-x64.exe` | 命令行 `FanqieDL-cli --cli` |
| Linux x64 | `FanqieDL-gui-linux-x64` / `-cli-` | `chmod +x` 后运行 |
| macOS arm64 | `FanqieDL-gui-macos-arm64.app.zip` | 解压后右键 → 打开（未签名，需绕过 Gatekeeper） |

同一个可执行文件两种模式：

```bash
./FanqieDL-gui-linux-x64          # 图形界面
./FanqieDL-gui-linux-x64 --cli    # 原始交互式命令行
./FanqieDL-gui-linux-x64 --selftest
```

## 目录

- `fanqie_all.py` — 核心：设备注册 → 密钥协商 → 5 签名取正文 → AES-CBC 解密；
  设备池绕限流、jsonl 断点续传、TXT / EPUB 导出。**原样引入，未改动。**
- `gui.py` — tkinter 壳，只调 core 的公开函数（`get_directory` / `do_download` /
  `DevicePool`），不重复实现协议。
- `launcher.py` — 统一入口；把运行时目录从 PyInstaller 临时解包目录迁到用户数据目录。
- `server.py` — 给「阅读」(Legado) 用的自建网关：搜索 / 详情 / 目录 / 正文四个 HTTP 接口，
  详见 [`legado/README.md`](legado/README.md)。
- `.github/workflows/build.yml` — 自检 + 三平台矩阵 + tag 触发发布。

运行时数据（设备池 `devices.json`、设置、断点 `store/*.jsonl`）：

- Windows `%APPDATA%\FanqieDL`
- macOS `~/Library/Application Support/FanqieDL`
- Linux `~/.local/share/FanqieDL`

## 在「阅读」(Legado) 里看番茄

Legado（开源阅读）的书源允许把所有请求指向自己的服务器，所以这里多了一个网关：
签名、设备注册、正文解密全在网关侧，App 只当阅读器（书架、进度、翻页、TTS 都能用）。

```bash
python3 server.py --port 8770
# 手机端：阅读 → 书源管理 → 网络导入 → http://<网关IP>:8770/source.json
```

书源与详细步骤见 [`legado/README.md`](legado/README.md)。上游再改签名时只需更新网关，
书源不用重装。

## 网关放在哪（选项与取舍）

| 位置 | 说明 | 何时用 |
|---|---|---|
| 电脑 | `systemctl --user start fanqie-bridge` + `fanqie-tunnel`（见 `deploy/`） | 家里有常开的机器，全家共用 |
| **手机本地** | Termux / Magisk 模块，阅读连 `127.0.0.1`，**不需要任何隧道** | 出门在外也要读，且不想依赖家里网络 |
| 路由器 | Entware python3 起 procd 服务，全家共用、最省电 | iStoreOS 之类能装 python 的网关 |
| VPS | 直接跑 `server.py` 或 frp 回源，地址固定 | 想一劳永逸、还想要固定域名 |

手机端的具体做法（Termux 一键脚本、Magisk 模块、proot、自建 APK 的工程量）见
[`phone/README.md`](phone/README.md)。

## 已知限制

- 付费 / 锁定章节匿名设备取不到，会自动跳过（和官方版一致）。
- 设备注册与正文接口都属于灰色地带，可用性随上游策略变动；上游再改签名时需要更新 `fanqie_all.py`。
- 未签名包：Windows SmartScreen / macOS Gatekeeper 会提示，需手动放行。

## 许可

核心 `fanqie_all.py` 来自 [`Daniel4871695/-`](https://github.com/Daniel4871695/-)，Apache License 2.0，
`LICENSE` 与 `NOTICE` 已随仓库保留。GUI 壳与 CI 配置同样以 Apache-2.0 发布。
