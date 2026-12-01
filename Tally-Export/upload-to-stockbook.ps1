# Stockbook - send new items and purchase bills from Tally Prime to your Stockbook server.
# Runs on the Tally computer, every 30 minutes (set up by Setup-Auto-Upload.bat).
# Settings are in upload-settings.txt next to this script:
#   server=https://yourshop.duckdns.org
#   key=<Tally upload key from Stockbook > Settings > Keys for other computers>
#   years=10          (how far back the FIRST upload reads)
# If Tally is closed it simply tries again next time; an interrupted first upload continues
# where it stopped. A log is kept in upload-log.txt.
param([switch]$Test)

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$TallyUrl = "http://localhost:9000"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Settings = Join-Path $Here "upload-settings.txt"
$LastFile = Join-Path $Here "last-upload-date.txt"
$ResumeFile = Join-Path $Here "upload-resume-date.txt"
$Log = Join-Path $Here "upload-log.txt"

function Log($msg) {
    $line = "{0:yyyy-MM-dd HH:mm}  {1}" -f (Get-Date), $msg
    Add-Content -Path $Log -Value $line
    Write-Host "  $msg"
}

function Read-Settings {
    if (-not (Test-Path $Settings)) { throw "upload-settings.txt is missing. Run Setup-Auto-Upload.bat first." }
    $s = @{}
    foreach ($l in Get-Content $Settings) {
        if ($l -match "^\s*([a-z]+)\s*=\s*(.*?)\s*$") { $s[$Matches[1]] = $Matches[2] }
    }
    if (-not $s["server"] -or -not $s["key"]) { throw "upload-settings.txt needs server= and key= lines." }
    $s["server"] = $s["server"].TrimEnd("/")
    if (-not $s["years"]) { $s["years"] = "10" }
    return $s
}

function Invoke-Tally([string]$body) {
    $wc = New-Object System.Net.WebClient
    $wc.Proxy = $null
    $wc.Headers.Add("Content-Type", "text/xml; charset=utf-8")
    try {
        $bytes = $wc.UploadData($TallyUrl, "POST", [System.Text.Encoding]::UTF8.GetBytes($body))
    } catch {
        throw "TALLY_CLOSED"
    }
    $text = [System.Text.Encoding]::UTF8.GetString($bytes)
    if ($bytes.Length -gt 1 -and $bytes[1] -eq 0) { $text = [System.Text.Encoding]::Unicode.GetString($bytes) }
    if ($text -match "<LINEERROR>(.*?)</LINEERROR>") { throw "Tally said: $($Matches[1])" }
    return ,$bytes
}

function Send-ToStockbook($cfg, [byte[]]$bytes) {
    $wc = New-Object System.Net.WebClient
    $wc.Headers.Add("Content-Type", "application/xml")
    $wc.Headers.Add("X-Stockbook-Key", $cfg["key"])
    try {
        $resp = $wc.UploadData("$($cfg['server'])/api/tally/push", "POST", $bytes)
        return [System.Text.Encoding]::UTF8.GetString($resp)
    } catch [System.Net.WebException] {
        $detail = $_.Exception.Message
        if ($_.Exception.Response) {
            $code = [int]$_.Exception.Response.StatusCode
            if ($code -eq 401) { $detail = "the Tally upload key is wrong (copy it again from Stockbook > Settings)" }
            else { $detail = "server answered $code" }
        }
        throw "Could not send to Stockbook at $($cfg['server']): $detail"
    }
}

function Daybook-Request($from, $to) {
    return "<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Data</TYPE>" +
           "<ID>Day Book</ID></HEADER><BODY><DESC><STATICVARIABLES><SVEXPORTFORMAT>`$`$SysName:XML</SVEXPORTFORMAT>" +
           ("<SVFROMDATE>{0:yyyyMMdd}</SVFROMDATE><SVTODATE>{1:yyyyMMdd}</SVTODATE>" -f $from, $to) +
           "</STATICVARIABLES></DESC></BODY></ENVELOPE>"
}

$StockItemsRequest = "<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE>" +
    "<ID>StockbookStockItems</ID></HEADER><BODY><DESC><STATICVARIABLES><SVEXPORTFORMAT>`$`$SysName:XML</SVEXPORTFORMAT>" +
    "</STATICVARIABLES><TDL><TDLMESSAGE><COLLECTION NAME=`"StockbookStockItems`" ISMODIFY=`"No`">" +
    "<TYPE>StockItem</TYPE><FETCH>Name,Parent</FETCH></COLLECTION></TDLMESSAGE></TDL></DESC></BODY></ENVELOPE>"

try {
    $cfg = Read-Settings

    if ($Test) {
        Write-Host ""
        try {
            $wc = New-Object System.Net.WebClient
            $null = $wc.DownloadString("$($cfg['server'])/api/health")
            Write-Host "  OK  Stockbook server reachable: $($cfg['server'])" -ForegroundColor Green
        } catch { Write-Host "  !!  Can't reach the Stockbook server at $($cfg['server'])" -ForegroundColor Red }
        try {
            $null = Invoke-Tally $StockItemsRequest
            Write-Host "  OK  Tally Prime is answering on this computer" -ForegroundColor Green
        } catch { Write-Host "  !!  Tally is not answering. Open Tally Prime (F1 > Settings > Connectivity: Both, port 9000)." -ForegroundColor Red }
        exit 0
    }

    $today = (Get-Date).Date
    $first = -not (Test-Path $LastFile)
    if ($first) {
        $from = $today.AddDays(-365 * [int]$cfg["years"])
        if (Test-Path $ResumeFile) { $from = [datetime]::ParseExact((Get-Content $ResumeFile -Raw).Trim(), "yyyy-MM-dd", $null) }
    } else {
        $from = [datetime]::ParseExact((Get-Content $LastFile -Raw).Trim(), "yyyy-MM-dd", $null).AddDays(-7)
    }

    $null = Send-ToStockbook $cfg (Invoke-Tally $StockItemsRequest)
    $cur = $from.Date
    $months = 0
    while ($cur -le $today) {
        $monthEnd = (Get-Date -Year $cur.Year -Month $cur.Month -Day 1).Date.AddMonths(1).AddDays(-1)
        if ($monthEnd -gt $today) { $monthEnd = $today }
        Write-Host ("  Sending bills {0:MMM yyyy}..." -f $cur)
        $null = Send-ToStockbook $cfg (Invoke-Tally (Daybook-Request $cur $monthEnd))
        $months++
        $cur = $monthEnd.AddDays(1)
        if ($first) { Set-Content -Path $ResumeFile -Value ("{0:yyyy-MM-dd}" -f $cur) }
    }
    Set-Content -Path $LastFile -Value ("{0:yyyy-MM-dd}" -f $today)
    if (Test-Path $ResumeFile) { Remove-Item $ResumeFile }
    Log ("OK - sent stock items and {0} month(s) of bills" -f $months)
    exit 0
} catch {
    if ($_.Exception.Message -eq "TALLY_CLOSED") {
        Log "Tally is not open - will try again next time"
        exit 0
    }
    Log ("PROBLEM: " + $_.Exception.Message)
    exit 1
}
