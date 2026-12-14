# Stockbook - send new items and purchase bills from Tally Prime to your Stockbook server.
# Runs on the Tally computer every 2 minutes (set up by Setup-Auto-Upload.bat). Each time it
# asks the server whether someone pressed "Sync now" in Stockbook (from any phone or computer);
# if so it syncs at once, otherwise it syncs by itself every 30 minutes.
# "Read all old bills" in Stockbook reads every bill of every company open in Tally (older years
# kept as separate companies too), so more medicines get their supplier.
# Settings are in upload-settings.txt next to this script:
#   server=https://yourshop.duckdns.org
#   key=<Tally upload key from Stockbook > Settings > Keys for other computers>
#   years=10          (how far back a full read goes)
#   pause=4           (seconds to rest between months, so the Stockbook website stays quick)
# If Tally is closed it simply tries again next time. A log is kept in upload-log.txt.
#
# Two-way: it also sends Tally's closing stock and what each supplier is owed, and puts into Tally
# what Stockbook asks for (new medicines as stock items, supplier orders as Purchase Orders).
# It updates itself from the Stockbook server when a newer version is there.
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
$LastRunFile = Join-Path $Here "last-sync-time.txt"
$FullTriesFile = Join-Path $Here "full-read-tries.txt"   # company|time of the last full read attempt
$ResumeFile = Join-Path $Here "full-read-resume.txt"     # company|month where an unfinished full read goes on
$AutoEveryMinutes = 30
$Log = Join-Path $Here "upload-log.txt"
$script:UseDaybook = $false
$script:BillsSent = 0
$script:Sample = $null
$script:PeriodIgnored = $false
$script:Company = $null      # Tally company to read (null = the active one)
$script:NoAlter = $false     # full read in progress: the server saves the change number at the end
$script:MaxAlter = 0
$script:ItemsNew = 0
$script:DetailsSet = 0
$script:BillsFound = 0       # bills the server found in what Tally sent (new or already there)
$script:Requested = $false
$script:FullCo = $null       # company whose full read is in progress
$SampleFile = Join-Path $Here "tally-sample.xml"
$AgentVersion = "5"
$Self = $MyInvocation.MyCommand.Path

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
    if (-not ($s["pause"] -match "^\d+$")) { $s["pause"] = "4" }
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
        if ($script:Company) { $req.Headers.Add("X-Stockbook-Company", [Uri]::EscapeDataString($script:Company)) }
        if ($script:NoAlter) { $req.Headers.Add("X-Stockbook-No-Alter", "1") }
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
        if ($text -match '"bills_found"\s*:\s*(\d+)') { $script:BillsFound += [int]$Matches[1] }
        if ($text -match '"new_medicines"\s*:\s*(\d+)') { $script:ItemsNew += [int]$Matches[1] }
        foreach ($k in @("mrp_set", "pack_set", "company_set")) {
            if ($text -match ('"' + $k + '"\s*:\s*(\d+)')) { $script:DetailsSet += [int]$Matches[1] }
        }
        if ($text -match '"max_alter_id"\s*:\s*(\d+)') { if ([long]$Matches[1] -gt $script:MaxAlter) { $script:MaxAlter = [long]$Matches[1] } }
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

function Sv-Company {
    if (-not $script:Company) { return "" }
    return "<SVCURRENTCOMPANY>" + [System.Security.SecurityElement]::Escape($script:Company) + "</SVCURRENTCOMPANY>"
}

