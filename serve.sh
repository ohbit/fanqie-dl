#!/usr/bin/env bash
# 番茄中转 + Cloudflare 隧道 一键启动
#   ./serve.sh            本地 8787 + 公网隧道
#   ./serve.sh --local    只起本地服务（局域网用）
#   ./serve.sh --stop     停止两者
set -u
cd "$(dirname "$0")"

PORT="${PORT:-8787}"
TOKFILE=".bridge-token"
LOGDIR="${TMPDIR:-/tmp}"

stop() {
  pkill -f "cloudflared tunnel --url http://127.0.0.1:$PORT" 2>/dev/null
  pkill -f "python3 server.py --port $PORT" 2>/dev/null
  sleep 1
  echo "已停止"
}

[ "${1:-}" = "--stop" ] && { stop; exit 0; }

# 口令：没有就生成一次，之后复用（换了要同步改书源）
if [ ! -s "$TOKFILE" ]; then
  python3 -c "import secrets,string;print(''.join(secrets.choice(string.ascii_lowercase+string.digits) for _ in range(18)))" > "$TOKFILE"
  chmod 600 "$TOKFILE"
  echo "已生成访问口令 -> $TOKFILE"
fi
TOK="$(cat "$TOKFILE")"

stop >/dev/null 2>&1

# 番茄设备注册域名常被本地 DNS/AdGuard 拦成 0.0.0.0，指定真实 IP 绕过
FANQIE_REG_IP="${FANQIE_REG_IP:-98.96.242.53}" \
FANQIE_TOKEN="$TOK" \
setsid nohup python3 server.py --port "$PORT" > "$LOGDIR/fqbridge.log" 2>&1 < /dev/null &
sleep 2

LAN_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo "本地：http://${LAN_IP:-127.0.0.1}:$PORT/t/$TOK"

[ "${1:-}" = "--local" ] && exit 0

command -v cloudflared >/dev/null || { echo "未安装 cloudflared"; exit 1; }
setsid nohup cloudflared tunnel --no-autoupdate --url "http://127.0.0.1:$PORT" \
  > "$LOGDIR/cf-tunnel.log" 2>&1 < /dev/null &

for i in $(seq 1 40); do
  URL="$(grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' "$LOGDIR/cf-tunnel.log" 2>/dev/null | head -1)"
  [ -n "${URL:-}" ] && break
  sleep 1
done

if [ -n "${URL:-}" ]; then
  echo "公网：$URL/t/$TOK"
  echo "$URL/t/$TOK" > .bridge-url
  echo
  echo "书源 bookSourceUrl 填：$URL/t/$TOK"
  echo "（快速隧道地址每次重启会变，变了重跑本脚本即可）"
else
  echo "隧道未就绪，看日志：$LOGDIR/cf-tunnel.log"
  tail -20 "$LOGDIR/cf-tunnel.log"
fi
