#!/usr/bin/env bash
# 安装 systemd 用户服务：fanqie-bridge（网关 8787）+ fanqie-tunnel（Cloudflare 快速隧道）
# 用法：./deploy/install.sh
set -eu

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
DEST="$HOME/.config/systemd/user"
mkdir -p "$DEST"

# 口令：没有就生成一次；systemd 与 serve.sh 共用同一份
if [ ! -s "$ROOT/.bridge-env" ]; then
  TOK="$(python3 -c "import secrets,string;print(''.join(secrets.choice(string.ascii_lowercase+string.digits) for _ in range(18)))")"
  printf 'FANQIE_TOKEN=%s\n' "$TOK" > "$ROOT/.bridge-env"
  chmod 600 "$ROOT/.bridge-env"
  echo "已生成口令：$ROOT/.bridge-env"
fi

for u in fanqie-bridge fanqie-tunnel; do
  sed "s#/home/ohbit/WorkSpace/fanqie-dl#$ROOT#g" "$HERE/$u.service" > "$DEST/$u.service"
  echo "写入 $DEST/$u.service"
done

systemctl --user daemon-reload
systemctl --user enable --now fanqie-bridge.service

if command -v cloudflared >/dev/null; then
  systemctl --user enable --now fanqie-tunnel.service
else
  echo "提示：没装 cloudflared，已跳过公网隧道（只跑局域网）"
fi

loginctl enable-linger "$(id -un)" 2>/dev/null || true
sleep 3

echo
echo "网关：$(systemctl --user is-active fanqie-bridge.service)"
echo "隧道：$(systemctl --user is-active fanqie-tunnel.service 2>/dev/null || echo skipped)"
TOK="$(sed -n 's/^FANQIE_TOKEN=//p' "$ROOT/.bridge-env" | head -1)"
[ -f "$ROOT/.bridge-url" ] && echo "书源导入：$(cat "$ROOT/.bridge-url")/source.json"
echo "局域网导入：http://<本机IP>:8787/t/$TOK/source.json"
