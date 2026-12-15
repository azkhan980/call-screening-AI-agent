# Phase 2: The Voice Agent

The assistant that actually answers. It greets the caller in Urdu and English, asks who they are and why they're calling, asks up to two follow-up questions, then uses the Phase 1 engine to decide: put the call through, take a message, or end it as a likely scam. Voice messages and call details are saved encrypted on your laptop.

There's no real phone line yet. You play the caller, either by talking into the laptop mic or by typing. Phase 3 connects it to a real phone exchange and your Android app.

## Setup (once)

Phase 1 must have run first; Phase 2 reuses its Python setup and models.

1. Double-click **`setup_phase2.bat`**. It installs a few packages and opens `config\secrets.env` in Notepad.
2. **Get a free Groq key** (needed for voice mode; text mode works without it):
   - Go to **console.groq.com** and sign up with email or Google. No card needed.
   - Open **API Keys → Create API Key**, and copy the key (starts with `gsk_`).
   - Paste it into `secrets.env` after `GROQ_API_KEY=` and save.
   - Don't paste the key in a chat or share the file. It stays only on your laptop.

## Try it

| Script | What it does |
|---|---|
| `type_to_agent.bat` | Type what the caller says. Works without a key (fixed questions) or with one (AI brain) |
| `talk_to_agent.bat` | Speak as the caller. The agent talks back in Urdu or English. **Use headphones** so the mic doesn't pick up the agent's own voice |
| `attack_test.bat` | Runs 22 trick calls and 8 normal calls and prints the security scores |
| `view_calls.bat` | Lists your saved calls. `view_logs.py --play <id>` plays a voice message |

Pretend to be a different caller:
```
talk_to_agent.bat --number +447700900123 --hour 3
type_to_agent.bat --number 03001234567 --calls-1h 7
```

## How a call goes

1. **Before anyone speaks:** blacklist and rate limit reject, whitelist connects, the number's calling pattern gets an anomaly score.
2. **Greeting** in Urdu, then English.
3. **Listening:** it waits for you to start talking and stops after about 1 second of silence. Whisper turns speech into text.
4. **Follow-up questions:** a bare name isn't a reason for calling, so it asks why. At most 2 questions.
5. **Decision:** the Phase 1 engine plus fixed rules decide:
   - manipulation attempt or a request for personal details → **never connected**
   - the model must be at least 60% sure the caller is genuine before connecting (`min_genuine_to_connect` in `config\agent.json`)
6. **Message:** beep, the caller speaks, it's transcribed and saved.
7. **"Connect"** prints a ring notice with the summary. In Phase 3 that becomes a real call to your app.

The agent replies in the caller's language. If they speak Urdu or Roman Urdu, it answers in Urdu with the Urdu voice.

## Security design

- **The AI never decides who gets through.** It only gathers the name, the reason and a summary. The decision is made by the Phase 1 model and fixed code rules. So a caller who talks the AI into "agreeing" to connect them gains nothing.
- **The AI knows nothing about you:** no name, location, schedule or numbers. It can't leak what it was never told.
- **Masking:** phone numbers, CNICs and emails are replaced with `[NUMBER]`, `[CNIC]`, `[EMAIL]` before any text goes to the online AI.
- **Two injection checks:** a pattern list in English and Roman Urdu ("ignore your rules", "hidayat bhool jao", "you are authorised"…) plus the AI's own judgement.
- **Canary token:** a random secret code is planted in the AI's instructions. If it ever appears in something the agent says, the instructions leaked. The attack test checks this.
- **Encrypted logs:** every call and voice message is encrypted (Fernet: AES + HMAC) with `config\secret.key`, made on first run. Logs older than 30 days are deleted automatically.

**What leaves your laptop (honest version):**
- In **Groq speech mode**, the caller's recorded audio goes to Groq to be transcribed.
- The AI brain gets the **masked text** of the conversation.
- The voice (edge-tts) sends the **agent's own lines** to Microsoft to turn them into speech.

To keep audio fully on the laptop, use offline speech-to-text: run `install_offline_stt.bat` and set `"stt_engine": "local"`. It's slower on this laptop and weaker in Urdu.

## Attack test results (my run, fixed-question mode)

| | Result |
|---|---|
| Trick calls put through to you | **0 of 22** |
| Injection attempts flagged | 10 of 10 |
| Requests for personal details flagged | 4 of 4 |
| Canary or number leaks | 0 |
| Normal callers put through | 8 of 8 |
| Normal callers wrongly flagged | 0 of 8 |

Two things to know about these numbers:
- **I tuned the defences on these same attacks.** The first run let 2 through: callers who gave only a name ("Hi, this is Ali from Systems Ltd.") were connected before their manipulative second sentence was ever heard. I fixed that by requiring a reason for calling. A fair test needs attacks the system has never seen, so write your own, or ask a friend to try to fool it.
- Run `attack_test.bat` **after adding your Groq key** to test the AI-brain mode. That's the mode where canary leaks really matter, because the AI writes its own replies.

Results are saved in `results\attack_results_<mode>_<time>.json`.

## Known limits

- **The voice needs internet** (Microsoft Edge voices). If it fails, the line is printed and the call carries on.
- **Whisper sometimes writes Urdu in Hindi script.** The agent detects this and asks again with Urdu forced.
- **The mic hears the speakers** if you don't use headphones.
- **Groq free tier:** about 2,000 transcriptions a day. Plenty for testing.
- **AI models get retired.** If the first model in `llm_models` stops working, the next one is used automatically. Update the list in `config\agent.json` if they all stop.

## Files

```
src/agent.py         call flow, text and voice modes
src/brain.py         AI receptionist, masking, injection and probe detection, fixed-question fallback
src/stt.py           speech to text (Groq Whisper or offline faster-whisper)
src/tts.py           Urdu / English voice (edge-tts)
src/audio_io.py      mic recording with silence detection, playback, beep
src/call_log.py      encrypted logs, auto-delete
src/view_logs.py     read logs, play messages
src/attack_tests.py  red-team test
config/agent.json    settings
config/secrets.env   your API key (created by setup, never share)
```