function Purchase-Request($from, $to, [long]$sinceAlter = 0) {
    # Only purchase vouchers, with the party and the stock items.
    # $sinceAlter > 0: only bills made or changed after that Tally AlterID (does not depend on dates,
    # which some Tally setups ignore in this request). -1: every bill of the company at once.
    if ($sinceAlter -ne 0) {
        $filter = "StockbookIsPurchase,StockbookNewer"
        $formula = "<SYSTEM TYPE=`"Formulae`" NAME=`"StockbookNewer`">`$AlterID &gt; $sinceAlter</SYSTEM>"
    } else {
        $filter = "StockbookIsPurchase,StockbookInPeriod"
        $formula = "<SYSTEM TYPE=`"Formulae`" NAME=`"StockbookInPeriod`">`$Date &gt;= ##SVFromDate AND `$Date &lt;= ##SVToDate</SYSTEM>"
    }
    return "<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE>" +
           "<ID>StockbookPurchases</ID></HEADER><BODY><DESC><STATICVARIABLES><SVEXPORTFORMAT>`$`$SysName:XML</SVEXPORTFORMAT>" +
           ("<SVFROMDATE>{0:yyyyMMdd}</SVFROMDATE><SVTODATE>{1:yyyyMMdd}</SVTODATE>" -f $from, $to) + (Sv-Company) +
           "</STATICVARIABLES><TDL><TDLMESSAGE><COLLECTION NAME=`"StockbookPurchases`" ISMODIFY=`"No`">" +
           "<TYPE>Voucher</TYPE><FETCH>Date,VoucherTypeName,VoucherNumber,PartyLedgerName,GUID,AlterID,IsCancelled,IsOptional," +
           "AllInventoryEntries,InventoryEntries</FETCH><FILTER>$filter</FILTER></COLLECTION>" +
           "<SYSTEM TYPE=`"Formulae`" NAME=`"StockbookIsPurchase`">`$`$IsPurchase:`$VoucherTypeName</SYSTEM>" +
           $formula + "</TDLMESSAGE></TDL></DESC></BODY></ENVELOPE>"
}

function Get-ServerAlterId($cfg, [bool]$single) {
    # The highest Tally AlterID of this company's purchase bills the server already has (0 = read in full)
    try {
        $wc = New-Object System.Net.WebClient
        $wc.Headers.Add("X-Stockbook-Key", $cfg["key"])
        $q = "?single=" + $(if ($single) { "true" } else { "false" })
        if ($script:Company) { $q += "&company=" + [Uri]::EscapeDataString($script:Company) }
        $text = $wc.DownloadString("$($cfg['server'])/api/tally/push-state$q")
        if ($text -match '"max_alter_id"\s*:\s*(\d+)') { return [long]$Matches[1] }
    } catch {}
    return 0
}

# Tell the Stockbook server what is happening (shown under Settings > Tally connection)
function Agent-Event($cfg, [string]$kind, [string]$text = "", $alters = $null) {
    $body = @{ event = $kind; text = $text; version = $AgentVersion }
    if ($alters) { $body["alters"] = $alters }
    $json = ConvertTo-Json $body -Compress
    $wc = New-Object System.Net.WebClient
    $wc.Encoding = [System.Text.Encoding]::UTF8
    $wc.Headers.Add("X-Stockbook-Key", $cfg["key"])
    $wc.Headers.Add("Content-Type", "application/json; charset=utf-8")
    return $wc.UploadString("$($cfg['server'])/api/tally/agent", "POST", $json)
}

function Agent-Event-Tally($cfg, [bool]$open, [string]$text, $companies) {
    $json = ConvertTo-Json @{ event = "tally"; tally_open = $open; text = $text; companies = @($companies); version = $AgentVersion } -Compress
    $wc = New-Object System.Net.WebClient
    $wc.Encoding = [System.Text.Encoding]::UTF8
    $wc.Headers.Add("X-Stockbook-Key", $cfg["key"])
    $wc.Headers.Add("Content-Type", "application/json; charset=utf-8")
    return $wc.UploadString("$($cfg['server'])/api/tally/agent", "POST", $json)
}

# A full read of a company is heavy: when nobody asked for it, try it at most every 12 hours
function Full-Read-Allowed([string]$co) {
    if (-not (Test-Path $FullTriesFile)) { return $true }
    foreach ($l in Get-Content $FullTriesFile) {
        $p = $l -split "\|", 2
        if ($p.Count -eq 2 -and $p[0] -eq $co) {
            try { return ((Get-Date) - [datetime]::ParseExact($p[1], "yyyy-MM-dd HH:mm", $null)).TotalHours -ge 12 } catch { return $true }
        }
    }
    return $true
}

function Forget-Full-Read([string]$co) {
    if (-not (Test-Path $FullTriesFile)) { return }
    $lines = @(Get-Content $FullTriesFile | Where-Object { -not $_.StartsWith("$co|") })
    if ($lines.Count) { Set-Content -Path $FullTriesFile -Value $lines } else { Remove-Item $FullTriesFile -ErrorAction SilentlyContinue }
}

# Where an unfinished full read of a company goes on (so a problem at night doesn't start it over)
function Get-Resume([string]$co) {
    if (-not (Test-Path $ResumeFile)) { return $null }
    foreach ($l in Get-Content $ResumeFile) {
        $p = $l -split "\|", 2
        if ($p.Count -eq 2 -and $p[0] -eq $co) {
            try { return [datetime]::ParseExact($p[1], "yyyy-MM-dd", $null) } catch { return $null }
        }
    }
    return $null
}

function Set-Resume([string]$co, $when) {
    $lines = @()
    if (Test-Path $ResumeFile) { $lines = @(Get-Content $ResumeFile | Where-Object { -not $_.StartsWith("$co|") }) }
    if ($when) { $lines += ("{0}|{1:yyyy-MM-dd}" -f $co, $when) }
    if ($lines.Count) { Set-Content -Path $ResumeFile -Value $lines } else { Remove-Item $ResumeFile -ErrorAction SilentlyContinue }
}

function Remember-Full-Read([string]$co) {
    $lines = @()
    if (Test-Path $FullTriesFile) { $lines = @(Get-Content $FullTriesFile | Where-Object { -not $_.StartsWith("$co|") }) }
    $lines += ("{0}|{1:yyyy-MM-dd HH:mm}" -f $co, (Get-Date))
    Set-Content -Path $FullTriesFile -Value $lines
}

function Progress($cfg, [string]$text) {
    Write-Host "  $text"
    $ans = ""
    try { $ans = Agent-Event $cfg "progress" $text } catch {}
    if ($ans -match '"stop"\s*:\s*true') { throw "STOPPED" }   # "Stop" pressed in Stockbook
}

# Names of the companies open in Tally right now (empty if Tally can't tell)
function Get-Companies {
    $req = "<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE>" +
        "<ID>StockbookCompanies</ID></HEADER><BODY><DESC><STATICVARIABLES><SVEXPORTFORMAT>`$`$SysName:XML</SVEXPORTFORMAT>" +
        "</STATICVARIABLES><TDL><TDLMESSAGE><COLLECTION NAME=`"StockbookCompanies`" ISMODIFY=`"No`">" +
        "<TYPE>Company</TYPE><FETCH>Name</FETCH></COLLECTION></TDLMESSAGE></TDL></DESC></BODY></ENVELOPE>"
    $names = @()
    try { $bytes = Invoke-Tally $req } catch {
        if ($_.Exception.Message -eq "TALLY_CLOSED") { throw }
        return $names
    }
    $text = [System.Text.Encoding]::UTF8.GetString($bytes)
    if ($bytes.Length -gt 1 -and $bytes[1] -eq 0) { $text = [System.Text.Encoding]::Unicode.GetString($bytes) }
    foreach ($m in [regex]::Matches($text, '<COMPANY NAME="([^"]+)"')) {
        $n = [System.Net.WebUtility]::HtmlDecode($m.Groups[1].Value).Trim()
        if ($n -and ($names -notcontains $n)) { $names += $n }
    }
    return $names
}

