#!/usr/bin/env bash
# Phase 4A step 1: put the exchange on your private Tailscale network.
# Run by 4A_1_setup_tailscale.bat (as root inside WSL).
set -uo pipefail
if [ "$(id -u)" != "0" ]; then echo "Run as root."; exit 1; fi

REPO=https://pkgs.tailscale.com/stable/ubuntu
KEYRING=/usr/share/keyrings/tailscale-archive-keyring.gpg
LIST=/etc/apt/sources.list.d/tailscale.list

undo_source () {   # a half-added source breaks "apt-get update" for everything else
  rm -f "$LIST" "$KEYRING"
}

if ! command -v tailscale >/dev/null; then
  echo "== Installing Tailscale (official package from pkgs.tailscale.com)"
  mkdir -p --mode=0755 /usr/share/keyrings
  # the signing key: retry if the connection drops, and make sure we really got it
  curl -fsSL --retry 5 --retry-delay 3 --retry-all-errors "$REPO/noble.noarmor.gpg" -o "$KEYRING.tmp"
  if [ ! -s "$KEYRING.tmp" ] || ! gpg --show-keys "$KEYRING.tmp" >/dev/null 2>&1; then
    rm -f "$KEYRING.tmp"; undo_source
    echo "Could not download Tailscale's signing key (internet dropped). Run this again."
    exit 1
  fi
  mv "$KEYRING.tmp" "$KEYRING"; chmod 0644 "$KEYRING"
  echo "deb [signed-by=$KEYRING] $REPO noble main" > "$LIST"; chmod 0644 "$LIST"
  if ! apt-get update -qq || ! DEBIAN_FRONTEND=noninteractive apt-get install -y -qq tailscale; then
    undo_source
    echo "Tailscale install failed (internet dropped?). Nothing was left half-installed. Run this again."
    exit 1
  fi
fi

echo "== Starting Tailscale"
if [ -d /run/systemd/system ]; then
  systemctl enable --now tailscaled >/dev/null 2>&1
else
  pgrep -x tailscaled >/dev/null || (nohup tailscaled --state=/var/lib/tailscale/tailscaled.state \
      >/var/log/tailscaled.log 2>&1 &)
  sleep 3
fi

if tailscale ip -4 >/dev/null 2>&1; then
  echo "Already connected to your Tailscale network."
else
  echo
  echo "A login link will appear below. Open it in your browser, create a free"
  echo "Tailscale account (or sign in), and approve this device."
  echo
  # --accept-dns=false: leave the laptop's own DNS alone; the exchange doesn't need it
  tailscale up --hostname=private-exchange --accept-dns=false --ssh=false
fi

TS_IP="$(tailscale ip -4 2>/dev/null | head -1)"
NAME="$(tailscale status --json 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null)"
echo
echo "Connected. The exchange's private address: ${TS_IP:-?}"
echo "Its private name: ${NAME:-?}"
echo
echo "Next:"
echo "  1. Install the Tailscale app on your Android phone and sign in with the SAME account."
echo "  2. In the Tailscale admin console (login.tailscale.com) open DNS and turn on"
echo "     'HTTPS Certificates' (MagicDNS must be on too)."
echo "  3. Run 4A_2_secure_exchange.bat"
