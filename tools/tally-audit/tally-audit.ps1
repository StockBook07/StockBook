# Stockbook Tally audit - Tally computer part. READ ONLY.
#
# What it does: asks Tally Prime on THIS computer for the companies that are open, their stock items,
# purchase bills, purchase returns (Debit Notes) and, for a small sample, batch stock; and looks at how the
# Stockbook connector on this computer is set up. The answers are saved in the "results" folder next to it.
#
# What it can never do:
#   - change Tally: every request passes Assert-ReadOnly, which lets through only "Export a Collection"
#     requests made of a short list of known words. An import has none of them, so it can't be sent;
#   - use the internet: it talks only to Tally on this computer (localhost);
#   - ask for sales bills, receipts, payments, ledgers with balances, or the Day Book;
#   - change the Stockbook connector, its settings or its scheduled task. The upload key is never shown or saved.
#
# Works with Windows PowerShell 5.1 (Windows 10 and 11) and with the old 2.0 of Windows 7: so no [ordered],
# ConvertTo-Json, Get-FileHash, Get-ScheduledTask or Stream.CopyTo in this file.
param(
    [int]$Port = 9000,
    [int]$BatchSample = 40,          # items to try batch stock on (0 = skip)
    [string]$OutDir = "",
    [string]$ConnectorDir = "",      # only if the connector's folder is not found by itself
    [int]$TimeoutMinutes = 10,
    [int]$PauseSeconds = 1,          # shortest rest after a question; a slow answer gets a rest twice as long as it took
    [double]$SlowSeconds = 8,        # while the shop works: one day of bills slower than this = leave the rest for later
    [switch]$NoWait                  # do not ask before the heavy part (for the tests)
)
$ErrorActionPreference = "Stop"
$ToolVersion = "3"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $OutDir) { $OutDir = Join-Path $Here "results" }
$TallyUrl = "http://127.0.0.1:$Port/"
$script:Company = $null
$script:Requests = 0
$script:LastSeconds = 0.0
$script:Writer = $null
$script:Counts = @{}
$script:Problems = New-Object System.Collections.ArrayList

# ---------- The read-only lock ----------
$AllowedTags = @("ENVELOPE", "HEADER", "VERSION", "TALLYREQUEST", "TYPE", "ID", "BODY", "DESC", "STATICVARIABLES",
    "SVEXPORTFORMAT", "SVCURRENTCOMPANY", "SVFROMDATE", "SVTODATE", "TDL", "TDLMESSAGE", "COLLECTION", "FETCH",
    "FILTER", "CHILDOF", "SYSTEM")
$AllowedTypes = @("Collection", "Company", "VoucherType", "StockItem", "Voucher", "Batch")

function Assert-ReadOnly([string]$body) {
    $start = "<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE><ID>StockbookAudit"
    if (-not $body.StartsWith($start, [StringComparison]::Ordinal)) { throw "BLOCKED: not a read-only request" }
    if ([regex]::Matches($body, "<TALLYREQUEST", "IgnoreCase").Count -ne 1) { throw "BLOCKED: not a read-only request" }
    if ($body.Contains("<!") -or $body.Contains("<?")) { throw "BLOCKED: not a read-only request" }
    foreach ($m in [regex]::Matches($body, "<\s*/?\s*([^\s>/]+)")) {
        if ($AllowedTags -cnotcontains $m.Groups[1].Value) { throw "BLOCKED: '$($m.Groups[1].Value)' is not allowed in a read-only request" }
    }
    foreach ($m in [regex]::Matches($body, "<TYPE>([^<]*)</TYPE>")) {
        if ($AllowedTypes -cnotcontains $m.Groups[1].Value) { throw "BLOCKED: type '$($m.Groups[1].Value)' is not allowed" }
    }
    # Bills may be asked for only with the purchase or the purchase-return filter
    if ($body.Contains("<TYPE>Voucher</TYPE>")) {
        $buy = '<SYSTEM TYPE="Formulae" NAME="StockbookAuditKind">$$IsPurchase:$VoucherTypeName</SYSTEM>'
        $ret = '<SYSTEM TYPE="Formulae" NAME="StockbookAuditKind">$$IsDebitNote:$VoucherTypeName</SYSTEM>'
        $f = [regex]::Match($body, "<FILTER>([^<]*)</FILTER>").Groups[1].Value
        if (-not ($body.Contains($buy) -or $body.Contains($ret)) -or (($f -split ",") -cnotcontains "StockbookAuditKind")) {
            throw "BLOCKED: bills can be asked for only with the purchase filter"
        }
    }
}

function Esc([string]$s) { return [System.Security.SecurityElement]::Escape($s) }

