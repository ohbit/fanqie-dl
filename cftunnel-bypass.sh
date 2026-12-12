#!/bin/sh
# Cloudflare Tunnel 直连放行（旁路由 192.168.80.10）
# 为什么：家里所有 TCP/UDP 都被 passwall2 劫持到东京节点，出口 IP 是共享的，
# trycloudflare 按 IP 限流直接回 429；且 QUIC 7844 经 tproxy 会被打断。
# 放行 CF 隧道专用网段后，隧道从家宽直连，QUIC 正常。
# 幂等：passwall2 重启会重建 nft 表，规则丢失后由 cron 每 5 分钟补回。

TABLE=inet/passwall2

nft list table $TABLE >/dev/null 2>&1 || exit 0
nft list table $TABLE | grep -q 'cftunnel' && exit 0

for net in 198.41.192.0/24 198.41.200.0/24 104.19.192.0/23; do
  for ch in dstnat mangle_prerouting mangle_output nat_output; do
    nft insert rule $TABLE $ch ip daddr $net counter return comment "cftunnel" 2>/dev/null
  done
done

logger -t cftunnel "bypass rules re-inserted"
