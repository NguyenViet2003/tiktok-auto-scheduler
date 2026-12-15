@echo off
title TikTok Auto Scheduler v6.3.10
python "%~dp0main.py"
if %errorlevel% neq 0 (
    echo.
    echo [ERROR] Could not start main.py. Code: %errorlevel%
    pause
)