function New-Request([string]$name, [string]$type, [string]$fetch, $formulas = $null, [string]$childOf = "", [string]$vars = "") {
    $co = ""
    if ($script:Company) { $co = "<SVCURRENTCOMPANY>" + (Esc $script:Company) + "</SVCURRENTCOMPANY>" }
    $filter = ""; $sys = ""
    if ($formulas) {
        $filter = "<FILTER>" + (@($formulas | ForEach-Object { $_[0] }) -join ",") + "</FILTER>"
        foreach ($f in $formulas) { $sys += '<SYSTEM TYPE="Formulae" NAME="' + $f[0] + '">' + (Esc $f[1]) + "</SYSTEM>" }
    }
    $child = ""
    if ($childOf) { $child = "<CHILDOF>" + (Esc $childOf) + "</CHILDOF>" }
    return "<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE><ID>StockbookAudit$name</ID></HEADER>" +
        '<BODY><DESC><STATICVARIABLES><SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>' + $vars + $co + "</STATICVARIABLES>" +
        "<TDL><TDLMESSAGE><COLLECTION NAME=`"StockbookAudit$name`" ISMODIFY=`"No`"><TYPE>$type</TYPE>$child<FETCH>$fetch</FETCH>$filter</COLLECTION>$sys</TDLMESSAGE></TDL></DESC></BODY></ENVELOPE>"
}

function Find-WebException($ex) {
    while ($ex) {
        if ($ex -is [System.Net.WebException]) { return $ex }
        $ex = $ex.InnerException
    }
    return $null
}

# Sends one checked request to Tally on this computer and gives back clean XML text
function Invoke-TallyRead([string]$body) {
    Assert-ReadOnly $body
    $script:Requests++
    $data = [System.Text.Encoding]::UTF8.GetBytes($body)
    $clock = [System.Diagnostics.Stopwatch]::StartNew()
    try {
        $req = [System.Net.HttpWebRequest]::Create($TallyUrl)
        if (-not $req.RequestUri.IsLoopback) { throw "BLOCKED: only Tally on this computer may be asked" }
        $req.Method = "POST"
        $req.Proxy = $null
        $req.AllowAutoRedirect = $false
        $req.ContentType = "text/xml; charset=utf-8"
        $req.Timeout = $TimeoutMinutes * 60000
        $req.ReadWriteTimeout = $TimeoutMinutes * 60000
        $req.ContentLength = $data.Length
        $rs = $req.GetRequestStream()
        $rs.Write($data, 0, $data.Length)
        $rs.Close()
        $resp = $req.GetResponse()
        $in = $resp.GetResponseStream()
        $ms = New-Object System.IO.MemoryStream
        $part = New-Object byte[] 65536
        while (($got = $in.Read($part, 0, $part.Length)) -gt 0) { $ms.Write($part, 0, $got) }
        $resp.Close()
    } catch {
        $we = Find-WebException $_.Exception
        if ($we -and $we.Status -eq [System.Net.WebExceptionStatus]::ConnectFailure) { throw "TALLY_CLOSED" }
        if ($we -and $we.Status -eq [System.Net.WebExceptionStatus]::Timeout) { throw "TALLY_SLOW" }
        if (([string]$_.Exception) -match "refused") { throw "TALLY_CLOSED" }
        throw
    }
    $script:LastSeconds = $clock.Elapsed.TotalSeconds
    # Rest first, so that Tally is free for the shop for longer than it was busy with this
    if ($PauseSeconds -gt 0) { Start-Sleep -Milliseconds ([int](1000 * [math]::Max($PauseSeconds, [math]::Min(60, 2 * $script:LastSeconds)))) }
    $bytes = $ms.ToArray()
    $enc = [System.Text.Encoding]::UTF8
    if ($bytes.Length -gt 1 -and ($bytes[1] -eq 0 -or ($bytes[0] -eq 255 -and $bytes[1] -eq 254))) { $enc = [System.Text.Encoding]::Unicode }
    $text = $enc.GetString($bytes).TrimStart([char]0xFEFF)
    $bytes = $null; $ms = $null
    $m = [regex]::Match($text, "<LINEERROR>(.*?)</LINEERROR>")
    if ($m.Success) { throw "TALLY_REFUSED" }
    if ($text -notmatch "<ENVELOPE") { throw "TALLY_REFUSED" }
    # Tally writes some things XML does not allow
    $text = [regex]::Replace($text, "^\s*<\?xml[^>]*\?>", "")
    $text = [regex]::Replace($text, "<(/?)([A-Za-z_][\w.\-]*):", '<$1$2_')
    $text = [regex]::Replace($text, "&(?!#[0-9]+;|#x[0-9a-fA-F]+;|[A-Za-z][A-Za-z0-9]*;)", "&amp;")
    $text = [regex]::Replace($text, "&#(?:x0*(?:[0-8bcBCefEF]|1[0-9a-fA-F])|0*(?:[0-8]|1[124-9]|2[0-9]|3[01]));", "")
    $text = [regex]::Replace($text, "[\x00-\x08\x0b\x0c\x0e-\x1f]", "")
    return $text
}

