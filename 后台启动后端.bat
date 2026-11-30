@echo off
chcp 65001 >nul
title YingBian Backend (background)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\start-backend-hidden.ps1"
