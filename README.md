# Securing an AI Voice Agent for Call Screening: Prompt-Injection Defence, Encrypted Delivery and Per-Second Moving Target Defence

An AI assistant that answers your calls first. It asks the caller for a name and a reason, screens out scams, spam and wrong numbers, and rings your phone only when the call looks genuine. Approved calls reach your Android phone over an encrypted private network, so the Wi-Fi you are on can't see the call. A separate lab tests per-second IP and port hopping for the voice path.

Everything runs on one ordinary Windows laptop (tested on an Intel i5-8350U with 8 GB RAM and no GPU) and costs nothing to run.

Author: **Azeem Ahmed Khan**, School of Architecture, Computing and Engineering, University of East London.

## What's in this repository

| Folder | What it does |
|---|---|
| `phase1_detection/` | Scam classifier for Urdu, Roman Urdu and English call transcripts (TF-IDF + logistic regression, explained with SHAP), caller anomaly model (ECOD-style), and the decision engine |
| `phase2_voice_agent/` | The voice agent: Whisper speech-to-text, LLM questions, Urdu/English neural voices, prompt-injection defences, encrypted call logs and a red-team test |
| `phase3_phone_exchange/` | Asterisk phone exchange inside WSL2, hardened; screened calls ring Linphone on the phone |
| `phase4_security/` | 4A: Tailscale (WireGuard), SIP over TLS, SRTP, fail2ban, LAN ports closed. 4B: `mtd_lab/`, the moving target defence lab with 3 hopping relays, access tickets, key ratchet, cover traffic and an intrusion detector |

Each folder has its own README with setup steps.

## Results (from the author's laptop)

| Test | Result |
|---|---|
| Scam classifier on unseen templates | macro-F1 0.78, scam recall 0.87 |
| Caller anomaly model | ROC AUC 0.997 (Isolation Forest: 0.812) |
| Red-team test, 22 manipulation attempts, repeated 5 times | 0 of 110 connected, 0 canary or number leaks |
| Genuine callers in the same test | 40 of 40 connected |
| Real call over Tailscale + TLS + SRTP | screened, phone rang, two-way audio |
| Voice loss with hopping every 1 s / 0.5 s (5 runs each) | 7.6% / 7.7% with a 2-second window; 0.07% / 0% with a 4-second window |
| Floods, replays, forged packets | flagged in every attack second |
| Relay secretly dropping 30% of traffic | caught after 1 s, replaced after 3.3 s |
| Blind scanning of a hopping relay (61,477 probes) | 0 hits |

Result files are in each phase's `results/` folder.

## Quick start

1. Install Python 3.12 on Windows.
2. `phase1_detection\run_phase1.bat` builds the data and trains the models.
3. Get a free API key from Groq, then run `phase2_voice_agent\setup_phase2.bat`. It creates `config\secrets.env` from `secrets.env.example`; paste your key there.
4. Follow `phase3_phone_exchange/README.md` to install WSL2 and Asterisk, and `phase4_security/README.md` for the secure setup and the lab.

## Secret files

These are created on your own machine and are never part of this repository (see `.gitignore`):

| File | What it holds | Sample in this repo |
|---|---|---|
| `phase2_voice_agent/config/secrets.env` | your Groq API key | `secrets.env.example` |
| `phase2_voice_agent/config/secret.key` | key that encrypts call logs | made automatically on first run |
| `phase2_voice_agent/config/canary.txt` | hidden token used to catch prompt leaks | made automatically on first run |
| `phase3_phone_exchange/accounts.txt` | SIP usernames and random passwords | `accounts.example.txt` |
| `phase2_voice_agent/calls/` | encrypted call recordings | none |

Never upload the real files. If a key is ever exposed, delete it at the provider and create a new one.

## Limits

The transcripts are synthetic, the red-team attacks were written by the author and run in text mode, each lab experiment was run once, and the hopping lab runs on one machine with simulated network delay. Real SIM calls need a GSM gateway, which is not connected yet. Callers should be told that an assistant answers and that messages are recorded; check local rules before using it beyond personal testing.

## License

MIT, see `LICENSE`.
