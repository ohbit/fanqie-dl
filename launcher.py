#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
统一入口：
  FanqieDL                 → 图形界面
  FanqieDL --cli           → 原始交互式命令行
  FanqieDL --selftest      → 自检（CI 用，验证签名实现齐全）

打包成单文件后 MUST 通过本文件启动，因为要把运行时目录
从 PyInstaller 的临时解包目录重定向到用户数据目录。
"""

import sys


def _selftest():
    import fanqie_all as core
    import gui

    need = ["x_gorgon", "assemble_helios", "assemble_medusa",
            "sign_request", "sign_get", "sign_post", "fetch_one",
            "get_directory", "do_download", "DevicePool"]
    missing = [n for n in need if not hasattr(core, n)]
    if missing:
        print("缺少关键实现：" + ", ".join(missing))
        return 1
    print(f"app 版本 : {core.VERSION_NAME} ({core.VERSION_CODE})")
    print(f"接口主机 : {core.API_HOST}")
    print(f"数据目录 : {gui.user_data_dir()}")
    print("selftest ok")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("--cli", "-c", "cli"):
        import fanqie_all as core
        import gui
        gui.bind_paths()
        return core.main()
    if argv and argv[0] == "--selftest":
        return _selftest()

    import gui
    return gui.run()


if __name__ == "__main__":
    raise SystemExit(main())
