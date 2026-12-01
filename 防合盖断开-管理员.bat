@echo off
chcp 65001 >nul
title 应变 - 防止合盖断开（管理员）

rem ============================================================
rem  笔记本合盖后手机连不上，是因为进入了「现代待机 S0」：
rem  系统把后台进程（含后端）挂起，网络看着还连着，实际不响应。
rem
rem  这个脚本做三件事：
rem    1. 合盖不睡眠（插电 + 电池都设）
rem    2. 插电时永不自动睡眠 / 不自动休眠
rem    3. 让后端进程（python.exe）阻止系统睡眠
rem
rem  ⚠ 需要管理员权限。右键 → 以管理员身份运行。
rem  想恢复：控制面板 → 电源选项 → 还原默认设置。
rem ============================================================

net session >nul 2>&1
if %errorlevel% neq 0 (
    echo [错误] 需要管理员权限。
    echo 请右键这个文件 - 以管理员身份运行。
    pause
    exit /b 1
)

echo === 1. 合盖不睡眠 ===
powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0
powercfg /setdcvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0
echo    完成

echo === 2. 插电时永不睡眠 ===
powercfg /setacvalueindex SCHEME_CURRENT SUB_SLEEP STANDBYIDLE 0
powercfg /setacvalueindex SCHEME_CURRENT SUB_SLEEP HIBERNATEIDLE 0
powercfg /setacvalueindex SCHEME_CURRENT SUB_SLEEP UNATTENDSLEEP 0
powercfg /change monitor-timeout-ac 15
echo    完成

echo === 3. 让后端进程阻止系统睡眠 ===
powercfg /requestsoverride PROCESS python.exe SYSTEM
echo    完成（后端运行期间系统不会睡）

echo === 4. 应用方案 ===
powercfg /setactive SCHEME_CURRENT
echo    完成

echo.
echo === 校验 ===
powercfg /query SCHEME_CURRENT SUB_BUTTONS LIDACTION | findstr /C:"当前交流" /C:"当前直流"
powercfg /query SCHEME_CURRENT SUB_SLEEP STANDBYIDLE | findstr /C:"当前交流"

echo.
echo ============================================================
echo  已设置。现在合盖后台仍会运行，手机可以继续连。
echo.
echo  补充两点：
echo   · 合盖后屏幕会关，但系统不睡；耗电会比平时快
echo   · 如果换网络（如热点切回校园网），IP 会变，需重新打包
echo    或让 App 用「自动寻找服务器」
echo ============================================================
pause
