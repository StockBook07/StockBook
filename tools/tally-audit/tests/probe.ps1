$f = [System.Reflection.BindingFlags]
foreach ($v in "PutDispProperty", "SetProperty", "PutRefDispProperty", "VB", "Plain") {
  foreach ($o in @(, @(9, 2048)) + @(, @(6, $false))) {
    try {
      $h = New-Object -ComObject WinHttp.WinHttpRequest.5.1
      $h.Open("GET", "https://github.com/robots.txt", $false)
      if ($v -eq "Plain") { $h.Option($o[0]) = $o[1] }
      elseif ($v -eq "VB") { [void][Reflection.Assembly]::LoadWithPartialName("Microsoft.VisualBasic"); [Microsoft.VisualBasic.Interaction]::CallByName($h, "Option", "Let", [object[]]@($o[0], $o[1])) }
      else { [void][System.__ComObject].InvokeMember("Option", $f::$v, $null, $h, [object[]]@($o[0], $o[1])) }
      $h.Send(); Write-Output "PROBE $v $($o[0]) ok $($h.Status)"
    } catch { $e = $_.Exception; while ($e.InnerException) { $e = $e.InnerException }; Write-Output "PROBE $v $($o[0]) FAIL $($e.Message)" }
  }
}
