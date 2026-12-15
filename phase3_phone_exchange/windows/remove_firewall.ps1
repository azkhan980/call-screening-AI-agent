# Removes everything 2_open_firewall.bat added.
$wsl = "{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}"
Get-NetFirewallHyperVRule -Name "PrivExch-*" -ErrorAction SilentlyContinue | Remove-NetFirewallHyperVRule
Get-NetFirewallRule -Name "PrivExch-*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
Set-NetFirewallHyperVVMSetting -Name $wsl -LoopbackEnabled False
Write-Host "Phone ports closed again." -ForegroundColor Green