function Daybook-Request($from, $to) {
    return "<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Data</TYPE>" +
           "<ID>Day Book</ID></HEADER><BODY><DESC><STATICVARIABLES><SVEXPORTFORMAT>`$`$SysName:XML</SVEXPORTFORMAT>" +
           ("<SVFROMDATE>{0:yyyyMMdd}</SVFROMDATE><SVTODATE>{1:yyyyMMdd}</SVTODATE>" -f $from, $to) + (Sv-Company) +
           "</STATICVARIABLES></DESC></BODY></ENVELOPE>"
}

# Item details for Stockbook: packing (units / description), MRP and company (category / group)
$ItemFields = "Name,GUID,Parent,Category,ClosingBalance,BaseUnits,AdditionalUnits,Conversion,Denominator,Description,MRPDetails"
$BasicItemFields = "Name,Parent,ClosingBalance"

function StockItems-Request([string]$fields = $ItemFields) {
    return "<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE>" +
        "<ID>StockbookStockItems</ID></HEADER><BODY><DESC><STATICVARIABLES><SVEXPORTFORMAT>`$`$SysName:XML</SVEXPORTFORMAT>" +
        (Sv-Company) + "</STATICVARIABLES><TDL><TDLMESSAGE><COLLECTION NAME=`"StockbookStockItems`" ISMODIFY=`"No`">" +
        "<TYPE>StockItem</TYPE><FETCH>$fields</FETCH></COLLECTION></TDLMESSAGE></TDL></DESC></BODY></ENVELOPE>"
}

