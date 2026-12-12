#!/usr/bin/env bash
# 在电脑上把网关装成 Magisk 模块（需要：已 root、adb 已连、模块目录准备好）
# 用法：
#   ./install.sh              # 只有一台设备时
#   ./install.sh c9e97e25     # 指定序列号（MIX 2）
set -eu

D="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$D/../.." && pwd)"
SER="${1:-}"
A="adb ${SER:+-s $SER}"

$A wait-for-device
$A shell 'su -c id' >/dev/null 2>&1 || { echo "设备没 root（su 不可用）"; exit 1; }

echo "[1/4] 推送文件"
$A push "$D/module.prop" /data/local/tmp/mp >/dev/null
$A push "$D/service.sh" /data/local/tmp/ms.sh >/dev/null
$A push "$ROOT/server.py" /data/local/tmp/fq-server.py >/dev/null
$A push "$ROOT/fanqie_all.py" /data/local/tmp/fq-core.py >/dev/null

echo "[2/4] 建目录、放模块"
$A shell 'su -c "mkdir -p /data/adb/modules/fanqie-gw /data/adb/fanqie-gw; \
  cp /data/local/tmp/mp /data/adb/modules/fanqie-gw/module.prop; \
  cp /data/local/tmp/ms.sh /data/adb/modules/fanqie-gw/service.sh; \
  chmod 755 /data/adb/modules/fanqie-gw/service.sh; \
  cp /data/local/tmp/fq-server.py /data/adb/fanqie-gw/server.py; \
  cp /data/local/tmp/fq-core.py /data/adb/fanqie-gw/fanqie_all.py"'

echo "[3/4] 生成口令（已存在则保留）"
TOK="$($A shell 'su -c "cat /data/adb/fanqie-gw/.bridge-env 2>/dev/null"' | sed -n 's/^FANQIE_TOKEN=//p' | tr -d '\r')"
if [ -z "$TOK" ]; then
  TOK="$(python3 -c "import secrets,string;print(''.join(secrets.choice(string.ascii_lowercase+string.digits) for _ in range(18)))")"
  $A shell "su -c 'echo FANQIE_TOKEN=$TOK > /data/adb/fanqie-gw/.bridge-env; chmod 600 /data/adb/fanqie-gw/.bridge-env'"
  echo "    新口令：$TOK"
else
  echo "    沿用已有口令：$TOK"
fi

echo "[4/4] 立即启动一次（不用重启）"
$A shell "su -c 'sh /data/adb/modules/fanqie-gw/service.sh >/dev/null 2>&1 &'"
sleep 12
$A shell "su -c 'tail -5 /data/adb/fanqie-gw/server.log'" || true

echo
echo "书源导入：http://127.0.0.1:8787/t/$TOK/source.json"
echo "（Magisk 里会看到模块 fanqie-gw；重启后自动拉起）"
