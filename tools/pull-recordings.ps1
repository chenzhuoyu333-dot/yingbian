# 一键把手机上的录屏/截图拷到电脑（USB 数据线 + adb）
#
# 用法：
#   1. 手机：设置 → 关于手机 → 连点「版本号」7 次，打开开发者选项
#      开发者选项 → 打开「USB 调试」
#   2. 数据线连电脑，手机弹「允许 USB 调试吗」→ 点允许
#   3. 双击 tools\拉手机视频.bat
#
# 拷完之后素材在：桌面\素材\录屏\（按手机型号分文件夹）

param(
    [string]$Target = "$env:USERPROFILE\Desktop\素材\录屏"
)

$ErrorActionPreference = "Continue"

function Line($text, $color = "Gray") { Write-Host $text -ForegroundColor $color }

$adb = Join-Path $env:LOCALAPPDATA "Android\Sdk\platform-tools\adb.exe"
if (-not (Test-Path $adb)) { $adb = "adb" }

try { $null = & $adb version 2>&1 } catch {
    Line "没找到 adb。" "Red"
    Line "先装 Android SDK platform-tools，或改用数据线复制（见 docs\怎么传视频.md）" "Yellow"
    exit 1
}

Line "" 
Line "正在检测手机..." "Cyan"
$devices = (& $adb devices) | Select-Object -Skip 1 | Where-Object { $_ -match "\S" }
if (-not $devices) {
    Line "没检测到手机。" "Red"
    Line "检查三件事：" "Yellow"
    Line "  1. 数据线是不是只充电的线（换一根能传文件的）" "Yellow"
    Line "  2. 手机有没有弹「允许 USB 调试」，要点允许" "Yellow"
    Line "  3. 开发者选项里的「USB 调试」有没有打开" "Yellow"
    exit 1
}

$model = (& $adb shell getprop ro.product.model 2>$null | Out-String).Trim()
if (-not $model) { $model = "phone" }
$model = $model -replace '[\\/:*?"<>|]', '_'
Line "已连接：$model" "Green"

$dest = Join-Path $Target $model
New-Item -ItemType Directory -Force $dest | Out-Null

# 各家录屏和截图的常见目录，存在才拷
# 华为/荣耀（MagicOS）：录屏在 Pictures/ScreenRecord，截图在 Pictures/Screenshots
# 小米/Redmi：DCIM/ScreenRecorder；OPPO/vivo：Movies/ScreenRecorder 或 DCIM/ScreenRecorder
$dirs = @(
    "/sdcard/Pictures/ScreenRecord",
    "/sdcard/Pictures/ScreenRecords",
    "/sdcard/Pictures/Screenrecords",
    "/sdcard/Pictures/ScreenRecordings",
    "/sdcard/Pictures/Screenshots",
    "/sdcard/DCIM/ScreenRecorder",
    "/sdcard/DCIM/ScreenRecord",
    "/sdcard/Movies/ScreenRecorder",
    "/sdcard/Movies/ScreenRecord",
    "/sdcard/DCIM/Screenshots",
    "/sdcard/DCIM/Camera",
    "/sdcard/Pictures/WeiXin",
    "/sdcard/Android/data/com.tencent.mm/MicroMsg/WeiXin"
)

$total = 0
foreach ($dir in $dirs) {
    $exists = (& $adb shell "[ -d $dir ] && echo yes" 2>$null | Out-String).Trim()
    if ($exists -ne "yes") { continue }
    Line "从 $dir 拷贝..." "Cyan"
    $before = (Get-ChildItem $dest -File -ErrorAction SilentlyContinue).Count
    & $adb pull -a $dir $dest 2>&1 | ForEach-Object { if ($_ -match "pull:|error") { Line "  $_" "DarkGray" } }
    $after = (Get-ChildItem $dest -File -ErrorAction SilentlyContinue).Count
    $total += ($after - $before)
}

Line ""
if ($total -gt 0) {
    Line "拷完 $total 个新文件 → $dest" "Green"
    Start-Process explorer.exe $dest
} else {
    # 常见目录都没有：全盘找最近一天的视频（荣耀/华为有时候存在别的目录）
    Line "常见目录里没找到，正在全盘找最近一天的视频..." "Yellow"
    $found = (& $adb shell "find /sdcard -maxdepth 4 -iname '*.mp4' -mtime -1 2>/dev/null") |
        ForEach-Object { $_.Trim() } |
        Where-Object { $_ -match "\.mp4$" } |
        Select-Object -Unique
    if ($found) {
        foreach ($path in $found) {
            Line "  $path" "DarkGray"
            & $adb pull -a $path $dest 2>&1 | Out-Null
            $total++
        }
        Line "拷完 $total 个文件 → $dest" "Green"
        Start-Process explorer.exe $dest
    } else {
        Line "没找到。两个办法：" "Red"
        Line "  1. 手机相册 → 视频 → 长按录屏 → 分享到电脑（微信/邮件）" "Yellow"
        Line "  2. 告诉我手机里录屏在哪个目录，我把它加进脚本" "Yellow"
        Line "目标文件夹：$dest" "Gray"
    }
}