# All stock items; an older Tally that refuses the detail fields still gets names and stock
function Get-StockItems {
    try { return Invoke-Tally (StockItems-Request) } catch {
        if ($_.Exception.Message -notlike "TALLY_ERROR:*") { throw }
        Log "Tally did not give item details (packing/MRP) - reading names only"
        return Invoke-Tally (StockItems-Request $BasicItemFields)
    }
}

# Supplier ledgers with their balance (what is owed to each party)
function Creditors-Request {
    return "<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE>" +
        "<ID>StockbookCreditors</ID></HEADER><BODY><DESC><STATICVARIABLES><SVEXPORTFORMAT>`$`$SysName:XML</SVEXPORTFORMAT>" +
        (Sv-Company) + "</STATICVARIABLES><TDL><TDLMESSAGE><COLLECTION NAME=`"StockbookCreditors`" ISMODIFY=`"No`">" +
        "<TYPE>Ledger</TYPE><CHILDOF>`$`$GroupSundryCreditors</CHILDOF><BELONGSTO>Yes</BELONGSTO>" +
        "<FETCH>Name,Parent,ClosingBalance</FETCH></COLLECTION></TDLMESSAGE></TDL></DESC></BODY></ENVELOPE>"
}

function Post-Json($cfg, [string]$path, $body) {
    $wc = New-Object System.Net.WebClient
    $wc.Encoding = [System.Text.Encoding]::UTF8
    $wc.Headers.Add("X-Stockbook-Key", $cfg["key"])
    $wc.Headers.Add("Content-Type", "application/json; charset=utf-8")
    return $wc.UploadString("$($cfg['server'])$path", "POST", (ConvertTo-Json $body -Compress))
}

# Two-way Tally: put into Tally what Stockbook asks for, and tell Stockbook what Tally answered
function Run-TallyJobs($cfg) {
    $wc = New-Object System.Net.WebClient
    $wc.Encoding = [System.Text.Encoding]::UTF8
    $wc.Headers.Add("X-Stockbook-Key", $cfg["key"])
    try { $ans = $wc.DownloadString("$($cfg['server'])/api/tally/agent-jobs") | ConvertFrom-Json } catch { return }
    foreach ($job in @($ans.jobs)) {
        if (-not $job) { continue }
        $answer = ""
        $err = ""
        try {
            $bytes = Invoke-Tally ([string]$job.xml)
            $answer = [System.Text.Encoding]::UTF8.GetString($bytes)
            if ($bytes.Length -gt 1 -and $bytes[1] -eq 0) { $answer = [System.Text.Encoding]::Unicode.GetString($bytes) }
        } catch {
            $m = $_.Exception.Message
            if ($m -eq "TALLY_CLOSED") { $err = "TALLY_CLOSED" }
            elseif ($m -like "TALLY_ERROR:*") { $err = "Tally said: " + $m.Substring(13) }
            elseif ($m -eq "TALLY_SLOW") { $err = "Tally took too long to answer - check in Tally whether it was added, then press Try again" }
            else { $err = $m }
        }
        try { $null = Post-Json $cfg "/api/tally/agent-jobs/result" @{ id = [int]$job.id; answer = $answer; error = $err } } catch {}
        Log ("Put into Tally (job {0}): {1}" -f $job.id, $(if ($err) { $err } else { "OK" }))
        if ($err -eq "TALLY_CLOSED") { break }
    }
}

