# Step 1: install WSL with Ubuntu 24.04 and turn on mirrored networking.
# Run through 1_install_wsl.bat (it asks for administrator rights).
$ErrorActionPreference = "Stop"
Write-Host "== Installing WSL + Ubuntu 24.04 (download is about 500 MB)" -ForegroundColor Cyan
wsl --install -d Ubuntu-24.04 --no-launch
if ($LASTEXITCODE -ne 0) {
  Write-Host "wsl --install reported a problem (code $LASTEXITCODE). If it says virtualization is off," -ForegroundColor Yellow
  Write-Host "turn on 'Intel Virtualization Technology' in the laptop's BIOS and run this again." -ForegroundColor Yellow
}

Write-Host "== Mirrored networking (lets your phone reach the exchange over Wi-Fi)" -ForegroundColor Cyan
$cfg = Join-Path $env:USERPROFILE ".wslconfig"
if (Test-Path $cfg) {
  Copy-Item $cfg "$cfg.backup" -Force
  Write-Host "Existing .wslconfig backed up to .wslconfig.backup"
}
@"
[wsl2]
# share the laptop's network address with Linux so phones on your Wi-Fi can reach Asterisk
networkingMode=mirrored
# keep Linux from using too much of the 8 GB RAM
memory=3GB
"@ | Set-Content -Path $cfg -Encoding ASCII
Write-Host "Wrote $cfg"
Write-Host ""
Write-Host "Done. RESTART the laptop if Windows asks you to." -ForegroundColor Green
Write-Host "After restarting, open 'Ubuntu 24.04' from the Start menu once and create a Linux"
Write-Host "username and password (anything you like; this is only for Linux on your laptop)."
