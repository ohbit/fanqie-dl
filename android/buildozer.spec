[app]

title = 番茄小说下载器
package.name = fanqiedl
package.domain = org.ohbit

source.dir = .
source.include_exts = py,png,jpg,kv,atlas,otf,ttf,json,txt
source.include_patterns = assets/*

version = 1.0

# 只要 arm64（覆盖 MIX 2 与 12S Pro），需要 32 位再加 armeabi-v7a
android.archs = arm64-v8a
android.minapi = 24
android.api = 33
android.ndk = 25b

android.accept_sdk_license = True
android.permissions = INTERNET,ACCESS_NETWORK_STATE,WRITE_EXTERNAL_STORAGE,READ_EXTERNAL_STORAGE,MANAGE_EXTERNAL_STORAGE
android.allow_backup = True
android.release_artifact = aab

orientation = portrait
fullscreen = 0
android.statusbar_hidden = 0

# 屏幕键盘弹出时不要顶掉整页
android.entrypoint = org.kivy.android.PythonActivity
android.presplash_color = #16161c

# 只留必要项：kivy 会自动带上 android/pyjnius；证书由 openssl recipe 提供
requirements = python3,kivy==2.3.0,openssl

# p4a master 的 python3 recipe 已跳到 3.14，pyjnius 1.7.0 / kivy 2.3.0 没有对应 wheel，
# 会直接构建失败；钉在 2024.01.21（Python 3.11 + pyjnius 1.6.1）稳定可用。
p4a.branch = v2024.01.21
p4a.local_recipes =

[buildozer]

log_level = 2
warn_on_root = 1
