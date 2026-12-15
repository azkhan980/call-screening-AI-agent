# Phase 3: Your Private Phone Exchange

Now the agent answers real phone calls. A phone exchange (Asterisk) runs inside Linux on your laptop. Every call is answered by the Phase 2 agent: same greeting, questions, scam check and decision rules. When a call is approved, **your Android phone rings** in the Linphone app, with the caller's name and reason showing as the caller name.

```
 Test caller (MicroSIP on laptop)          Your phone (Linphone, Android)
            │  dials 1000                              ▲ rings with "Ali - Systems Ltd - report"
            ▼                                          │
   ┌──────────────────── Asterisk (inside WSL) ────────┴───────┐
   │ answers → hands the call to the agent (127.0.0.1:4573)    │
   │ agent: greet, listen, Whisper, scam model, decide         │
   │   connect → ring your phone   no answer → take message    │
   │   scam / blacklist / too many calls → end                 │
   └────────────────────────────────────────────────────────────┘
```

Later, the GSM dongle with your real SIM plugs into the same place where MicroSIP comes in now. Nothing else changes.

## One-time setup (about 30–40 minutes)

### Step 1: Install Linux (WSL)
1. Double-click **`1_install_wsl.bat`** and click **Yes** on the administrator prompt.
2. It installs Ubuntu 24.04 (about 500 MB) and turns on *mirrored networking*, which lets your phone reach the exchange over Wi-Fi. It also limits Linux to 3 GB of RAM.
3. **Restart the laptop** if asked.
4. Open **Ubuntu 24.04** from the Start menu once and create a Linux username and password (anything you like).

If it says virtualization is turned off, it has to be enabled in the laptop's BIOS. Send me a screenshot and I'll guide you.

### Step 2: Open only the phone ports
1. Double-click **`2_open_firewall.bat`** and click **Yes**.
2. It opens just 3 things, and only on **private (home) networks**: UDP/TCP 5060 (call setup) and UDP 10000–10100 (voice).
3. If it says your Wi-Fi is **Public**, switch **your home Wi-Fi only** to Private: Settings → Network & internet → Wi-Fi → your network → **Private network**.
4. Run `wsl --shutdown` in a terminal (or restart) so Linux picks up the settings.

To undo it any time: `close_firewall.bat`.

### Step 3: Install the exchange
1. Double-click **`3_setup_exchange.bat`**.
2. It installs Asterisk and the same Python libraries as your Windows setup, creates **random 20-character passwords**, and writes the Asterisk configuration.
3. Your account details are saved to **`accounts.txt`** in this folder. Keep it private.

### Step 4: Your phone (Linphone)
1. Install **Linphone** from the Play Store (free).
2. Open it → **Use SIP account** (or "Third-party SIP account").
3. Enter the **Linphone** details from `accounts.txt`: username `owner`, the password, domain = the laptop address, transport **UDP**.
4. The phone must be on the **same Wi-Fi** as the laptop (Phase 4 removes this limit).
5. Allow Linphone notifications and turn off battery optimisation for it, so it can ring in the background.

### Step 5: The test caller (MicroSIP on the laptop)
1. Download **MicroSIP** (free) from microsip.org and install it.
2. **Menu → Add account**: enter the **MicroSIP** details from `accounts.txt` (username `caller`, the password, SIP server and domain `127.0.0.1`).
3. If it won't sign in, open **Menu → Settings** and set **Source port** to `5070`, because Asterisk already uses 5060.

## Every time

1. Double-click **`start_exchange.bat`** and keep the window open. It shows each call live.
2. Make sure Linphone and MicroSIP both show as signed in (green).
3. In **MicroSIP**, dial a number:

| Dial | The agent thinks the call is from |
|---|---|
| `1000` | an unknown local number |
| `03001234567` (any number) | that number. Use it to test your whitelist / blacklist |
| `00447700900123` | a foreign number |

4. Talk as the caller through the laptop mic. If the agent approves the call, **your phone rings** showing who it is and why.
5. Don't answer, and the caller is asked to leave a message.
6. Read the calls afterwards with `phase2_voice_agent\view_calls.bat`. Phone calls are saved in the same encrypted log.

**Echo test:** in Linphone, dial `100` and you'll hear yourself. That checks audio works both ways between your phone and the laptop.

To stop: close the window, then `stop_exchange.bat`.

## Tests I ran (real Asterisk 20.6, same Ubuntu 24.04 as your WSL)

| Call | Result |
|---|---|
| Genuine caller, you answer | connected, your phone answered |
| Genuine caller, you don't answer | rang 25 s, then took a message |
| HBL OTP scam | ended early (97% scam), message only |
| Blacklisted number | rejected before any talk |
| 6th call from one number in an hour | rejected by the rate limit |
| Recordings left after calls | none: question recordings are deleted after transcription |

These used test speech in place of Whisper and the voices, because my test machine has no internet. The real voices and Whisper were already tested in Phase 2. **The Wi-Fi part (your phone signing in and ringing) can only be tested on your laptop.**

## Security in this phase

- **Only PJSIP listens.** Ubuntu's default Asterisk also starts the old SIP driver, IAX2 (port 4569) and a remote-control port (5038). Setup switches all of them off. Checked: after setup, Asterisk listens only on 5060.
- **Home network only:** both accounts accept connections only from private address ranges (192.168.x, 10.x, 172.16–31.x, localhost). The firewall ports open only on networks marked Private.
- **No anonymous calls:** every call needs one of the two accounts and its random password. Unknown callers land in an empty route.
- **The agent's control port (4573) listens on 127.0.0.1 only.** Nothing on the network can reach it.
- **Recordings:** each answer is deleted from disk right after transcription. Voice messages are kept only in the encrypted Phase 2 log.
- **Real caller history:** the anomaly features (calls this hour/day, new number, number series) now come from actual calls, kept in Linux at `/var/lib/callscreener/`. Only numbers and times are stored there.

**Not secure yet, and that's what Phase 4 is for:**
- Call setup and voice travel **unencrypted** over your Wi-Fi (plain SIP/RTP). Someone on the same Wi-Fi could listen. Phase 4 adds TLS + SRTP and the encrypted tunnel.
- There's no automatic blocking of password-guessing on port 5060 yet (the passwords are long and random, but Phase 4 adds the secret knock).
- Your phone and laptop must be on the same Wi-Fi.

## Files

```
1_install_wsl.bat / 2_open_firewall.bat / 3_setup_exchange.bat   one-time setup
start_exchange.bat / stop_exchange.bat                             daily use
close_firewall.bat                                                 undo step 2
accounts.txt               your phone account details (made by step 3, keep private)
asterisk/                  Asterisk config templates (accounts, call routing, voice ports, hardening)
config/exchange.json       ring time, listening limits, ring-screen text length
src/exchange_agent.py      connects the Phase 2 agent to Asterisk
src/call_history.py        real calling-pattern features for the anomaly model
src/tts_file.py            turns the agent's lines into phone-quality audio
wsl/                       Linux-side setup, start and stop scripts
windows/                   PowerShell scripts used by the .bat files
```
