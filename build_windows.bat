@echo off
setlocal
cd /d "%~dp0"
echo === Cat Game Windows EXE build ===
where py >nul 2>nul
if errorlevel 1 (
  echo Python 3.11 or 3.12 is required. Install it from python.org and enable Add Python to PATH.
  pause
  exit /b 1
)
if not exist .venv (
  py -3.11 -m venv .venv
  if errorlevel 1 py -3.12 -m venv .venv
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install "kivy[base]==2.3.1" pyinstaller
if errorlevel 1 (
  echo Dependency installation failed.
  pause
  exit /b 1
)
python -m PyInstaller --noconfirm --clean --onedir --windowed --name CatGame --collect-all kivy --collect-all kivy_deps.sdl2 --collect-all kivy_deps.glew --collect-all kivy_deps.angle main.py
if errorlevel 1 (
  echo EXE build failed. See the error above.
  pause
  exit /b 1
)
echo.
echo BUILD COMPLETE: dist\CatGame\CatGame.exe
echo Copy the whole dist\CatGame folder when distributing; the EXE needs its runtime files.
pause
