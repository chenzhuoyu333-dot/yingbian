# 后台隐藏启动后端：黑屏、锁屏、关掉这个窗口都不影响服务
#
# 用法：双击根目录的「后台启动后端.bat」，或
#       powershell -ExecutionPolicy Bypass -File tools\start-backend-hidden.ps1
# 停止：双击「停止后端.bat」

param([int]$Port = 8000)

$ErrorActionPreference = "Continue"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

function Line($text, $color = "Gray") { Write-Host $text -ForegroundColor $color }

# 本机端口是否已经在监听（不要用 Get-NetTCPConnection -State Listen，个别机器 State 为空）
function Test-Port([int]$p) {
    try {
        $client = New-Object System.Net.Sockets.TcpClient
        $iar = $client.BeginConnect("127.0.0.1", $p, $null, $null)
        if (-not $iar.AsyncWaitHandle.WaitOne(400)) { $client.Close(); return $false }
        $client.EndConnect($iar)
        $client.Close()
        return $true
    } catch { return $false }
}

function Get-PortOwner([int]$p) {
    $line = netstat -ano | Select-String (":" + $p + "\s+.*LISTENING\s+(\d+)\s*$") | Select-Object -First 1
    if ($line -and $line.Matches.Count -gt 0) { return $line.Matches[0].Groups[1].Value }
    return 0
}

function Show-Addresses([int]$p) {
    $ips = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254*" } |
        ForEach-Object { $_.IPAddress })
    if ($ips.Count -eq 0) {
        $ips = @(ipconfig | Select-String "IPv4" | ForEach-Object { ($_.Line -split ":")[-1].Trim() } |
            Where-Object { $_ -notlike "127.*" -and $_ -notlike "169.254*" })
    }
    foreach ($ip in $ips) { Line ("    http://" + $ip + ":$p") "White" }
}

# 已经在跑就不重复启动
if (Test-Port $Port) {
    $procId = Get-PortOwner $Port
    Line "后端已经在运行了（PID $procId），没有重复启动。" "Green"
    Write-Host ""
    Line "手机该填的地址：" "Cyan"
    Show-Addresses $Port
    Start-Sleep -Seconds 3
    exit 0
}

# 找 Python 3.10+
$python = $null
foreach ($candidate in @("python", "py")) {
    try {
        $ver = & $candidate --version 2>&1
        if ($ver -match "Python (\d+)\.(\d+)") {
            $major = [int]$Matches[1]; $minor = [int]$Matches[2]
            if ($major -ge 3 -and $minor -ge 10) { $python = $candidate; break }
        }
    } catch { }
}
if (-not $python) {
    Line "没找到 Python 3.10+，先运行一次「启动后端.bat」按提示装好环境。" "Red"
    Start-Sleep -Seconds 6
    exit 1
}

$logDir = Join-Path $repo "logs"
if (-not (Test-Path $logDir)) { New-Item -ItemType Directory -Path $logDir | Out-Null }
$outLog = Join-Path $logDir "backend.out.log"
$errLog = Join-Path $logDir "backend.err.log"

$proc = Start-Process -FilePath $python `
    -ArgumentList @("-m", "uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", $Port) `
    -WorkingDirectory $repo `
    -WindowStyle Hidden `
    -PassThru `
    -RedirectStandardOutput $outLog `
    -RedirectStandardError $errLog

Set-Content -Path (Join-Path $repo "logs\backend.pid") -Value $proc.Id -Encoding ASCII

# 等它真正开始监听（最多 15 秒）
$ok = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Milliseconds 500
    if (Test-Port $Port) { $ok = $true; break }
    if ($proc.HasExited) { break }
}

Write-Host ""
if ($ok) {
    Line "后端已在后台启动（PID $($proc.Id)），这个窗口马上会自己关掉。" "Green"
    Line "之后黑屏、锁屏、关窗口都不影响；要停就双击「停止后端.bat」。" "Gray"
    Write-Host ""
    Line "手机该填的地址：" "Cyan"
    Show-Addresses $Port
    Line ""
    Line "提示：电脑睡眠/休眠时服务仍会暂停，电源设置里把【睡眠】改成【从不】。" "Yellow"
    Start-Sleep -Seconds 4
} else {
    Line "启动失败，最近几行错误如下：" "Red"
    if (Test-Path $errLog) { Get-Content $errLog -Tail 15 }
    Line "完整日志在 logs\backend.err.log" "Gray"
    Start-Sleep -Seconds 8
    exit 1
}
