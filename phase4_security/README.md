# Phase 4: Security Network

Phase 4 has two halves:

- **4A: protect your real calls** (this part, built): encrypted calls, reachable from anywhere, invisible on local networks, brute-force blocking.
- **4B: the Moving Target Defense lab** (built, see the second half of this file): chained relays, per-second address and port hopping, access tickets, key rotation, cover traffic, ML intrusion detection with automatic relay replacement, and measurements.

---

## 4A: what changes

| Before (Phase 3) | After (Phase 4A) |
|---|---|
| Calls travel as plain SIP/RTP over Wi-Fi: anyone on the same network can listen | **TLS** (call setup) + **SRTP / AES-128** (voice), inside a **WireGuard** tunnel (Tailscale) |
| Phone and laptop must be on the same Wi-Fi | Works **from anywhere**: any Wi-Fi or mobile data |
| Exchange listens on the Wi-Fi network (port 5060) | Exchange listens **only on its private Tailscale address**; nothing on Wi-Fi, hotspot or office networks |
| Firewall ports opened for Wi-Fi | **Closed again**: the laptop accepts nothing from the local network |
| Unlimited password guessing | **5 wrong passwords → that address blocked for 1 hour** (fail2ban) |
| Old phone logins could pile up | **One login per device**: a new login replaces the old one |
| Plain calls accepted | **Unencrypted calls are refused** for your phone |

The test caller (MicroSIP) still uses `127.0.0.1`, which never leaves the laptop. Later, the GSM SIM gateway will plug in the same way.

## Setup (about 20 minutes)

Close `start_exchange.bat` first.

### Step 1: Tailscale on the laptop
1. Double-click **`4A_1_setup_tailscale.bat`**
2. It installs Tailscale inside Linux, then shows a **login link**. Open it in your browser and **create a free Tailscale account** (Google sign-in is fine). Approve the device. It will be called **private-exchange**.
3. The window then shows the exchange's private address (`100.x.x.x`) and name (`private-exchange.xxxx.ts.net`)

### Step 2: Tailscale on your phone
1. Install **Tailscale** from the Play Store
2. Sign in with the **same account**, and allow the VPN connection when Android asks
3. Keep it **connected** (the toggle at the top). In Android battery settings, set Tailscale to **Unrestricted**.

### Step 3: Turn on certificates (one click, in your browser)
1. Go to **login.tailscale.com → DNS**
2. Make sure **MagicDNS** is on
3. Scroll down and click **Enable HTTPS** (HTTPS Certificates)

