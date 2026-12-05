[app]
title = Cat Game
package.name = catgame
package.domain = org.catgame
source.dir = .
source.include_exts = py,txt,json
version = 1.0.0
requirements = python3,kivy,pyjnius
orientation = landscape
fullscreen = 1

# Устройства Android 6.0+; обе распространённые ARM-архитектуры.
android.api = 35
android.build_tools_version = 35.0.0
android.minapi = 23
android.ndk = 27c
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True
android.allow_backup = True
android.enable_androidx = True

# Не включаем ненужные разрешения: игра работает офлайн.
# Сборка запускается из Linux/WSL, не из Pydroid 3.
p4a.bootstrap = sdl2
p4a.branch = master

[buildozer]
log_level = 2
warn_on_root = 1
