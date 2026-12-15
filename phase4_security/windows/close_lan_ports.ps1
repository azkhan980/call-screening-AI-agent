# Phase 4A: the exchange now listens only on Tailscale and 127.0.0.1,
# so the Wi-Fi ports opened in Phase 3 step 2 are no longer needed. This removes them,
# then CHECKS that they are really gone and reports exactly what happened.
# (Loopback stays allowed so MicroSIP on this laptop can still reach the exchange.)
$wsl   = "{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}"
$hvNames  = "PrivExch-SIP-UDP", "PrivExch-SIP-TCP", "PrivExch-RTP"
$winNames = "PrivExch-SIP-UDP-Win", "PrivExch-SIP-TCP-Win", "PrivExch-RTP-Win"

Write-Host "== Removing the Wi-Fi phone ports" -ForegroundColor Cyan
foreach ($n in $hvNames) {
  try { Remove-NetFirewallHyperVRule -Name $n -ErrorAction Stop; Write-Host "  removed $n (WSL firewall)" }
  catch {
    if ($_.Exception.Message -match "No MSFT_NetFirewallHyperVRule objects found") { Write-Host "  $n already gone" }
    else { Write-Host "  could not remove ${n}: $($_.Exception.Message)" -ForegroundColor Yellow }
  }
}
foreach ($n in $winNames) {
  try { Remove-NetFirewallRule -Name $n -ErrorAction Stop; Write-Host "  removed $n (Windows firewall)" }
  catch {
    if ($_.Exception.Message -match "No MSFT_NetFirewallRule objects found") { Write-Host "  $n already gone" }
    else { Write-Host "  could not remove ${n}: $($_.Exception.Message)" -ForegroundColor Yellow }
  }
}
Set-NetFirewallHyperVVMSetting -Name $wsl -LoopbackEnabled True

Write-Host ""
Write-Host "== Checking" -ForegroundColor Cyan
$left = @()
$left += Get-NetFirewallHyperVRule -ErrorAction SilentlyContinue | Where-Object { $_.Name -like "PrivExch*" -and $_.Enabled -eq "True" } | ForEach-Object { $_.Name }
$left += Get-NetFirewallRule -ErrorAction SilentlyContinue | Where-Object { $_.Name -like "PrivExch*" -and $_.Enabled -eq "True" } | ForEach-Object { $_.Name }

if ($left.Count -eq 0) {
  Write-Host "Confirmed: no Wi-Fi phone ports are open any more." -ForegroundColor Green
  Write-Host "Your phone reaches the exchange only through Tailscale."
} else {
  Write-Host "Still open: $($left -join ', ')" -ForegroundColor Yellow
  Write-Host "Trying to switch them off instead..." -ForegroundColor Yellow
  foreach ($n in $left) {
    Set-NetFirewallHyperVRule -Name $n -Enabled False -ErrorAction SilentlyContinue
    Set-NetFirewallRule -Name $n -Enabled False -ErrorAction SilentlyContinue
  }
  $still = @()
  $still += Get-NetFirewallHyperVRule -ErrorAction SilentlyContinue | Where-Object { $_.Name -like "PrivExch*" -and $_.Enabled -eq "True" } | ForEach-Object { $_.Name }
  $still += Get-NetFirewallRule -ErrorAction SilentlyContinue | Where-Object { $_.Name -like "PrivExch*" -and $_.Enabled -eq "True" } | ForEach-Object { $_.Name }
  if ($still.Count -eq 0) {
    Write-Host "Confirmed: the remaining rules are now switched off." -ForegroundColor Green
  } else {
    Write-Host "NOT closed: $($still -join ', '). Send a screenshot of this window to Claude." -ForegroundColor Red
  }
}
Write-Host ""
Write-Host "(The exchange itself no longer listens on Wi-Fi, so even an open rule here has nothing to reach.)"