### Step 4: Switch the exchange to encrypted-only
1. Double-click **`4A_2_secure_exchange.bat`**
2. It gets a trusted certificate (Let's Encrypt, through Tailscale), writes the encrypted-only config, turns on the brute-force blocker, restarts Asterisk, and **updates `accounts.txt`** in the Phase 3 folder

### Step 5: Close the Wi-Fi ports
1. Double-click **`4A_3_close_wifi_ports.bat`** and click **Yes**
2. Your laptop stops accepting phone traffic from any local network

### Step 6: Update Linphone
Open the new `phase3_phone_exchange\accounts.txt` and change your Linphone account:
- **Domain:** the `private-exchange....ts.net` name (from the file)
- **Transport:** **TLS**
- In Linphone **Settings → Calls** (or Security): **Media encryption = SRTP**, and turn on **"Media encryption mandatory"**

MicroSIP stays exactly the same.

### Then, as before
`start_exchange.bat` → MicroSIP dials `1000` → your phone rings. This now works with your phone **anywhere**, as long as Tailscale is connected on it.

Each time it starts, the exchange also renews its 90-day certificate when fewer than 30 days are left.

**Phone blocked?** If you mistype the password 5 times, your phone gets blocked for an hour. Run **`unblock_my_phone.bat`**.

## Tests I ran (Asterisk 20.6, Ubuntu 24.04, a stand-in Tailscale address and certificate)

| Test | Result |
|---|---|
| Your phone logs in over TLS from the Tailscale address | **200 OK**, TLS 1.2, ECDHE-RSA-AES256-GCM |
| Same correct password from outside the Tailscale range | **refused** |
| Plain SIP (port 5060) on the Tailscale address | **nothing listening** |
| What Asterisk listens on | only `127.0.0.1:5060` and `<Tailscale IP>:5061` |
| Approved call rings your phone | arrives over TLS as **`RTP/SAVP`** with an **`AES_CM_128_HMAC_SHA1_80`** key, so the voice is encrypted |
| 8 wrong passwords | attempts 1–5 refused, then the **address is blocked**; even the correct password fails |
| `unblock_my_phone.bat` | block lifted, login works again |
| Re-running Phase 3 setup | secure mode **kept** |

The real Tailscale login, certificate and Linphone over TLS can only be tested on your laptop and phone.

## Honest limits

- **Tailscale is a third party.** Its coordination servers know which devices are in your network and their IP addresses. They can't see call contents: traffic is end-to-end encrypted with WireGuard. If a direct connection isn't possible, traffic goes through Tailscale's relay servers, still encrypted.
- **The certificate's name is public.** Let's Encrypt publishes every certificate in public Certificate Transparency logs, so the name `private-exchange.xxxx.ts.net` can be looked up. It reveals that the name exists, not where you are or anything about your calls.
- **This isn't end-to-end between the caller and you.** The agent on your laptop has to hear the caller to screen them, so the laptop decrypts the voice. The protection covers the path between the laptop and your phone.
- **The caller side is plain** for now: MicroSIP over 127.0.0.1 (never leaves the laptop), and later the GSM SIM, where the mobile network's own encryption applies.
- **Battery:** Linphone and Tailscale both need to stay running in the background on your phone.

## Files

```
4A_1_setup_tailscale.bat     install Tailscale in Linux and log in
4A_2_secure_exchange.bat     certificate + encrypted-only config + brute-force blocker
4A_3_close_wifi_ports.bat    remove the Phase 3 Wi-Fi firewall rules
unblock_my_phone.bat         lift brute-force blocks
asterisk/pjsip-secure.conf.tmpl   the encrypted-only account config
fail2ban/asterisk.local      block rule: 5 failures in 10 min -> 1 hour block
wsl/                         Linux-side scripts
windows/close_lan_ports.ps1  used by step 3
tools/sip_tls_probe.py       scripted TLS phone used for testing (login, wrong-password, SRTP check)
```

---

## 4B: Moving Target Defense lab

A working model of the "maximum security" network from the plan, small enough to run on this laptop:

```
 phone  ──►  relay 1  ──►  relay 2  ──►  relay 3  ──►  home
        ◄──          ◄──          ◄──          ◄──      (echoes back)
```

Each node is its **own process**, with its own block of 65,536 addresses (`127.x.0.0/16`) and 40,000 ports. That's about **2.6 billion possible endpoints per relay**.

| Layer | How it works here |
|---|---|
| **Address + port hopping** | Every second, each node listens on a new (address, port) chosen by HMAC(secret, time slot). Only its neighbours can compute it. It keeps the previous and next endpoints open too (make-before-break), so nothing is lost at the switch. |
| **Access tickets** (single-packet authorisation) | Every packet carries an 8-byte ticket that changes every second. Without it, a packet is dropped silently before any decryption. Scanners get no answer. |
| **Encryption + key rotation** | Each link uses ChaCha20-Poly1305. Keys move forward every 10 s with a one-way hash ratchet and old keys are deleted, so a stolen key can't decrypt the past (forward secrecy). |
| **Replay protection** | Every packet has a random 96-bit nonce, and a repeat is dropped. |
| **Cover traffic** | The phone sends the same 50 packets/s, all the same size, whether you talk or not. |
| **Intrusion detection** | The Phase 1 ECOD-style tail model runs on every relay's per-second counters: junk packets, forged packets, replays, expired keys, and **traffic disappearing inside a relay** (measured by its neighbours, so a hacked relay can't hide it by lying). |
| **Burn and replace** | When a relay is caught losing traffic, the controller kills it and starts a new one with a new address block, a new hopping secret and new link keys, then tells its neighbours. |

Relays add 15 ms ± 3 ms of delay each, to imitate real internet hops.

### Run it

Double-click **`4B_run_mtd_lab.bat`**. It takes about 7 minutes; `4B_run_mtd_lab.bat --quick` takes about 4. It runs 4 experiments and writes `mtd_lab/results/mtd_results.json` plus 3 charts.

### My results (full run, Ubuntu 24.04)

**E1: what hopping costs** (3 relays, ~23 s of voice each, 1,150 frames)

