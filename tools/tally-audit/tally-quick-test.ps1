# Stockbook Tally quick test - Tally computer. READ ONLY, about 10 minutes, after the shop's work.
#
# It answers two questions before a new connector is made:
#   1. can Tally give only the new purchase bills quickly (asked by change number, not by date)?
#   2. can this Windows open a secure connection to Stockbook?
#
# It uses the reading part and the read-only lock of tally-audit.ps1, so it can't change Tally.
# To Stockbook it sends nothing: it only opens the address in server-address.txt (no key, no data) and looks whether
# the connection works. Only times and counts are saved: no names, no rates, no bills.
# Works with Windows PowerShell 5.1 and 2.0.
param(
    [int]$TallyPort = 9000,
    [string]$Address = "",           # https address to open; empty = the one in server-address.txt
    [string]$ResultDir = "",
    [int]$LimitMinutes = 9,          # no new question to Tally after this
    [switch]$NoAsk                   # for the tests
)
$QuickHere = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $QuickHere "tally-audit.ps1") -Port $TallyPort -PauseSeconds 0 -TimeoutMinutes 4
if (-not $ResultDir) { $ResultDir = Join-Path $QuickHere "results" }
$QuickVersion = "2"
$script:Report = New-Object System.Collections.ArrayList
$script:QuickClock = [System.Diagnostics.Stopwatch]::StartNew()

function Say([string]$t, [string]$color = "Gray") {
    $null = $script:Report.Add($t)
    Write-Host "  $t" -ForegroundColor $color
}

function Secs([double]$s) { return $s.ToString("0.0", [Globalization.CultureInfo]::InvariantCulture) }

# One question to Tally: how long it took and how much came back. $null when it was not answered.
function Ask([string]$label, [string]$tag, [string]$body, $keep = $null) {
    if ($script:QuickClock.Elapsed.TotalMinutes -ge $LimitMinutes) { Say "$label : not asked, the time was over" "Yellow"; return $null }
    Write-Host "  (asking Tally: $label ...)" -ForegroundColor DarkGray
    $clock = [System.Diagnostics.Stopwatch]::StartNew()
    try { $xml = Invoke-TallyRead $body } catch {
        $w = Why $_
        Say ("{0} : no answer, {1} after {2} s" -f $label, $w, (Secs $clock.Elapsed.TotalSeconds)) "Yellow"
        if ($w -eq "TALLY_CLOSED" -or $w -like "BLOCKED*" -or $w -eq "TALLY_SLOW") { throw $w }
        return $null
    }
    $box = @{ n = 0; seconds = $script:LastSeconds }
    Read-Elements $xml $tag {
        param($e)
        $box.n++
        if ($keep) { & $keep $e }
    }
    Say ("{0} : {1} s, {2} came, {3} KB" -f $label, (Secs $box.seconds), $box.n, [int]($xml.Length / 1024))
    return $box
}

function To-Long([string]$s) { $n = [long]0; if ([long]::TryParse($s.Trim(), [ref]$n)) { return $n }; return [long]0 }

# The number above which only the newest few records lie
function Few([long[]]$alters) {
    $a = @($alters | Where-Object { $_ -gt 0 } | Sort-Object -Descending)
    if ($a.Count -lt 2) { return $null }
    $i = [math]::Min(5, $a.Count - 1)
    return @{ above = $a[$i]; n = @($a | Where-Object { $_ -gt $a[$i] }).Count; top = $a[0] }
}

