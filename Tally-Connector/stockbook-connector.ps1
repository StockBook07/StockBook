# Stockbook connector: brings new purchase bills from Tally Prime on THIS computer to Stockbook. It only READS Tally.
#
# Set up by the file from Stockbook > Settings > Tally connection > Connect Tally. After that it runs every 2 minutes
# without a window, and asks Stockbook what to do. Companies, sync and new versions all come from Stockbook.
#
# What it can never do:
#   - change Tally: every request passes Assert-ReadOnly, which lets through only "Export a Collection" requests
#     made of a short list of known words. An import has none of them;
#   - ask for sales bills, customers, ledger balances or the Day Book;
#   - read bills of a company that is not chosen in Stockbook (name and Tally ID must both be the same).
#
# How it stays out of the way: it asks for the company's change number first and for nothing else when that is
# unchanged, reads a few bills at a time, and rests twice as long as Tally was busy.
#
# Works with the PowerShell 2.0 of Windows 7 and with 5.1: so no [ordered], ConvertTo-Json, -in or $PSScriptRoot here.
# The key is kept locked for this Windows user (DPAPI) in settings.txt.
param(
    [switch]$Install,                # used once by the setup file; the key comes in the environment (SB_KEY)
    [switch]$SelfCheck,              # a new version is tried with this before it replaces the old one
    [string]$Server = "",
    [int]$TallyPort = 9000,
    [switch]$NoTask                  # for the tests: do not make the scheduled task
)
$ErrorActionPreference = "Stop"
$ConnectorVersion = "4"
$Protocol = 6
$Self = $MyInvocation.MyCommand.Path
$Here = Split-Path -Parent $Self
$SettingsFile = Join-Path $Here "settings.txt"
$StateFile = Join-Path $Here "state.txt"
$LogFile = Join-Path $Here "log.txt"
$TaskName = "Stockbook Tally connector"
$AutoMinutes = 30            # automatic sync
$NightHour = 21              # the whole list (all medicines with stock, all bills) is read once after this hour
$SlowSeconds = 3.0           # a slower answer: ask for fewer bills the next time
$TallyTimeoutSeconds = 120
$FirstPart = 5               # bills asked for at once: starts here ...
$BiggestPart = 20            # ... and grows to this while Tally is quick
$script:Company = $null
$script:LastSeconds = 0.0
$script:Cfg = $null
$script:Started = $false
# TLS 1.2: Windows 7 does not choose it by itself
try { [System.Net.ServicePointManager]::SecurityProtocol = [Enum]::ToObject([System.Net.SecurityProtocolType], 3072) } catch {}

function Log([string]$t) {
    try {
        if ((Test-Path $LogFile) -and (Get-Item $LogFile).Length -gt 300KB) { Move-Item -Force $LogFile ($LogFile + ".old") }
        [System.IO.File]::AppendAllText($LogFile, ("{0:yyyy-MM-dd HH:mm:ss}  {1}`r`n" -f (Get-Date), $t))
    } catch {}
}

# ---------- Small files: name=value ----------
function Read-Pairs([string]$file) {
    $h = @{}
    if (Test-Path $file) {
        foreach ($l in [System.IO.File]::ReadAllLines($file)) {
            $i = $l.IndexOf("=")
            if ($i -gt 0) { $h[$l.Substring(0, $i)] = $l.Substring($i + 1) }
        }
    }
    return $h
}

function Write-Pairs([string]$file, $h) {
    $lines = @($h.Keys | Sort-Object | ForEach-Object { "$_=" + $h[$_] })
    [System.IO.File]::WriteAllLines("$file.new", [string[]]$lines)
    Move-Item -Force "$file.new" $file
}

function Lock-Text([string]$s) {
    Add-Type -AssemblyName System.Security
    $b = [System.Security.Cryptography.ProtectedData]::Protect([System.Text.Encoding]::UTF8.GetBytes($s), $null, [System.Security.Cryptography.DataProtectionScope]::CurrentUser)
    return [Convert]::ToBase64String($b)
}

function Unlock-Text([string]$s) {
    Add-Type -AssemblyName System.Security
    $b = [System.Security.Cryptography.ProtectedData]::Unprotect([Convert]::FromBase64String($s), $null, [System.Security.Cryptography.DataProtectionScope]::CurrentUser)
    return [System.Text.Encoding]::UTF8.GetString($b)
}

function Good-Server([string]$s) {
    return ($s -match '^https://[A-Za-z0-9.\-]+(:\d+)?$' -or $s -match '^http://(127\.0\.0\.1|localhost)(:\d+)?$')
}

function Load-Settings {
    $h = Read-Pairs $SettingsFile
    if (-not $h["server"] -or -not $h["key"]) { throw "settings.txt is missing. Use Connect Tally in Stockbook again." }
    if (-not (Good-Server $h["server"])) { throw "the server address is not right" }
    $port = 9000
    if ($h["port"] -match '^\d+$') { $port = [int]$h["port"] }
    $script:Cfg = @{ server = $h["server"]; key = (Unlock-Text $h["key"]); port = $port }
}

