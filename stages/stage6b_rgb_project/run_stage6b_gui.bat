@echo off
chcp 65001 >nul
cd /d "%~dp0"
python stage6b_gui.py
if errorlevel 1 (
  echo.
  echo Please install dependencies: python -m pip install -r requirements.txt
  pause
)