function Test-Tally {
    Say "--- TALLY ---" "Cyan"
    $cos = Read-Companies
    Say ("Open companies: {0}" -f $cos.Count)
    if ($cos.Count -ne 1) { Say "STOPPED: keep only MEDICOS open in Tally (close the others), then run this again." "Yellow"; return }
    $times = @($script:LastSeconds)
    foreach ($i in 1, 2) { $null = Read-Companies; $times += $script:LastSeconds }
    Say ("Small check, is anything new : {0} s, change number given: {1}" -f (($times | ForEach-Object { Secs $_ }) -join " / "), $(if (To-Long $cos[0].altv) { "yes" } else { "NO" }))
    $script:Company = $cos[0].name
    $b = Tally-Date $cos[0].books
    if (-not $b) { $b = (Get-Date).Date.AddYears(-3) }
    $all = Period-Vars $b (Get-Date).Date.AddYears(1)

    $alters = New-Object System.Collections.ArrayList
    $dates = @{}
    $head = Ask "List of all purchase bills, without items" "VOUCHER" (New-Request "PurchaseHeads" "Voucher" "Date,GUID,AlterID" $KindBuy "" $all) {
        param($e) $n = To-Long (Txt $e "ALTERID"); $null = $alters.Add($n); $dates["$n"] = Txt $e "DATE" }
    if (-not $head) { return }
    $few = Few ([long[]]@($alters))
    if (-not $few) { Say "Too few bills with a change number: the rest of the bills test was left out" "Yellow"; return }

    $new = @("StockbookAuditNew", ('$AlterID > ' + $few.above))
    $none = @("StockbookAuditNew", ('$AlterID > ' + $few.top))
    $lines = $LineTiers[0]
    Say ("Newest bills by change number, expected: {0}" -f $few.n)
    $x = Ask "A. Newest bills with items, number first" "VOUCHER" (New-Request "NewLines" "Voucher" $lines @($new, $KindBuy[0]) "" $all)
    $null = Ask "B. Newest bills with items, kind first" "VOUCHER" (New-Request "NewLines" "Voucher" $lines @($KindBuy[0], $new) "" $all)
    $null = Ask "C. Nothing new" "VOUCHER" (New-Request "NewLines" "Voucher" $lines @($none, $KindBuy[0]) "" $all)
    $d = @($dates.Keys | Where-Object { [long]$_ -gt $few.above } | ForEach-Object { Tally-Date $dates[$_] } | Where-Object { $_ } | Sort-Object)
    if ($d.Count) {
        $null = Ask "D. Newest bills with items, and only their dates" "VOUCHER" (New-Request "NewLines" "Voucher" $lines @($new, $KindBuy[0]) "" (Period-Vars $d[0] $d[-1]))
    }
    $ok = $x -and $x.n -eq $few.n
    $script:BillsVerdict = if (-not $x) { "NOT KNOWN" } elseif (-not $ok) { "NO, Tally did not keep to the change number" } elseif ($x.seconds -le 3) { "YES" } else { "SLOW, " + (Secs $x.seconds) + " seconds" }

    $ia = New-Object System.Collections.ArrayList
    $i1 = Ask "All medicines, without stock" "STOCKITEM" (New-Request "ItemHeads" "StockItem" "GUID,AlterID") { param($e) $null = $ia.Add((To-Long (Txt $e "ALTERID"))) }
    if ($i1) {
        $fi = Few ([long[]]@($ia))
        if ($fi) {
            Say ("Newest medicines by change number, expected: {0}" -f $fi.n)
            $null = Ask "Newest medicines" "STOCKITEM" (New-Request "NewItems" "StockItem" "Name,GUID,AlterID,BaseUnits" (, @("StockbookAuditNew", ('$AlterID > ' + $fi.above))))
        }
        $null = Ask "All medicines with stock (for the night)" "STOCKITEM" (New-Request "ItemStock" "StockItem" "GUID,ClosingBalance")
    }
}

# ---------- The secure connection ----------
function Inner-Text($ex) {
    $w = Find-WebException $ex
    if ($w) { return [string]$w.Status }
    while ($ex.InnerException) { $ex = $ex.InnerException }
    return $ex.GetType().Name + " " + ("0x{0:X8}" -f [System.Runtime.InteropServices.Marshal]::GetHRForException($ex))
}

# Opens the address the way PowerShell does. 3072 = TLS 1.2, 0 = what this Windows does by itself.
# The server's certificate is always checked.
function Open-Net([string]$url, [int]$protocol) {
    $old = [System.Net.ServicePointManager]::SecurityProtocol
    try {
        if ($protocol) { [System.Net.ServicePointManager]::SecurityProtocol = [Enum]::ToObject([System.Net.SecurityProtocolType], $protocol) }
        $q = [System.Net.HttpWebRequest]::Create($url)
        $q.Method = "GET"; $q.Timeout = 20000; $q.AllowAutoRedirect = $false; $q.KeepAlive = $false
        $q.UserAgent = "Stockbook-quick-test"
        $q.ConnectionGroupName = "p$protocol"
        $a = $q.GetResponse()
        $code = [int]$a.StatusCode
        $script:ServerDate = [string]$a.Headers["Date"]
        $a.Close()
        return "works ($code)"
    } catch {
        $w = Find-WebException $_.Exception
        if ($w -and $w.Response) { $w.Response.Close(); return "works (with an error page)" }   # the secure part was fine
        return "no: " + (Inner-Text $_.Exception)
    } finally { try { [System.Net.ServicePointManager]::SecurityProtocol = $old } catch {} }
}

# The same with the part of Windows itself (WinHTTP), TLS 1.2 only
function Open-Windows([string]$url) {
    try {
        $h = New-Object -ComObject WinHttp.WinHttpRequest.5.1
        $h.SetTimeouts(20000, 20000, 20000, 20000)
        $h.Open("GET", $url, $false)
        $set = [System.Reflection.BindingFlags]::PutDispProperty  # written like this for PowerShell 2.0
        $null = [System.__ComObject].InvokeMember("Option", $set, $null, $h, [object[]]@(9, 0x0800))    # TLS 1.2 only
        $null = [System.__ComObject].InvokeMember("Option", $set, $null, $h, [object[]]@(6, $false))    # no redirects
        $h.Send()
        return "works ($($h.Status))"
    } catch { return "no: " + (Inner-Text $_.Exception) }
}

