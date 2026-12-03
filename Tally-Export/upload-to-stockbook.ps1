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
$script:PeriodIgnored = $false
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
    # Compress first: Tally's XML shrinks 10-20 times, so big months upload quickly.
    $ms = New-Object System.IO.MemoryStream
    $gz = New-Object System.IO.Compression.GZipStream($ms, [System.IO.Compression.CompressionMode]::Compress)
    $gz.Write($bytes, 0, $bytes.Length)
    $gz.Close()
    $body = $ms.ToArray()
    try {
        $req = [System.Net.HttpWebRequest]::Create("$($cfg['server'])/api/tally/push")
        $req.Method = "POST"
        $req.ContentType = "application/gzip"
        $req.Headers.Add("X-Stockbook-Key", $cfg["key"])
        $req.Timeout = 30 * 60 * 1000
        $req.ReadWriteTimeout = 30 * 60 * 1000
        $req.ContentLength = $body.Length
        $rs = $req.GetRequestStream()
        $rs.Write($body, 0, $body.Length)
        $rs.Close()
        $resp = $req.GetResponse()
        $sr = New-Object System.IO.StreamReader($resp.GetResponseStream())
        $text = $sr.ReadToEnd()
        $resp.Close()
        if ($text -match '"bills_new"\s*:\s*(\d+)') { $script:BillsSent += [int]$Matches[1] }
        return $text
    } catch {
        $detail = $_.Exception.Message
        $we = Find-WebException $_.Exception
        if ($we -and $we.Response) {
            $code = [int]$we.Response.StatusCode
            if ($code -eq 401) { $detail = "the Tally upload key is wrong (copy it again from Stockbook > Settings)" }
            else { $detail = "server answered $code" }
        } elseif ($we -and $we.Status -eq [System.Net.WebExceptionStatus]::Timeout) {
            $detail = "no answer within 30 minutes (internet too slow?)"
        }
        throw "Could not send to Stockbook at $($cfg['server']): $detail"
    }
}

function Save-Sample {
    if (-not $script:Sample) { return }
    $n = [math]::Min($script:Sample.Length, 300000)
    $part = New-Object byte[] $n
    [Array]::Copy($script:Sample, $part, $n)
    [System.IO.File]::WriteAllBytes($SampleFile, $part)
}