| Hopping | Round trip | Jitter | Frames lost |
|---|---|---|---|
| no hopping | 95.19 ms | 11.0 ms | 0 of 1151 (0.0%) |
| every 10 s | 96.06 ms | 10.46 ms | 0 of 1152 (0.0%) |
| every 1 s | 95.15 ms | 10.38 ms | 0 of 1152 (0.0%) |
| every 0.5 s | 95.27 ms | 9.98 ms | 0 of 1152 (0.0%) |

Hopping every second, or even every half second, costs **nothing measurable**: about 95 ms round trip, a third of the 300 ms voice limit, and no frames lost at endpoint changes.

**E2: cover traffic** (talk 3 s / silence 3 s, a wire-tapper counts packets)

| | Packets/s talking | Packets/s silent | Wire-tapper's best guess |
|---|---|---|---|
| cover OFF | 49.9 | 0.0 | **100%** correct |
| cover ON | 49.9 | 50.2 | **54%** correct |

With cover traffic the tapper is no better than a coin toss (50%). Every packet is the same size (202 bytes) either way.

**E3: attacks on relay 1 / relay 2**

Normal traffic first: **0 alerts** and 0.0% single-second alarms in 66 relay-seconds.

| Attack | Attack seconds detected | First detection | Detector's reason | Call loss |
|---|---|---|---|---|
| Flood at a leaked (old) endpoint | 100.0% | 0 s | junk without a valid ticket (flood / scan) | 0.0% |
| Flood that follows the endpoint (wire-tapper) | 100.0% | 0 s | junk without a valid ticket (flood / scan) | 0.077% |
| Replay of captured packets | 90.9% | 1 s | replayed packets | 0.0% |
| Forged packets with a copied ticket | 100.0% | 0 s | forged packets (valid ticket, failed decryption) | 0.0% |
| Relay 2 goes rogue (drops 30%) | 50.0% | 1 s | traffic disappearing inside this relay | 5.304% |

- **Stale flood:** 26,998 junk packets were sent, but they only reached relay 1 in seconds [0, 1]. After that, relay 1 had **hopped away** and the flood hit nothing. That's the moving target working.
- **Rogue relay:** caught after 1 s, **burned and replaced after 3.8 s**. Call loss was 36.3% while it was rogue and **0.0% after**; voice came back 0.0 s after the swap. (Only half of the rogue seconds are flagged because the detector needs one full second of evidence, and the relay was gone by second 4.)
- No attack caused a false **alert** (2 alarms in a row) outside its attack window.

**E4: blind scanning** (random probes at 3,000/s for 20 s)

| Target | Probes | Reached the relay | Expected by chance |
|---|---|---|---|
| fixed endpoint, address known | 61,491 | 1 | 1.537275 |
| hopping every 1 s | 61,490 | 0 | 7e-05 |

Even the hits on the fixed endpoint got nothing back, thanks to the tickets. Against the hopping relay, a blind scanner at this rate would expect one packet to land roughly every **290,000 seconds (about 3.4 days)** of non-stop probing (3,000/s × 3 live endpoints ÷ 2.6 billion). Even that packet is dropped by the ticket check, and the scanner can't tell it landed. With a real IPv6 /64 the same sum gives about 2.6 trillion years.

### Repeated runs on the real laptop (5 runs per setting)

A single run can mislead on a busy laptop, so the whole lab was run 5 times with the 2-second endpoint window and 5 times with a 4-second window (`--grace 4`). Every run is in `mtd_lab/results/runs/` (2 s; `run_1` overlapped another test by mistake and is left out, `run_6` replaces it) and `mtd_lab/results/runs_grace4/` (4 s). Means and standard deviations are in `mtd_lab/results/summary_5_runs.json`.

| Test | 2-second window | 4-second window |
|---|---|---|
| Voice lost, hopping every 1 s | 7.6% ± 6.9% (0% to 15.2%) | 0.07% ± 0.16% (0% to 0.36%) |
| Voice lost, hopping every 0.5 s | 7.7% ± 7.2% (0% to 15.2%) | 0% in all runs |
| Longest WSL freeze seen | up to 3.4 s | up to 3.3 s |
| Talk vs silence guessed, cover on | 55% | 55% |
| Floods, replay, forgery: attack seconds flagged | 100% | 96% to 100% |
| Rogue relay removed after | 3.5 s on average | 3.5 s on average |
| Alerts outside an attack (10 attack runs per setting) | 3 | 0 |
| Blind-scan hits on the hopping relay | 0 | 0 |

