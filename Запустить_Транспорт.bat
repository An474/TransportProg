@echo off
chcp 65001 >nul
title Информационная система транспортного отдела (LocalLogistic)
cd /d "%~dp0"

set "READY_TO_RUN=0"
if exist "python_runtime\python.exe" if exist "frontend\dist\index.html" (
    set "READY_TO_RUN=1"
)
if exist "backend\venv\Scripts\python.exe" if exist "frontend\dist\index.html" (
    set "READY_TO_RUN=1"
)

if "%READY_TO_RUN%"=="0" (
    echo ======================================================================
    echo   Первый запуск: автоматическая установка зависимостей и сборка...
    echo   Это займет 1-3 минуты при первом открытии с GitHub.
    echo ======================================================================
    echo.
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy\install_windows.ps1"
    if %ERRORLEVEL% NEQ 0 (
        echo.
        echo [ОШИБКА] Не удалось автоматически подготовить окружение.
        pause
        exit /b %ERRORLEVEL%
    )
)

if exist "backend\venv\Scripts\python.exe" (
    "backend\venv\Scripts\python.exe" run.py
) else if exist "python_runtime\python.exe" (
    "python_runtime\python.exe" run.py
) else (
    python run.py
)

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo Произошла ошибка при работе приложения.
    pause
)
