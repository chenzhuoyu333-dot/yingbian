@echo off
chcp 65001 >nul
title YingBian Backend (stop)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\stop-backend.ps1"