function Test-Connection-Secure([string]$url) {
    Say "--- SECURE CONNECTION ---" "Cyan"
    $sp = ""
    try { $sp = [Environment]::OSVersion.ServicePack } catch {}
    Say ("Windows {0} {1}, PowerShell {2}, .NET {3}, {4} bit" -f [Environment]::OSVersion.Version, $sp, $PSVersionTable.PSVersion, [Environment]::Version, ([IntPtr]::Size * 8))
    $v4 = ""
    try { $k = Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full" -ErrorAction Stop; $v4 = "{0} ({1})" -f $k.Version, $k.Release } catch { $v4 = "not installed" }
    Say ".NET 4: $v4"
    if ($url -notmatch "^https://[^\s/]+(/\S*)?$") { Say "No https address in server-address.txt: this part was left out" "Yellow"; return }
    $script:ServerDate = ""
    $auto = Open-Net $url 0
    Say "PowerShell, as it is : $auto"
    $net = Open-Net $url 3072
    Say "PowerShell, TLS 1.2 : $net"
    $win = Open-Windows $url
    Say "Windows, TLS 1.2 : $win"
    if ($script:ServerDate) {
        try {
            $there = [datetime]::Parse($script:ServerDate, [Globalization.CultureInfo]::InvariantCulture, [Globalization.DateTimeStyles]::AdjustToUniversal)
            Say ("This computer's clock is off by about {0} minutes" -f [int][math]::Abs(((Get-Date).ToUniversalTime() - $there).TotalMinutes))
        } catch {}
    }
    $script:WebVerdict = if ($net -like "works*" -or $win -like "works*") { "YES" } elseif ($auto -like "works*") { "ONLY THE OLD WAY" } else { "NO, a Windows update is needed" }
}

function Quick-Main {
    Write-Host ""
    Write-Host "  STOCKBOOK - Tally quick test (read only, about 10 minutes)" -ForegroundColor Cyan
    Write-Host "  Nothing is changed in Tally or Stockbook. Keep only MEDICOS open in Tally."
    Write-Host "  Tally can be slow meanwhile: run this after the shop's work."
    Write-Host ""
    if (-not $NoAsk) {
        $go = $false
        for ($i = 0; $i -lt 20 -and -not $go; $i++) { $go = (Read-Host "  Type go when nobody uses Tally") -match "^\s*go\s*$" }
        if (-not $go) { return 3 }
    }
    $script:QuickClock = [System.Diagnostics.Stopwatch]::StartNew()
    $script:BillsVerdict = "NOT KNOWN"; $script:WebVerdict = "NOT KNOWN"
    $code = 0
    Say ("Stockbook quick test {0}, {1:yyyy-MM-dd HH:mm}" -f $QuickVersion, (Get-Date))
    try {
        if (-not $Address) {
            $f = Join-Path $QuickHere "server-address.txt"
            if (Test-Path $f) { $Address = ([string](@([System.IO.File]::ReadAllLines($f)) | Where-Object { $_.Trim() } | Select-Object -First 1)).Trim() }
        }
        Test-Connection-Secure $Address
    } catch { Say ("This part stopped: " + (Why $_)) "Yellow"; $code = 1 }
    try { Test-Tally } catch {
        $w = Why $_
        Say "The Tally part stopped: $w" "Yellow"
        if ($w -eq "TALLY_SLOW" -and $script:BillsVerdict -eq "NOT KNOWN") { $script:BillsVerdict = "NO, Tally did not answer in 4 minutes" }
        if ($w -eq "TALLY_CLOSED") { Say "Open Tally Prime with MEDICOS, then run this again." "Yellow" }
        $code = 1
    }
    Say "--- ANSWERS ---" "Cyan"
    Say "1. Only the new bills, quickly : $script:BillsVerdict" "Green"
    Say "2. Secure connection to Stockbook : $script:WebVerdict" "Green"
    Say ("Time taken: {0} minutes, questions to Tally: {1}" -f (Secs $script:QuickClock.Elapsed.TotalMinutes), $script:Requests)
    $null = New-Item -ItemType Directory -Force -Path $ResultDir
    $file = Join-Path $ResultDir ("SAFE-quick-test-{0:yyyy-MM-dd-HHmm}.txt" -f (Get-Date))
    [System.IO.File]::WriteAllLines($file, [string[]]@($script:Report), (New-Object System.Text.UTF8Encoding($false)))
    Write-Host ""
    Write-Host "  DONE. Take a photo of this window and send it to Claude. It has only times and counts." -ForegroundColor Green
    Write-Host "  Saved as: $file"
    return $code
}

if ($MyInvocation.InvocationName -ne ".") { exit ([int](@(Quick-Main)[-1])) }
