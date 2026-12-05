# Cat Game — проекты сборки APK и EXE

В архиве лежит исходный код игры (`main.py`) и конфигурации для двух платформ.

## Проверка исходника
Исходный Python-файл прошёл `py_compile` в среде подготовки архива. Это подтверждает синтаксис, но не заменяет запуск игры с Kivy на устройстве.

## Windows EXE
1. Используй Windows 10/11 и установи Python 3.11 (64-bit) с python.org.
2. Распакуй архив.
3. Запусти `build\build_windows.bat`.
4. Результат: `dist\CatGame\CatGame.exe`.

Важно: распространяй всю папку `dist\CatGame`, а не один EXE — в ней находятся библиотеки Kivy и SDL2.

## Android APK
Нужен Linux или WSL2 (Ubuntu), Java 17 и доступ в интернет для загрузки Android SDK/NDK и Python-for-Android.
1. Установи системные пакеты:
   `sudo apt update`
   `sudo apt install -y git zip unzip openjdk-17-jdk python3-pip python3-venv build-essential autoconf libtool pkg-config zlib1g-dev libncurses-dev libffi-dev libssl-dev cmake`
2. Перейди в каталог проекта и выполни:
   `bash build/build_android.sh`
3. APK появится в каталоге `bin/`.

Сборка APK не выполняется в Pydroid 3. Первая сборка может занять значительное время и скачать несколько гигабайт инструментов.

## Автоматическая сборка через GitHub Actions
В `.github/workflows/build.yml` добавлен workflow:
- Windows job создаёт папку с EXE и загружает её как artifact.
- Android job собирает APK и загружает его как artifact.

Чтобы использовать: создай GitHub-репозиторий, загрузи в него содержимое этого проекта и запусти workflow во вкладке Actions. Результаты скачиваются из завершённого запуска workflow.

## Что реально проверено
- `main.py` успешно прошёл `python -m py_compile`.
- Сборка APK/EXE здесь не была выполнена: в текущей среде отсутствуют Kivy, Buildozer, PyInstaller, Android SDK/NDK и Windows-компилятор; сетевой доступ к PyPI недоступен.
- Поэтому этот архив — воспроизводимый проект сборки, а не уже собранные установщики. Не устанавливай APK/EXE из неизвестных источников.
