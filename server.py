#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
番茄小说 → 开源阅读（Legado）中转服务

把 fanqie_all.py 里已跑通的 5 签名链路包成 HTTP 接口，供阅读 App 的书源调用：

    GET /search?kw=关键词[&limit=10]   搜索
    GET /book?id=<book_id>              详情
    GET /toc?bid=<book_id>              目录
    GET /content?bid=<book_id>&cid=<item_id>   正文（纯文本）

用法：
    python3 server.py --port 8787
    # 可选：本机 DNS 把 log5-applog-lq.fqnovel.com 拉黑时，手动指定真实 IP
    FANQIE_REG_IP=98.96.242.53 python3 server.py --port 8787

只用标准库，Termux / Windows / Linux / macOS 都能直接跑。
"""

import argparse
import json
import os
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# ---- 可选：绕过本地 DNS 对设备注册域名的拦截 ----
REG_HOST = "log5-applog-lq.fqnovel.com"
REG_IP = os.environ.get("FANQIE_REG_IP", "").strip()
if REG_IP:
    _orig_gai = socket.getaddrinfo

    def _gai(host, port, family=0, type=0, proto=0, flags=0):
        if host == REG_HOST:
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (REG_IP, port))]
        return _orig_gai(host, port, family, type, proto, flags)

    socket.getaddrinfo = _gai

import fanqie_all as core  # noqa: E402

# 手机上跑没必要一次注册 8 台
core.FRESH_ON_EACH_RUN = False
core.FRESH_COUNT = 3

STATE = {"pool": None}
LOCK = threading.Lock()
_toc_cache = {}
NAME_CACHE = {}


def get_pool():
    if STATE["pool"] is None:
        p = core.DevicePool()
        try:
            p.ensure(3)
        except Exception as e:
            print(f"[!] 设备注册异常：{e}", flush=True)
        STATE["pool"] = p
    return STATE["pool"]


def search(kw, limit=10):
    out = []
    for b in core.search_books(kw, limit):
        bid = str(b.get("book_id"))
        NAME_CACHE[bid] = (b.get("name") or "", b.get("author") or "未知",
                           b.get("abstract") or "", b.get("status") or "")
        out.append({
            "id": bid,
            "name": b.get("name") or "",
            "author": b.get("author") or "未知",
            "abstract": b.get("abstract") or "",
            "status": b.get("status") or "",
            "cover": "",
            "url": f"/book?id={bid}",
        })
    return out


def toc(bid):
    if bid in _toc_cache:
        return _toc_cache[bid]
    ids, titles, locked = core.get_directory(bid)
    chapters = []
    for i, cid in enumerate(ids, 1):
        chapters.append({
            "index": i,
            "id": str(cid),
            "title": titles.get(str(cid)) or f"第{i}章",
            "locked": str(cid) in locked,
            "url": f"/content?bid={bid}&cid={cid}",
        })
    data = {"book_id": str(bid), "count": len(chapters), "chapters": chapters}
    if len(_toc_cache) > 200:
        _toc_cache.clear()
    _toc_cache[bid] = data
    return data


def content(bid, cid):
    pool = get_pool()
    title, text, _dev = core.fetch_one(pool, str(bid), str(cid))
    return {"book_id": str(bid), "id": str(cid), "title": title or "", "content": text or ""}


class Handler(BaseHTTPRequestHandler):
    server_version = "FanqieBridge/1.0"

    def log_message(self, fmt, *args):
        sys.stderr.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))

    def _send(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        raw = self.path
        # 有的客户端直接塞 UTF-8 原始中文，这里统一还原成正常字符串
        try:
            raw = raw.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
        u = urlparse(raw)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path in ("/", "/ping"):
                return self._send({"ok": True, "service": "fanqie-bridge"})
            if u.path == "/search":
                kw = q.get("kw") or q.get("key") or q.get("keyword") or ""
                if not kw:
                    return self._send({"books": []})
                return self._send({"books": search(kw, int(q.get("limit") or 10))})
            if u.path == "/book":
                bid = q.get("id") or q.get("bid") or ""
                d = toc(bid)
                name, author, abstract, status = NAME_CACHE.get(
                    bid, (q.get("name") or f"番茄 {bid}", "", f"共 {d['count']} 章", ""))
                return self._send({
                    "id": bid, "name": name, "author": author,
                    "abstract": abstract or f"共 {d['count']} 章",
                    "status": status, "cover": "",
                    "firstChapter": d["chapters"][0]["title"] if d["chapters"] else "",
                    "tocUrl": f"/toc?bid={bid}",
                })
            if u.path == "/toc":
                return self._send(toc(q.get("bid") or q.get("id") or ""))
            if u.path == "/content":
                with LOCK:      # 设备池非线程安全，正文请求串行化
                    return self._send(content(q.get("bid") or "", q.get("cid") or q.get("id") or ""))
            return self._send({"error": "not found"}, 404)
        except Exception as e:
            return self._send({"error": f"{type(e).__name__}: {e}"}, 500)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8787)
    args = ap.parse_args()
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"番茄中转已启动：http://{args.host}:{args.port}")
    print("书源地址填：http://<本机局域网IP>:%d" % args.port)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")


if __name__ == "__main__":
    main()
