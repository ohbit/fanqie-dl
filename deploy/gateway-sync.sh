#!/usr/bin/env bash
# 在电脑上跑：把代码推到旁路由并重启网关容器（升级/改代码时用）
#   ./deploy/gateway-sync.sh                 同步 + 重启网关容器（隧道不动，地址不变）
#   ./deploy/gateway-sync.sh --tunnel        连隧道一起重启（会换公网域名）
#   ./deploy/gateway-sync.sh --url           只打印当前公网地址
#
# 默认网关：root@192.168.80.10（可用 GW=root@1.2.3.4 覆盖）
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
GW="${GW:-root@192.168.80.10}"

if [ "${1:-}" = "--url" ]; then
  ssh -o BatchMode=yes "$GW" 'docker logs fanqie-tunnel 2>&1 | grep -oE "https://[a-z0-9-]+\.trycloudflare\.com" | head -1'
  exit 0
fi

echo "→ 传输代码到 $GW:/root/fanqie"
ssh -o BatchMode=yes "$GW" 'mkdir -p /root/fanqie/legado'
tar czf - -C "$ROOT" fanqie_all.py server.py legado/fanqie.json \
  | ssh -o BatchMode=yes "$GW" 'tar xzf - -C /root/fanqie'
# 安装脚本也送过去，网关上直接跑
scp -q -o BatchMode=yes "$HERE/gateway-install.sh" "$GW:/root/fanqie/gateway-install.sh"

echo "→ 同步口令"
TOK="$(sed -n 's/^FANQIE_TOKEN=//p' "$ROOT/.bridge-env" 2>/dev/null | head -1 || true)"
if [ -n "$TOK" ]; then
  ssh -o BatchMode=yes "$GW" "printf 'FANQIE_TOKEN=%s\n' '$TOK' > /root/fanqie/.bridge-env && chmod 600 /root/fanqie/.bridge-env"
else
  echo "  本机没有 .bridge-env，沿用网关上已有的口令"
fi

echo "→ 安装/重启容器"
ssh -o BatchMode=yes "$GW" 'sh /root/fanqie/gateway-install.sh'

if [ "${1:-}" = "--tunnel" ]; then
  echo "→ 重启隧道（域名会变）"
  ssh -o BatchMode=yes "$GW" 'docker restart fanqie-tunnel >/dev/null; sleep 15; docker logs fanqie-tunnel 2>&1 | grep -oE "https://[a-z0-9-]+\.trycloudflare\.com" | head -1'
fi

echo
echo "→ 当前公网地址"
ssh -o BatchMode=yes "$GW" 'docker logs fanqie-tunnel 2>&1 | grep -oE "https://[a-z0-9-]+\.trycloudflare\.com" | head -1'
