@echo off
chcp 65001 >nul
cd /d "%~dp0"
python scripts\preflight.py
if errorlevel 1 goto error
python scripts\rgb_hw_run.py --self-test
if errorlevel 1 goto error
echo [PASS] Host protocol + fixture static checks. Vivado RTL simulation is still mandatory.
pause
exit /b 0
:error
echo [FAIL] Offline checks failed.
pause
exit /b 1
