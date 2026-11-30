# 停止后台运行的后端
param([int]$Port = 8000)

$ErrorActionPreference = "Continue"
$repo = Split-Path -Parent $PSScriptRoot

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

if (-not (Test-Port $Port)) {
    Write-Host "端口 $Port 上没有正在运行的后端。" -ForegroundColor Yellow
    Start-Sleep -Seconds 3
    exit 0
}

$procs = @(netstat -ano | Select-String (":" + $Port + "\s+.*LISTENING\s+(\d+)\s*$") |
    ForEach-Object { $_.Matches[0].Groups[1].Value } | Select-Object -Unique)

foreach ($procId in $procs) {
    try {
        $p = Get-Process -Id $procId -ErrorAction Stop
        Write-Host ("正在停止 " + $p.ProcessName + "（PID " + $procId + "）…") -ForegroundColor Cyan
        Stop-Process -Id $procId -Force
    } catch {
        Write-Host ("停止 PID " + $procId + " 失败：" + $_.Exception.Message) -ForegroundColor Red
    }
}

Remove-Item (Join-Path $repo "logs\backend.pid") -ErrorAction SilentlyContinue
Start-Sleep -Seconds 1
if (-not (Test-Port $Port)) {
    Write-Host "已停止，端口已释放。" -ForegroundColor Green
} else {
    Write-Host "还在监听，可能被别的程序占用，用「检查后端.bat」看看。" -ForegroundColor Yellow
}
Start-Sleep -Seconds 2
