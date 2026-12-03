# Stockbook - send new items and purchase bills from Tally Prime to your Stockbook server.
# Runs on the Tally computer, every 30 minutes (set up by Setup-Auto-Upload.bat).
# Settings are in upload-settings.txt next to this script:
#   server=https://yourshop.duckdns.org
#   key=<Tally upload key from Stockbook > Settings > Keys for other computers>
#   years=10          (how far back the FIRST upload reads)
# If Tally is closed it simply tries again next time; an interrupted first upload continues
# where it stopped. A log is kept in upload-log.txt.
#
# Only PURCHASE bills are asked from Tally (not the whole Day Book with thousands of sales
# bills), so Tally answers quickly. If Tally is still slow, the period is split into smaller
# parts automatically.
param([switch]$Test)

$ErrorActionPreference = "Stop"
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch {}
$TallyUrl = "http://localhost:9000"
$TallyTimeoutMs = 20 * 60 * 1000
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Settings = Join-Path $Here "upload-settings.txt"
$LastFile = Join-Path $Here "last-upload-date.txt"
$ResumeFile = Join-Path $Here "upload-resume-date.txt"
$Log = Join-Path $Here "upload-log.txt"
$script:UseDaybook = $false
$script:BillsSent = 0
$script:Sample = $null
$SampleFile = Join-Path $Here "tally-sample.xml"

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

function Find-WebException($ex) {
    while ($ex) {
        if ($ex -is [System.Net.WebException]) { return $ex }
        $ex = $ex.InnerException
    }
    return $null
}

function Invoke-Tally([string]$body) {
    $data = [System.Text.Encoding]::UTF8.GetBytes($body)
    try {
        $req = [System.Net.HttpWebRequest]::Create($TallyUrl)
        $req.Method = "POST"
        $req.Proxy = $null
        $req.ContentType = "text/xml; charset=utf-8"
        $req.Timeout = $TallyTimeoutMs
        $req.ReadWriteTimeout = $TallyTimeoutMs
        $req.ContentLength = $data.Length
        $rs = $req.GetRequestStream()
        $rs.Write($data, 0, $data.Length)
        $rs.Close()
        $resp = $req.GetResponse()
        $in = $resp.GetResponseStream()
        $ms = New-Object System.IO.MemoryStream
        $buf = New-Object byte[] 65536
        while (($n = $in.Read($buf, 0, $buf.Length)) -gt 0) { $ms.Write($buf, 0, $n) }
        $resp.Close()
        $bytes = $ms.ToArray()
    } catch {
        $we = Find-WebException $_.Exception
        if ($we -and $we.Status -eq [System.Net.WebExceptionStatus]::ConnectFailure) { throw "TALLY_CLOSED" }
        if ($we -and $we.Status -eq [System.Net.WebExceptionStatus]::Timeout) { throw "TALLY_SLOW" }
        throw "Tally did not answer properly: $($_.Exception.Message)"
    }
    $text = [System.Text.Encoding]::UTF8.GetString($bytes)
    if ($bytes.Length -gt 1 -and $bytes[1] -eq 0) { $text = [System.Text.Encoding]::Unicode.GetString($bytes) }
    if ($text -match "<LINEERROR>(.*?)</LINEERROR>") { throw "TALLY_ERROR: $($Matches[1])" }
    return ,$bytes
}

function Send-ToStockbook($cfg, [byte[]]$bytes) {
    $wc = New-Object System.Net.WebClient
    $wc.Headers.Add("Content-Type", "application/xml")
    $wc.Headers.Add("X-Stockbook-Key", $cfg["key"])
    try {
        $resp = $wc.UploadData("$($cfg['server'])/api/tally/push", "POST", $bytes)
        $text = [System.Text.Encoding]::UTF8.GetString($resp)
        if ($text -match '"bills_new"\s*:\s*(\d+)') { $script:BillsSent += [int]$Matches[1] }
        return $text
    } catch {
        $detail = $_.Exception.Message
        $we = Find-WebException $_.Exception
        if ($we -and $we.Response) {
            $code = [int]$we.Response.StatusCode
            if ($code -eq 401) { $detail = "the Tally upload key is wrong (copy it again from Stockbook > Settings)" }
            else { $detail = "server answered $code" }
        }
        throw "Could not send to Stockbook at $($cfg['server']): $detail"
    }
}

