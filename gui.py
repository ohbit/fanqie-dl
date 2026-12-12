#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
番茄小说下载器 · 图形界面
================================================================================
只是一层 tkinter 壳，所有下载/签名/解密逻辑全部复用 fanqie_all.py，
不重复实现任何协议细节。这样上游（社区版 fanqie_all.py）更新时替换
单文件即可，GUI 不用跟着改。
"""

import os
import queue
import sys
import threading
import traceback

import fanqie_all as core

APP_TITLE = "番茄小说下载器"
LOG_Q = "log_queue"


# ---------------------------------------------------------------------------
# 打包成单文件后 __file__ 指向临时解包目录（退出即删），
# 设备池 / 断点记录 / 设置必须重定向到用户目录，否则每次启动都重新注册设备。
# ---------------------------------------------------------------------------
def user_data_dir():
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "FanqieDL")
    if sys.platform == "darwin":
        return os.path.join(os.path.expanduser("~"), "Library",
                            "Application Support", "FanqieDL")
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(
        os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "FanqieDL")


def bind_paths():
    """把 core 的运行时目录全部迁到用户数据目录。必须在任何下载动作之前调用。"""
    d = user_data_dir()
    os.makedirs(os.path.join(d, "store"), exist_ok=True)
    core.HERE = d
    core.WORK_DIR = d
    core.PROFILE = os.path.join(d, "profile.json")
    core.POOL_PATH = os.path.join(d, "devices.json")
    core.STORE_DIR = os.path.join(d, "store")
    core.SETTINGS_PATH = os.path.join(d, "settings.json")
    return d


class QueueWriter:
    """把 core 的 print 输出灌进队列，由主线程搬到 Text 控件（tk 非线程安全）。"""

    def __init__(self, q):
        self.q = q

    def write(self, s):
        if s:
            self.q.put(s)
        return len(s)

    def flush(self):
        pass

    def isatty(self):
        return False

    def reconfigure(self, *a, **kw):
        pass


def run():
    bind_paths()
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox

    log_queue = queue.Queue()
    stop_flag = threading.Event()

    # 让「停止」能立刻生效：do_download 每章都会走 fetch_one
    _orig_fetch = core.fetch_one

    def _guarded_fetch(pool, book_id, item_id, pace=None):
        if stop_flag.is_set():
            raise KeyboardInterrupt
        return _orig_fetch(pool, book_id, item_id, pace)

    core.fetch_one = _guarded_fetch

    root = tk.Tk()
    root.title(APP_TITLE)
    root.geometry("900x640")
    root.minsize(760, 520)

    cfg = core.load_settings()

    var_book = tk.StringVar()
    var_dir = tk.StringVar(value=cfg.get("save_dir") or core.get_output_dir())
    var_start = tk.StringVar(value="1")
    var_end = tk.StringVar(value="")
    var_txt = tk.BooleanVar(value=True)
    var_epub = tk.BooleanVar(value=False)
    var_status = tk.StringVar(value="就绪")

    frm = ttk.Frame(root, padding=12)
    frm.pack(fill="x")

    ttk.Label(frm, text="书籍链接 / ID").grid(row=0, column=0, sticky="w", pady=4)
    ent_book = ttk.Entry(frm, textvariable=var_book)
    ent_book.grid(row=0, column=1, columnspan=3, sticky="ew", padx=6, pady=4)

    ttk.Label(frm, text="保存目录").grid(row=1, column=0, sticky="w", pady=4)
    ent_dir = ttk.Entry(frm, textvariable=var_dir)
    ent_dir.grid(row=1, column=1, columnspan=2, sticky="ew", padx=6, pady=4)

    def pick_dir():
        d = filedialog.askdirectory(initialdir=var_dir.get() or os.path.expanduser("~"))
        if d:
            var_dir.set(d)

    ttk.Button(frm, text="浏览…", command=pick_dir, width=8).grid(
        row=1, column=3, sticky="w", pady=4)

    ttk.Label(frm, text="章节范围").grid(row=2, column=0, sticky="w", pady=4)
    range_box = ttk.Frame(frm)
    range_box.grid(row=2, column=1, columnspan=3, sticky="w", padx=6, pady=4)
    ttk.Label(range_box, text="从").pack(side="left")
    ttk.Entry(range_box, textvariable=var_start, width=7).pack(side="left", padx=4)
    ttk.Label(range_box, text="到").pack(side="left")
    ttk.Entry(range_box, textvariable=var_end, width=7).pack(side="left", padx=4)
    ttk.Label(range_box, text="（留空 = 到最后一章）").pack(side="left", padx=6)

    ttk.Label(frm, text="导出格式").grid(row=3, column=0, sticky="w", pady=4)
    fmt_box = ttk.Frame(frm)
    fmt_box.grid(row=3, column=1, columnspan=3, sticky="w", padx=6, pady=4)
    ttk.Checkbutton(fmt_box, text="TXT", variable=var_txt).pack(side="left")
    ttk.Checkbutton(fmt_box, text="EPUB", variable=var_epub).pack(side="left", padx=12)

    frm.columnconfigure(1, weight=1)

    btns = ttk.Frame(root, padding=(12, 0, 12, 8))
    btns.pack(fill="x")
    btn_parse = ttk.Button(btns, text="只解析目录", width=12)
    btn_parse.pack(side="left")
    btn_start = ttk.Button(btns, text="开始下载", width=12)
    btn_start.pack(side="left", padx=8)
    btn_stop = ttk.Button(btns, text="停止", width=8, state="disabled")
    btn_stop.pack(side="left")
    ttk.Label(btns, textvariable=var_status).pack(side="left", padx=16)

    log_box = ttk.Frame(root, padding=(12, 0, 12, 12))
    log_box.pack(fill="both", expand=True)
    text = tk.Text(log_box, wrap="word", height=20, state="disabled",
                   font=("Consolas", 10) if os.name == "nt" else ("Monospace", 10))
    scroll = ttk.Scrollbar(log_box, orient="vertical", command=text.yview)
    text.configure(yscrollcommand=scroll.set)
    text.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")

    def append(s):
        text.configure(state="normal")
        text.insert("end", s)
        text.see("end")
        text.configure(state="disabled")

    def pump():
        try:
            while True:
                append(log_queue.get_nowait())
        except queue.Empty:
            pass
        root.after(120, pump)

    def busy(on):
        btn_start.configure(state="disabled" if on else "normal")
        btn_parse.configure(state="disabled" if on else "normal")
        btn_stop.configure(state="normal" if on else "disabled")

    def worker(fn, *args):
        def body():
            try:
                fn(*args)
            except KeyboardInterrupt:
                print("\n  已停止（进度已保存，重新点开始可续传）")
            except Exception as e:
                print(f"\n  ✗ 出错：{type(e).__name__}: {e}")
                print(traceback.format_exc())
            finally:
                busy(False)
                var_status.set("就绪")

        busy(True)
        var_status.set("运行中…")
        stop_flag.clear()
        threading.Thread(target=body, daemon=True).start()

    def parse_only():
        raw = var_book.get().strip()
        if not raw:
            messagebox.showwarning(APP_TITLE, "先填书籍链接或 ID")
            return

        def job():
            var_status.set("正在解析目录…")
            book_id = core.extract_book_id(raw)
            if not book_id:
                print("  ✗ 解析不出 book_id，换一个链接或直接填数字 ID")
                return
            ids, _titles, locked = core.get_directory(book_id)
            if ids:
                var_end.set(str(len(ids)))
                print(f"  ✓ book_id={book_id}  共 {len(ids)} 章"
                      f"（付费/锁定 {len(locked)} 章，会自动跳过）")

        worker(job)

    def start():
        raw = var_book.get().strip()
        if not raw:
            messagebox.showwarning(APP_TITLE, "先填书籍链接或 ID")
            return
        dir_path = os.path.abspath(os.path.expanduser(var_dir.get().strip()
                                                      or core.get_output_dir()))
        if not (var_txt.get() or var_epub.get()):
            messagebox.showwarning(APP_TITLE, "至少勾选一种导出格式")
            return

        fmt = tuple(k for k, on in (("txt", var_txt.get()), ("epub", var_epub.get())) if on)

        def job():
            os.makedirs(dir_path, exist_ok=True)
            core.OUTPUT_DIR = dir_path
            c = core.load_settings()
            c["save_dir"] = dir_path
            core.save_settings(c)
            var_dir.set(dir_path)

            print(f"\n  保存目录：{dir_path}")
            book_id = core.extract_book_id(raw)
            if not book_id:
                print("  ✗ 解析不出 book_id，换一个链接或直接填数字 ID")
                return
            print(f"  book_id：{book_id}")

            var_status.set("注册设备…")
            pool = core.DevicePool(path=core.POOL_PATH)
            core.ensure_pool(pool)

            var_status.set("取目录…")
            ids, titles, locked = core.get_directory(book_id)
            total = len(ids)
            if not total:
                print("  ✗ 拿不到目录（书可能已下架）")
                return

            try:
                start_ch = max(1, int(var_start.get().strip() or 1))
            except ValueError:
                start_ch = 1
            try:
                end_ch = int(var_end.get().strip() or total)
            except ValueError:
                end_ch = total
            end_ch = max(start_ch, min(end_ch, total))

            name = core.book_name_from_id(book_id)
            var_status.set(f"下载中 第{start_ch}-{end_ch}章")
            core.do_download(book_id, name, start_ch, end_ch, pool,
                             dir_data=(ids, titles, locked), formats=fmt)
            print("\n  ── 本轮结束 ──")

        worker(job)

    def stop():
        stop_flag.set()
        var_status.set("正在停止…")
        print("\n  ⏹ 收到停止请求，当前章节结束后退出")

    btn_parse.configure(command=parse_only)
    btn_start.configure(command=start)
    btn_stop.configure(command=stop)

    def on_close():
        if str(btn_start["state"]) == "disabled":
            if not messagebox.askyesno(APP_TITLE, "正在下载，确定退出？进度已保存，下次可续传。"):
                return
            stop_flag.set()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)

    print("  番茄小说下载器 · 图形界面")
    print(f"  数据目录：{core.WORK_DIR}")
    print("  填书籍链接 → 开始下载。付费/锁定章节匿名设备拿不到，会自动跳过。\n")

    root.after(120, pump)
    root.mainloop()
    return 0


if __name__ == "__main__":
    run()
