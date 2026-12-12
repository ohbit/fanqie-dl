#!/usr/bin/env bash
# 番茄中转 + Cloudflare 隧道 一键启动（不装 systemd 时用这个）
#   ./serve.sh            本地 8787 + 公网快速隧道
#   ./serve.sh --local    只起本地服务（家里 WiFi 用）
#   ./serve.sh --stop     停止两者
#
# 装了 systemd 用户服务的话不需要它：
#   systemctl --user start fanqie-bridge fanqie-tunnel
set -u
cd "$(dirname "$0")"

PORT="${PORT:-8787}"
LOGDIR="${TMPDIR:-/tmp}"

# 口令只有一个来源：.bridge-env（systemd 的 EnvironmentFile 也用这份）
if [ ! -s .bridge-env ]; then
  TOK="$(python3 -c "import secrets,string;print(''.join(secrets.choice(string.ascii_lowercase+string.digits) for _ in range(18)))")"
  printf 'FANQIE_TOKEN=%s\n' "$TOK" > .bridge-env
  chmod 600 .bridge-env
  echo "已生成访问口令 -> .bridge-env"
fi
TOK="$(sed -n 's/^FANQIE_TOKEN=//p' .bridge-env | head -1 | tr -d '\r')"

stop() {
  pkill -f "cloudflared tunnel .*--url http://127.0.0.1:$PORT" 2>/dev/null
  pkill -f "server.py --port $PORT" 2>/dev/null
  sleep 1
}

[ "${1:-}" = "--stop" ] && { stop; echo "已停止"; exit 0; }

stop

# 设备注册域名常被本地 DNS/AdGuard 拦成 0.0.0.0，默认指定一个真实 IP 绕过
FANQIE_REG_IP="${FANQIE_REG_IP:-98.96.242.53}" \
FANQIE_TOKEN="$TOK" \
setsid nohup python3 server.py --port "$PORT" > "$LOGDIR/fqbridge.log" 2>&1 < /dev/null &
sleep 2

LAN_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo "本地书源导入：http://${LAN_IP:-127.0.0.1}:$PORT/t/$TOK/source.json"

[ "${1:-}" = "--local" ] && exit 0

command -v cloudflared >/dev/null || { echo "未安装 cloudflared（apt/官方脚本装一下）"; exit 1; }

# 出口被旁路由代理劫持时 QUIC 不稳，强制走 TCP 上的 http2
setsid nohup cloudflared tunnel --no-autoupdate --protocol http2 \
  --url "http://127.0.0.1:$PORT" > "$LOGDIR/cf-tunnel.log" 2>&1 < /dev/null &

URL=""
for _ in $(seq 1 60); do
  URL="$(grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' "$LOGDIR/cf-tunnel.log" 2>/dev/null | head -1)"
  [ -n "${URL:-}" ] && break
  sleep 2
done

if [ -n "${URL:-}" ]; then
  printf '%s/t/%s\n' "$URL" "$TOK" > .bridge-url
  echo "公网书源导入：$URL/t/$TOK/source.json"
  echo "（快速隧道的域名每次重启都会变；变了重新网络导入一次即可）"
else
  echo "隧道未就绪，看日志：$LOGDIR/cf-tunnel.log"
  tail -10 "$LOGDIR/cf-tunnel.log"
fi
