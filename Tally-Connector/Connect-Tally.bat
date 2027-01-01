@echo off
setlocal
title Stockbook - Connect Tally
echo.
echo   STOCKBOOK - connect this computer's Tally
echo   It only reads Tally. Nothing in Tally is changed.
echo.
set "SB_FILE=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$t = [IO.File]::ReadAllText($env:SB_FILE); & ([scriptblock]::Create($t.Substring($t.LastIndexOf('#SETUP-PART'))))"
echo.
if not defined SB_NO_PAUSE pause
exit /b
#SETUP-PART
$ErrorActionPreference = "Stop"
$server = "@@SERVER@@"
$code = "@@CODE@@"
try {
    try { [Net.ServicePointManager]::SecurityProtocol = [Enum]::ToObject([Net.SecurityProtocolType], 3072) } catch {}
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
