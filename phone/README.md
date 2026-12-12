# 手机本地跑网关：几种方案怎么选

目标：**阅读 App 和网关在同一台手机上**，书源地址填 `http://127.0.0.1:8787/...`。
好处是彻底不用隧道、不用 VPS，出家门（4G）也一样能用；代价是手机得一直有个进程活着。

---

## 结论先给

| 机型 / 情况 | 推荐方案 |
|---|---|
| 已 root（MIX 2 / Magisk） | **Termux + Magisk `service.d` 兜底**（或 Termux:Boot），进程杀不死 |
| 未 root（12S Pro / Android 15） | **Termux + Termux:Boot**，需 adb 关掉 phantom 进程杀手 |
| 想零依赖、要图标、给家人用 | **自建 APK 前台服务**（工程量 1-2 天，见方案 5） |
| 手机只是「顺便」 | **放到路由器上跑**（方案 6），手机什么都不装 |

## 1. Termux（当前方案，最省事）

```bash
pkg install -y python curl
curl -fsSL https://raw.githubusercontent.com/ohbit/fanqie-dl/main/phone/termux-bootstrap.sh -o t.sh && bash t.sh
```

`phone/termux-bootstrap.sh` 会下 `server.py` + `fanqie_all.py`、生成口令、起服务、拿 wake lock、
并写好 `~/.termux/boot/fanqie.sh` 开机自启。

- 优点：零编译，5 分钟；两个机型都能用。
- 缺点：进程跟着 Termux 走，清理后台/省电策略容易杀；Android 12+ 有 phantom process killer。

## 2. Termux + Termux:Boot（解决自启）

从 F-Droid 装 **Termux:Boot**，打开一次，之后 `~/.termux/boot/*.sh` 会在开机时执行。
再配合「电池优化 → 不优化 Termux」「自启动 → 允许」，基本能长期活着。

Android 12+ 还要关掉子进程杀手（**每台机只需做一次**，需 adb）：

```bash
adb shell settings put global settings_enable_monitor_phantom_procs false
adb shell settings put global device_config put activity_manager max_phantom_processes 2147483647
```

## 3. Termux + proot-distro（要跑完整 Linux 时）

```bash
pkg install -y proot-distro
proot-distro install debian
proot-distro login debian -- bash -lc 'apt update && apt install -y python3 && python3 /root/server.py'
```

- 适合：想顺便在手机上跑 cron / 别的服务，或需要 glibc 生态（PyInstaller 的 linux 二进制能直接用）。
- 代价：多占 1-2 GB，proot 有性能损耗（对本题无所谓）。

## 4. 已 root：Magisk `service.d`（最抗杀）

把网关塞进 Magisk 模块，`service.d/*.sh` 开机延迟启动，进程属于 root 域，**不受 phantom killer 和
厂商省电策略影响**。模块骨架见 `phone/magisk/`：

```bash
# 手机上（root）
cd /data/local/tmp && cp -r <模块目录> /data/adb/modules/fanqie-gw
# service.sh 会自动复用 Termux 的 python3（LD_LIBRARY_PATH 指到 $PREFIX/lib）
```

- 优点：最稳，Termux 卸载了也能跑（前提是 python 拷进模块目录）。
- 缺点：只对已 root 的机器有效（MIX 2 可以，12S Pro 不行）。

## 5. 自建 APK：前台服务（体验最好，工作量最大）

`android/` 下现在是「下载器」壳（Kivy）。要变成「网关」壳需要：

1. 用 python-for-android 的 **Service** 机制把 `server.py` 跑在前台服务里（通知栏常驻）；
2. 界面只留三样：端口、口令、开关；
3. `android.permission.FOREGROUND_SERVICE` + 电池优化白名单。

Legado 连 `http://127.0.0.1:8787`，APK 装完就完事，不用 Termux、不怕清后台。
现有 `android.yml` 构建链可以直接复用，改动量约 200-300 行。

## 6. 放路由器上跑（手机什么都不装）

iStoreOS 是 aarch64 + Entware，`opkg install python3` 后把 `server.py` 放 `/opt/fanqie/`，
`/etc/init.d` 起个 procd 服务；全家设备（手机、平板、电脑）共用同一份网关，手机端只填
`http://192.168.80.10:8787/...`。外网要的话，网关上再跑一个 cloudflared 就行。

- 优点：常开、省电、只维护一份；番茄出口固定。
- 缺点：网关性能弱（单核 ARM），并发取正文会比电脑慢；路由器挂了全家断。

---

## 几个坑（实测）

- **番茄风控看出口 IP**：手机 4G 是运营商大 NAT，共享 IP 更容易被限流；家里宽带经代理出口反而更稳。
  手机本地跑如果频繁 502，优先怀疑这个，而不是代码。
- **127.0.0.1 不算明文流量限制对象**：Android 9+ 的 cleartext 策略默认放行 loopback，阅读连本机没问题。
- **首次要注册设备**：`/health` 显示 `devices: 0` 时等 10-60 秒，日志在 `server.log`。
- **别用 QPython / Pydroid 3**：装不了这套依赖、也没有常驻能力，试过就别浪费时间。
