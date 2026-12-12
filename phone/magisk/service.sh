#!/system/bin/sh
# Magisk 模块开机脚本：常驻番茄网关（root 域进程，不被 phantom killer / 省电策略杀）
# 依赖：/data/adb/fanqie-gw/ 下有 server.py、fanqie_all.py、.bridge-env
#       python 解释器：优先模块自带 python/，否则复用 Termux 的
MODDIR=${0%/*}
GW=/data/adb/fanqie-gw
PORT=${PORT:-8787}
REG_IP=${FANQIE_REG_IP:-98.96.242.53}

mkdir -p "$GW"

if [ -x "$MODDIR/python/bin/python3" ]; then
  PY="$MODDIR/python/bin/python3"
  export PYTHONHOME="$MODDIR/python"
  export LD_LIBRARY_PATH="$MODDIR/python/lib"
elif [ -x /data/data/com.termux/files/usr/bin/python3 ]; then
  PREFIX=/data/data/com.termux/files/usr
  PY="$PREFIX/bin/python3"
  export LD_LIBRARY_PATH="$PREFIX/lib"
else
  echo "找不到 python3（既没模块自带，也没装 Termux）" >> "$GW/server.log"
  exit 0
fi

[ -s "$GW/.bridge-env" ] || {
  echo "缺 $GW/.bridge-env（里面是 FANQIE_TOKEN=xxx）" >> "$GW/server.log"
  exit 0
}
TOK="$(sed -n 's/^FANQIE_TOKEN=//p' "$GW/.bridge-env" | head -1)"

# 等系统网络就绪（开机时 data/wifi 还没起来）
sleep 20

while true; do
  FANQIE_TOKEN="$TOK" FANQIE_REG_IP="$REG_IP" \
    "$PY" "$GW/server.py" --port "$PORT" >> "$GW/server.log" 2>&1
  echo "--- 进程退出（$?），10 秒后重启 ---" >> "$GW/server.log"
  sleep 10
done
