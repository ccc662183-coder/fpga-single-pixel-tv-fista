@echo off
chcp 65001 >nul
cd /d "%~dp0"
python tests\test_stage6b.py
if errorlevel 1 goto fail
python tests\test_board_adapter_mock.py
if errorlevel 1 goto fail
echo ALL OFFLINE TESTS PASSED - no real FPGA was used.
pause
exit /b 0
:fail
echo Stage-6B self-test FAILED.
pause
exit /b 1
