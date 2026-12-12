#!/bin/sh
# 在旁路由（OpenWrt / iStoreOS）上用 Docker 常驻番茄网关 + Cloudflare 隧道
# 前提：网关已装 docker，且 /root/fanqie 下已有 fanqie_all.py、server.py、legado/fanqie.json
# 用法（在网关上跑）： sh /root/fanqie/gateway-install.sh
set -eu

APP=/root/fanqie
TOKFILE="$APP/.bridge-env"

command -v docker >/dev/null || { echo "没有 docker，先装：opkg update && opkg install docker dockerd"; exit 1; }
[ -f "$APP/server.py" ] || { echo "缺 $APP/server.py，先从电脑 rsync 过去"; exit 1; }

if [ ! -s "$TOKFILE" ]; then
  TOK=$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n' | cut -c1-18)
  printf 'FANQIE_TOKEN=%s\n' "$TOK" > "$TOKFILE"
  chmod 600 "$TOKFILE"
  echo "已生成口令 -> $TOKFILE"
fi

# 1) 网关本体（局域网直连 8787）
if docker ps -a --format '{{.Names}}' | grep -qx fanqie-gateway; then
  docker restart fanqie-gateway >/dev/null
else
  docker run -d --name fanqie-gateway --restart=always \
    -p 8787:8787 --env-file "$TOKFILE" -e TZ=Asia/Shanghai \
    -v "$APP:/app" -w /app python:3.12-alpine \
    python3 server.py --port 8787 --host 0.0.0.0 >/dev/null
fi

# 2) 公网隧道（host 网络，才能命中网关 passwall2 里给 CF 网段开的 bypass 规则）
if docker ps -a --format '{{.Names}}' | grep -qx fanqie-tunnel; then
  echo "隧道已在运行，URL 见： docker logs fanqie-tunnel 2>&1 | grep trycloudflare"
else
  docker run -d --name fanqie-tunnel --restart=always --network host \
    cloudflare/cloudflared:latest tunnel --no-autoupdate --protocol http2 \
    --url http://127.0.0.1:8787 >/dev/null
fi

sleep 12
URL=$(docker logs fanqie-tunnel 2>&1 | grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' | head -1 || true)
TOK=$(sed -n 's/^FANQIE_TOKEN=//p' "$TOKFILE" | head -1)
[ -n "$URL" ] && printf '%s\n' "$URL" > "$APP/.bridge-url"

echo
echo "容器："
docker ps --format '  {{.Names}}  {{.Status}}'
echo "局域网导入： http://<网关IP>:8787/t/$TOK/source.json"
[ -n "$URL" ] && echo "公网导入：   $URL/t/$TOK/source.json"
