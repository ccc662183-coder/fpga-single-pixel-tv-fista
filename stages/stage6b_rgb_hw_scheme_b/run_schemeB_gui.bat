@echo off
chcp 65001 >nul
cd /d "%~dp0"
python stage6b_schemeB_gui.py
if errorlevel 1 (
  echo GUI failed. Install python -m pip install -r requirements_schemeB_gui.txt
  pause
)
