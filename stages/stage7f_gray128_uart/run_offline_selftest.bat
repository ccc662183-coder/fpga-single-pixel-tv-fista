@echo off
cd /d "%~dp0"
python scripts\stage7f_board_run.py --self-test
if errorlevel 1 exit /b 1
pause
