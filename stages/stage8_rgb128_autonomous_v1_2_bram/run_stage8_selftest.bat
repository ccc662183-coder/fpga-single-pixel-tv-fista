@echo off
chcp 65001 >nul
cd /d "%~dp0"
python scripts\rgb128_autonomous_run.py --self-test
if errorlevel 1 (echo [FAIL] Stage-8 preflight; check Python environment.)
pause
