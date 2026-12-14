@echo off
cd /d "%~dp0"
python stage7f_gui.py
if errorlevel 1 pause
