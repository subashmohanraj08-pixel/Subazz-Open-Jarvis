# Subazz-Open-Jarvis

🤖 𝗝𝗔𝗥𝗩𝗜𝗦-𝗣𝗖 — ᴍʏ ᴘᴇʀꜱᴏɴᴀʟ ᴀɪ ᴛʜᴀᴛ ᴄᴏɴᴛʀᴏʟꜱ ᴍʏ ᴘᴄ 💻 |

<div align="center">



### 𝗬𝗼𝘂𝗿 𝗣𝗖. 𝗬𝗼𝘂𝗿 𝗔𝗜. 𝗬𝗼𝘂𝗿 𝗿𝘂𝗹𝗲𝘀.

</div>

Meet Jarvis-PC 🚀, a personal AI assistant that lives on your own computer and actually does things. Say "chrome open pannu" or "volume 40" and it happens. No cloud account, no subscription, no packages to install. Just Python, plus your voice 🎙️ or keyboard ⌨️.

## ✨ 𝗪𝗵𝗮𝘁 𝗶𝘁 𝗰𝗮𝗻 𝗱𝗼

- 🚀 Open and close apps
- 🔊 Control volume, brightness and music
- 📁 Find, read and organise files, with recoverable delete
- 🌐 Search the web and open sites
- ⏰ Set timers, reminders and notes
- 🧠 Remember things about you: routine, important folders, contacts
- 🐙 Look up your GitHub repos, READMEs and commits
- 💬 Search your WhatsApp chats from an exported file
- 🎙️ Say "Hey Jarvis" and a command, in the browser tab or as a background voice assistant that talks back in Tanglish (`python -m jarvis_pc listen`)
- 📸 Take screenshots, lock the screen, use the clipboard
- 📊 Watch live CPU, memory and battery on a glowing arc-reactor dashboard

## 🗣️ 𝗧𝗮𝗹𝗸𝘀 𝗹𝗶𝗸𝗲 𝘆𝗼𝘂

Jarvis understands English, தமிழ் and Tanglish. It works instantly with direct commands. Connect a free local model through Ollama and you can talk naturally, like "find my resume and open it". If the model goes offline, Jarvis keeps working with direct commands. Voice input works in Chrome and Edge 🎧. The background assistant needs no browser: it listens offline, answers with an ElevenLabs voice (or your PC's own), and can start with Windows. Setup is in `docs/USAGE.md`.

## 🛡️ 𝗦𝗮𝗳𝗲 𝗯𝘆 𝗱𝗲𝘀𝗶𝗴𝗻

- ✅ Every risky action shows an Allow / Deny card
- 🚫 Dangerous commands like disk wipes are blocked outright
- 🔐 Sign in with your own PIN or password
- 🏠 Runs only on your PC, protected by a private token
- 🙈 Contacts and WhatsApp are only shown to a model running on your own PC
- 📜 Every action is logged for review
- ♻️ Deleted files go to a trash you can restore from

## ⚡ 𝚀𝚞𝚒𝚌𝚔 𝚜𝚝𝚊𝚛𝚝

1. Install Python 3.9 or newer 🐍
2. Download or clone the project
3. Double-click `start-jarvis.bat` (Windows) or run `./start-jarvis.sh` (Mac/Linux)
4. Your browser opens Jarvis. Say hello 👋
5. Want it to understand plain sentences? Run `python -m jarvis_pc brain` and follow the steps. Windows blocked the `.bat`? See `docs/USAGE.md` (Voice section)

## 💡 𝗕𝘂𝗶𝗹𝘁 𝗳𝗼𝗿 𝘁𝗶𝗻𝗸𝗲𝗿𝗲𝗿𝘀

Add your own abilities in a few lines of Python. It uses only the standard library, comes with 209 automated tests, and the code is small enough to read in an afternoon. Works on Windows, macOS and Linux.

**Your computer, finally listening.** 🎙️
