@echo off
chcp 65001 >nul
cd /d "%~dp0"
python scripts\offline_verify.py
if errorlevel 1 (
  echo [FAIL] Offline vectors or source integrity did not match.
) else (
  echo [PASS] Offline vectors checked. Next run Vivado XSim separately.
)
pause
