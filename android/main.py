#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
番茄小说下载器 · Android GUI 壳

核心逻辑复用仓库根目录的 fanqie_all.py（社区版，已适配 5 签名章节接口），
本文件只做三件事：
  1. 把 /sdcard/Download/番茄小说 设为默认成品目录（不可写则回退应用私有目录）
  2. 用 Kivy 提供「输入书名 → 选章数 → 开始下载 → 看进度」的界面
  3. 把核心的 stdout 重定向到界面日志区（核心是纯 print 驱动的）
"""

import os
import re
import sys
import threading
import traceback

# ---- 必须在 import 核心之前定好输出目录 ----
APP_DIR = os.path.dirname(os.path.abspath(__file__))
SD_DOWNLOAD = "/storage/emulated/0/Download/番茄小说"
PRIVATE_DOWNLOAD = os.path.join(APP_DIR, "output")


def _pick_output_dir():
    for d in (SD_DOWNLOAD, PRIVATE_DOWNLOAD):
        try:
            os.makedirs(d, exist_ok=True)
            p = os.path.join(d, ".w")
            with open(p, "w", encoding="utf-8") as f:
                f.write("1")
            os.remove(p)
            return d
        except OSError:
            continue
    return PRIVATE_DOWNLOAD


OUTPUT_DIR = _pick_output_dir()
os.environ["FANQIE_OUTPUT"] = OUTPUT_DIR

from kivy.app import App                                    # noqa: E402
from kivy.clock import Clock                                # noqa: E402
from kivy.core.text import LabelBase                        # noqa: E402
from kivy.metrics import dp                                 # noqa: E402
from kivy.uix.boxlayout import BoxLayout                    # noqa: E402
from kivy.uix.button import Button                          # noqa: E402
from kivy.uix.label import Label                            # noqa: E402
from kivy.uix.scrollview import ScrollView                  # noqa: E402
from kivy.uix.spinner import Spinner                        # noqa: E402
from kivy.uix.textinput import TextInput                    # noqa: E402

import fanqie_all as core                                   # noqa: E402

# 手机上启动就注册 8 台设备太慢，改成 3 台且复用设备池
core.FRESH_ON_EACH_RUN = False
core.FRESH_COUNT = 3

CJK_FONT = None
for _name in ("NotoSansSC-Regular.otf", "NotoSansSC-Regular.ttc", "wqy-microhei.ttc"):
    _p = os.path.join(APP_DIR, "assets", _name)
    if os.path.exists(_p):
        CJK_FONT = _p
        break
if CJK_FONT:
    LabelBase.register(name="Roboto",
                       fn_regular=CJK_FONT,
                       fn_bold=CJK_FONT)

BG = (0.09, 0.09, 0.11, 1)
FG = (0.92, 0.92, 0.94, 1)
ACCENT = (0.98, 0.42, 0.20, 1)


class LogWriter:
    """把核心里的 print 收进队列，由 UI 线程消费。"""

    def __init__(self, q):
        self.q = q

    def write(self, s):
        if s:
            self.q.put(s)
        return len(s) if s else 0

    def flush(self):
        pass

    def isatty(self):
        return False

    def reconfigure(self, **kw):
        pass


class Root(BoxLayout):
    def __init__(self, **kw):
        super().__init__(orientation="vertical", padding=dp(12), spacing=dp(8), **kw)
        self.busy = False

        title = Label(text="番茄小说下载器", size_hint_y=None, height=dp(40),
                      font_size=dp(22), bold=True, color=ACCENT)
        self.add_widget(title)

        self.book = TextInput(hint_text="书名 / 书籍链接 / 书籍ID",
                              multiline=False, size_hint_y=None, height=dp(46),
                              font_size=dp(16))
        self.add_widget(self.book)

        self.range = TextInput(hint_text="章数：空=全本，50=前50章，100-200=区间",
                               multiline=False, size_hint_y=None, height=dp(46),
                               font_size=dp(16))
        self.add_widget(self.range)

        row = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(8))
        self.fmt = Spinner(text="TXT", values=("TXT", "TXT + EPUB", "仅 EPUB"),
                           size_hint_x=0.42, font_size=dp(15))
        row.add_widget(self.fmt)
        self.act = Button(text="开始下载", background_color=ACCENT,
                          font_size=dp(16))
        self.act.bind(on_release=self.on_start)
        row.add_widget(self.act)
        self.add_widget(row)

        self.status = Label(text=f"保存位置：{OUTPUT_DIR}", size_hint_y=None,
                            height=dp(36), font_size=dp(12), color=FG,
                            halign="left", valign="middle", text_size=(None, None))
        self.status.bind(size=lambda *a: setattr(self.status, "text_size",
                                                 (self.status.width, None)))
        self.add_widget(self.status)

        sv = ScrollView(do_scroll_x=False)
        self.log = Label(text="就绪。输入书名后点「开始下载」。\n",
                         size_hint_y=None, font_size=dp(12), color=FG,
                         halign="left", valign="top", markup=False)
        self.log.bind(width=lambda *a: setattr(self.log, "text_size", (self.log.width, None)))
        self.log.bind(texture_size=lambda *a: setattr(self.log, "height", self.log.texture_size[1]))
        sv.add_widget(self.log)
        self.add_widget(sv)

        self._buf = []
        self._event = Clock.schedule_interval(self._drain, 0.2)

    # ---------- 日志 ----------
    def push(self, text):
        self._buf.append(text)

    def _drain(self, _dt):
        if not self._buf:
            return
        chunk = "".join(self._buf)
        self._buf = []
        self.log.text += chunk
        if len(self.log.text) > 40000:
            self.log.text = self.log.text[-30000:]
        return True

    # ---------- 交互 ----------
    def set_busy(self, busy):
        self.busy = busy
        self.act.disabled = busy
        self.act.text = "下载中…" if busy else "开始下载"

    def on_start(self, *_):
        if self.busy:
            return
        q = self.book.text.strip()
        if not q:
            self.status.text = "先输入书名 / 链接 / 书籍 ID"
            return
        rng = self.range.text.strip()
        fmt = self.fmt.text
        formats = []
        if fmt in ("TXT", "TXT + EPUB"):
            formats.append("txt")
        if fmt in ("TXT + EPUB", "仅 EPUB"):
            formats.append("epub")
        self.set_busy(True)
        self.status.text = "准备中…"
        threading.Thread(target=self._work, args=(q, rng, tuple(formats)),
                         daemon=True).start()

    # ---------- 后台任务 ----------
    def _work(self, q, rng, formats):
        old_out = sys.stdout
        sys.stdout = LogWriter(self)
        try:
            self._run(q, rng, formats)
        except Exception:
            self.push("\n[异常]\n" + traceback.format_exc()[-2000:] + "\n")
        finally:
            sys.stdout = old_out
            Clock.schedule_once(lambda *_: self.set_busy(False), 0)

    def _run(self, q, rng, formats):
        bid = core.extract_book_id(q)
        name = None
        if not (bid and (q.isdigit() or q.startswith("http"))):
            self.push(f"搜索：{q}\n")
            books = core.search_books(q, 10)
            if not books:
                self.push("没搜到，换个关键词或直接贴书籍链接。\n")
                return
            for i, b in enumerate(books[:5], 1):
                self.push(f"  {i}. {b['name']}  [{b['book_id']}]\n")
            bid, name = books[0]["book_id"], books[0]["name"]
            self.push(f"取第一条：{name}\n")

        start, end = self._parse_range(rng)
        pool = core.DevicePool()
        try:
            pool.ensure(3)
        except Exception as e:
            self.push(f"设备注册异常：{e}\n")

        try:
            ids, titles, locked = core.get_directory(bid)
        except Exception as e:
            self.push(f"取目录失败：{e}\n")
            return
        self.push(f"目录：{len(ids)} 章，锁定 {len(locked)} 章\n")
        dir_data = (ids, titles, locked)

        end = min(end, len(ids)) if end else len(ids)
        self.status.text = f"下载中：{(name or bid)[:20]}  第 {start}-{end} 章"
        core.do_download(bid, name or f"book_{bid}", start, end, pool,
                         dir_data=dir_data, formats=formats)
        self.status.text = f"完成。文件在：{core.get_output_dir()}"

    @staticmethod
    def _parse_range(s):
        s = (s or "").strip().lower()
        if s in ("", "a", "all", "全本"):
            return 1, 10 ** 9
        m = re.fullmatch(r"(\d+)\s*-\s*(\d+)", s)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            return max(1, min(a, b)), max(a, b)
        if s.isdigit():
            return 1, max(1, int(s))
        return 1, 10 ** 9


class FanqieApp(App):
    def build(self):
        self.title = "番茄小说下载器"
        return Root()

    def on_start(self):
        try:
            from android.permissions import request_permissions, Permission
            request_permissions([
                Permission.INTERNET,
                Permission.WRITE_EXTERNAL_STORAGE,
                Permission.READ_EXTERNAL_STORAGE,
            ])
        except Exception:
            pass


if __name__ == "__main__":
    FanqieApp().run()
