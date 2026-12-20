# Jarvis-PC: Product Requirements (v1.1)

Status: draft for review. Owner: Subash. Last updated: 2026-12-20.

## 1. What this is

Jarvis-PC is a personal assistant that runs on the owner's own computer and does things on it: open apps, change volume, find and organise files, set reminders, search the web. It already works (53 tests pass). This release makes it *personal*: it knows who you are, asks for a PIN, and can look at your GitHub work and your WhatsApp history.

## 2. Goals

1. Sign in with a local PIN or password before Jarvis will act.
2. Jarvis knows the owner: name, language, daily routine, important folders, contacts, GitHub username.
3. Jarvis can answer questions about the owner's GitHub work.
4. Jarvis can answer questions about the owner's WhatsApp chats, from exported chat files.
5. Everything private stays on the PC. Nothing personal reaches a cloud model.
6. A public landing page (Vercel) explains the project. The app itself is not hosted.

## 3. Non-goals

- Hosting Jarvis on Vercel or any cloud. Jarvis controls the local PC and listens on 127.0.0.1 only. A cloud copy cannot control the owner's PC, and exposing the PC to the internet is an unacceptable risk.
- Live WhatsApp access. WhatsApp has no official API for personal accounts, and automating WhatsApp Web risks a ban and leaks messages. v1.1 reads chats the owner exports (WhatsApp > Chat > Export chat).
- Storing passwords. Contacts hold a name and a note, never a password or card number.
- Writing to GitHub (no commits, no issues). Read-only, public data.

## 4. Users and scenarios

One user, the owner, on Windows, macOS or Linux, speaking English, Tamil or Tanglish.

- "Jarvis, enna routine ippo?" reads back the routine saved in the profile.
- "Open my resume folder" resolves the saved folder labelled *resume*.
- "Enoda latest GitHub repos enna?" lists recent public repos.
- "WhatsApp la Amma enna sonnanga?" searches an imported chat.

## 5. Requirements

### 5.1 Sign in
- PIN or password, 4 to 64 characters, set from the web screen or `python -m jarvis_pc pin`.
- Stored only as a salted PBKDF2-SHA256 hash in `~/.jarvis/auth.json` (file mode 600).
- After a PIN exists, every API call except login needs both the URL token and a session key.
- 5 wrong tries lock sign-in for 60 seconds. Sessions last 8 hours and end on sign-out.
- If no PIN is set the app still works (as v1.0) and nudges the owner to create one.

### 5.2 Profile
- Stored in `~/.jarvis/profile.json` (mode 600): name, language, GitHub username, routine, folders, contacts.
- Folder entries must lie inside the allowed file roots and must not be a protected location.
- The profile is added to the model prompt only when the brain is local (see 5.5).

### 5.3 GitHub
- Tools: list recent repos, read a README, list recent commits. Public API, read-only, no token stored.
- Output is treated as untrusted text, like any web page.

### 5.4 WhatsApp
- Import asks for approval, accepts `.txt` or `.zip` exports (max 20 MB), copies parsed messages to `~/.jarvis/whatsapp/`.
- Search by text and chat; empty search returns the latest messages.
- Handles the Android and iPhone export formats.

### 5.5 Privacy rule
Contacts and WhatsApp content are returned only when every model Jarvis might use runs on this computer (offline rules, Ollama or an OpenAI-compatible server on localhost). If a remote server is configured, Jarvis refuses and says why.

### 5.6 Quality
- Standard library only; Python 3.9+.
- Every new feature has automated tests; CI runs them on 3.9 to 3.13.
- No secrets in the repository; runtime data lives only under `~/.jarvis/`.

## 6. Milestones

| # | Milestone | Done when |
|---|-----------|-----------|
| 1 | Cleanup | unused workflow removed, folders flattened, `.gitignore` added |
| 2 | Plan | this PRD reviewed |
| 3 | v1.1 build | sign-in, profile, GitHub, WhatsApp work and are tested |
| 4 | Feedback | owner reviews and requests changes |
| 5 | Security pass | secrets scan, file modes, rate limit, dependency check |
| 6 | Landing page | `site/` deploys on Vercel |

## 7. Open questions

- Vercel account and project name for the landing page (needs the owner's access).
- Whether GitHub push access for Claude should be enabled so the work can be pushed.