function Purchase-Request($from, $to, [long]$sinceAlter = 0) {
    # Only purchase vouchers, with the party and the stock items.
    # $sinceAlter > 0: only bills made or changed after that Tally AlterID (does not depend on dates,
    # which some Tally setups ignore in this request).
    if ($sinceAlter -gt 0) {
        $filter = "StockbookIsPurchase,StockbookNewer"
        $formula = "<SYSTEM TYPE=`"Formulae`" NAME=`"StockbookNewer`">`$AlterID &gt; $sinceAlter</SYSTEM>"
    } else {
        $filter = "StockbookIsPurchase,StockbookInPeriod"
        $formula = "<SYSTEM TYPE=`"Formulae`" NAME=`"StockbookInPeriod`">`$Date &gt;= ##SVFromDate AND `$Date &lt;= ##SVToDate</SYSTEM>"
    }
    return "<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE>" +
           "<ID>StockbookPurchases</ID></HEADER><BODY><DESC><STATICVARIABLES><SVEXPORTFORMAT>`$`$SysName:XML</SVEXPORTFORMAT>" +
           ("<SVFROMDATE>{0:yyyyMMdd}</SVFROMDATE><SVTODATE>{1:yyyyMMdd}</SVTODATE>" -f $from, $to) +
           "</STATICVARIABLES><TDL><TDLMESSAGE><COLLECTION NAME=`"StockbookPurchases`" ISMODIFY=`"No`">" +
           "<TYPE>Voucher</TYPE><FETCH>Date,VoucherTypeName,VoucherNumber,PartyLedgerName,GUID,AlterID,IsCancelled,IsOptional," +
           "AllInventoryEntries,InventoryEntries</FETCH><FILTER>$filter</FILTER></COLLECTION>" +
           "<SYSTEM TYPE=`"Formulae`" NAME=`"StockbookIsPurchase`">`$`$IsPurchase:`$VoucherTypeName</SYSTEM>" +
           $formula + "</TDLMESSAGE></TDL></DESC></BODY></ENVELOPE>"
}

function Get-ServerAlterId($cfg) {
    # The highest Tally AlterID of purchase bills the server already has (0 = unknown / older server)
    try {
        $wc = New-Object System.Net.WebClient
        $wc.Headers.Add("X-Stockbook-Key", $cfg["key"])
        $text = $wc.DownloadString("$($cfg['server'])/api/tally/push-state")
        if ($text -match '"max_alter_id"\s*:\s*(\d+)') { return [long]$Matches[1] }
    } catch {}
    return 0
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
    Write-Host (" {0:N1} MB from Tally," -f ($bytes.Length / 1MB)) -NoNewline
    $text = Send-ToStockbook $cfg $bytes
    # If Tally sent bills from well before or after this period, it ignored the dates and sent
    # everything at once - then the other months are not needed.
    if ($text -match '"first_bill_date"\s*:\s*"(\d{4}-\d{2}-\d{2})"') {
        $firstBill = [datetime]::ParseExact($Matches[1], "yyyy-MM-dd", $null)
        if ($firstBill -lt $from.AddDays(-40)) { $script:PeriodIgnored = $true }
    }
    if ($text -match '"last_bill_date"\s*:\s*"(\d{4}-\d{2}-\d{2})"') {
        $lastBill = [datetime]::ParseExact($Matches[1], "yyyy-MM-dd", $null)
        if ($lastBill -gt $to.AddDays(40)) { $script:PeriodIgnored = $true }
    }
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

    # Only one upload at a time (the 30-minute task may start while a long first upload still runs)
    $script:Mutex = New-Object System.Threading.Mutex($false, "StockbookTallyUpload")
    $got = $false
    try { $got = $script:Mutex.WaitOne(0) } catch [System.Threading.AbandonedMutexException] { $got = $true }
    if (-not $got) { Write-Host "  Another upload is already running."; exit 0 }

    $today = (Get-Date).Date
    $first = -not (Test-Path $LastFile)
    if ($first) {
        $from = $today.AddDays(-365 * [int]$cfg["years"])
        if (Test-Path $ResumeFile) { $from = [datetime]::ParseExact((Get-Content $ResumeFile | Select-Object -First 1).Trim(), "yyyy-MM-dd", $null) }
    } else {
        $from = [datetime]::ParseExact((Get-Content $LastFile | Select-Object -First 1).Trim(), "yyyy-MM-dd", $null).AddDays(-7)
    }

    $null = Send-ToStockbook $cfg (Invoke-Tally $StockItemsRequest)

    # After the first upload: ask Tally only for bills made or changed since the last upload
    if (-not $first) {
        $alter = Get-ServerAlterId $cfg
        if ($alter -gt 0) {
            Write-Host ("  Sending new bills (after Tally change number {0})..." -f $alter) -NoNewline
            $bytes = Invoke-Tally (Purchase-Request $today.AddDays(-3650) $today $alter)
            Write-Host (" {0:N1} MB from Tally," -f ($bytes.Length / 1MB)) -NoNewline
            $null = Send-ToStockbook $cfg $bytes
            Write-Host (" {0} bills" -f $script:BillsSent)
            Set-Content -Path $LastFile -Value ("{0:yyyy-MM-dd}" -f $today)
            Log ("OK - sent stock items and {0} new purchase bills ({1:N1} MB from Tally)" -f $script:BillsSent, ($bytes.Length / 1MB))
            exit 0
        }
    }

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
        if ($script:PeriodIgnored) {
            Log "Tally sent the bills of all years in one answer, so the remaining months are not needed."
            break
        }
    }
    Set-Content -Path $LastFile -Value ("{0:yyyy-MM-dd}" -f $today)
    if (Test-Path $ResumeFile) { Remove-Item $ResumeFile }
    Log ("OK - sent stock items and {0} month(s): {1} new purchase bills" -f $months, $script:BillsSent)
    if ($first -and $script:BillsSent -eq 0 -and $script:Sample) {
        # Nothing was recognised: keep a piece of Tally's biggest answer so it can be checked.
        Save-Sample
        Log "No purchase bills were found in Tally's answers. A sample was saved in tally-sample.xml - send it for checking."
    }
    exit 0
} catch {
    $msg = $_.Exception.Message
    if ($msg -eq "TALLY_CLOSED") {
        Log ("Tally is not open - will try again next time ({0} new bills sent so far this run)" -f $script:BillsSent)
        exit 0
    }
    Write-Host ""
    Log ("PROBLEM: {0} ({1} new bills sent before this)" -f $msg, $script:BillsSent)
    try { Save-Sample } catch {}
    exit 1
}