The single "final run" below lost only 0.25% with the 2-second window; the repeated runs show that was luck. Freezes longer than the window cause the loss, and the 4-second window covers them. The cost is about 9 live endpoints per relay instead of 5. To repeat: `4B_repeat_5_runs.bat` (2 s) and `4B_grace4_5_runs.bat` (4 s).

### Results on the real laptop (Windows 11 + WSL, i5-8350U, 8 GB, first final run, 452 s)

| Test | Result |
|---|---|
| Voice lost: no hopping / every 10 s / every 1 s / every 0.5 s | 0% / 0% / 0.25% (3 of 1,217) / 0% |
| Longest freeze WSL caused | 2,392 ms |
| Talk vs silence guessed by a wire-tapper: cover OFF / ON | 94.8% / 61.2% |
| Normal traffic | 0 alerts (2 seconds in a row) in 63 relay-seconds |
| Flood on old endpoints | detected 100%, call loss 0% |
| Flood that follows the hops | detected 100%, call loss 12.7% |
| Replayed packets | detected 100%, call loss 1.5% |
| Forged packets | detected 100%, call loss 2.2% |
| Rogue relay dropping 30% | caught after 1 s, removed after 3.3 s, 0% loss after removal, voice back in 0.01 s |
| Blind scanning: fixed endpoint / hopping | 2 hits / 0 hits (about 61,000 probes each) |

Two weak spots remain on this laptop. A flood that follows the hops is caught at once, but on an 8 GB laptop it slows everything down and costs 12.7% of the call; relays on separate servers would carry that load instead. And a few WSL freezes ran slightly past the 2-second window, which explains the 0.25% loss at 1 s hopping. A 3-second window would remove it, at the cost of a slightly bigger target.

### What these results do and don't show

- **A problem found on the real laptop, and fixed (second try, confirmed by the final run above).** On Windows + WSL, hopping lost 6% of frames at 1 s and 11% at 0.5 s, and the rogue relay went undetected. My first guess, ports reserved by Windows, was wrong: the second run showed only 2 ports reserved and no failed binds. The real cause is that WSL sometimes freezes a process for a second or more. When a relay wakes up late, its neighbours have already moved to an endpoint it hasn't opened yet, so those packets are thrown away. Each relay now opens its endpoints 2 seconds ahead and keeps old ones 2 seconds after their turn, and access tickets are accepted for 2 seconds back. In a test where a relay was frozen for 1.5 s every 4 s, loss went from 3.4% to 0%. The results now show the longest freeze each run saw (`worst_freeze_ms`). The detector also learns "normal" only from seconds with no loss, so loss caused by the machine can't teach it that a dropping relay is normal. Cost: an attacker now has about 5 live endpoints per relay to guess instead of 3, still far beyond blind scanning.

- **It's a lab on one machine.** The "network" is the laptop's own loopback, so delays are simulated, not real internet paths. Real relays would be cheap servers in different countries. The code is the same, but they cost money.
- **The address space is smaller than real IPv6.** A real relay would get a /64 (1.8 × 10¹⁹ addresses) instead of 65,536.
- **Hopping protects against attackers who aren't watching the link.** An attacker who can see every packet on the link (the "following flood") always knows the current endpoint. Against them, the tickets, encryption and detector do the work, not the hopping.
- **The hash ratchet gives forward secrecy, but not recovery after a break-in.** If an attacker steals a key and keeps it, they can follow future keys too. A Diffie-Hellman ratchet (like Signal's) would fix that.
- **The detector was trained on short runs of normal traffic.** More varied normal traffic (real networks are noisier) would need a recalibrated threshold.
- **The rogue relay is only one kind of insider attack.** A relay that copies traffic out instead of dropping it wouldn't change the neighbours' counts. The end-to-end encryption (SRTP) is what protects against that.

### Files

```
4B_run_mtd_lab.bat           runs the experiments inside Linux
mtd_lab/mtdlib.py            hopping endpoints, tickets, ratchet keys, packet format
mtd_lab/node.py              phone / relay / home node (one process each)
mtd_lab/chain.py             controller: builds the chain, collects counters, burns relays
mtd_lab/attacker.py          stale flood, following flood, replay, forgery, blind scanner
mtd_lab/detector.py          per-relay features + ECOD tail model with per-feature reasons
mtd_lab/run_experiments.py   experiments E1-E4, results JSON and charts
```
