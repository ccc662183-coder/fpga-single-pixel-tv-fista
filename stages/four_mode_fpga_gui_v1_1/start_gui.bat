@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -c "import numpy, PIL, serial, tkinter" 2>nul || (
    echo Installing required Python packages...
    python -m pip install -r requirements.txt || (pause & exit /b 1)
)
python four_mode_gui.py
if errorlevel 1 pause
