@echo off
title Packaging Portable Distribution
cd /d "%~dp0\.."

echo ========================================================
echo   Creating portable zip distribution...
echo ========================================================
echo.

if exist "python_runtime\python.exe" (
    "python_runtime\python.exe" scripts\pack_portable.py
) else (
    python scripts\pack_portable.py
)

echo.
pause
