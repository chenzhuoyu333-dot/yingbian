@echo off
chcp 65001 >nul
title 拉手机录屏
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0pull-recordings.ps1"
echo.
pause >nul
