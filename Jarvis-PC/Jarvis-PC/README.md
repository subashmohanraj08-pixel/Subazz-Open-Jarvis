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
```

## What it can do

Open and close apps, change volume and brightness, play/pause/skip media, lock the screen, take screenshots, read and write the clipboard, show notifications, shut down / restart / sleep (with a 30-second cancel window), list/find/read/write/move files, open websites and searches, read a web page, run a shell command, set timers and reminders, remember facts, keep notes, do maths, report CPU / memory / battery / disk.

## Two modes

**Without an AI model (works immediately).** Jarvis understands direct commands such as `open chrome`, `volume 40`, `chrome open pannu`, `remind me in 10 minutes to stretch`. Say `help` to see the list.

**With a local AI model (free-form requests).** Install [Ollama](https://ollama.com), then run:

```
ollama pull llama3.2
```

Restart Jarvis. It finds Ollama on its own, and then you can say things like "find my resume and open it" or "turn the sound down a bit and open YouTube". If the model stops responding, Jarvis falls back to direct commands. LM Studio, llama.cpp and other OpenAI-compatible servers also work: set `brain` and `openai_url` in the config.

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
| `port` | Web screen port, default 8765 |

## Voice

Press **Mic** in the web screen and speak. This uses your browser's built-in speech recognition, so it works in Chrome and Edge, and Chrome sends the audio to Google for recognition. Turn on **Speak replies** to have Jarvis answer aloud. Typing works everywhere.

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
