@echo off
setlocal
title Stockbook - Connect Tally
echo.
echo   STOCKBOOK - connect this computer's Tally
echo   It only reads Tally. Nothing in Tally is changed.
echo.
rem Windows 7 is version 6.1. XP (5.x) and Vista (6.0) are too old; an unreadable version just goes on.
if not defined SB_VER for /f "tokens=2 delims=[]" %%v in ('ver') do for /f "tokens=2" %%w in ("%%v") do set "SB_VER=%%w"
for /f "tokens=1,2 delims=." %%a in ("%SB_VER%") do (
  if %%a LSS 6 goto :old
  if "%%a.%%b"=="6.0" goto :old
)
set "SB_FILE=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$t = [IO.File]::ReadAllText($env:SB_FILE); & ([scriptblock]::Create($t.Substring($t.LastIndexOf('#SETUP-PART'))))"
echo.
if not defined SB_NO_PAUSE pause
exit /b
:old
echo   STOPPED: this Windows is too old for Stockbook.
echo   It needs Windows 7, 8, 10 or 11. Nothing was installed.
echo   Run this file on a computer with a newer Windows where Tally also opens.
echo.
if not defined SB_NO_PAUSE pause
exit /b
#SETUP-PART
$ErrorActionPreference = "Stop"
$server = "@@SERVER@@"
$code = "@@CODE@@"
try {
    try { [Net.ServicePointManager]::SecurityProtocol = [Enum]::ToObject([Net.SecurityProtocolType], 3072) } catch { $noTls = $true }
    function Get-Bytes([string]$method, [string]$path, [string]$key) {
        $q = [Net.HttpWebRequest]::Create($server + $path)
        $q.Method = $method; $q.Timeout = 60000; $q.AllowAutoRedirect = $false; $q.UserAgent = "Stockbook-connector-setup"
        $q.Headers.Add("X-Stockbook-Key", $key)
        if ($method -eq "POST") { $q.ContentLength = 0 }
        $a = $q.GetResponse()
        $in = $a.GetResponseStream()
        $ms = New-Object IO.MemoryStream
        $part = New-Object byte[] 65536
        while (($n = $in.Read($part, 0, $part.Length)) -gt 0) { $ms.Write($part, 0, $n) }
        $a.Close()
        return , $ms.ToArray()
    }
    $dir = Join-Path ([Environment]::GetFolderPath("LocalApplicationData")) "Stockbook Tally"
    if ($env:SB_DIR) { $dir = $env:SB_DIR }
    $null = New-Item -ItemType Directory -Force -Path $dir
    $got = @{}
    try {
        foreach ($l in [Text.Encoding]::UTF8.GetString((Get-Bytes "POST" "/api/tally/pair" $code)).Split("`n")) { $i = $l.IndexOf("="); if ($i -gt 0) { $got[$l.Substring(0, $i)] = $l.Substring($i + 1).Trim() } }
    } catch {
        $x = $_.Exception; while ($x -and $x -isnot [Net.WebException]) { $x = $x.InnerException }
        if ($x -and $x.Response) { throw "This file is too old or was used before. Download a new one in Stockbook: Settings, Tally connection, Connect Tally." }
        if ($noTls -or ($x -and ("SecureChannelFailure", "TrustFailure") -contains "$($x.Status)")) { throw "Windows could not make a safe connection to Stockbook. Check the date and time of this computer, install the Windows updates (on Windows 7 also Service Pack 1), and run this file again." }
        throw "No connection to Stockbook. Check the internet on this computer and run this file again."
    }
    $script = Get-Bytes "GET" "/api/tally/connector-script" $got["key"]
    $sha = [BitConverter]::ToString((New-Object Security.Cryptography.SHA256Managed).ComputeHash($script)).Replace("-", "").ToLower()
    if ($sha -ne $got["sha256"]) { throw "The connector did not arrive whole. Run this file again." }
    $file = Join-Path $dir "stockbook-connector.ps1"
    [IO.File]::WriteAllBytes($file, $script)
    $env:SB_KEY = $got["key"]
    $more = @()
    if ($env:SB_PORT) { $more = @("-TallyPort", $env:SB_PORT, "-NoTask") }
    & (Get-Process -Id $PID).Path -NoProfile -ExecutionPolicy Bypass -File $file -Install -Server $server @more
} catch {
    Write-Host "  STOPPED: $($_.Exception.Message)" -ForegroundColor Red
}