# A newer version of this script on the Stockbook server: replace this file (used from the next run)
function Update-Self($cfg, [string]$ans) {
    # The server offers only a version the owner approved (Tally-Export/agent-release.json) and says its SHA-256.
    if (-not ($ans -match '"script_version"\s*:\s*"([^"]+)"')) { return }
    $want = $Matches[1]
    if ($want -eq $AgentVersion -or -not $Self) { return }
    try {
        # Going back to the version kept from the last update: use that copy, nothing is downloaded
        if ((Test-Path "$Self.prev") -and ((Get-Content "$Self.prev" -Raw) -match ('\$AgentVersion = "' + [regex]::Escape($want) + '"'))) {
            Copy-Item -Force $Self "$Self.newer"
            Copy-Item -Force "$Self.prev" $Self
            Log "Upload script put back to version $want"
            return
        }
        $wc = New-Object System.Net.WebClient
        $wc.Headers.Add("X-Stockbook-Key", $cfg["key"])
        $bytes = $wc.DownloadData("$($cfg['server'])/api/tally/agent-script")
        $sha = $null
        if ($ans -match '"script_sha256"\s*:\s*"([0-9a-fA-F]{64})"') { $sha = $Matches[1].ToLower() }
        if (-not $sha) { Log "Stockbook did not say the new upload script's checksum - kept this one"; return }
        $h = [System.Security.Cryptography.SHA256]::Create()
        $got = -join ($h.ComputeHash($bytes) | ForEach-Object { $_.ToString("x2") })
        if ($got -ne $sha) { Log "The new upload script did not match its checksum - kept this one"; return }
        $text = [System.Text.Encoding]::UTF8.GetString($bytes)
        if ($text -notmatch ('\$AgentVersion = "' + [regex]::Escape($want) + '"')) { return }
        $errs = $null
        $null = [System.Management.Automation.Language.Parser]::ParseInput($text, [ref]$null, [ref]$errs)
        if ($errs -and $errs.Count -gt 0) { Log "The new upload script from Stockbook has a mistake - kept this one"; return }
        # Keep this version so it can be put back; settings (upload-settings.txt) and logs are separate files and stay as they are
        Copy-Item -Force $Self "$Self.prev"
        [System.IO.File]::WriteAllBytes("$Self.new", $bytes)
        Move-Item -Force "$Self.new" $Self
        Log "Upload script updated to version $want (the old one is kept as $(Split-Path -Leaf $Self).prev)"
    } catch { Log "Could not update the upload script: $($_.Exception.Message)" }
}

