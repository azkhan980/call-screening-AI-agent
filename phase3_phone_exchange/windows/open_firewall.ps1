# Step 2: open ONLY the phone ports, ONLY on private (home) networks.
#   UDP+TCP 5060      SIP sign-in and call setup
#   UDP 10000-10100   the voice itself
# Run through 2_open_firewall.bat (it asks for administrator rights).
$ErrorActionPreference = "Stop"
$wsl = "{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}"   # Microsoft's fixed ID for WSL

Write-Host "== Hyper-V firewall (protects WSL)" -ForegroundColor Cyan
# let Windows apps on this laptop (MicroSIP) reach WSL through 127.0.0.1
Set-NetFirewallHyperVVMSetting -Name $wsl -LoopbackEnabled True
foreach ($r in @(
    @{Name="PrivExch-SIP-UDP"; Proto="UDP"; Ports="5060"},
    @{Name="PrivExch-SIP-TCP"; Proto="TCP"; Ports="5060"},
    @{Name="PrivExch-RTP";     Proto="UDP"; Ports="10000-10100"})) {
  Get-NetFirewallHyperVRule -Name $r.Name -ErrorAction SilentlyContinue | Remove-NetFirewallHyperVRule
  New-NetFirewallHyperVRule -Name $r.Name -DisplayName "Private Exchange $($r.Name)" `
    -Direction Inbound -VMCreatorId $wsl -Protocol $r.Proto -LocalPorts $r.Ports `
    -Action Allow -Profiles Private | Out-Null
  Write-Host "  allowed $($r.Proto) $($r.Ports) (private networks only)"
}

Write-Host "== Windows firewall (same ports, private networks only)" -ForegroundColor Cyan
foreach ($r in @(
    @{Name="PrivExch-SIP-UDP-Win"; Proto="UDP"; Ports="5060"},
    @{Name="PrivExch-SIP-TCP-Win"; Proto="TCP"; Ports="5060"},
    @{Name="PrivExch-RTP-Win";     Proto="UDP"; Ports="10000-10100"})) {
  Get-NetFirewallRule -Name $r.Name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
  New-NetFirewallRule -Name $r.Name -DisplayName "Private Exchange $($r.Name)" -Direction Inbound `
    -Protocol $r.Proto -LocalPort $r.Ports -Action Allow -Profile Private | Out-Null
  Write-Host "  allowed $($r.Proto) $($r.Ports) (private networks only)"
}

Write-Host ""
Write-Host "== Your Wi-Fi network type" -ForegroundColor Cyan
Get-NetConnectionProfile | ForEach-Object {
  Write-Host ("  {0}: {1}" -f $_.Name, $_.NetworkCategory)
  if ($_.NetworkCategory -ne "Private") {
    Write-Host "  -> This network is not Private, so the phone ports stay CLOSED on it." -ForegroundColor Yellow
    Write-Host "     For your HOME Wi-Fi only: Settings > Network & internet > Wi-Fi > (your network)" -ForegroundColor Yellow
    Write-Host "     > Network profile type > Private network." -ForegroundColor Yellow
  }
}
Write-Host ""
Write-Host "Done. Run 'wsl --shutdown' or restart so WSL picks up the settings." -ForegroundColor Green
