#!/usr/bin/env bash
# 常驻：拉起 Cloudflare 快速隧道，拿到公网地址后写回 .bridge-url
# 由 systemd --user 的 fanqie-tunnel.service 调用；也可手动跑（前台会一直挂着）
#
# 说明：口令走「路径前缀」/t/<TOKEN>/，因此公网地址天然带鉴权，
#       书源用一条网络导入地址即可：<公网地址>/source.json
set -u
cd "$(dirname "$0")"

PORT="${PORT:-8787}"
LOG="${TMPDIR:-/tmp}/cf-tunnel.log"

# 口令统一从 .bridge-env 读（和 fanqie-bridge.service 用同一份）
TOK=""
if [ -f .bridge-env ]; then
  TOK="$(sed -n 's/^FANQIE_TOKEN=//p' .bridge-env | head -1 | tr -d '\r\n')"
fi
if [ -z "$TOK" ]; then
  echo "缺少口令，先跑 ./serve.sh 生成" >&2
  exit 1
fi

: > "$LOG"

cloudflared tunnel --no-autoupdate --protocol http2 --url "http://127.0.0.1:$PORT" >> "$LOG" 2>&1 &
CF_PID=$!
trap 'kill $CF_PID 2>/dev/null' TERM INT

URL=""
for _ in $(seq 1 60); do
  URL="$(grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' "$LOG" 2>/dev/null | head -1)"
  [ -n "$URL" ] && break
  kill -0 $CF_PID 2>/dev/null || break
  sleep 2
done

if [ -n "$URL" ]; then
  BASE="$URL/t/$TOK"
  printf '%s\n' "$BASE" > .bridge-url
  echo "公网地址：$BASE" >&2
  echo "书源网络导入：$BASE/source.json" >&2
else
  echo "!! 未拿到隧道地址，日志见 $LOG" >&2
  tail -5 "$LOG" >&2
fi

wait $CF_PID
