# SPM Studio 0.0.1 — install on macOS 12+ (Apple Silicon and Intel)

Download: **`SPM-Studio-0.0.1.zip`** from the repository's *Releases* page (one archive for every operating system; for a private repository you must be signed in to GitHub)
(the same application as the Ubuntu and Windows versions).

The zip contains only the application source: no virtual environment, no API keys, no login tokens, no AI
chat history, no personal scans/results, no AI sign-in. It was checked for secrets before release.

## Easiest: one command (installs or updates)

```bash
curl -fsSL https://raw.githubusercontent.com/maxlpld/SPM-Studio/main/get-spm-studio.sh | bash
```

It downloads the newest release from GitHub and runs the installer below (Python 3.12 or newer must be installed
first, see Requirements). Run it again at any time to update. Later updates: **Settings › Check for
updates…** in the app, or `~/.local/bin/spm-studio --update`.

**Private repository** (while the project is private, the command above cannot download anything): sign in
once with the GitHub CLI (`sudo apt install gh` / `brew install gh`, then `gh auth login`) and use

```bash
gh api -H 'Accept: application/vnd.github.raw' repos/maxlpld/SPM-Studio/contents/get-spm-studio.sh | bash
```

The script and later in-app updates then use that sign-in automatically. See `README.md › Private repository`.

The manual install from the downloaded archive works exactly as before:

## Requirements

- macOS 12 Monterey or newer, your normal user account (never `sudo`).
- **Python 3.12 or newer** — the `python3` that comes with the Xcode command-line tools is too old. Install the
  official one from https://www.python.org/downloads/macos/ (recommended), or with Homebrew
  `brew install python@3.12` (the installer offers this when Homebrew is present).
- ~1.5 GB free disk space, internet for the one-time dependency download.

## Install (Terminal, copy/paste)

```bash
cd ~/Downloads
unzip -q SPM-Studio-0.0.1.zip
cd SPM-Studio-0.0.1
bash install_spm_studio_macos.sh
open ~/Applications/"SPM Studio.app"
```

(If Safari already unzipped the download, use `cd ~/Downloads/SPM-Studio-0.0.1`
instead of the `unzip` line.) You can also double-click `install_spm_studio_macos.command` in Finder; if
macOS refuses, right-click it › *Open*, or use the Terminal commands above.

The installer copies the app to `~/Library/Application Support/SPMStudio/releases/0.0.1`, creates its own
Python environment there, installs the dependencies, runs the offscreen self-test (`SMOKE PASSED`) and only
then creates **`~/Applications/SPM Studio.app`** (Spotlight: “SPM Studio”) and the command
`~/.local/bin/spm-studio`. If it prints `SMOKE FAILED`, nothing was activated — read the printed error
before retrying.

Options: `--dry-run`, `--stage` / `--activate` (two steps), `--prune-old` (remove older releases after an upgrade).

## Connecting an AI (optional)

The scientific application needs no AI, no API key and nothing else to install. To use the AI panel, click the
button with the stars in the header, then *Connections…*:

- **Sign in with your browser** — your Claude or ChatGPT account, through the provider's own command-line
  program (the window shows the one-line install command and opens the sign-in). The AI can then read and change
  the files of the project a chat is in.
- **A cloud AI with an API key** — Anthropic, OpenAI, Gemini, OpenRouter, Mistral, DeepSeek or a compatible
  server (the key goes to the system keyring).
- **A local AI** — Ollama, LM Studio, llama.cpp: nothing leaves the computer.

You choose the model and the effort by hand in the message box. Start a chat in the built-in **Scripts** project
and ask for a script: the AI reads the guide of the scripts folder and builds it there.
Full guide: `docs/AI_ASSISTANT_SETUP.md`.

## Figures to Overleaf (optional)

*Settings › Documents*: add your Overleaf Git token and your projects; *Export…* can then upload figures. Git
must be installed (`xcode-select --install`). Details: [`docs/DOCUMENTS.md`](docs/DOCUMENTS.md).

## Push-to-talk voice input

Hold the mic button or **F11** (on laptops: **fn + F11**, or disable the F11 *Show Desktop* shortcut in
System Settings › Keyboard › Keyboard Shortcuts). macOS asks once for microphone access. The ~40 MB offline
speech model is fetched once after you confirm; afterwards transcription is fully offline.

## Where your data lives

| What | Folder |
|---|---|
| Application (replaceable) | `~/Library/Application Support/SPMStudio`, `~/Applications/SPM Studio.app` |
| Tools, results, chats of the AI panel | `~/.local/share/spm-studio-ai` |
| Settings, themes, profiles | `~/.config/spm-studio-ai` |
| Crash log | `~/.cache/spm-studio-ai/crash.log` |

## Uninstall / remove

```bash
cd ~/Downloads/SPM-Studio-0.0.1
bash uninstall_spm_studio_macos.sh                                  # dry run
bash uninstall_spm_studio_macos.sh --apply                          # type: REMOVE NEW SPM
bash uninstall_spm_studio_macos.sh --apply --remove-ai-runtime      # also SPM's private Node.js/Pi program files
```

Your data and your AI connections are always kept.

## Troubleshooting

- **“Python 3.12 or newer is required”**: install Python from python.org (or `brew install python@3.12`), rerun.
- **`SMOKE FAILED`**: nothing switched; `rm -rf ~/Library/Application\ Support/SPMStudio/releases/0.0.1`, retry.
- **“SPM Studio.app can't be opened”**: right-click › *Open* once (the app is created locally by the
  installer and is not notarised).
- **Downloads fail with a certificate error** (python.org Python): run
  `/Applications/Python\ 3.12/Install\ Certificates.command` once — SPM Studio itself uses `certifi`.
