# Jarvis-PC

A personal assistant that controls your own PC. It runs on your machine, talks to you in English, Tamil or Tanglish, and asks before it does anything risky.

It needs only Python 3.9 or newer. No packages to install.

## Start it

**Windows:** double-click `start-jarvis.bat`
**macOS / Linux:** run `./start-jarvis.sh`

A terminal window opens and your browser shows the Jarvis screen. Keep the terminal open while you use it.

Other ways to run it:

```
python -m jarvis_pc gui        # web screen (default for the launchers)
python -m jarvis_pc chat       # chat in the terminal
python -m jarvis_pc ask "volume 40"
python -m jarvis_pc doctor     # checks your setup and tells you what is missing
python -m jarvis_pc tools      # lists everything Jarvis can do
python -m jarvis_pc pin        # set, change or remove the sign-in PIN
```

## What it can do

Know your name, routine, folders and contacts, read your public GitHub work, search exported WhatsApp chats. Open and close apps, change volume and brightness, play/pause/skip media, lock the screen, take screenshots, read and write the clipboard, show notifications, shut down / restart / sleep (with a 30-second cancel window), list/find/read/write/move files, open websites and searches, read a web page, run a shell command, set timers and reminders, remember facts, keep notes, do maths, report CPU / memory / battery / disk.

## Two modes

**Without an AI model (works immediately).** Jarvis understands direct commands such as `open chrome`, `volume 40`, `chrome open pannu`, `remind me in 10 minutes to stretch`. Say `help` to see the list.