# "Check Tally fields" in Stockbook: read about 25 stock items with every field Tally gives (read-only,
# nothing is written in Tally). A copy is kept on this computer; Stockbook keeps only a summary.
function Send-Discovery($cfg) {
    $req = "<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE>" +
        "<ID>StockbookFieldCheck</ID></HEADER><BODY><DESC><STATICVARIABLES><SVEXPORTFORMAT>`$`$SysName:XML</SVEXPORTFORMAT>" +
        (Sv-Company) + "</STATICVARIABLES><TDL><TDLMESSAGE><COLLECTION NAME=`"StockbookFieldCheck`" ISMODIFY=`"No`">" +
        "<TYPE>StockItem</TYPE><FETCH>*</FETCH><FILTERS>StockbookFew</FILTERS></COLLECTION>" +
        "<SYSTEM TYPE=`"Formulae`" NAME=`"StockbookFew`">`$`$LineNumber &lt;= 25</SYSTEM></TDLMESSAGE></TDL></DESC></BODY></ENVELOPE>"
    try { $bytes = Invoke-Tally $req } catch {
        # Some Tally versions refuse the filter: read the normal item fields instead
        $bytes = Invoke-Tally (StockItems-Request)
    }
    $n = [math]::Min($bytes.Length, 2000000)
    $part = New-Object byte[] $n
    [Array]::Copy($bytes, $part, $n)
    [System.IO.File]::WriteAllBytes((Join-Path $Here "tally-fields-sample.xml"), $part)
    $ms = New-Object System.IO.MemoryStream
    $gz = New-Object System.IO.Compression.GZipStream($ms, [System.IO.Compression.CompressionMode]::Compress)
    $gz.Write($part, 0, $part.Length)
    $gz.Close()
    $wc = New-Object System.Net.WebClient
    $wc.Headers.Add("X-Stockbook-Key", $cfg["key"])
    $wc.Headers.Add("X-Stockbook-Version", $AgentVersion)
    $wc.Headers.Add("Content-Type", "application/gzip")
    $null = $wc.UploadData("$($cfg['server'])/api/tally/discovery", "POST", $ms.ToArray())
    Log "Sent the Tally field check (a copy is in tally-fields-sample.xml)"
}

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
            $null = Invoke-Tally (StockItems-Request $BasicItemFields)
            Write-Host "  OK  Tally Prime is answering on this computer" -ForegroundColor Green
        } catch { Write-Host "  !!  Tally is not answering. Open Tally Prime (F1 > Settings > Connectivity: Both, port 9000)." -ForegroundColor Red }
        exit 0
    }

    # Only one upload at a time (the 2-minute task may start while a long read still runs)
    $script:Mutex = New-Object System.Threading.Mutex($false, "StockbookTallyUpload")
    $got = $false
    try { $got = $script:Mutex.WaitOne(0) } catch [System.Threading.AbandonedMutexException] { $got = $true }
    if (-not $got) { exit 0 }

    # Did someone press "Sync now" / "Read all old bills" in Stockbook?
    $mode = $null
    try {
        $ans = Agent-Event $cfg "check"
        if ($ans -match '"request"\s*:\s*"(new|all|connect|discover)"') { $mode = $Matches[1] }
        Update-Self $cfg $ans
        if ($ans -match '"jobs"\s*:\s*[1-9]') { Run-TallyJobs $cfg }
        # Automatic sync switched off in Stockbook: Tally is read only when Sync is pressed there
        if (-not $mode -and $ans -match '"auto"\s*:\s*false') { exit 0 }
    } catch {
        $we = Find-WebException $_.Exception
        if ($we -and $we.Response -and [int]$we.Response.StatusCode -eq 401) { throw "the Tally upload key is wrong (copy it again from Stockbook > Settings)" }
        # older server without "Sync now": just keep the 30-minute rhythm
    }
    if ($mode -eq "discover") {
        try { Send-Discovery $cfg } catch {
            $txt = if ($_.Exception.Message -eq "TALLY_CLOSED") { "Tally is not open on the shop computer" } else { $_.Exception.Message }
            Log "Field check failed: $txt"
            try { $null = Agent-Event $cfg "error" "Field check: $txt" } catch {}
        }
        exit 0
    }
    if ($mode -eq "connect") {
        # "Connect to Tally" in Stockbook: only check that Tally is open, sync nothing
        try {
            $open = @(Get-Companies)
            $txt = if ($open.Count) { "Tally is open with: " + ($open -join ", ") } else { "Tally is open" }
            $null = Agent-Event-Tally $cfg $true $txt $open
            Log "Connect check: $txt"
        } catch {
            $txt = if ($_.Exception.Message -eq "TALLY_CLOSED") { "Tally is not open on the shop computer" } else { "Tally did not answer: $($_.Exception.Message)" }
            try { $null = Agent-Event-Tally $cfg $false $txt @() } catch {}
            Log "Connect check: $txt"
        }
        exit 0
    }
    $due = $true
    if (Test-Path $LastRunFile) {
        try {
            $last = [datetime]::ParseExact((Get-Content $LastRunFile | Select-Object -First 1).Trim(), "yyyy-MM-dd HH:mm:ss", $null)
            $due = ((Get-Date) - $last).TotalMinutes -ge ($AutoEveryMinutes - 2)
        } catch {}
    }
    if (-not $mode -and -not $due) { exit 0 }
    $script:Requested = [bool]$mode
    if (-not $mode) { $mode = "new" }
    Set-Content -Path $LastRunFile -Value ("{0:yyyy-MM-dd HH:mm:ss}" -f (Get-Date))
    # Keep the computer awake while this sync runs (e.g. all night); it can sleep again afterwards
    try {
        Add-Type -Namespace Stockbook -Name Awake -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint esFlags);'
        $null = [Stockbook.Awake]::SetThreadExecutionState([uint32]"0x80000001")
    } catch {}

    $today = (Get-Date).Date
    $list = @(Get-Companies)
    if ($list.Count -eq 0) { $list = @($null) }   # Tally didn't say: use the company that is open
    try { $null = Agent-Event $cfg "start" $(if ($mode -eq "all") { "Reading all old bills from Tally..." } else { "Syncing with Tally..." }) } catch {}
    $alters = @{}
    $done = @()
    foreach ($co in $list) {
        $script:Company = $co
        $label = if ($co) { " - $co" } else { "" }
        Progress $cfg "Reading stock items$label"
        try { $items = Get-StockItems } catch {
            $m = $_.Exception.Message
            if ($co -and $m -like "TALLY_ERROR:*") { Log "Company '$co' is not open in Tally - skipped"; continue }
            throw
        }
        $script:NoAlter = $false
        $null = Send-ToStockbook $cfg $items
        try { $null = Send-ToStockbook $cfg (Invoke-Tally (Creditors-Request)) } catch { Log "Supplier balances not read$label - $($_.Exception.Message)" }
        $alter = 0
        if ($mode -ne "all") { $alter = Get-ServerAlterId $cfg ($list.Count -eq 1) }
        if ($alter -gt 0) {
            # Only bills made or changed since the last time (fast)
            Progress $cfg "Reading new bills$label"
            $before = $script:BillsSent
            $bytes = Invoke-Tally (Purchase-Request $today.AddDays(-3650) $today $alter)
            $null = Send-ToStockbook $cfg $bytes
            $done += ("{0} new bills{1}" -f ($script:BillsSent - $before), $label)
        } else {
            # Every bill, month by month (first time for this company, or "Read all old bills")
            $coKey = if ($co) { $co } else { "" }
            if (-not $script:Requested -and -not (Full-Read-Allowed $coKey)) {
                $done += ("waiting to read all bills{0} (tried in the last 12 hours)" -f $label)
                continue
            }
            Remember-Full-Read $coKey
            $script:NoAlter = $true
            $script:MaxAlter = 0
            $script:PeriodIgnored = $false
            $before = $script:BillsSent
            $script:FullCo = $coKey
            $cur = $today.AddDays(-365 * [int]$cfg["years"]).Date
            $start = $cur
            $resume = Get-Resume $coKey
            if ($resume -and $resume -gt $cur -and $resume -le $today) {
                $cur = $resume
                Log ("Going on with the full read{0} from {1:MMM yyyy}" -f $label, $cur)
            }
            $total = 0
            $c = $start
            while ($c -le $today) { $total++; $c = (Get-Date -Year $c.Year -Month $c.Month -Day 1).Date.AddMonths(1) }
            $foundBefore = $script:BillsFound
            $i = 0
            $c = $start
            while ($c -lt $cur) { $i++; $c = (Get-Date -Year $c.Year -Month $c.Month -Day 1).Date.AddMonths(1) }
            while ($cur -le $today) {
                $i++
                $monthEnd = (Get-Date -Year $cur.Year -Month $cur.Month -Day 1).Date.AddMonths(1).AddDays(-1)
                if ($monthEnd -gt $today) { $monthEnd = $today }
                Progress $cfg ("Reading bills {0:MMM yyyy}{1} ({2} of {3} months, {4} new bills so far)" -f $cur, $label, $i, $total, ($script:BillsSent - $before))
                Send-Period $cfg $cur $monthEnd
                $cur = $monthEnd.AddDays(1)
                if ($script:PeriodIgnored) { break }  # Tally sent all years in one answer
                Set-Resume $coKey $cur
                Start-Sleep -Seconds ([int]$cfg["pause"])  # rest, so the website stays quick
            }
            if ($script:BillsFound -eq $foundBefore -and -not $script:PeriodIgnored) {
                # Some Tally companies send nothing when asked month by month: ask for all bills at once
                Progress $cfg ("No bills came month by month{0}; asking Tally for all its bills at once" -f $label)
                try {
                    $bytes = Invoke-Tally (Purchase-Request $start $today -1)
                    Write-Host (" {0:N1} MB from Tally," -f ($bytes.Length / 1MB)) -NoNewline
                    if (-not $script:Sample -or $bytes.Length -gt $script:Sample.Length) { $script:Sample = $bytes }
                    $null = Send-ToStockbook $cfg $bytes
                } catch {
                    if ($_.Exception.Message -in @("TALLY_CLOSED", "STOPPED")) { throw }
                    Log ("Asking for all bills at once{0} did not work: {1}" -f $label, $_.Exception.Message)
                }
            }
            if ($script:BillsFound -eq $foundBefore -and -not $script:PeriodIgnored) {
                # Last try: Tally's Day Book (all vouchers; only purchases are used), month by month
                Log ("Still no bills{0}; trying the Day Book" -f $label)
                $script:UseDaybook = $true
                $d = $start
                $j = 0
                while ($d -le $today) {
                    $j++
                    $dEnd = (Get-Date -Year $d.Year -Month $d.Month -Day 1).Date.AddMonths(1).AddDays(-1)
                    if ($dEnd -gt $today) { $dEnd = $today }
                    Progress $cfg ("Reading Day Book {0:MMM yyyy}{1} ({2} of {3} months, {4} new bills so far)" -f $d, $label, $j, $total, ($script:BillsSent - $before))
                    Send-Period $cfg $d $dEnd
                    $d = $dEnd.AddDays(1)
                    if ($script:PeriodIgnored) { break }
                    Start-Sleep -Seconds ([int]$cfg["pause"])
                }
                $script:UseDaybook = $false
            }
            if ($script:BillsFound -eq $foundBefore) {
                Log ("Tally sent no purchase bills at all{0}" -f $label)
                $done += ("no purchase bills came from Tally{0} - is the right company open?" -f $label)
            }
            Set-Resume $coKey $null
            $script:FullCo = $null
            $script:NoAlter = $false
            if ($script:MaxAlter -gt 0) {
                # Save it now, so a later problem doesn't make this company be read in full again
                $alters[$coKey] = $script:MaxAlter
                try { $null = Agent-Event $cfg "progress" ("Read all bills{0}" -f $label) @{ $coKey = $script:MaxAlter } } catch {}
            } elseif ($script:BillsFound -eq $foundBefore) {
                # No purchase bills at all (e.g. an old year's company): from now on only look for new ones,
                # instead of reading every year again. "Read all old bills" still reads it in full.
                $alters[$coKey] = 1
            }
            $done += ("{0} new bills{1} (all bills read)" -f ($script:BillsSent - $before), $label)
        }
    }
    $summary = "OK: {0} new items, {1}" -f $script:ItemsNew, ($done -join "; ")
    if ($script:DetailsSet -gt 0) { $summary += ("; {0} item details filled" -f $script:DetailsSet) }
    Log $summary
    try { $null = Agent-Event $cfg "done" $summary $alters } catch {}
    if ($script:BillsSent -eq 0 -and $mode -eq "all" -and $script:Sample) { Save-Sample }
    exit 0
} catch {
    $msg = $_.Exception.Message
    # A full read that hit a problem goes on by itself at the next run (about 30 minutes later),
    # from the month it reached. Not when someone pressed Stop.
    if ($script:FullCo -ne $null -and $msg -ne "STOPPED") { try { Forget-Full-Read $script:FullCo } catch {} }
    if ($msg -eq "STOPPED") {
        Log ("Stopped from Stockbook ({0} new bills were saved)" -f $script:BillsSent)
        try { $null = Agent-Event $cfg "error" ("Stopped. {0} new bills were saved before it stopped." -f $script:BillsSent) } catch {}
        exit 0
    }
    if ($msg -eq "TALLY_CLOSED") {
        if ($script:Requested -or $script:BillsSent -gt 0) {
            Log ("Tally is not open - will try again next time ({0} new bills sent so far this run)" -f $script:BillsSent)
            try { $null = Agent-Event $cfg "error" ("Tally is not open on the shop computer. Open Tally with your company and press Sync again. ({0} new bills sent before it stopped)" -f $script:BillsSent) } catch {}
        }
        exit 0
    }
    Write-Host ""
    Log ("PROBLEM: {0} ({1} new bills sent before this)" -f $msg, $script:BillsSent)
    try { $null = Agent-Event $cfg "error" ("Problem on the shop computer: {0} ({1} new bills sent before this)" -f $msg, $script:BillsSent) } catch {}
    try { Save-Sample } catch {}
    exit 1
}
