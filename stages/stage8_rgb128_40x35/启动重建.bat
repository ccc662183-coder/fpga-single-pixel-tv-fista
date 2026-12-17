@echo off
setlocal
pushd "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "S8PY=python"
if exist ".venv\Scripts\python.exe" set "S8PY=.venv\Scripts\python.exe"
"%S8PY%" scripts\verify.py --hardware
if errorlevel 1 goto fail
"%S8PY%" host\stage8_gui.py
if errorlevel 1 goto fail
popd
exit /b 0
:fail
echo Check README.md, Python and the bitstream checksum.
pause
popd
exit /b 1