**With a local AI model (free-form requests).** Install [Ollama](https://ollama.com), then run:

```
ollama pull llama3.2:1b
```

`llama3.2:1b` is small and light. `llama3.2` is smarter but needs more free memory, so pick the small one on a busy laptop. Then run:

```
python -m jarvis_pc brain --use ollama --model llama3.2:1b
```

Restart Jarvis. The top of the web screen now shows the model name instead of "Offline commands", and you can say things like "find my resume and open it" or "turn the sound down a bit and open YouTube". If the model stops responding, Jarvis falls back to direct commands. `python -m jarvis_pc brain` on its own shows what Jarvis will use and what is missing.

**An online model instead.** Run `python -m jarvis_pc brain --use openai --url <server address> --model <model name> --ask-key`. The key is typed hidden and saved only in `~/.jarvis/config.json` (owner-only). Your requests then go to that service, so contacts and WhatsApp stay hidden from it (see the privacy rule below). LM Studio, llama.cpp and other OpenAI-compatible servers on your own computer work the same way, with no key.

## Sign in with a PIN

The web screen offers **Set PIN** on first run. Use 4 to 64 characters. Jarvis stores only a salted hash (`~/.jarvis/auth.json`, owner-only). Once a PIN exists, every request needs the PIN's session on top of the URL token. Five wrong tries lock sign-in for a minute, and each further lockout doubles (up to an hour). Sessions last 8 hours or until you press **Sign out**. Forgot it? Run `python -m jarvis_pc pin --remove` from your own account, or delete `~/.jarvis/auth.json`.

## About you

Jarvis keeps a profile in `~/.jarvis/profile.json`: name, language, GitHub username, daily routine, important folders and contacts. Say things like:

```
my name is Subash
my github is subashmohanraj08-pixel
add routine 07:00 gym
save folder resume ~/Documents/Resume
add contact Amma - mother
show profile
```

Folders must be inside your allowed `file_roots`. Contacts hold a name and a short note, never passwords.

## GitHub

`github repos`, `readme of <repo>`, `commits of <repo>`. Read-only, public data, no token needed.

## WhatsApp

WhatsApp has no official way for other programs to read a personal account, so Jarvis works from chats you export yourself: in WhatsApp open the chat, then **Export chat** (without media), and save the file inside your allowed folders.

```
import whatsapp ~/Downloads/WhatsApp Chat with Amma.txt
whatsapp chats
search whatsapp for dinner in Amma
latest whatsapp from Amma
```

Importing asks for your approval and copies the parsed messages to `~/.jarvis/whatsapp/` (owner-only, and off limits to the file tools).

## Privacy rule

Contacts and WhatsApp content are shown only when every model Jarvis might use runs on your computer: offline commands, Ollama, or an OpenAI-compatible server on `localhost`. If `openai_url` points to a remote server (and `brain` is `auto` or `openai`), Jarvis refuses to show or import them and says why. Results from these tools are also kept out of `~/.jarvis/audit.jsonl`.

## Safety: what Jarvis will and won't do

- **It asks first.** Closing apps, writing/moving/deleting files, running commands, reading the clipboard and power actions all show an approval card. Allow or Deny, or press Y / N. No answer within 2 minutes counts as No.
- **Deleting is recoverable.** Files go to `~/.jarvis/trash`, never straight to oblivion. Jarvis never overwrites an existing file when moving.
- **Files stay in your home folder** (or the folders you list in `file_roots`). `.ssh`, `.aws`, browser password stores and Jarvis's own token and config are off limits.
- **Some commands are refused outright**, even if you approve: wiping `/` or your home folder, formatting disks, fork bombs, `curl ... | sh`, encoded PowerShell, and similar.
- **The web screen is local only.** It listens on `127.0.0.1`, needs a secret token, rejects foreign host names, and sends a strict content security policy. Other devices on your Wi-Fi cannot reach it.
- **Everything is logged** to `~/.jarvis/audit.jsonl`.

This is a safety net, not a guarantee. A shell command you approve runs with your full account permissions, so read the approval card before pressing Allow. If you connect a cloud model, your requests go to that provider.

## Settings

Run `python -m jarvis_pc config` to see the file location (`~/.jarvis/config.json`). Useful keys:

| Key | Meaning |
|---|---|
| `name` | What Jarvis calls you. Default `Boss`. |
| `brain` | `auto`, `ollama`, `openai` or `offline` |
| `ollama_model` | Model to prefer, e.g. `llama3.2` |
| `confirm_level` | `risky` (default) or `all` to approve every action that changes something |
| `file_roots` | Folders Jarvis may touch. Empty means your home folder. |
| `voice_lang` | `en-IN`, `ta-IN` or `en-US` for the mic and spoken replies |
| `reply_style` | `tanglish` (default) or `english`, for the background voice assistant |
| `voice_tts` / `voice_stt` | How the background assistant speaks (`auto`, `elevenlabs`, `system`) and listens (`offline`, `auto`, `online`) |
| `port` | Web screen port, default 8765 |

## Voice

Press **Mic** in the web screen and speak. This uses your browser's built-in speech recognition, so it works in Chrome and Edge, and Chrome sends the audio to Google for recognition. Turn on **Speak replies** to have Jarvis answer aloud. Typing works everywhere.

**Hey Jarvis.** Tick **Hey Jarvis** under the message box and allow the microphone. Then say "Hey Jarvis, open Chrome" in one go, or say "Hey Jarvis", wait for the beep, and give the command. It keeps listening and the setting is remembered. Things to know:

- It works only while the Jarvis tab is open in Chrome or Edge. It cannot listen when the browser is closed.
- Chrome and Edge send the audio they hear to their speech service, because that is how browser recognition works. Leave the box unticked if you do not want that.
- Only phrases that start with "Hey Jarvis" (or just "Jarvis") are acted on. Everything else is ignored.
- Risky actions still show the Allow / Deny card and wait for you. Voice cannot approve them.
- The **Mic** button pauses Hey Jarvis while you use it, then it resumes.

### Natural talking in the browser (best accuracy)

If the offline background assistant mishears you, use the web screen: Chrome's speech recognition is far more accurate than the small offline model, and it understands Tamil. Put three things together:

1. **An AI brain** so Jarvis understands normal sentences. The free way that fits a small laptop is an online model, for example Google Gemini from [Google AI Studio](https://aistudio.google.com/): create an API key there, then run
   `py -3 -m jarvis_pc brain --use openai --url https://generativelanguage.googleapis.com/v1beta/openai --model <name> --ask-key`
   Model names change, so first run `py -3 -m jarvis_pc brain --use openai --url https://generativelanguage.googleapis.com/v1beta/openai --ask-key`, then `py -3 -m jarvis_pc brain --list-models`, and use a "flash" model from that list for `--model`. Free-tier limits are set by Google and can change. Online brains never see your contacts or WhatsApp chats.
2. **The ElevenLabs voice** (`voice --ask-key` once). Tick **Speak replies** in the web screen and replies are spoken in that voice, in Tanglish, instead of the browser's robot voice. Without a key or credits it falls back to the browser voice.
3. **Hey Jarvis** ticked, with the Jarvis tab or window left open (minimised is fine, closed is not).

Chrome sends the audio you speak to Google for recognition, and the AI brain gets the text of your request. Leave this mode off if you do not want that; the offline background assistant below keeps everything on your PC.

### Background assistant (works with the tab closed)

`python -m jarvis_pc listen` runs Jarvis as a voice assistant with no browser at all, like "Hey Siri". It listens on your microphone, wakes on "Hey Jarvis", runs the request and answers out loud, in Tanglish by default ("Chrome open pannitten, Boss.").

Set it up once on Windows (use `py -3` in place of `python`):

1. `py -3 -m pip install -r requirements-voice.txt` (installs `vosk` and `sounddevice`)
2. `py -3 -m jarvis_pc voice --get-model` (downloads a 36 MB offline speech model from alphacephei.com)
3. `py -3 -m jarvis_pc voice --ask-key` (type your ElevenLabs API key; it is hidden and saved only in `~/.jarvis/config.json`)
4. `py -3 -m jarvis_pc voice --test` (Jarvis speaks a test line and tells you which voice worked)
5. `py -3 -m jarvis_pc listen`, then say "Hey Jarvis, battery enna"
6. To start it whenever you sign in to Windows: `py -3 -m jarvis_pc voice --autostart on` (undo with `off`). Stop it any time with `voice --stop`.

Windows may need Settings > Privacy & security > Microphone > "Let desktop apps access your microphone" switched on.

**Jarvis does not react?** Run `py -3 -m jarvis_pc voice --hear`. For 25 seconds it shows the microphone loudness and the words it recognised (on your screen only), then says what is wrong. `voice --mics` lists the microphones and `voice --mic <number>` picks one. `listen --show` prints what it hears while it runs.

How it works and what to know:

- **Offline and online.** Hearing "Hey Jarvis" and the command is done on your PC with Vosk, so it works without internet. Speaking uses ElevenLabs when it can, and falls back to your PC's own voice with no internet, no key, or no credits. The direct commands work offline; free-form answers need a brain (`python -m jarvis_pc brain`).
- **Better Tamil recognition (optional).** `voice --stt auto` sends the short clip after "Hey Jarvis" to ElevenLabs Scribe for a more accurate transcript. It is off by default; only speech that already started with "Hey Jarvis" is ever uploaded.
- **Voices.** The main voice is *Mini* (`nUX4UWK0Tf1qh5zvFZWR`), a Hindi child-character voice from the ElevenLabs library. Library voices may need a paid plan through the API, and Mini has a Hindi accent in English or Tanglish. If ElevenLabs refuses it, Jarvis uses the fallback *Sarah* (`EXAVITQu4vr4xnSDxMaL`, a warm female voice that works on the free plan), then your PC's voice. Change them with `voice --voice <id>` and `voice --fallback-voice <id>`. `voice --test` shows what happened.
- **Credits.** The free plan has about 10,000 credits a month, and the fast model uses half a credit per character. Jarvis stops using ElevenLabs after `eleven_monthly_chars` (default 3000) characters a month, shortens replies to `eleven_max_chars` (200), and keeps the last 60 spoken replies on disk so repeats are free. `voice --status` shows the count.
- **Tanglish.** `voice --reply english` switches replies to English. Offline replies come from a built-in phrasebook; an AI brain is told to answer in Tanglish. If the pronunciation of Latin-letter Tamil sounds odd, try `voice --lang ta` (or `en`) and `voice --test` again.
- **Safety by voice.** Nobody can click Allow by voice, so anything that needs approval (deleting, running commands, closing apps, power) is refused and Jarvis tells you to use the screen. Contacts, profile, WhatsApp, notes, remembered facts, folder listings and file contents are never read aloud. By voice Jarvis also will not save new facts or profile details, change the clipboard, open files, or start an app that is not on its known list; do those on the screen.
- **Your mic.** Windows shows its microphone indicator while it runs. Audio is not saved. Other talk in the room is ignored and never sent anywhere. The log is `~/.jarvis/voice.log` (it holds status lines, not what you said).
- **Misheard words.** The offline model sometimes writes "Hey Jarvis" as "hey job is" or "hey jar this"; close sounds are accepted after a greeting word. Spoken numbers ("volume forty five") are turned into digits before the command runs.
- When it is running, the "Hey Jarvis" box in the web screen is paused so the two do not fight over the microphone.
- Not covered yet: start-with-sign-in on macOS and Linux (run `listen` yourself there).

**Windows blocks `start-jarvis.bat`?** Downloaded scripts can be stopped by SmartScreen or Smart App Control. Open the folder, type `cmd` in the address bar, press Enter, and run `py -3 -m jarvis_pc gui`. Do not switch Smart App Control off.

## Add your own ability

Create a function in `jarvis_pc/tools/` and register it:

```python
from . import tool

@tool("empty_recycle_bin_count", "Say how many files are in Jarvis's trash.", readonly=True)
def trash_count(ctx):
    return str(len(list((ctx.home / "trash").iterdir())))
```

Add the module name to the import list in `jarvis_pc/tools/__init__.py`. Mark anything that changes your system with `risk=CONFIRM` so it asks first.

## Optional extras

`pip install psutil` gives live CPU and battery readings on Windows and macOS. On Linux, `pactl` (volume), `playerctl` (media keys), `xclip` (clipboard), `notify-send` and `scrot` enable the matching features. `python -m jarvis_pc doctor` shows which are missing.

## Tests

```
python -m unittest discover -s tests -t .
```

## Not yet verified on a real desktop

The code and tests were run on Linux. The Windows and macOS adapters (volume keys, screenshots, clipboard, notifications, power) follow documented system calls but were not run on those systems. If one misbehaves, `python -m jarvis_pc doctor` and the audit log are the first places to look.
