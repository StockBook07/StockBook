# Stockbook - export new items and purchase bills from Tally Prime to a file.
# Runs on the Tally computer. Needs nothing installed except Tally Prime with its
# XML server switched on (F1 > Settings > Connectivity > Client/Server configuration:
# "TallyPrime acts as: Both", Port 9000).
# The file is saved next to this script (e.g. on your pen drive).

$ErrorActionPreference = "Stop"
$TallyUrl = "http://localhost:9000"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$StateFile = Join-Path $Here "last-export-date.txt"
$Company = ""   # optional: exact company name in Tally; empty = the company that is open

function Write-Step($msg) { Write-Host "  $msg" }

function Invoke-Tally([string]$body) {
    $wc = New-Object System.Net.WebClient
    $wc.Proxy = $null
    $wc.Headers.Add("Content-Type", "text/xml; charset=utf-8")
    try {
        $bytes = $wc.UploadData($TallyUrl, "POST", [System.Text.Encoding]::UTF8.GetBytes($body))
    } catch {
        throw "Could not reach Tally at $TallyUrl. Open Tally Prime (with your company loaded) and make sure F1 > Settings > Connectivity has 'TallyPrime acts as: Both', Port 9000."
    }
    $text = [System.Text.Encoding]::UTF8.GetString($bytes)
    if ($bytes.Length -gt 1 -and $bytes[1] -eq 0) { $text = [System.Text.Encoding]::Unicode.GetString($bytes) }
    if ($text -match "<LINEERROR>(.*?)</LINEERROR>") { throw "Tally said: $($Matches[1])" }
    return ,$bytes
}

function Company-Vars {
    if ($Company) { return "<SVCURRENTCOMPANY>$([System.Security.SecurityElement]::Escape($Company))</SVCURRENTCOMPANY>" }
    return ""
}

try {
    Write-Host ""
    Write-Host "  =========================================="
    Write-Host "    Stockbook - export from Tally Prime"
    Write-Host "  =========================================="
    Write-Host ""

    $today = Get-Date
    if (Test-Path $StateFile) {
        # re-read a week before the last export: late entries are caught, duplicates are skipped by Stockbook
        $from = [datetime]::ParseExact((Get-Content $StateFile -Raw).Trim(), "yyyy-MM-dd", $null).AddDays(-7)
    } else {
        $from = $today.AddDays(-365)
    }
    Write-Step ("Reading purchase bills from {0:dd MMM yyyy} to {1:dd MMM yyyy}" -f $from, $today)

    $work = Join-Path ([System.IO.Path]::GetTempPath()) ("stockbook-export-" + [guid]::NewGuid())
    New-Item -ItemType Directory -Path $work | Out-Null

    # 1) All stock items (so brand-new items reach Stockbook even before they are bought)
    Write-Step "Stock items..."
    $items = "<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE>" +
             "<ID>StockbookStockItems</ID></HEADER><BODY><DESC><STATICVARIABLES><SVEXPORTFORMAT>`$`$SysName:XML</SVEXPORTFORMAT>" +
             (Company-Vars) + "</STATICVARIABLES><TDL><TDLMESSAGE><COLLECTION NAME=`"StockbookStockItems`" ISMODIFY=`"No`">" +
             "<TYPE>StockItem</TYPE><FETCH>Name,Parent</FETCH></COLLECTION></TDLMESSAGE></TDL></DESC></BODY></ENVELOPE>"
    [System.IO.File]::WriteAllBytes((Join-Path $work "stock-items.xml"), (Invoke-Tally $items))

    # 2) Day Book month by month (Stockbook only uses the purchase bills in it)
    $cur = $from.Date
    $n = 0
    while ($cur -le $today.Date) {
        $monthEnd = (Get-Date -Year $cur.Year -Month $cur.Month -Day 1).AddMonths(1).AddDays(-1).Date
        if ($monthEnd -gt $today.Date) { $monthEnd = $today.Date }
        Write-Step ("Bills {0:MMM yyyy}..." -f $cur)
        $daybook = "<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Data</TYPE>" +
                   "<ID>Day Book</ID></HEADER><BODY><DESC><STATICVARIABLES><SVEXPORTFORMAT>`$`$SysName:XML</SVEXPORTFORMAT>" +
                   (Company-Vars) + ("<SVFROMDATE>{0:yyyyMMdd}</SVFROMDATE><SVTODATE>{1:yyyyMMdd}</SVTODATE>" -f $cur, $monthEnd) +
                   "</STATICVARIABLES></DESC></BODY></ENVELOPE>"
        $n++
        [System.IO.File]::WriteAllBytes((Join-Path $work ("daybook-{0:D2}.xml" -f $n)), (Invoke-Tally $daybook))
        $cur = $monthEnd.AddDays(1)
    }

    $out = Join-Path $Here ("Stockbook-Tally-{0:yyyy-MM-dd_HHmm}.zip" -f $today)
    Compress-Archive -Path (Join-Path $work "*.xml") -DestinationPath $out -Force
    Remove-Item -Recurse -Force $work
    Set-Content -Path $StateFile -Value ("{0:yyyy-MM-dd}" -f $today)

    Write-Host ""
    Write-Host "  DONE. File saved:" -ForegroundColor Green
    Write-Host "    $out" -ForegroundColor Green
    Write-Host ""
    Write-Host "  At the shop: Stockbook > Medicine Database > Import from Tally > choose this file."
    exit 0
} catch {
    Write-Host ""
    Write-Host "  PROBLEM: $($_.Exception.Message)" -ForegroundColor Red
    if ($work -and (Test-Path $work)) { Remove-Item -Recurse -Force $work }
    exit 1
}
