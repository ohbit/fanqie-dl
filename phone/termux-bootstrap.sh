#!/data/data/com.termux/files/usr/bin/bash
# 在 Termux 里一键把「番茄网关」跑起来（不用外网隧道，阅读连 127.0.0.1 即可）
#
# 用法（Termux 内）：
#   pkg install -y curl && bash termux-bootstrap.sh
#   可选：PORT=8788 bash termux-bootstrap.sh
#
# 装完：
#   - 网关常驻在 $HOME/fanqie-gw，日志 $HOME/fanqie-gw/server.log
#   - 阅读里网络导入：http://127.0.0.1:8787/t/<口令>/source.json
#   - 想开机自启：装 Termux:Boot（F-Droid），本脚本已写好 ~/.termux/boot/fanqie.sh
set -u

REPO_RAW="${REPO_RAW:-https://raw.githubusercontent.com/ohbit/fanqie-dl/main}"
DIR="${DIR:-$HOME/fanqie-gw}"
PORT="${PORT:-8787}"

command -v python >/dev/null 2>&1 || { echo "先装 python：pkg install -y python"; exit 1; }
command -v curl >/dev/null 2>&1 || { echo "先装 curl：pkg install -y curl"; exit 1; }

mkdir -p "$DIR"
cd "$DIR" || exit 1

# 取核心文件（已存在就不覆盖；要升级删掉再跑一次）
for f in server.py fanqie_all.py; do
  if [ ! -s "$f" ]; then
    echo "下载 $f …"
    curl -fsSL "$REPO_RAW/$f" -o "$f" || { echo "下载 $f 失败（网络？）"; exit 1; }
  fi
done

# 口令：生成一次，之后复用
if [ ! -s .bridge-env ]; then
  python -c "import secrets,string;print('FANQIE_TOKEN='+''.join(secrets.choice(string.ascii_lowercase+string.digits) for _ in range(18)))" > .bridge-env
  chmod 600 .bridge-env
  echo "已生成口令 -> $DIR/.bridge-env"
fi
TOK="$(sed -n 's/^FANQIE_TOKEN=//p' .bridge-env | head -1)"

# 设备注册域名常被本地 DNS 拦成 0.0.0.0，默认钉一个真实 IP（服务端也会 DoH 兜底）
REG_IP="${FANQIE_REG_IP:-98.96.242.53}"

# 停掉旧实例
pkill -f "server.py --port $PORT" 2>/dev/null
sleep 1

# 防休眠（Termux 通知栏会出现 wake lock）
command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock

FANQIE_TOKEN="$TOK" FANQIE_REG_IP="$REG_IP" \
  nohup python server.py --port "$PORT" > "$DIR/server.log" 2>&1 &

sleep 3
if curl -fsS --max-time 8 "http://127.0.0.1:$PORT/t/$TOK/health" >/dev/null 2>&1; then
  echo
  echo "✅ 网关已起来"
  echo "   书源导入地址：http://127.0.0.1:$PORT/t/$TOK/source.json"
else
  echo "⚠️ /health 还不通，可能正在注册设备（首次要 10-60 秒）。日志："
  tail -15 "$DIR/server.log"
fi

# 开机自启（需要装 Termux:Boot 并在里面跑过一次本脚本）
BOOT="$HOME/.termux/boot"
mkdir -p "$BOOT"
cat > "$BOOT/fanqie.sh" <<EOF
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock 2>/dev/null
cd "$DIR" || exit 0
FANQIE_TOKEN="$TOK" FANQIE_REG_IP="$REG_IP" nohup python server.py --port $PORT >> "$DIR/server.log" 2>&1 &
EOF
chmod +x "$BOOT/fanqie.sh"
echo "已写开机自启：$BOOT/fanqie.sh（装 Termux:Boot 后生效）"