function Purchase-Request($from, $to) {
    # Only purchase vouchers of the period, with the party and the stock items.
    return "<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE>" +
           "<ID>StockbookPurchases</ID></HEADER><BODY><DESC><STATICVARIABLES><SVEXPORTFORMAT>`$`$SysName:XML</SVEXPORTFORMAT>" +
           ("<SVFROMDATE>{0:yyyyMMdd}</SVFROMDATE><SVTODATE>{1:yyyyMMdd}</SVTODATE>" -f $from, $to) +
           "</STATICVARIABLES><TDL><TDLMESSAGE><COLLECTION NAME=`"StockbookPurchases`" ISMODIFY=`"No`">" +
           "<TYPE>Voucher</TYPE><FETCH>Date,VoucherTypeName,VoucherNumber,PartyLedgerName,GUID,IsCancelled,IsOptional," +
           "AllInventoryEntries,InventoryEntries</FETCH><FILTER>StockbookIsPurchase,StockbookInPeriod</FILTER></COLLECTION>" +
           "<SYSTEM TYPE=`"Formulae`" NAME=`"StockbookIsPurchase`">`$`$IsPurchase:`$VoucherTypeName</SYSTEM>" +
           "<SYSTEM TYPE=`"Formulae`" NAME=`"StockbookInPeriod`">`$Date &gt;= ##SVFromDate AND `$Date &lt;= ##SVToDate</SYSTEM>" +
           "</TDLMESSAGE></TDL></DESC></BODY></ENVELOPE>"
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

# Send the bills of one period. If Tally is too slow, split the period in two and try again.
function Send-Period($cfg, [datetime]$from, [datetime]$to) {
    try {
        if ($script:UseDaybook) { $bytes = Invoke-Tally (Daybook-Request $from $to) }
        else { $bytes = Invoke-Tally (Purchase-Request $from $to) }
    } catch {
        $msg = $_.Exception.Message
        if ($msg -like "TALLY_ERROR:*" -and -not $script:UseDaybook) {
            Log ("Tally did not accept the purchase-only request ({0}); using the Day Book instead" -f $msg.Substring(13))
            $script:UseDaybook = $true
            Send-Period $cfg $from $to
            return
        }
        if ($msg -eq "TALLY_SLOW" -and $to -gt $from) {
            $mid = $from.AddDays([math]::Floor(($to - $from).TotalDays / 2))
            Log ("Tally is slow for {0:dd MMM yyyy} - {1:dd MMM yyyy}; sending it in two parts" -f $from, $to)
            Send-Period $cfg $from $mid
            Send-Period $cfg $mid.AddDays(1) $to
            return
        }
        if ($msg -eq "TALLY_SLOW") { throw ("Tally took more than 20 minutes for one day ({0:dd MMM yyyy})" -f $from) }
        if ($msg -like "TALLY_ERROR:*") { throw ("Tally said: " + $msg.Substring(13)) }
        throw
    }
    if (-not $script:Sample -or $bytes.Length -gt $script:Sample.Length) { $script:Sample = $bytes }
    $null = Send-ToStockbook $cfg $bytes
}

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
        if (Test-Path $ResumeFile) { $from = [datetime]::ParseExact((Get-Content $ResumeFile | Select-Object -First 1).Trim(), "yyyy-MM-dd", $null) }
    } else {
        $from = [datetime]::ParseExact((Get-Content $LastFile | Select-Object -First 1).Trim(), "yyyy-MM-dd", $null).AddDays(-7)
    }

    $null = Send-ToStockbook $cfg (Invoke-Tally $StockItemsRequest)
    $cur = $from.Date
    $months = 0
    while ($cur -le $today) {
        $monthEnd = (Get-Date -Year $cur.Year -Month $cur.Month -Day 1).Date.AddMonths(1).AddDays(-1)
        if ($monthEnd -gt $today) { $monthEnd = $today }
        $before = $script:BillsSent
        Write-Host ("  Sending bills {0:MMM yyyy}..." -f $cur) -NoNewline
        Send-Period $cfg $cur $monthEnd
        Write-Host (" {0} bills" -f ($script:BillsSent - $before))
        $months++
        $cur = $monthEnd.AddDays(1)
        if ($first) { Set-Content -Path $ResumeFile -Value ("{0:yyyy-MM-dd}" -f $cur) }
    }
    Set-Content -Path $LastFile -Value ("{0:yyyy-MM-dd}" -f $today)
    if (Test-Path $ResumeFile) { Remove-Item $ResumeFile }
    Log ("OK - sent stock items and {0} month(s): {1} new purchase bills" -f $months, $script:BillsSent)
    if ($first -and $script:BillsSent -eq 0 -and $script:Sample) {
        # Nothing was recognised: keep a piece of Tally's biggest answer so it can be checked.
        $n = [math]::Min($script:Sample.Length, 300000)
        $part = New-Object byte[] $n
        [Array]::Copy($script:Sample, $part, $n)
        [System.IO.File]::WriteAllBytes($SampleFile, $part)
        Log "No purchase bills were found in Tally's answers. A sample was saved in tally-sample.xml - send it for checking."
    }
    exit 0
} catch {
    $msg = $_.Exception.Message
    if ($msg -eq "TALLY_CLOSED") {
        Log ("Tally is not open - will try again next time ({0} new bills sent so far this run)" -f $script:BillsSent)
        exit 0
    }
    Log ("PROBLEM: {0} ({1} new bills sent before this)" -f $msg, $script:BillsSent)
    exit 1
}
