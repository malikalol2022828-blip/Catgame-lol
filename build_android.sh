#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
echo "=== Cat Game Android APK build ==="
if ! command -v java >/dev/null 2>&1; then
  echo "Java is missing. Install OpenJDK 17 first." >&2
  exit 1
fi
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip setuptools wheel
python -m pip install "buildozer" "Cython==0.29.36"
buildozer android debug
echo
echo "APK output is in bin/"
ls -lh bin/*.apk
