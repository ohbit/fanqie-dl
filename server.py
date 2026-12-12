#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Legado（阅读）番茄小说网关
==========================

把 fanqie_all.py 的「设备注册 + 五签名 + 正文解密」能力包成一组 HTTP 接口，
再用一份极简书源把「搜索 / 详情 / 目录 / 正文」全部指过来。

这样 Legado 只当阅读器用，番茄的反爬逻辑集中在网关一处：
上游一改签名，只需要更新网关，不用动 App、也不用重装书源。

接口（全部 GET，返回 JSON）：
    /search?query=关键词        搜索，返回前 10 条（上游硬限制）
    /book?book_id=ID           书籍详情
    /toc?book_id=ID            目录（含每章绝对 URL）
    /content?book_id=ID&item_id=ITEM   正文
    /source.json               书源 JSON（bookSourceUrl 自动填当前地址）
    /health                    健康检查

用法：
    python3 server.py                        # 监听 0.0.0.0:8770
    python3 server.py --port 9000
    python3 server.py --host 127.0.0.1 --devices 2
    python3 server.py --reg-ip 101.47.85.10  # 手动指定设备注册域名的 IP

依赖：只用标准库 + 同目录的 fanqie_all.py（无第三方包）。
"""

import argparse
import json
import os
import socket
import ssl
import sys
import threading
import time
import traceback
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, unquote, quote

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import fanqie_all as core  # noqa: E402

core.QUIET = True  # 关掉核心里的调试输出，避免刷屏

SOURCE_TEMPLATE = os.path.join(HERE, "legado", "fanqie.json")

# 访问口令：外网暴露（隧道 / 端口映射）时务必设置，否则等于给全网开了免费代理。
# 传法一（推荐，书源用这个）：请求头  X-FQ-Token: <TOKEN>
#   阅读的书源会把以 "/" 开头的地址解析到域名根，路径前缀会被丢掉，所以书源统一走请求头。
# 传法二：路径前缀 /t/<TOKEN>/search?query=…   —— 浏览器手测/导入书源时方便
# 传法三：?token=<TOKEN>
TOKEN = os.environ.get("FANQIE_TOKEN", "").strip()


def header_token(headers):
    h = (headers.get("X-FQ-Token") or headers.get("x-fq-token") or "").strip()
    if not h:
        auth = (headers.get("Authorization") or "").strip()
        if auth.lower().startswith("bearer "):
            h = auth[7:].strip()
    return h


def hdr_ok(headers):
    return bool(TOKEN) and header_token(headers) == TOKEN

# ---------------------------------------------------------------- 全局状态

POOL = core.DevicePool()
POOL_LOCK = threading.Lock()      # 设备池初始化
FETCH_LOCK = threading.Lock()     # 正文串行取（并发容易触发风控）
READY = threading.Event()

CACHE = {}                        # (book_id, item_id) -> text
CACHE_LOCK = threading.Lock()
CACHE_MAX = 400
START_TS = time.time()
STATS = {"search": 0, "book": 0, "toc": 0, "content": 0, "cache_hit": 0, "error": 0}


def ensure_devices(n=3, timeout=40):
    """确保设备池里有可用设备；失败不抛，由调用方按错误返回。"""
    with POOL_LOCK:
        if READY.is_set():
            return True, ""
        try:
            POOL.ensure(n)
            READY.set()
            return True, ""
        except Exception as e:  # 注册失败（多半是 DNS 被拦或者网络不通）
            return False, f"{type(e).__name__}: {e}"


def warmup():
    ok, err = ensure_devices(3)
    if ok:
        print(f"[网关] 设备池就绪（{len(getattr(POOL, 'devices', []) or [])} 台）")
    else:
        print(f"[网关] 设备注册失败：{err}")
        print("[网关] 提示：注册域名 log5-applog-lq.fqnovel.com 常被 DNS 过滤（AdGuard/去广告规则）"
              "解析成 0.0.0.0，可用 --reg-ip 指定真实 IP。")


# ---------------------------------------------------------------- DNS 兜底
#
# 设备注册只打到固定域名 log5-applog-lq.fqnovel.com，而这条域名经常被去广告规则
# （AdGuard 的 -applog*.fqnovel.com）拉黑成 0.0.0.0，导致注册必然失败、device_id=0。
# 这里不改系统 DNS、不动路由器：启动时用 DoH 取一次真实 A 记录，把该域名的解析钉住。

REG_HOST = "log5-applog-lq.fqnovel.com"
_DOH_URL = "https://1.1.1.1/dns-query?name={host}&type=A"


def _doh_resolve(host, timeout=6):
    req = urllib.request.Request(_DOH_URL.format(host=host),
                                 headers={"accept": "application/dns-json"})
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
        data = json.loads(r.read())
    for ans in data.get("Answer", []):
        if ans.get("type") == 1:
            return ans["data"]
    return None


def pin_register_host(ip=None):
    """把 REG_HOST 钉到指定 IP（ip 为空则先 DoH 解析）。成功返回 IP。"""
    if not ip:
        try:
            ip = _doh_resolve(REG_HOST)
        except Exception as e:
            print(f"[网关] DoH 解析失败（{type(e).__name__}: {e}），沿用系统 DNS")
            return None
    if not ip:
        return None

    orig = socket.getaddrinfo

    def patched(host, port, family=0, type=0, proto=0, flags=0):
        if host == REG_HOST:
            return orig(ip, port, family, type, proto, flags)
        return orig(host, port, family, type, proto, flags)

    socket.getaddrinfo = patched
    print(f"[网关] 注册域名 {REG_HOST} → {ip}（进程内钉住，不改系统 DNS）")
    return ip


def read_source_template():
    with open(SOURCE_TEMPLATE, "r", encoding="utf-8") as f:
        return f.read()


def base_of(handler):
    """根据请求头推断网关自身地址（手机访问时就是手机用的那个地址）。"""
    host = handler.headers.get("X-Forwarded-Host") or handler.headers.get("Host") or ""
    if not host:
        host = f"{handler.server.server_address[0]}:{handler.server.server_address[1]}"
    scheme = handler.headers.get("X-Forwarded-Proto") or ""
    if not scheme:
        # 阅读/部分客户端不带 X-Forwarded-Proto，公网域名默认按 https 生成内链，
        # 否则拿到 http://xxx.trycloudflare.com 会被 CF 301，书源跟不了跳转。
        h = host.rsplit(":", 1)[0] if ":" in host and not host.endswith("]") else host
        private = (h.startswith(("127.", "10.", "192.168.", "localhost", "172.16.", "172.17.",
                                 "172.18.", "172.19.", "172.2", "172.30.", "172.31.")))
        scheme = "http" if private else "https"
    return f"{scheme}://{host}"


# ---------------------------------------------------------------- 业务

def do_search(keyword, base):
    """搜索。返回 Legado 书源直接可用的结构。"""
    if not keyword.strip():
        return {"code": 0, "data": {"books": []}}

    books, last_err = [], None
    for attempt in range(3):
        try:
            prof = core.load_profile()
            pairs = core.device_pairs(prof) + [
                ("query", keyword), ("offset", "0"), ("count", "10")]
            status, raw = core._send("/reading/bookapi/search/page/v/", pairs, prof,
                                     debug=False)
            j = json.loads(raw)
            if j.get("code") not in (0, "0", None):
                raise core.ApiError(j.get("code"), f"搜索失败：{j.get('message')}", "")
            for cell in j.get("data") or []:
                for b in (cell.get("book_data") or []):
                    bid = str(b.get("book_id") or "")
                    if not bid:
                        continue
                    books.append({
                        "name": b.get("book_name") or b.get("title") or "",
                        "author": b.get("author") or "",
                        "url": f"{base}/book?book_id={bid}",
                        "book_id": bid,
                        "coverUrl": b.get("thumb_url") or b.get("horiz_thumb_url") or "",
                        "intro": b.get("abstract") or "",
                        "kind": ",".join(x for x in [b.get("category"), b.get("tags")] if x),
                        "wordCount": str(b.get("word_number") or ""),
                        "lastChapter": "",
                    })
            break
        except Exception as e:
            last_err = e
            time.sleep(0.6 + attempt)
    else:
        raise core.ApiError("search", f"搜索失败：{last_err}", "")

    return {"code": 0, "data": {"books": books}}


def do_book(book_id, base):
    """书籍详情。用签名版 multi-detail（免签名的那个域名现在返回空包）。"""
    prof = core.load_profile()
    pairs = core.device_pairs(prof) + [
        ("book_id", str(book_id)), ("book_type", "0"), ("get_related_audio_infos", "0")]
    status, raw = core._send("/reading/bookapi/multi-detail/v/", pairs, prof, debug=False)
    j = json.loads(raw)
    if j.get("code") not in (0, "0", None):
        raise core.ApiError(j.get("code"), f"详情失败：{j.get('message')}", "")
    data = j.get("data")
    it = data[0] if isinstance(data, list) and data else (data or {})

    tags = it.get("tags") or ""
    roles = it.get("roles") or ""
    try:
        roles = "、".join(json.loads(roles)) if roles else ""
    except Exception:
        pass

    intro = it.get("abstract") or ""
    extra = []
    if tags:
        extra.append("标签：" + tags.replace(",", " / "))
    if roles:
        extra.append("主角：" + roles)
    if extra:
        intro = intro + "\n\n" + "\n".join(extra)

    status_map = {"0": "连载中", "1": "已完结", "4": "已断更"}
    kind = ",".join(x for x in [
        it.get("category") or "", status_map.get(str(it.get("creation_status")), ""),
        (it.get("score") or "") and f"{it.get('score')}分"] if x)

    return {
        "code": 0,
        "book_id": str(it.get("book_id") or book_id),
        "name": it.get("book_name") or "",
        "author": it.get("author") or "",
        "coverUrl": it.get("thumb_url") or "",
        "intro": intro,
        "kind": kind,
        "lastChapter": it.get("last_chapter_title") or "",
        "wordCount": str(it.get("word_number") or ""),
        "tocUrl": f"{base}/toc?book_id={it.get('book_id') or book_id}",
    }


TOC_CACHE = {}
TOC_TTL = 600


def do_toc(book_id, base):
    """目录。走网页目录接口（免签名），带 10 分钟缓存。"""
    now = time.time()
    hit = TOC_CACHE.get(str(book_id))
    if hit and now - hit[0] < TOC_TTL:
        ids, titles = hit[1], hit[2]
    else:
        ids, titles, locked = core.get_directory(str(book_id))
        ids = [str(x) for x in ids]
        TOC_CACHE[str(book_id)] = (now, ids, titles, locked)
        hit = TOC_CACHE[str(book_id)]
    ids, titles, locked = hit[1], hit[2], hit[3]

    chapters = []
    for idx, item in enumerate(ids, 1):
        name = titles.get(item) or f"第 {idx} 章"
        if item in locked:
            name = "🔒 " + name
        chapters.append({
            "name": name,
            "url": f"{base}/content?book_id={book_id}&item_id={item}",
            "item_id": item,
        })
    return {"code": 0, "book_id": str(book_id), "chapters": chapters}


def do_content(book_id, item_id):
    """正文。串行取 + 内存缓存。"""
    key = (str(book_id), str(item_id))
    with CACHE_LOCK:
        cached = CACHE.get(key)
    if cached:
        STATS["cache_hit"] += 1
        return {"code": 0, "content": cached}

    ok, err = ensure_devices(2)
    if not ok:
        raise core.ApiError("device", f"设备池不可用：{err}", "")

    with FETCH_LOCK:
        with CACHE_LOCK:
            cached = CACHE.get(key)
        if cached:
            STATS["cache_hit"] += 1
            return {"code": 0, "content": cached}
        title, text, _dev = core.fetch_one(POOL, str(book_id), str(item_id))

    with CACHE_LOCK:
        if len(CACHE) >= CACHE_MAX:
            for k in list(CACHE)[:60]:
                CACHE.pop(k, None)
        CACHE[key] = text
    return {"code": 0, "title": title, "content": text}


def smoke(base):
    """自检：跑一遍 搜索→详情→目录→正文，逐步报告状态与耗时。

    手机浏览器直接打开 /check 就能看到，用来区分「服务端/网络问题」和「书源配错」。
    """
    out = {"ok": False, "steps": [], "sample": {}}

    def step(name, fn):
        t0 = time.time()
        try:
            d = fn()
            out["steps"].append({"step": name, "ok": True, "ms": int((time.time() - t0) * 1000)})
            return d
        except Exception as e:
            out["steps"].append({"step": name, "ok": False,
                                 "ms": int((time.time() - t0) * 1000),
                                 "error": f"{type(e).__name__}: {e}"[:240]})
            raise

    try:
        d = step("search", lambda: do_search("凡人修仙传", base))
        books = ((d or {}).get("data") or {}).get("books") or []
        if not books:
            raise RuntimeError("搜索返回 0 本书")
        bid = books[0]["book_id"]
        step("book", lambda: do_book(bid, base))
        toc = step("toc", lambda: do_toc(bid, base))
        chs = (toc or {}).get("chapters") or []
        if not chs:
            raise RuntimeError("目录为空")
        c = step("content", lambda: do_content(bid, chs[0]["item_id"]))
        text = (c or {}).get("content") or ""
        out["ok"] = bool(text)
        out["sample"] = {"book": books[0].get("name"), "book_id": bid,
                         "chapters": len(chs), "chars": len(text),
                         "preview": text[:60].replace("\n", " ") if text else ""}
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {e}"[:300]
    out["devices"] = len(getattr(POOL, "devices", []) or [])
    out["stats"] = dict(STATS)
    return out


# ---------------------------------------------------------------- HTTP

INDEX_HTML = """<!doctype html><meta charset="utf-8">
<title>番茄网关</title>
<style>
body{{font:15px/1.7 -apple-system,system-ui,sans-serif;max-width:680px;margin:40px auto;padding:0 18px;color:#222}}
code{{background:#f4f4f4;padding:1px 5px;border-radius:4px}}
a{{color:#0a58ca}}
.box{{background:#fafafa;border:1px solid #eee;border-radius:10px;padding:14px 18px;margin:14px 0}}
</style>
<h2>番茄小说 · Legado 网关</h2>
<div class="box">
设备池：<b>{devices}</b> 台 ｜ 已跑 {uptime} ｜
请求 搜索{search} / 详情{book} / 目录{toc} / 正文{content}（缓存命中 {hit}，失败 {error}）
</div>
<div class="box">
<b>在「阅读」(Legado) 里导入</b><br>
我的 → 书源管理 → 右上角 ⋮ → 网络导入 → 粘贴：<br>
<code>{base}/source.json</code>
</div>
<div class="box">
<b>自测</b><br>
<a href="{base}/search?query=%E6%96%97%E7%A0%B4%E8%8B%8D%E7%A9%B9">搜索「斗破苍穹」</a> ·
<a href="{base}/health">健康检查</a>
</div>
<p style="color:#888;font-size:13px">
仅限个人用途。上游接口随时可能变，签名逻辑集中在网关（fanqie_all.py），改一处即可。
</p>
"""


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "FanqieGateway/1.0"

    def parse_request(self):
        """容忍请求行里的裸中文（标准要求百分号编码，但手工测试时经常直接粘）。"""
        try:
            line = self.raw_requestline
            if line and any(b > 127 for b in line):
                text = line.decode("utf-8", "replace")
                method, _, rest = text.partition(" ")
                path, _, ver = rest.rpartition(" ")
                path = quote(path, safe="/?=&%:+,;@!$'()*~")
                self.raw_requestline = f"{method} {path} {ver}".encode("iso-8859-1")
        except Exception:
            pass
        return super().parse_request()

    def log_message(self, fmt, *args):  # 安静一点
        sys.stderr.write("%s %s\n" % (time.strftime("%H:%M:%S"), fmt % args))

    # ---- helpers
    def _json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _text(self, s, ctype="text/html; charset=utf-8", status=200):
        body = s.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    @staticmethod
    def _demojibake(v):
        """Legado 若直接塞了未编码的 UTF-8，request line 会按 latin-1 解成乱码，这里还原。"""
        try:
            if any("\x80" <= ch <= "\xff" for ch in v):
                return v.encode("latin-1", "ignore").decode("utf-8", "ignore") or v
        except Exception:
            pass
        return v

    def _qs(self, q, *names, default=""):
        for n in names:
            v = (q.get(n) or [""])[0]
            if v:
                # 书源可能已经编码过一次，这里再做一次保险的二次解码
                for _ in range(2):
                    if "%" in v and len(v) > 2:
                        v = unquote(v)
                    else:
                        break
                return self._demojibake(v).strip()
        return default

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        q = parse_qs(parsed.query, keep_blank_values=True)
        bare = base_of(self)          # 不带口令前缀的网关地址
        base = bare

        if TOKEN:
            pref = "/t/" + TOKEN
            if path == pref or path.startswith(pref + "/"):
                path = path[len(pref):] or "/"
            elif q.get("token", [""])[0] != TOKEN and not hdr_ok(self.headers):
                # 留痕：客户端到底发了哪些头，方便判断是不是书源 header 没透传
                keys = [k for k in self.headers.keys()
                        if k.lower() not in ("host", "connection", "accept", "accept-encoding",
                                             "user-agent", "cache-control", "pragma")]
                info = f"[401] {self.path[:70]} src={self.client_address[0]} hdr={keys}"
                print(info, file=sys.stderr, flush=True)
                return self._json({
                    "code": 401,
                    "message": "unauthorized：缺少口令。请重新导入 /t/<口令>/source.json",
                }, 401)
            # 内链（目录/正文的绝对地址）一律带口令：阅读不带 header 也能走通
            base = bare + pref

        try:
            if path == "/":
                return self._text(INDEX_HTML.format(
                    base=base,
                    devices=len(getattr(POOL, "devices", []) or []),
                    uptime=f"{int(time.time() - START_TS)}s",
                    search=STATS["search"], book=STATS["book"], toc=STATS["toc"],
                    content=STATS["content"], hit=STATS["cache_hit"],
                    error=STATS["error"]))

            if path == "/health":
                ok, err = ensure_devices(1) if not READY.is_set() else (True, "")
                return self._json({
                    "ok": ok, "error": err,
                    "devices": len(getattr(POOL, "devices", []) or []),
                    "uptime": int(time.time() - START_TS), "stats": STATS})

            if path == "/source.json":
                # 阅读会把 "/search" 这类以 "/" 开头的规则地址解析到域名根（前缀丢失），
                # 而 header 字段在部分版本上不生效 —— 所以 searchUrl 直接写成带口令的绝对地址，
                # 内链（bookUrl/tocUrl/章节 url）由 base 生成时也已带口令。header 仅作兼容保留。
                tpl = read_source_template().replace("__SERVER__", bare)
                obj = json.loads(tpl)
                # 强制用 bare+口令前缀，不管用户是从 /t/<TOKEN>/source.json 还是裸 /source.json 导入，
                # 拿到的 searchUrl 都带口令 —— 这样彻底不依赖客户端是否透传 header。
                pref = ("/t/" + TOKEN) if TOKEN else ""
                for s in obj:
                    s["bookSourceUrl"] = bare
                    if pref:
                        s["searchUrl"] = bare + pref + "/search?query={{key}}"
                        s["header"] = "X-FQ-Token: " + TOKEN
                return self._json(obj)

            if path == "/check":
                return self._json(smoke(base))

            if path == "/search":
                STATS["search"] += 1
                kw = self._qs(q, "query", "key", "keyword", "q")
                return self._json(do_search(kw, base))

            if path == "/book":
                STATS["book"] += 1
                return self._json(do_book(self._qs(q, "book_id", "id"), base))

            if path == "/toc":
                STATS["toc"] += 1
                return self._json(do_toc(self._qs(q, "book_id", "id"), base))

            if path == "/content":
                STATS["content"] += 1
                return self._json(do_content(self._qs(q, "book_id"), self._qs(q, "item_id", "id")))

            return self._json({"code": -1, "message": "no such endpoint"}, 404)

        except core.ApiError as e:
            STATS["error"] += 1
            return self._json({"code": -1, "message": f"{e}"}, 502)
        except Exception as e:
            STATS["error"] += 1
            traceback.print_exc()
            return self._json({"code": -1, "message": f"{type(e).__name__}: {e}"}, 500)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--reg-ip", default=os.environ.get("FANQIE_REG_IP", ""),
                    help="手动指定设备注册域名的 IP（默认自动 DoH 解析）")
    ap.add_argument("--no-warmup", action="store_true", help="不预先注册设备")
    ap.add_argument("--token", default="", help="访问口令，等价于环境变量 FANQIE_TOKEN")
    args = ap.parse_args()

    global TOKEN
    if args.token.strip():
        TOKEN = args.token.strip()

    if args.reg_ip:
        pin_register_host(args.reg_ip)
    elif not os.environ.get("FANQIE_NO_DNS_PIN"):
        pin_register_host()

    pref = "/t/" + TOKEN if TOKEN else ""
    print(f"[网关] http://{args.host}:{args.port}  （书源网络导入地址：http://<本机IP>:{args.port}{pref}/source.json）")
    if not args.no_warmup:
        threading.Thread(target=warmup, daemon=True).start()

    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    srv.daemon_threads = True
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n[网关] 退出")
        srv.server_close()


if __name__ == "__main__":
    main()
