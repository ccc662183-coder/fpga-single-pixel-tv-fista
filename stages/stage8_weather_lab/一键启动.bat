@echo off
setlocal
pushd "%~dp0"
set PYTHONUTF8=1
set PYTHONDONTWRITEBYTECODE=1
set PYTHONPATH=
set PYTHONHOME=
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -B "code\launch.pyw"
    goto done
)
if exist "%LOCALAPPDATA%\Programs\Python\Python313\pythonw.exe" (
    start "" "%LOCALAPPDATA%\Programs\Python\Python313\pythonw.exe" -B "code\launch.pyw"
    goto done
)
where pyw.exe >nul 2>&1
if not errorlevel 1 (
    start "" pyw.exe -3.13 -B "code\launch.pyw"
    goto done
)
where pythonw.exe >nul 2>&1
if not errorlevel 1 (
    start "" pythonw.exe -B "code\launch.pyw"
    goto done
)
echo Install 64-bit Python 3.13 with the packages in requirements.txt.
echo See README.md for setup.
pause
:done
popd
endlocal