# ---------- JSON ----------
function Json-Text([string]$s) {
    if ($s -match '[\x00-\x1f"\\]') {
        $s = $s.Replace('\', '\\').Replace('"', '\"')
        $s = [regex]::Replace($s, '[\x00-\x1f]', { param($m) '\u{0:x4}' -f [int][char]$m.Value })
    }
    return '"' + $s + '"'
}

function To-Json($v) {
    if ($null -eq $v) { return "null" }
    if ($v -is [string]) { return (Json-Text $v) }
    if ($v -is [bool]) { if ($v) { return "true" } else { return "false" } }
    if ($v -is [int] -or $v -is [long]) { return [string]$v }
    if ($v -is [System.Collections.IDictionary]) {
        $l = @(foreach ($k in @($v.Keys)) { (Json-Text ([string]$k)) + ":" + (To-Json $v[$k]) })
        return "{" + ($l -join ",") + "}"
    }
    if ($v -is [System.Collections.IEnumerable]) {
        $l = @(foreach ($x in $v) { To-Json $x })
        return "[" + ($l -join ",") + "]"
    }
    return (Json-Text ([string]$v))
}

function From-Json([string]$s) {
    if (Get-Command ConvertFrom-Json -ErrorAction SilentlyContinue) { return (ConvertFrom-Json $s) }
    Add-Type -AssemblyName System.Web.Extensions
    $j = New-Object System.Web.Script.Serialization.JavaScriptSerializer
    $j.MaxJsonLength = 50000000
    return $j.DeserializeObject($s)
}

# ---------- Stockbook ----------
function Find-WebException($ex) {
    while ($ex) {
        if ($ex -is [System.Net.WebException]) { return $ex }
        $ex = $ex.InnerException
    }
    return $null
}

function Read-All($stream) {
    $ms = New-Object System.IO.MemoryStream
    $part = New-Object byte[] 65536
    while (($got = $stream.Read($part, 0, $part.Length)) -gt 0) { $ms.Write($part, 0, $got) }
    return , $ms.ToArray()
}

# One call to Stockbook; gives back the bytes of the answer. A refusal is thrown as "SERVER <code>: <why>".
# A lost connection or a server that is just starting: twice more, a little later. Nothing comes in twice, bills are known by their id.
function Ask-Server([string]$method, [string]$path, $body = $null, [string]$type = "application/json; charset=utf-8", $headers = $null, [int]$seconds = 60) {
    foreach ($wait in 3, 15, 0) {
        try { return , (Ask-Once $method $path $body $type $headers $seconds) }
        catch {
            $m = $_.Exception.Message
            if (-not $wait -or $m -eq "NO_SERVER: Timeout" -or $m -notmatch "^(NO_SERVER: |SERVER 50[234]: )") { throw $m }
            Log "$m - trying again"
            Start-Sleep -Seconds $wait
        }
    }
}

function Ask-Once([string]$method, [string]$path, $body = $null, [string]$type = "application/json; charset=utf-8", $headers = $null, [int]$seconds = 60) {
    try {
        $q = [System.Net.HttpWebRequest]::Create($script:Cfg.server + "/api" + $path)
        $q.Method = $method
        $q.KeepAlive = $false                    # a question to Tally can take longer than a server keeps a connection open
        $q.AllowAutoRedirect = $false            # the key goes to this address only
        $q.UserAgent = "Stockbook-connector/$ConnectorVersion"
        $q.Timeout = $seconds * 1000
        $q.ReadWriteTimeout = $seconds * 1000
        $q.Headers.Add("X-Stockbook-Key", $script:Cfg.key)
        if ($headers) { foreach ($k in @($headers.Keys)) { $q.Headers.Add($k, $headers[$k]) } }
        if ($method -eq "POST") {
            if ($null -eq $body) { $body = New-Object byte[] 0 }
            if ($body -is [string]) { $body = [System.Text.Encoding]::UTF8.GetBytes($body) }
            $q.ContentType = $type
            $q.ContentLength = $body.Length
            $s = $q.GetRequestStream(); $s.Write($body, 0, $body.Length); $s.Close()
        }
        $a = $q.GetResponse()
        $code = [int]$a.StatusCode
        $bytes = Read-All $a.GetResponseStream()
        $a.Close()
    } catch {
        $w = Find-WebException $_.Exception
        if (-not $w -and $_.Exception.GetBaseException() -is [System.IO.IOException]) { throw "NO_SERVER: broken off" }
        if (-not $w) { throw }
        if (-not $w.Response) { throw "NO_SERVER: $($w.Status)" }
        $code = [int]$w.Response.StatusCode
        $why = ""
        try { $why = [string](From-Json ([System.Text.Encoding]::UTF8.GetString((Read-All $w.Response.GetResponseStream())))).detail } catch {}
        $w.Response.Close()
        throw "SERVER ${code}: $why"
    }
    if ($code -ne 200) { throw "SERVER ${code}: unexpected answer" }
    return , $bytes
}

function Tell([string]$kind, [string]$text = "", $more = $null) {
    $b = @{ event = $kind; text = $text; version = $ConnectorVersion; protocol = $Protocol }
    if ($more) { foreach ($k in @($more.Keys)) { $b[$k] = $more[$k] } }
    return (From-Json ([System.Text.Encoding]::UTF8.GetString((Ask-Server "POST" "/tally/agent" (To-Json $b)))))
}

function Progress([string]$text) {
    $a = Tell "progress" $text
    if ($a.stop) { throw "STOPPED" }         # Stop was pressed in Stockbook
}

# Sends a piece of data of the company that is being read
function Send-Data([string]$xml, [bool]$noAlter = $false) {
    $raw = [System.Text.Encoding]::UTF8.GetBytes("<ENVELOPE>" + $xml + "</ENVELOPE>")
    $ms = New-Object System.IO.MemoryStream
    $gz = New-Object System.IO.Compression.GZipStream($ms, [System.IO.Compression.CompressionMode]::Compress)
    $gz.Write($raw, 0, $raw.Length)
    $gz.Close()
    $h = @{ "X-Stockbook-Company" = [Uri]::EscapeDataString($script:Company.name); "X-Stockbook-Company-Id" = $script:Company.guid }
    if ($noAlter) { $h["X-Stockbook-No-Alter"] = "1" }
    return (From-Json ([System.Text.Encoding]::UTF8.GetString((Ask-Server "POST" "/tally/push" $ms.ToArray() "application/gzip" $h 600))))
}

# ---------- The read-only lock ----------
$AllowedTags = @("ENVELOPE", "HEADER", "VERSION", "TALLYREQUEST", "TYPE", "ID", "BODY", "DESC", "STATICVARIABLES",
    "SVEXPORTFORMAT", "SVCURRENTCOMPANY", "SVFROMDATE", "SVTODATE", "TDL", "TDLMESSAGE", "COLLECTION", "FETCH", "FILTER", "SYSTEM")
$AllowedTypes = @("Collection", "Company", "StockItem", "Voucher")
$KindBuy = '$$IsPurchase:$VoucherTypeName'

function Assert-ReadOnly([string]$body) {
    $start = "<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE><ID>StockbookRead"
    if (-not $body.StartsWith($start, [StringComparison]::Ordinal)) { throw "BLOCKED: not a read-only request" }
    if ([regex]::Matches($body, "<TALLYREQUEST", "IgnoreCase").Count -ne 1) { throw "BLOCKED: not a read-only request" }
    if ($body.Contains("<!") -or $body.Contains("<?")) { throw "BLOCKED: not a read-only request" }
    foreach ($m in [regex]::Matches($body, "<\s*/?\s*([^\s>/]+)")) {
        if ($AllowedTags -cnotcontains $m.Groups[1].Value) { throw "BLOCKED: '$($m.Groups[1].Value)' is not allowed" }
    }
    foreach ($m in [regex]::Matches($body, "<TYPE>([^<]*)</TYPE>")) {
        if ($AllowedTypes -cnotcontains $m.Groups[1].Value) { throw "BLOCKED: type '$($m.Groups[1].Value)' is not allowed" }
    }
    # The only formulas: "is a purchase bill" and a comparison of the change number
    foreach ($m in [regex]::Matches($body, "<SYSTEM[^>]*>([^<]*)</SYSTEM>")) {
        if ($m.Value -cne ('<SYSTEM TYPE="Formulae" NAME="StockbookKind">' + $KindBuy + '</SYSTEM>') -and
            $m.Value -cnotmatch '^<SYSTEM TYPE="Formulae" NAME="Stockbook(Above|Below)">\$AlterID &[gl]t; \d+</SYSTEM>$') { throw "BLOCKED: this formula is not allowed" }
    }
    if ($body.Contains("<TYPE>Voucher</TYPE>")) {
        $f = [regex]::Match($body, "<FILTER>([^<]*)</FILTER>").Groups[1].Value
        if (-not $body.Contains('NAME="StockbookKind">' + $KindBuy + "<") -or (($f -split ",") -cnotcontains "StockbookKind")) { throw "BLOCKED: only purchase bills can be asked for" }
    }
}

# The days the bills are asked for: from the first day of the books. Without days it understands, Tally silently gives
# only the period that is open on its screen. How it wants them written differs, see Find-Dates.
# From / To: fewer days than that. Tally looks through every bill of the days asked for, so a year at once is slow.
$script:Dates = 1
$script:From = $null
$script:To = $null
function Bill-Days {
    $a = $script:Company.books; $b = (Get-Date).Date.AddYears(1)
    if ($script:From -ne $null) { $a = $script:From }
    if ($script:To -ne $null) { $b = $script:To }
    $en = [Globalization.CultureInfo]::InvariantCulture
    $how = 'd-MMM-yyyy'; $type = ' TYPE="Date"'
    if ($script:Dates -eq 2) { $how = 'yyyyMMdd' }
    if ($script:Dates -ge 3) { $type = '' }
    return "<SVFROMDATE$type>" + $a.ToString($how, $en) + "</SVFROMDATE><SVTODATE$type>" + $b.ToString($how, $en) + "</SVTODATE>"
}

# above / below: only records whose change number is higher than above and lower than below (0 = no limit)
function New-Request([string]$name, [string]$type, [string]$fetch, [long]$above = 0, [long]$below = 0) {
    $co = ""; $vars = ""
    if ($script:Company) {
        $co = "<SVCURRENTCOMPANY>" + [System.Security.SecurityElement]::Escape($script:Company.name) + "</SVCURRENTCOMPANY>"
        if ($type -eq "Voucher") { $vars = Bill-Days }
    }
    $f = @(); $sys = ""
    if ($above -gt 0) { $f += "StockbookAbove"; $sys += '<SYSTEM TYPE="Formulae" NAME="StockbookAbove">$AlterID &gt; ' + $above + "</SYSTEM>" }
    if ($below -gt 0) { $f += "StockbookBelow"; $sys += '<SYSTEM TYPE="Formulae" NAME="StockbookBelow">$AlterID &lt; ' + $below + "</SYSTEM>" }
    if ($type -eq "Voucher") { $f += "StockbookKind"; $sys += '<SYSTEM TYPE="Formulae" NAME="StockbookKind">' + $KindBuy + "</SYSTEM>" }
    $filter = ""
    if ($f.Count) { $filter = "<FILTER>" + ($f -join ",") + "</FILTER>" }
    return "<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE><ID>StockbookRead$name</ID></HEADER>" +
        '<BODY><DESC><STATICVARIABLES><SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>' + $vars + $co + "</STATICVARIABLES>" +
        "<TDL><TDLMESSAGE><COLLECTION NAME=`"StockbookRead$name`" ISMODIFY=`"No`"><TYPE>$type</TYPE><FETCH>$fetch</FETCH>$filter</COLLECTION>$sys</TDLMESSAGE></TDL></DESC></BODY></ENVELOPE>"
}

# ---------- Tally ----------
function Ask-Tally([string]$body) {
    Assert-ReadOnly $body
    $data = [System.Text.Encoding]::UTF8.GetBytes($body)
    $clock = [System.Diagnostics.Stopwatch]::StartNew()
    try {
        $q = [System.Net.HttpWebRequest]::Create("http://127.0.0.1:$($script:Cfg.port)/")
        $q.Method = "POST"
        $q.Proxy = $null
        $q.AllowAutoRedirect = $false
        $q.ContentType = "text/xml; charset=utf-8"
        $q.Timeout = $TallyTimeoutSeconds * 1000
        $q.ReadWriteTimeout = $TallyTimeoutSeconds * 1000
        $q.ContentLength = $data.Length
        $s = $q.GetRequestStream(); $s.Write($data, 0, $data.Length); $s.Close()
        $a = $q.GetResponse()
        $bytes = Read-All $a.GetResponseStream()
        $a.Close()
    } catch {
        $w = Find-WebException $_.Exception
        if ($w -and $w.Status -eq [System.Net.WebExceptionStatus]::Timeout) { throw "TALLY_SLOW" }
        if (($w -and $w.Status -eq [System.Net.WebExceptionStatus]::ConnectFailure) -or ([string]$_.Exception) -match "refused") { throw "TALLY_CLOSED" }
        throw "TALLY_BROKE"
    }
    $script:LastSeconds = $clock.Elapsed.TotalSeconds
    # Rest first, so Tally is free for the shop for longer than it was busy with this
    Start-Sleep -Milliseconds ([int](1000 * [math]::Min(30, 2 * $script:LastSeconds)))
    $enc = [System.Text.Encoding]::UTF8
    if ($bytes.Length -gt 1 -and ($bytes[1] -eq 0 -or ($bytes[0] -eq 255 -and $bytes[1] -eq 254))) { $enc = [System.Text.Encoding]::Unicode }
    $text = $enc.GetString($bytes).TrimStart([char]0xFEFF)
    $bytes = $null
    if ($text -match "<LINEERROR>" -or $text -notmatch "<ENVELOPE") { throw "TALLY_REFUSED" }
    # Tally writes some things XML does not allow
    $text = [regex]::Replace($text, "^\s*<\?xml[^>]*\?>", "")
    $text = [regex]::Replace($text, "<(/?)([A-Za-z_][\w.\-]*):", '<$1$2_')
    $text = [regex]::Replace($text, "&(?!#[0-9]+;|#x[0-9a-fA-F]+;|[A-Za-z][A-Za-z0-9]*;)", "&amp;")
    $text = [regex]::Replace($text, "&#(?:x0*(?:[0-8bcBCefEF]|1[0-9a-fA-F])|0*(?:[0-8]|1[124-9]|2[0-9]|3[01]));", "")
    return [regex]::Replace($text, "[\x00-\x08\x0b\x0c\x0e-\x1f]", "")
}

# Calls $do for every <tag> record, one at a time (so a big answer does not fill the memory)
function Read-Elements([string]$xml, [string]$tag, [scriptblock]$do) {
    $set = New-Object System.Xml.XmlReaderSettings
    $set.CheckCharacters = $false
    $set.IgnoreWhitespace = $true
    $set.XmlResolver = $null
    $r = [System.Xml.XmlReader]::Create((New-Object System.IO.StringReader($xml)), $set)
    $doc = New-Object System.Xml.XmlDocument
    $null = $r.Read()
    while (-not $r.EOF) {
        if ($r.NodeType -eq [System.Xml.XmlNodeType]::Element -and $r.Name -ceq $tag) {
            $el = $doc.ReadNode($r)
            # Tally also sends a counter with the same name, <VOUCHER>0</VOUCHER>: that is not a record
            if ($el.HasAttributes -or @($el.ChildNodes | Where-Object { $_.NodeType -eq [System.Xml.XmlNodeType]::Element }).Count) { & $do $el }
        } else { $null = $r.Read() }
    }
    $r.Close()
}

function Txt($el, [string]$name) {
    foreach ($c in $el.ChildNodes) { if ($c.Name -ceq $name) { return $c.InnerText.Trim() } }
    return ""
}

function To-Long([string]$s) { $n = [long]0; if ([long]::TryParse($s.Trim(), [ref]$n)) { return $n }; return [long]0 }

function Tally-Date([string]$s) {
    $d = [datetime]::MinValue
    foreach ($f in @("yyyyMMdd", "d-MMM-yyyy", "d-MMM-yy")) {
        if ([datetime]::TryParseExact($s, $f, [Globalization.CultureInfo]::InvariantCulture, [Globalization.DateTimeStyles]::None, [ref]$d)) { return $d }
    }
    return (Get-Date).Date.AddYears(-10)
}

# The companies open in Tally now: name, Tally ID, first day of its books, change number of its bills
function Read-Companies {
    $script:Company = $null
    $list = New-Object System.Collections.ArrayList
    Read-Elements (Ask-Tally (New-Request "Companies" "Company" "Name,GUID,BooksFrom,AltVchId")) "COMPANY" {
        param($e)
        $n = $e.GetAttribute("NAME")
        if (-not $n) { $n = Txt $e "NAME" }
        $n = [regex]::Replace($n.Trim(), "\s+", " ")
        if ($n -and (Txt $e "GUID")) { $null = $list.Add(@{ name = $n; guid = Txt $e "GUID"; books = (Tally-Date (Txt $e "BOOKSFROM")); altv = Txt $e "ALTVCHID" }) }
    }
    return , $list
}

function Tag([string]$name, [string]$v) { return "<$name>" + [System.Security.SecurityElement]::Escape($v) + "</$name>" }
function Copy-Tags($el, [string[]]$names) { $x = ""; foreach ($n in $names) { $x += Tag $n (Txt $el $n) }; return $x }

# What Stockbook needs of one bill, and nothing else. Of the ledgers only a discount at the foot of the bill is sent.
function Small-Bill($e, [string]$guid) {
    $x = '<VOUCHER VCHTYPE="Purchase">' + (Tag "GUID" $guid) + (Copy-Tags $e @("DATE", "ALTERID", "VOUCHERNUMBER", "PARTYLEDGERNAME", "ISCANCELLED", "ISOPTIONAL"))
    $party = Txt $e "PARTYLEDGERNAME"
    foreach ($tag in @("ALLINVENTORYENTRIES.LIST", "INVENTORYENTRIES.LIST")) {
        $any = $false
        foreach ($l in $e.ChildNodes) {
            if ($l.Name -cne $tag -or -not (Txt $l "STOCKITEMNAME")) { continue }
            $any = $true
            $x += "<ALLINVENTORYENTRIES.LIST>" + (Copy-Tags $l @("STOCKITEMNAME", "RATE", "AMOUNT", "ACTUALQTY", "BILLEDQTY"))
            foreach ($b in $l.ChildNodes) {
                if ($b.Name -ceq "BATCHALLOCATIONS.LIST") { $x += "<BATCHALLOCATIONS.LIST>" + (Copy-Tags $b @("BATCHNAME", "EXPIRYPERIOD", "AMOUNT", "ACTUALQTY", "BILLEDQTY")) + "</BATCHALLOCATIONS.LIST>" }
            }
            $x += "</ALLINVENTORYENTRIES.LIST>"
        }
        if ($any) { break }              # the same lines can be listed under both names
    }
    foreach ($tag in @("LEDGERENTRIES.LIST", "ALLLEDGERENTRIES.LIST")) {
        $any = $false
        foreach ($l in $e.ChildNodes) {
            if ($l.Name -cne $tag) { continue }
            $any = $true
            $n = Txt $l "LEDGERNAME"
            if ($n -cne $party -and $n -match "(?i)disc|scheme|rebate") { $x += "<LEDGERENTRIES.LIST>" + (Copy-Tags $l @("LEDGERNAME", "AMOUNT")) + "</LEDGERENTRIES.LIST>" }
        }
        if ($any) { break }
    }
    return $x + "</VOUCHER>"
}

function Guid-Of($e) { $g = Txt $e "GUID"; if (-not $g) { $g = $e.GetAttribute("REMOTEID") }; return $g }

# The list of purchase bills, without their items: changed after $above, or all (0)
$script:DayOf = @{}              # change number -> day of the bill
function Read-Heads([long]$above) {
    $script:DayOf = @{}
    $h = New-Object System.Collections.ArrayList
    Read-Elements (Ask-Tally (New-Request "Heads" "Voucher" "Date,GUID,AlterID,IsCancelled,IsOptional" $above)) "VOUCHER" {
        param($e)
        $n = To-Long (Txt $e "ALTERID"); $g = Guid-Of $e
        if ($n -gt $above -and $g) {
            $off = (Txt $e "ISCANCELLED") -eq "Yes" -or (Txt $e "ISOPTIONAL") -eq "Yes"
            $null = $h.Add(@{ alter = $n; guid = $g; off = $off; day = (Txt $e "DATE") })
            $script:DayOf["$n"] = (Txt $e "DATE")
        }
    }
    return , $h
}

# Once for each company: which way of writing the days gives its bills from the first day of its books?
function Find-Dates($state, [string]$id) {
    if ($state["dates|$id"]) { $script:Dates = [int]$state["dates|$id"]; return }
    $best = 1; $most = -1; $from = ""
    $early = $script:Company.books.AddYears(1).ToString("yyyyMMdd")
    foreach ($s in 1..3) {
        $script:Dates = $s
        Progress "Looking for the oldest bills of $($script:Company.name)"
        try { $h = Read-Heads 0 } catch { if ($_.Exception.Message -ne "TALLY_REFUSED") { $script:Dates = 1; throw }; continue }
        $first = ""
        foreach ($b in $h) { if ($b.day -and (-not $first -or [string]::CompareOrdinal($b.day, $first) -lt 0)) { $first = $b.day } }
        if ($h.Count -gt $most) { $best = $s; $most = $h.Count; $from = $first }
        if ($first -and [string]::CompareOrdinal($first, $early) -lt 0) { break }
    }
    $script:Dates = $best
    $state["dates|$id"] = "$best"
    Write-Pairs $StateFile $state
    Log "$($script:Company.name): books from $($script:Company.books.ToString('yyyyMMdd')), first bill $from, $most bills (dates $best)"
}

function Day-Of([long]$alter) {
    $d = [datetime]::MinValue
    if ([datetime]::TryParseExact([string]$script:DayOf["$alter"], "yyyyMMdd", [Globalization.CultureInfo]::InvariantCulture, [Globalization.DateTimeStyles]::None, [ref]$d)) { return $d }
    return $null
}

# Asks for the bills of this part: only in their own days ($near), or in all days
function Ask-Bills([long[]]$part, [bool]$near) {
    if ($near) {
        foreach ($a in $part) {
            $d = Day-Of $a
            if ($d -eq $null) { $script:From = $null; $script:To = $null; break }
            if ($script:From -eq $null -or $d -lt $script:From) { $script:From = $d }
            if ($script:To -eq $null -or $d -gt $script:To) { $script:To = $d }
        }
    }
    try { $q = New-Request "Bills" "Voucher" "Date,VoucherTypeName,VoucherNumber,PartyLedgerName,GUID,AlterID,IsCancelled,IsOptional,AllInventoryEntries,InventoryEntries,LedgerEntries" ($part[0] - 1) ($part[-1] + 1) }
    finally { $script:From = $null; $script:To = $null }
    return (Ask-Tally $q)
}

# Reads the bills with these change numbers, a few at a time, oldest change first, and sends each part.
# A part that arrived is remembered by Stockbook, so a broken-off read goes on from there.
function Read-Bills([long[]]$alters, [string]$what, [bool]$noAlter = $false) {
    $todo = @($alters | Sort-Object -Unique)
    $size = $FirstPart; $i = 0; $new = 0; $slow = 0
    $script:Came = @{}
    while ($i -lt $todo.Count) {
        $part = @($todo[$i..([math]::Min($i + $size, $todo.Count) - 1)])
        $d0 = Day-Of $part[0]                  # bills more than 2 months apart are asked for separately
        for ($k = 1; $k -lt $part.Count; $k++) {
            $d = Day-Of $part[$k]
            if ($d0 -ne $null -and $d -ne $null -and [math]::Abs(($d - $d0).TotalDays) -gt 60) { $part = @($part[0..($k - 1)]); break }
        }
        Progress ("{0}: {1} of {2}" -f $what, $i, $todo.Count)
        $want = @{}; foreach ($a in $part) { $want["$a"] = 1 }
        $x = New-Object System.Text.StringBuilder
        foreach ($near in @($true, $false)) {
            Read-Elements (Ask-Bills ([long[]]$part) $near) "VOUCHER" {
                param($e)
                $a = "" + (To-Long (Txt $e "ALTERID"))
                if ($want.ContainsKey($a) -and -not $script:Came.ContainsKey($a)) { $script:Came[$a] = 1; $null = $x.Append((Small-Bill $e (Guid-Of $e))) }
            }
            # One didn't come (its day was changed just now?): once more, in all days
            if (-not @($part | Where-Object { -not $script:Came.ContainsKey("$_") }).Count) { break }
        }
        if ($x.Length) { $new += [int](Send-Data $x.ToString() $noAlter).bills_new }
        $i += $part.Count
        if ($script:LastSeconds -gt $SlowSeconds) {
            $slow++
            if ($part.Count -eq 1 -and $slow -ge 4) { throw "TALLY_SLOW" }   # busy with something else: later
            $size = [math]::Max(1, [int][math]::Floor($part.Count / 2))
        } else {
            $slow = 0
            if ($script:LastSeconds -lt $SlowSeconds / 2) { $size = [math]::Min($BiggestPart, $size + 5) }
        }
    }
    return $new
}

function Read-Items {
    Progress "Reading the medicine list from $($script:Company.name)"
    $x = New-Object System.Text.StringBuilder
    Read-Elements (Ask-Tally (New-Request "Items" "StockItem" "Name,Parent,ClosingBalance")) "STOCKITEM" {
        param($e)
        $n = $e.GetAttribute("NAME")
        if (-not $n) { $n = Txt $e "NAME" }
        if ($n.Trim()) { $null = $x.Append('<STOCKITEM NAME="' + [System.Security.SecurityElement]::Escape($n.Trim()) + '">' + (Copy-Tags $e @("PARENT", "CLOSINGBALANCE")) + "</STOCKITEM>") }
    }
    if ($x.Length) { $null = Send-Data $x.ToString() $true }
}

# Compares all bills with Stockbook: bills cancelled or deleted in Tally are no longer used there, and bills
# that never arrived are read now
function Check-All-Bills {
    Progress "Comparing the bill list of $($script:Company.name)"
    $all = Read-Heads 0
    if (-not $all.Count) { return 0 }
    $rows = New-Object System.Collections.ArrayList
    $by = @{}
    foreach ($h in $all) { $null = $rows.Add(@($h.guid, [int]$h.off)); $by[$h.guid] = $h.alter }
    $a = From-Json ([System.Text.Encoding]::UTF8.GetString((Ask-Server "POST" "/tally/bill-list" (To-Json @{ company = $script:Company.name; guid = $script:Company.guid; bills = $rows }) "application/json; charset=utf-8" $null 300)))
    $lost = @($a.missing | Where-Object { $_ -and $by.ContainsKey([string]$_) } | ForEach-Object { [long]$by[[string]$_] })
    if (-not $lost.Count) { return 0 }
    return (Read-Bills ([long[]]$lost) "Reading bills that were missing" $true)
}

# ---------- One sync ----------
function Night-Due([string]$last) {
    # Has the night's list been read since the last time it was $NightHour?
    $t = (Get-Date).Date.AddHours($NightHour)
    if ((Get-Date) -lt $t) { $t = $t.AddDays(-1) }
    return (-not $last -or [string]::CompareOrdinal($last, $t.ToString("yyyy-MM-dd HH:mm")) -lt 0)
}

function Show-Open($list) {
    $names = @($list | ForEach-Object { $_.name })
    $text = "Tally is open, but no company is open in it"
    if ($names.Count) { $text = "Tally is open with: " + ($names -join ", ") }
    $open = New-Object System.Collections.ArrayList
    foreach ($c in $list) { $null = $open.Add(@{ name = $c.name; guid = $c.guid }) }
    $null = Tell "tally" $text @{ tally_open = $true; open = $open }
    return $text
}

# $mode: new | all. $asked: somebody pressed a button (otherwise the automatic sync).
function Sync($jobs, [string]$mode, [bool]$asked, [bool]$countOnly, $state) {
    $open = Read-Companies
    $null = Show-Open $open
    if (-not $jobs.Count) {
        if ($asked) { $null = Tell "error" "Choose a company in Stockbook first: Settings, Tally connection." }
        return
    }
    $read = @(); $counted = @(); $alters = @{}; $new = 0; $night = $false
    foreach ($job in $jobs) {
        $co = $null
        foreach ($c in $open) { if ($c.name -ceq $job.name -and $c.guid -ceq $job.guid) { $co = $c } }
        if (-not $co) { Log "$($job.name) is not open in Tally"; continue }
        $script:Company = $co
        $id = $co.guid + "|" + $co.name
        $nightDue = Night-Due $state["night|$id"]
        if ($job.mode -eq "on" -and -not $asked -and -not $nightDue -and $co.altv -and $state["altv|$id"] -eq $co.altv) { $read += $co.name; continue }
        if (-not $script:Started) { $script:Started = $true; $null = Tell "start" "Syncing with Tally..." }
        Find-Dates $state $id
        $above = [long]0
        if ($job.mode -eq "count" -or $mode -ne "all") {
            $q = "?company=" + [Uri]::EscapeDataString($co.name) + "&guid=" + [Uri]::EscapeDataString($co.guid)
            $above = [long](From-Json ([System.Text.Encoding]::UTF8.GetString((Ask-Server "GET" "/tally/push-state$q")))).max_alter_id
        }
        if ($job.mode -eq "count" -or $asked -or $nightDue) { Read-Items }
        # All years are only looked through when asked, at night and for the first time. In between a sync looks at the
        # last 13 months, so Tally is not held up; an older bill that was changed then comes at night.
        $whole = $job.mode -eq "count" -or $asked -or $nightDue -or $above -eq 0
        if (-not $whole) { $script:From = (Get-Date).Date.AddMonths(-13); if ($script:From -lt $co.books) { $script:From = $co.books } }
        elseif ($job.mode -eq "on" -and $above -gt 0 -and $state["full|$id"] -and [long]$state["full|$id"] -lt $above) { $above = [long]$state["full|$id"] }
        try { $heads = Read-Heads $above } finally { $script:From = $null }
        $use = @($heads | Where-Object { -not $_.off } | ForEach-Object { $_.alter })
        $label = "Reading bills from $($co.name)"
        if ($job.mode -eq "count") { $label = "Counting bills in $($co.name)" }
        if ($use.Count) { $new += Read-Bills ([long[]]$use) $label }
        if ($job.mode -eq "count") { $counted += $co.name; continue }
        $top = $above
        foreach ($h in $heads) { if ($h.alter -gt $top) { $top = $h.alter } }
        if ($top -gt 0) { $alters[$co.name] = $top }
        if ($whole -or -not $state["full|$id"]) { $state["full|$id"] = "$(if ($whole) { $top } else { $above })" }
        if ($nightDue -or $asked) {
            $new += Check-All-Bills
            $state["night|$id"] = (Get-Date).ToString("yyyy-MM-dd HH:mm")
        }
        $state["altv|$id"] = $co.altv
        $read += $co.name
    }
    $text = "OK: $new new bills"
    if ($counted.Count -and -not $read.Count) { $text = "OK: counted " + ($counted -join ", ") }
    $null = Tell "done" $text @{ read = $read; counted = $counted; alters = $alters; count_only = $countOnly }
    Log $text
}

function Plain-Why([string]$m) {
    if ($m -eq "TALLY_CLOSED") { return "Tally is not open on the shop computer" }
    if ($m -eq "TALLY_SLOW") { return "Tally was busy. The sync goes on by itself later." }
    if ($m -eq "TALLY_REFUSED") { return "Tally did not accept the question" }
    if ($m -eq "TALLY_BROKE") { return "Tally closed in the middle. The sync goes on by itself later." }
    if ($m -match "^NO_SERVER: ") { return "The internet connection of the shop computer was lost for a moment. The sync goes on by itself later." }
    if ($m -match "^SERVER \d+: (.+)$") { return $Matches[1] }
    return "The connector on the shop computer had a problem: $m"
}

# ---------- A newer version, from the Stockbook server only ----------
function Hex-Hash([byte[]]$b) {
    $h = (New-Object System.Security.Cryptography.SHA256Managed).ComputeHash($b)
    return [BitConverter]::ToString($h).Replace("-", "").ToLower()
}

function Update-Self($ans) {
    $want = [string]$ans.script_version
    if (-not $want -or $want -eq $ConnectorVersion) { return }
    $bytes = Ask-Server "GET" "/tally/connector-script"
    if ((Hex-Hash $bytes) -ne [string]$ans.script_sha) { Log "The new version did not arrive whole - kept this one"; return }
    $try = Join-Path $Here "connector-new.ps1"
    [System.IO.File]::WriteAllBytes($try, $bytes)
    $exe = (Get-Process -Id $PID).Path
    $ErrorActionPreference = "Continue"      # what it writes to the error stream is read, not thrown
    $out = & $exe -NoProfile -ExecutionPolicy Bypass -File $try -SelfCheck 2>&1 | Out-String
    if ($out -notmatch ("(?m)^OK " + [regex]::Escape($want) + "\s*$")) { Log "The new version $want did not start - kept this one"; Remove-Item $try; return }
    $ErrorActionPreference = "Stop"
    Copy-Item -Force $Self ($Self + ".old")
    Move-Item -Force $try $Self
    Log "Updated to version $want"
}

# ---------- Each run ----------
function Main {
    $mutex = New-Object System.Threading.Mutex($false, "StockbookTallyConnector")
    $mine = $false
    try { $mine = $mutex.WaitOne(0, $false) } catch { $mine = $true }   # the one before was broken off
    if (-not $mine) { return }
    try {
        Load-Settings
        $ans = Tell "check"
        $state = Read-Pairs $StateFile
        $asked = [string]$ans.request
        $jobs = @($ans.companies | Where-Object { $_ })
        $count = @($jobs | Where-Object { $_.mode -eq "count" })
        $ago = 999999
        try { $ago = ((Get-Date) - [datetime]::ParseExact($state["last"], "yyyy-MM-dd HH:mm:ss", [Globalization.CultureInfo]::InvariantCulture)).TotalMinutes } catch {}
        $due = $ago -ge ($AutoMinutes - 1) -or $ago -lt 0
        $countOnly = $false
        if (-not $asked -and -not $ans.auto) { $jobs = $count; $countOnly = $true }
        try {
            if ($asked -eq "connect") { Log (Show-Open (Read-Companies)) }
            elseif ($asked -or ($due -and $jobs.Count)) {
                $state["last"] = (Get-Date).ToString("yyyy-MM-dd HH:mm:ss")
                Write-Pairs $StateFile $state
                $mode = "new"
                if ($asked -eq "all") { $mode = "all" }
                Sync $jobs $mode ([bool]$asked) $countOnly $state
                Write-Pairs $StateFile $state
            }
        } catch {
            $m = $_.Exception.Message
            Log "$m (line $($_.InvocationInfo.ScriptLineNumber))"
            $why = Plain-Why $m
            if (($m -eq "TALLY_SLOW" -or $m -match "^NO_SERVER: ") -and $count.Count) {     # a count goes on after 5 minutes, not after half an hour
                $state["last"] = (Get-Date).AddMinutes(5 - $AutoMinutes).ToString("yyyy-MM-dd HH:mm:ss")
                Write-Pairs $StateFile $state
            }
            if ($m -ne "STOPPED") {
                if ($asked -eq "connect") { $null = Tell "tally" $why @{ tally_open = $false; open = @() } }
                # Tally closed while nobody asked: not a problem, the next run tries again
                elseif ($asked -or $script:Started) { $null = Tell "error" $why }
            }
        }
        Update-Self $ans
    } catch { Log $_.Exception.Message }
    finally { try { $mutex.ReleaseMutex() } catch {} }
}

# ---------- Setup ----------
function Make-Task {
    $vbs = Join-Path $Here "run-hidden.vbs"
    [System.IO.File]::WriteAllText($vbs, 'CreateObject("WScript.Shell").Run "powershell -NoProfile -ExecutionPolicy Bypass -File ""' + $Self + '""", 0, False' + "`r`n", [System.Text.Encoding]::Unicode)
    $esc = { param($s) [System.Security.SecurityElement]::Escape($s) }
    $user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    $xml = '<?xml version="1.0" encoding="UTF-16"?><Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">' +
        '<RegistrationInfo><Description>Brings new purchase bills from Tally to Stockbook. Only reads Tally.</Description></RegistrationInfo>' +
        '<Triggers><TimeTrigger><Repetition><Interval>PT2M</Interval><StopAtDurationEnd>false</StopAtDurationEnd></Repetition><StartBoundary>2026-01-01T00:00:00</StartBoundary><Enabled>true</Enabled></TimeTrigger></Triggers>' +
        '<Principals><Principal id="Author"><UserId>' + (& $esc $user) + '</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>' +
        '<Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries><StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>' +
        '<StartWhenAvailable>true</StartWhenAvailable><Enabled>true</Enabled><Hidden>false</Hidden><ExecutionTimeLimit>PT10M</ExecutionTimeLimit></Settings>' +
        '<Actions Context="Author"><Exec><Command>wscript.exe</Command><Arguments>"' + (& $esc $vbs) + '"</Arguments></Exec></Actions></Task>'
    $f = Join-Path $Here "task.xml"
    [System.IO.File]::WriteAllText($f, $xml, [System.Text.Encoding]::Unicode)
    $ErrorActionPreference = "Continue"
    $null = & schtasks.exe /Create /F /TN $TaskName /XML $f 2>&1
    if ($LASTEXITCODE -ne 0) { throw "Windows did not let the connector start by itself (scheduled task)." }
    Remove-Item $f
}

function Setup {
    if (-not (Good-Server $Server) -or -not $env:SB_KEY) { throw "Use the file from Stockbook: Settings, Tally connection, Connect Tally." }
    Write-Pairs $SettingsFile @{ server = $Server; key = (Lock-Text $env:SB_KEY); port = "$TallyPort" }
    Load-Settings
    $null = Tell "check"
    Write-Host "  OK   Connected to Stockbook" -ForegroundColor Green
    if (-not $NoTask) { Make-Task; Write-Host "  OK   It will run by itself from now on, without a window" -ForegroundColor Green }
    try {
        $text = Show-Open (Read-Companies)
        Write-Host "  OK   $text" -ForegroundColor Green
        Write-Host ""
        Write-Host "  DONE. Now choose your company in Stockbook: Settings, Tally connection." -ForegroundColor Green
    } catch {
        $m = $_.Exception.Message
        Write-Host "  --   $(Plain-Why $m)" -ForegroundColor Yellow
        Write-Host "       In Tally Prime: F1 > Settings > Connectivity > TallyPrime acts as: Both, port $TallyPort. Open your company."
        Write-Host "       Then press Connect to Tally in Stockbook: Settings, Tally connection. This file is not needed again."
        try { $null = Tell "tally" (Plain-Why $m) @{ tally_open = $false; open = @() } } catch {}
    }
}

if ($MyInvocation.InvocationName -ne ".") {
    if ($SelfCheck) {
        try {
            Load-Settings
            Assert-ReadOnly (New-Request "Bills" "Voucher" "Date" 1 5)
            $null = From-Json '{"a": [1]}'
            $null = Ask-Server "GET" "/health"
            Write-Output "OK $ConnectorVersion"
            exit 0
        } catch { Write-Output $_.Exception.Message; exit 1 }
    }
    if ($Install) {
        try { Setup; exit 0 } catch { Write-Host "  STOPPED: $($_.Exception.Message)" -ForegroundColor Red; exit 1 }
    }
    Main
}