# Calls $do for every <tag> element, one at a time (so a big answer does not fill the memory)
function Read-Elements([string]$xml, [string]$tag, [scriptblock]$do) {
    $set = New-Object System.Xml.XmlReaderSettings
    $set.CheckCharacters = $false
    $set.IgnoreWhitespace = $true
    # a DTD is refused by default, in the old and the new .NET
    $set.XmlResolver = $null
    $sr = New-Object System.IO.StringReader($xml)
    $r = [System.Xml.XmlReader]::Create($sr, $set)
    $doc = New-Object System.Xml.XmlDocument
    $null = $r.Read()
    while (-not $r.EOF) {
        if ($r.NodeType -eq [System.Xml.XmlNodeType]::Element -and $r.Name -ceq $tag) {
            $el = $doc.ReadNode($r)      # also moves on to the next element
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

function Kids($el, [string]$name) {
    $l = New-Object System.Collections.ArrayList
    foreach ($c in $el.ChildNodes) { if ($c.Name -ceq $name) { $null = $l.Add($c) } }
    return , $l
}

function Name-Of($el) {
    $n = $el.GetAttribute("NAME")
    if (-not $n) { $n = Txt $el "NAME" }
    return $n.Trim()
}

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
    if ($v -is [double]) { return $v.ToString("R", [Globalization.CultureInfo]::InvariantCulture) }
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

function Out-Rec($rec) {
    $script:Writer.WriteLine((To-Json $rec))
    $k = [string]$rec["k"]
    $script:Counts[$k] = 1 + [int]$script:Counts[$k]
}

function Why($e) {
    $m = $e.Exception.Message
    if ($m -like "TALLY_*" -or $m -like "BLOCKED*") { return $m }
    $x = $e.Exception
    while ($x.InnerException) { $x = $x.InnerException }
    return "ERROR {0} line {1}" -f $x.GetType().Name, $e.InvocationInfo.ScriptLineNumber
}

# One part of the work: a problem in it is written down and the other parts go on
function Section([string]$name, [scriptblock]$do) {
    Write-Host ("  {0} ..." -f $name)
    $ok = $true; $why = ""
    try { & $do } catch {
        $ok = $false; $why = Why $_
        Write-Host ("    not complete: {0}" -f $why) -ForegroundColor Yellow
        $null = $script:Problems.Add("$name : $why")
        if ($why -eq "TALLY_CLOSED" -or $why -like "BLOCKED*") { throw }
    }
    Out-Rec (@{ k = "section"; co = $script:CoNo; name = $name; ok = $ok; why = $why })
}

# Tries the longest list of fields first; an older Tally that refuses one is asked for fewer
function Invoke-Tiers([string]$name, [string]$type, [string[]]$tiers, $formulas = $null, [string]$childOf = "", [string]$vars = "") {
    for ($i = 0; $i -lt $tiers.Count; $i++) {
        try { return @{ xml = (Invoke-TallyRead (New-Request $name $type $tiers[$i] $formulas $childOf $vars)); tier = $i } } catch {
            if ($_.Exception.Message -ne "TALLY_REFUSED" -or $i -eq $tiers.Count - 1) { throw }
        }
    }
}

# ---------- Reading Tally ----------
$KindBuy = , @("StockbookAuditKind", '$$IsPurchase:$VoucherTypeName')
$KindReturn = , @("StockbookAuditKind", '$$IsDebitNote:$VoucherTypeName')

function Period-Vars([datetime]$a, [datetime]$b) {
    return "<SVFROMDATE>{0:yyyyMMdd}</SVFROMDATE><SVTODATE>{1:yyyyMMdd}</SVTODATE>" -f $a, $b
}

function Read-Companies {
    $a = Invoke-Tiers "Companies" "Company" @("Name,GUID,StartingFrom,BooksFrom,LastVoucherDate,AltVchId,AltMstId", "Name,StartingFrom,BooksFrom", "Name")
    $list = New-Object System.Collections.ArrayList
    Read-Elements $a.xml "COMPANY" {
        param($e)
        $n = Name-Of $e
        if ($n) { $null = $list.Add(@{ name = $n; guid = Txt $e "GUID"; from = Txt $e "STARTINGFROM"; books = Txt $e "BOOKSFROM"
                    lastv = Txt $e "LASTVOUCHERDATE"; altv = Txt $e "ALTVCHID"; altm = Txt $e "ALTMSTID" }) }
    }
    return , $list
}

function Read-Types {
    $a = Invoke-Tiers "VoucherTypes" "VoucherType" @("Name,Parent")
    Read-Elements $a.xml "VOUCHERTYPE" {
        param($e)
        Out-Rec (@{ k = "vtype"; co = $script:CoNo; name = Name-Of $e; parent = Txt $e "PARENT" })
    }
}

function Read-Items {
    $script:Items = New-Object System.Collections.ArrayList
    $a = Invoke-Tiers "Items" "StockItem" @(
        "Name,GUID,MasterID,AlterID,Parent,Category,BaseUnits,AdditionalUnits,Conversion,Denominator,ClosingBalance,Description,MRPDetails,IsBatchwiseOn,IsPerishableOn",
        "Name,GUID,AlterID,Parent,Category,BaseUnits,AdditionalUnits,Conversion,Denominator,ClosingBalance",
        "Name,Parent,ClosingBalance")
    $n = 0
    Read-Elements $a.xml "STOCKITEM" {
        param($e)
        $mrp = @()
        foreach ($d in (Kids $e "MRPDETAILS.LIST")) {
            foreach ($r in (Kids $d "MRPRATEDETAILS.LIST")) {
                $v = Txt $r "MRPRATE"
                if ($v) { $mrp += , @((Txt $d "FROMDATE"), $v) }
            }
        }
        $rec = @{ k = "item"; co = $script:CoNo; name = Name-Of $e; guid = Txt $e "GUID"; mid = Txt $e "MASTERID"; alter = Txt $e "ALTERID"
            group = Txt $e "PARENT"; cat = Txt $e "CATEGORY"; unit = Txt $e "BASEUNITS"; unit2 = Txt $e "ADDITIONALUNITS"
            conv = Txt $e "CONVERSION"; den = Txt $e "DENOMINATOR"; closing = Txt $e "CLOSINGBALANCE"; descr = Txt $e "DESCRIPTION"
            batchwise = Txt $e "ISBATCHWISEON"; perishable = Txt $e "ISPERISHABLEON"; mrp = $mrp }
        Out-Rec $rec
        $null = $script:Items.Add(@($rec.name, $rec.guid, $rec.closing, $rec.batchwise))
    }
    Out-Rec (@{ k = "tier"; co = $script:CoNo; name = "items"; tier = $a.tier })
}

# Closing stock again, this time naming today's date: shows whether the connector's way gives another day's stock
function Read-StockToday {
    $d = (Get-Date).Date
    $xml = Invoke-TallyRead (New-Request "StockToday" "StockItem" "Name,ClosingBalance" $null "" (Period-Vars $script:Books $d))
    Read-Elements $xml "STOCKITEM" {
        param($e)
        Out-Rec (@{ k = "stock_today"; co = $script:CoNo; name = Name-Of $e; closing = Txt $e "CLOSINGBALANCE" })
    }
}

function Tally-Date([string]$s) {
    $d = [datetime]::MinValue
    $inv = [Globalization.CultureInfo]::InvariantCulture
    foreach ($f in @("yyyyMMdd", "d-MMM-yyyy", "d-MMM-yy", "yyyy-MM-dd")) {
        if ([datetime]::TryParseExact($s, $f, $inv, [Globalization.DateTimeStyles]::None, [ref]$d)) { return $d }
    }
    return $null
}

# The list of every purchase bill (no items yet)
function Get-Heads {
    $h = @{}
    $a = Invoke-Tiers "PurchaseHeads" "Voucher" @("Date,VoucherTypeName,GUID,AlterID,IsCancelled,IsOptional,IsDeleted", "Date,VoucherTypeName,GUID,AlterID,IsCancelled,IsOptional") $KindBuy "" (Period-Vars $script:Books $script:EndDate)
    Read-Elements $a.xml "VOUCHER" {
        param($e)
        $g = Txt $e "GUID"
        if (-not $g) { $g = $e.GetAttribute("REMOTEID") }
        $h[$g] = @{ k = "head"; co = $script:CoNo; guid = $g; date = Txt $e "DATE"; type = Txt $e "VOUCHERTYPENAME"; alter = Txt $e "ALTERID"
            cancelled = Txt $e "ISCANCELLED"; optional = Txt $e "ISOPTIONAL"; deleted = Txt $e "ISDELETED" }
    }
    return $h
}

function Line-Of($e) {
    $b = @()
    foreach ($x in (Kids $e "BATCHALLOCATIONS.LIST")) {
        $b += , (@{ batch = Txt $x "BATCHNAME"; expiry = Txt $x "EXPIRYPERIOD"; actual = Txt $x "ACTUALQTY"; billed = Txt $x "BILLEDQTY"; amount = Txt $x "AMOUNT" })
    }
    return @{ item = Txt $e "STOCKITEMNAME"; actual = Txt $e "ACTUALQTY"; billed = Txt $e "BILLEDQTY"; rate = Txt $e "RATE"
        discount = Txt $e "DISCOUNT"; amount = Txt $e "AMOUNT"; mrp = Txt $e "MRPRATE"; batches = $b }
}

# Tax, discount and rounding of a bill: only the KIND and the amount are kept. Bank details are not looked at.
function Charges-Of($e, [string]$party) {
    $sum = @{}
    foreach ($tag in @("LEDGERENTRIES.LIST", "ALLLEDGERENTRIES.LIST")) {
        $rows = Kids $e $tag
        if (-not $rows.Count) { continue }
        foreach ($l in $rows) {
            $n = (Txt $l "LEDGERNAME")
            $kind = "other"
            if ($n -ceq $party -or (Txt $l "ISPARTYLEDGER") -eq "Yes") { $kind = "party" }
            elseif ($n -match "(?i)gst|\bvat\b|\btax\b|cess") { $kind = "tax" }
            elseif ($n -match "(?i)disc|scheme|rebate") { $kind = "discount" }
            elseif ($n -match "(?i)round") { $kind = "round" }
            $v = 0.0
            $m = [regex]::Match((Txt $l "AMOUNT").Replace(",", ""), "-?\d+(\.\d+)?")
            if ($m.Success) { $v = [double]::Parse($m.Value, [Globalization.CultureInfo]::InvariantCulture) }
            $sum[$kind] = [math]::Round([double]$sum[$kind] + $v, 2)
        }
        break
    }
    return $sum
}

function Save-Voucher($e, [string]$kind, $seen) {
    $g = Txt $e "GUID"
    if (-not $g) { $g = $e.GetAttribute("REMOTEID") }
    if ($kind -ne "bill") {
        if ($seen.ContainsKey($g)) { return }
        $seen[$g] = 1
    }
    $party = Txt $e "PARTYLEDGERNAME"
    $all = @(); $plain = @()
    foreach ($x in (Kids $e "ALLINVENTORYENTRIES.LIST")) { $l = Line-Of $x; if ($l.item) { $all += , $l } }
    foreach ($x in (Kids $e "INVENTORYENTRIES.LIST")) { $l = Line-Of $x; if ($l.item) { $plain += , $l } }
    # Tally may give the same lines under two names: the connector reads both, so remember if both came
    $lines = $all
    if (-not $all.Count) { $lines = $plain }
    $rec = @{ k = $kind; co = $script:CoNo; guid = $g; date = Txt $e "DATE"; type = Txt $e "VOUCHERTYPENAME"; alter = Txt $e "ALTERID"
        cancelled = Txt $e "ISCANCELLED"; optional = Txt $e "ISOPTIONAL"; both = [bool]($all.Count -and $plain.Count); lines = $lines }
    if ($kind -eq "bill") {
        $rec["no"] = Txt $e "VOUCHERNUMBER"
        $rec["party"] = $party
        $rec["charges"] = Charges-Of $e $party
        $seen[$g] = $rec          # kept, not written yet: read again if the bill is changed meanwhile
        return
    }
    Out-Rec $rec
}

$LineTiers = @(
    "Date,VoucherTypeName,VoucherNumber,PartyLedgerName,GUID,AlterID,IsCancelled,IsOptional,AllInventoryEntries,InventoryEntries,LedgerEntries",
    "Date,VoucherTypeName,VoucherNumber,PartyLedgerName,GUID,AlterID,IsCancelled,IsOptional,AllInventoryEntries,InventoryEntries")

# The bills of one period with their items. Too slow for Tally: the period is cut in two.
function Read-Lines([datetime]$a, [datetime]$b, $seen) {
    $f = @($KindBuy[0], @("StockbookAuditPeriod", '$Date >= ##SVFromDate AND $Date <= ##SVToDate'))
    try {
        $x = Invoke-Tiers "PurchaseLines" "Voucher" $LineTiers $f "" (Period-Vars $a $b)
    } catch {
        if ($_.Exception.Message -ne "TALLY_SLOW" -or $b -le $a) { throw }
        $mid = $a.AddDays([math]::Floor(($b - $a).TotalDays / 2))
        Read-Lines $a $mid $seen
        Read-Lines $mid.AddDays(1) $b $seen
        return
    }
    Read-Elements $x.xml "VOUCHER" { param($e) Save-Voucher $e "bill" $seen }
}

# The next piece: smaller after a slow answer, bigger after a quick one
function Next-Days([int]$days) {
    if ($script:LastSeconds -gt 3) { return [int][math]::Max(1, [math]::Floor($days / 2)) }
    if ($script:LastSeconds -lt 1) { return [int][math]::Min(31, $days * 2) }
    return $days
}

# While the shop works: bills only, starting with one single day, and it gives up as soon as Tally is slow.
# Whatever is not read here is read in the second part.
function Read-BillsGently($bills) {
    $a = $script:Books
    $today = (Get-Date).Date
    $days = 1
    try {
        while ($a -le $today) {
            $b = $a.AddDays($days - 1)
            if ($b -gt $today) { $b = $today }
            Read-Lines $a $b $bills
            Write-Host ("    bills up to {0:dd-MM-yyyy}: {1} read (Tally took {2:0.0} seconds)" -f $b, $bills.Count, $script:LastSeconds)
            if ($days -eq 1 -and $script:LastSeconds -gt $SlowSeconds) {
                Write-Host "    Tally is slow now: the other bills are left for the second part." -ForegroundColor Yellow
                return
            }
            $a = $b.AddDays(1)
            $days = Next-Days $days
        }
    } catch {
        $w = Why $_
        if ($w -eq "TALLY_CLOSED" -or $w -like "BLOCKED*") { throw }
        Write-Host "    left for the second part: $w" -ForegroundColor Yellow
    }
}

function Bills-ToRead($heads, $bills) {
    return , @($heads.Values | Where-Object {
            $x = $bills[$_.guid]
            -not $x -or $x.alter -ne $_.alter -or $x.date -ne $_.date -or $x.cancelled -ne $_.cancelled })
}

# Lists the bills, reads those that are new or changed, and lists again, until a new list has nothing new.
# So an entry made while this tool was running does not spoil the comparison.
function Read-Bills($bills) {
    $heads = @{}; $need = @(); $same = $false; $first = 0
    for ($round = 1; $round -le 4; $round++) {
        $before = $heads
        $heads = Get-Heads
        $need = Bills-ToRead $heads $bills
        $first = [math]::Max($first, $need.Count * [int]($round -gt 1))
        $same = $round -gt 1 -and $before.Count -eq $heads.Count
        if ($same -and -not $need.Count) { break }
        if ($round -eq 4) { break }
        $dates = @($need | ForEach-Object { Tally-Date $_.date } | Where-Object { $_ } | Sort-Object -Unique)
        $days = 7; $i = 0
        while ($i -lt $dates.Count) {
            $a = $dates[$i]
            $b = $a.AddDays($days - 1)
            Read-Lines $a $b $bills
            while ($i -lt $dates.Count -and $dates[$i] -le $b) { $i++ }
            Write-Host ("    bills up to {0:dd-MM-yyyy}: {1} of {2} read" -f $b, $bills.Count, $heads.Count)
            $days = Next-Days $days
        }
    }
    $missing = @($heads.Keys | Where-Object { -not $bills.ContainsKey($_) }).Count
    foreach ($h in $heads.Values) { Out-Rec $h }
    # A bill deleted in Tally since the first part is not in the last list: it is not written
    foreach ($g in $heads.Keys) { if ($bills.ContainsKey($g)) { Out-Rec $bills[$g] } }
    # "complete" = the last list agrees with the one before it, and every bill on it was read as it is now
    Out-Rec (@{ k = "bills_check"; co = $script:CoNo; listed = $heads.Count; read = $heads.Count - $missing; missing = $missing; changed_during = $first
            complete = [bool]($heads.Count -gt 0 -and $same -and -not $need.Count) })
}

function Read-Returns {
    $seen = @{}
    $xml = Invoke-TallyRead (New-Request "PurchaseReturns" "Voucher" "Date,VoucherTypeName,GUID,AlterID,IsCancelled,IsOptional,AllInventoryEntries,InventoryEntries" $KindReturn "" (Period-Vars $script:Books $script:EndDate))
    Read-Elements $xml "VOUCHER" { param($e) Save-Voucher $e "return" $seen }
}

# Only a sample: does this Tally give the stock left of each batch?
function Read-Batches {
    $pick = @($script:Items | Where-Object { $_[3] -ne "No" -and $_[2] -match "[1-9]" -and $_[0] -notmatch '"' })
    if (-not $pick.Count) { $pick = @() }
    $step = [math]::Max(1, [math]::Floor($pick.Count / [math]::Max(1, $BatchSample)))
    $done = 0
    for ($i = 0; $i -lt $pick.Count -and $done -lt $BatchSample; $i += $step) {
        $done++
        $it = $pick[$i]
        $xml = Invoke-TallyRead (New-Request "Batches" "Batch" "Name,ClosingBalance,ExpiryPeriod,GodownName" $null ('"' + $it[0] + '"'))
        $rows = New-Object System.Collections.ArrayList
        foreach ($tag in @("BATCH", "BATCHNAME")) {
            if ($rows.Count) { break }
            Read-Elements $xml $tag {
                param($e)
                $n = Name-Of $e
                if ($n -or (Txt $e "CLOSINGBALANCE")) { $null = $rows.Add(@{ batch = $n; closing = Txt $e "CLOSINGBALANCE"; expiry = Txt $e "EXPIRYPERIOD" }) }
            }
        }
        Out-Rec (@{ k = "batches"; co = $script:CoNo; item = $it[0]; closing = $it[2]; rows = @($rows) })
    }
}

# Names (never values) of the fields this Tally has on stock items, e.g. the shop's own "packing" field
function Read-FieldNames {
    $tags = @{}
    $pick = @($script:Items | Where-Object { $_[1] } | Select-Object -First 3)
    foreach ($it in $pick) {
        $xml = Invoke-TallyRead (New-Request "Fields" "StockItem" "*" (, @("StockbookAuditOne", ('$GUID = "' + $it[1].Replace('"', "") + '"'))))
        $n = 0
        Read-Elements $xml "STOCKITEM" {
            param($e)
            foreach ($c in $e.ChildNodes) { if ($c.InnerText.Trim()) { $tags[$c.Name] = 1 } }
        }
    }
    Out-Rec (@{ k = "fields"; co = $script:CoNo; names = @($tags.Keys | Sort-Object) })
}

# ---------- The connector on this computer (looked at, never touched) ----------
function Hide-Private([string]$s) {
    $i = 0
    foreach ($c in $script:Names) { $i++; if ($c) { $s = $s.Replace($c, "[company $i]") } }
    $s = [regex]::Replace($s, "https?://\S+", "[address]")
    $s = [regex]::Replace($s, "(?i)[a-z]:\\[^\s:]*", "[path]")
    $s = [regex]::Replace($s, "(?i)(key\s*[=:]\s*)\S+", '$1[hidden]')
    return [regex]::Replace($s, "[A-Za-z0-9_\-]{24,}", "[hidden]")
}

# The connector's Windows task, only looked at
function Get-UploadTask {
    $svc = New-Object -ComObject Schedule.Service
    $svc.Connect()
    return $svc.GetFolder("\Stockbook").GetTask("Tally upload")
}

function Find-Connector {
    if ($ConnectorDir) { return $ConnectorDir }
    try {
        $t = Get-UploadTask
        $m = [regex]::Match([string]$t.Definition.Actions.Item(1).Arguments, '([A-Za-z]:\\[^"]*?)\\run-hidden\.vbs')
        if ($m.Success) { return $m.Groups[1].Value }
    } catch {}
    foreach ($p in @("C:\Stockbook-Tally", "D:\Stockbook-Tally", "C:\Tally-Export", "D:\Tally-Export", "$Here\..")) {
        if ([System.IO.File]::Exists("$p\upload-to-stockbook.ps1")) { return $p }   # Test-Path stops on a drive that is not there
    }
    return ""
}

function Read-Connector {
    $r = @{ k = "connector"; found = $false; now = "{0:yyyy-MM-dd HH:mm:ss}" -f (Get-Date); ps = [string]$PSVersionTable.PSVersion; windows = [string][Environment]::OSVersion.Version }
    try {
        $t = Get-UploadTask
        $r["task"] = @("Unknown", "Disabled", "Queued", "Ready", "Running")[[int]$t.State]
        $r["task_last_run"] = "{0:yyyy-MM-dd HH:mm:ss}" -f $t.LastRunTime
        $r["task_result"] = [string]$t.LastTaskResult
        $r["task_next_run"] = "{0:yyyy-MM-dd HH:mm:ss}" -f $t.NextRunTime
        $r["task_missed"] = [string]$t.NumberOfMissedRuns
        $r["task_logon"] = [string]$t.Definition.Principal.LogonType
        $r["task_on_battery"] = [string](-not $t.Definition.Settings.DisallowStartIfOnBatteries)
    } catch { $r["task"] = "not found or not visible to this Windows user" }
    $dir = Find-Connector
    if ($dir -and (Test-Path (Join-Path $dir "upload-to-stockbook.ps1"))) {
        $r.found = $true
        $src = Join-Path $dir "upload-to-stockbook.ps1"
        $code = [System.IO.File]::ReadAllText($src)
        $m = [regex]::Match($code, '(?:\$AgentVersion|version)\s*=\s*"(\d+)"')
        $r["version"] = $m.Groups[1].Value
        # the same file with Unix line ends, to compare with the versions in Git
        $h = [System.Security.Cryptography.SHA256]::Create()
        $r["sha256"] = -join ($h.ComputeHash([System.IO.File]::ReadAllBytes($src)) | ForEach-Object { $_.ToString("x2") })
        $plain = [System.Text.Encoding]::UTF8.GetBytes($code.TrimStart([char]0xFEFF).Replace("`r`n", "`n"))
        $r["sha256_lf"] = -join ($h.ComputeHash($plain) | ForEach-Object { $_.ToString("x2") })
        $set = Join-Path $dir "upload-settings.txt"
        $r["settings_file"] = Test-Path $set
        if ($r.settings_file) {
            foreach ($l in [System.IO.File]::ReadAllLines($set)) {
                if ($l -match "^\s*([a-z]+)\s*=\s*(.*?)\s*$") {
                    $k = $Matches[1]; $v = $Matches[2]
                    if ($k -eq "key") { $r["key_saved_as_plain_text"] = [bool]$v }        # only yes or no
                    elseif ($k -eq "server") { $r["server_https"] = $v.StartsWith("https://") }
                    elseif ($k -eq "years" -or $k -eq "pause") { $r[$k] = $v }
                }
            }
            $v = $null; $l = $null
        }
        try {
            $open = @()
            foreach ($a in (Get-Acl $dir).Access) {
                $who = [string]$a.IdentityReference
                if ($a.AccessControlType -eq "Allow" -and $who -match "(?i)(\\Users|Everyone|Authenticated Users)$" -and ([string]$a.FileSystemRights) -match "Write|Modify|FullControl") { $open += ($who -split "\\")[-1] }
            }
            $r["folder_writable_by"] = @($open | Select-Object -Unique)
        } catch { $r["folder_writable_by"] = @("could not read") }
        foreach ($f in @("last-sync-time.txt", "full-read-tries.txt", "full-read-resume.txt")) {
            $p = Join-Path $dir $f
            if (Test-Path $p) {
                $r[$f] = @([System.IO.File]::ReadAllLines($p) | Select-Object -First 20 | ForEach-Object { Hide-Private $_ })
                $r["$f changed"] = "{0:yyyy-MM-dd HH:mm:ss}" -f (Get-Item $p).LastWriteTime
            }
        }
        $p = Join-Path $dir "tally-sample.xml"
        $r["raw_sample_kept_bytes"] = 0
        if (Test-Path $p) { $r["raw_sample_kept_bytes"] = (Get-Item $p).Length }
    }
    Out-Rec $r
    if ($r.found) {
        $p = Join-Path $dir "upload-log.txt"
        if (Test-Path $p) {
            $lines = @([System.IO.File]::ReadAllLines($p))
            Out-Rec (@{ k = "log_file"; lines = $lines.Count; first = $(if ($lines.Count) { $lines[0].Substring(0, [math]::Min(16, $lines[0].Length)) } else { "" })
                    last = $(if ($lines.Count) { $lines[-1].Substring(0, [math]::Min(16, $lines[-1].Length)) } else { "" }) })
            foreach ($l in ($lines | Select-Object -Last 1500)) { Out-Rec (@{ k = "clog"; t = (Hide-Private $l) }) }
        }
    }
}

# ---------- Run ----------
function Use-Company($c) {
    $script:Company = $c.name
    Write-Host ("  Company {0}: {1}" -f $script:CoNo, $c.name) -ForegroundColor Cyan
    $b = Tally-Date $c.books
    if (-not $b) { $b = Tally-Date $c.from }
    if (-not $b) { $b = (Get-Date).Date.AddYears(-15) }
    $script:Books = $b
    $script:EndDate = (Get-Date).Date.AddYears(1)
}

# Nothing is asked of Tally while this waits
function Wait-ForOwner {
    Write-Host ""
    Write-Host "  PART 1 IS DONE. Tally is not being read now." -ForegroundColor Green
    Write-Host "  Keep this window and Tally open. After the shop's work is over, type  go  here and press Enter."
    for ($i = 0; $i -lt 100; $i++) { if ((Read-Host "  Type go when nobody uses Tally") -match "^\s*go\s*$") { return } }
    throw "NOT_STARTED"
}

function Main {
    Write-Host ""
    Write-Host "  STOCKBOOK - Tally audit (read only)" -ForegroundColor Cyan
    Write-Host "  It only reads. Nothing is changed in Tally or Stockbook, and nothing is sent anywhere."
    Write-Host "  Part 1 reads the bills in small pieces with rests: Tally can be used meanwhile."
    Write-Host "  Part 2 is heavier. It starts only when you say so, after the shop's work. Leave this window open."
    Write-Host ""
    $null = New-Item -ItemType Directory -Force -Path $OutDir
    $stamp = "{0:yyyy-MM-dd-HHmm}" -f (Get-Date)
    $file = Join-Path $OutDir "PRIVATE-tally-data-$stamp.jsonl"
    $script:CoNo = 0
    $script:Names = @()
    $script:Writer = New-Object System.IO.StreamWriter("$file.part", $false, (New-Object System.Text.UTF8Encoding($false)))
    $finished = $false
    $closed = $false
    $connectorDone = $false
    try {
        Out-Rec (@{ k = "meta"; tool = $ToolVersion; started = "{0:yyyy-MM-ddTHH:mm:sszzz}" -f (Get-Date) })
        try {
            $cos = Read-Companies
            $script:Names = @($cos | ForEach-Object { $_.name })
            if (-not $cos.Count) { $null = $script:Problems.Add("Tally did not name any open company") }
            Write-Host ("  Open companies in Tally: {0}" -f $cos.Count)
            Section "connector on this computer" { Read-Connector }
            $connectorDone = $true
            Write-Host ""
            Write-Host "  PART 1 (Tally can be used)" -ForegroundColor Cyan
            $work = @()
            foreach ($c in $cos) {
                $script:CoNo++
                Use-Company $c
                $c["k"] = "tally_company"; $c["co"] = $script:CoNo
                Out-Rec $c
                $bills = @{}
                Read-BillsGently $bills
                $work += , @($c, $bills)
            }
            if ($cos.Count -and -not $NoWait) { Wait-ForOwner }
            Write-Host ""
            Write-Host "  PART 2 (please do not use Tally now)" -ForegroundColor Cyan
            $script:CoNo = 0
            foreach ($w in $work) {
                $script:CoNo++
                Use-Company $w[0]
                $script:Bills = $w[1]
                Section "voucher types" { Read-Types }
                Section "stock items" { Read-Items }
                Section "stock on today's date" { Read-StockToday }
                Section "purchase returns" { Read-Returns }
                if ($BatchSample -gt 0) { Section "batch stock (sample)" { Read-Batches } }
                Section "field names" { Read-FieldNames }
                Section "purchase bills" { Read-Bills $script:Bills }
            }
        } catch {
            $w = Why $_
            if ($w -eq "TALLY_CLOSED") { $closed = $true }
            $null = $script:Problems.Add($w)
        }
        $script:Company = $null; $script:CoNo = 0
        if (-not $connectorDone) { Section "connector on this computer" { Read-Connector } }
        Out-Rec (@{ k = "end"; requests = $script:Requests; ended = "{0:yyyy-MM-ddTHH:mm:sszzz}" -f (Get-Date); problems = @($script:Problems) })
        $finished = $true
    } finally { $script:Writer.Close() }
    if ($finished) { Move-Item -Force "$file.part" $file }
    Write-Host ""
    foreach ($k in @("tally_company", "item", "head", "bill", "return", "batches")) { Write-Host ("  {0,-14} {1}" -f $k, [int]$script:Counts[$k]) }
    if ($closed) {
        Write-Host ""
        Write-Host "  Tally did not answer. Open Tally Prime with your companies, then run this again." -ForegroundColor Yellow
        Write-Host "  (In Tally: F1 > Settings > Connectivity > act as Both, port $Port)" -ForegroundColor Yellow
        return 2
    }
    if ($script:Problems.Count) {
        Write-Host "  Some parts were not complete (the report will say which):" -ForegroundColor Yellow
        foreach ($p in $script:Problems) { Write-Host "    $p" -ForegroundColor Yellow }
    }
    Write-Host ""
    Write-Host "  DONE. Copy this file to the laptop, into the 'results' folder of the audit tool:" -ForegroundColor Green
    Write-Host "  $file" -ForegroundColor Green
    Write-Host "  It has your purchase rates in it: do not send it to anyone, not even to Claude."
    return 0
}

if ($MyInvocation.InvocationName -ne ".") { exit ([int](@(Main)[-1])) }
