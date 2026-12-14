# SPM Studio 0.0.1 — install on Ubuntu / Linux

Download: **`SPM-Studio-0.0.1.zip`** from the repository's *Releases* page (one archive for every operating system; for a private repository you must be signed in to GitHub)

The zip contains only the application source: no virtual environment, no API keys, no login tokens, no AI
chat history, no personal scans/results, no AI sign-in. It was checked for secrets before release.

## Easiest: one command (installs or updates)

```bash
curl -fsSL https://raw.githubusercontent.com/maxlpld/SPM-Studio/main/get-spm-studio.sh | bash
```

It downloads the newest release from GitHub, offers to install the missing Qt packages with `sudo apt`,
and runs the installer below. Run it again at any time to update. Later updates: **Settings › Check for
updates…** in the app, or `spm-studio --update`.

**Private repository** (while the project is private, the command above cannot download anything): sign in
once with the GitHub CLI (`sudo apt install gh` / `brew install gh`, then `gh auth login`) and use

```bash
gh api -H 'Accept: application/vnd.github.raw' repos/maxlpld/SPM-Studio/contents/get-spm-studio.sh | bash
```

The script and later in-app updates then use that sign-in automatically. See `README.md › Private repository`.

The manual install from the downloaded archive works exactly as before:

## Requirements

- Ubuntu 24.04 / 26.04 (or similar), **Python 3.12 or newer** with `venv` + `pip`, run as your normal user (never `sudo`).
- ~1.5 GiB free disk space, internet for the one-time dependency download.
- Qt system libraries:

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip unzip libxcb-cursor0 libgl1 libegl1 libxkbcommon-x11-0
```

## Install (fresh machine)

```bash
cd ~/Downloads
unzip -q SPM-Studio-0.0.1.zip
cd SPM-Studio-0.0.1
bash install_spm_studio_clean.sh          # builds its own venv, runs the self-test, then activates
~/.local/bin/spm-studio
```

SPM Studio also appears in the application menu. If the installer prints `SMOKE FAILED`, nothing was
activated — read the printed error before retrying.

## Upgrade from 0.8.1 (or 0.7.x) on a PC that already has SPM Studio

```bash
cd ~/Downloads
rm -rf SPM-Studio-0.0.1
unzip -q SPM-Studio-0.0.1.zip
cd SPM-Studio-0.0.1
bash install_spm_studio_clean.sh --stage       # builds 0.0.1 next to the current version + self-test
bash install_spm_studio_clean.sh --activate    # switches the launcher/menu entry to 0.0.1
~/.local/bin/spm-studio
bash install_spm_studio_clean.sh --prune-old   # later, once happy: removes older releases (type REMOVE OLD RELEASES)
```

Scans, results, scripts, settings, chats and AI connections are shared and kept.

Check the version in use:

```bash
readlink -f ~/.local/share/spm-studio-ai-app/current        # must end in releases/0.0.1
```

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
must be installed (`sudo apt install git`). Details: [`docs/DOCUMENTS.md`](docs/DOCUMENTS.md).

## Push-to-talk voice input

Hold the mic button or **F11**. The small (~40 MB) offline speech model is fetched once after you confirm;
afterwards transcription is fully offline. No audio is ever sent anywhere.

## Uninstall / remove

```bash
cd SPM-Studio-0.0.1
bash uninstall_new_spm_studio.sh --dry-run
bash uninstall_new_spm_studio.sh --apply                      # type: REMOVE NEW SPM
bash uninstall_new_spm_studio.sh --apply --remove-ai-runtime  # also SPM's private Node.js/Pi program files
```

Your data and your AI connections are always kept. Old Research Studio leftovers:
`bash uninstall_old_research_studio.sh --dry-run` (then `--apply`).

## Troubleshooting

- `SMOKE FAILED`: nothing switched; remove `~/.local/share/spm-studio-ai-app/releases/0.0.1` and retry.
- Qt "xcb" error: `sudo apt install libxcb-cursor0`.
- Sign-in window does not open: run the command shown in the setup page in any terminal.
- Crash log: `~/.cache/spm-studio-ai/crash.log`.
