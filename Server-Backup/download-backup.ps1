# Stockbook - download a full backup from your Stockbook server to this computer.
# Settings in backup-settings.txt (written by Setup-Backup-Download.bat):
#   server=https://yourshop.duckdns.org
#   key=<Backup key from Stockbook > Settings > Keys for other computers>
#   folder=D:\StockbookServerBackups
#   keep=30
$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Settings = Join-Path $Here "backup-settings.txt"
$Log = Join-Path $Here "backup-log.txt"

function Log($msg) {
    Add-Content -Path $Log -Value ("{0:yyyy-MM-dd HH:mm}  {1}" -f (Get-Date), $msg)
    Write-Host "  $msg"
}

try {
    $s = @{}
    foreach ($l in Get-Content $Settings) { if ($l -match "^\s*([a-z]+)\s*=\s*(.*?)\s*$") { $s[$Matches[1]] = $Matches[2] } }
    $server = $s["server"].TrimEnd("/")
    $folder = $s["folder"]
    $keep = if ($s["keep"]) { [int]$s["keep"] } else { 30 }
    New-Item -ItemType Directory -Force -Path $folder | Out-Null

    $out = Join-Path $folder ("stockbook-full-backup-{0:yyyy-MM-dd_HHmm}.zip" -f (Get-Date))
    $wc = New-Object System.Net.WebClient
    $wc.Headers.Add("X-Stockbook-Key", $s["key"])
    $wc.DownloadFile("$server/api/backup/download", $out)
    # Locked with the shop's backup password (Settings > Backup password): keep it as .zip.sblock
    $head = [System.Text.Encoding]::ASCII.GetString([System.IO.File]::ReadAllBytes($out), 0, 7)
    if ($head -eq "SBLOCK1") { Move-Item $out "$out.sblock" -Force; $out = "$out.sblock" }
    $size = [math]::Round((Get-Item $out).Length / 1MB, 2)

    Get-ChildItem $folder -Filter "stockbook-full-backup-*.zip*" | Sort-Object Name -Descending |
        Select-Object -Skip $keep | Remove-Item -Force
    Log "OK - saved $out ($size MB)"
    exit 0
} catch {
    Log ("PROBLEM: " + $_.Exception.Message + " (is the internet on and the backup key right?)")
    exit 1
}
