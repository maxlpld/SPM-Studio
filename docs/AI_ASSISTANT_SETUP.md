# The AI panel

The AI panel is optional: every scientific tool of SPM Studio works without it. Open it with the button that
shows the stars, in the header (or Ctrl+Alt+A). Nothing is sent anywhere, installed or signed in until you
connect an AI yourself.

## Connect your AI

*Connections…* (the link button of the panel, or **Settings › General › AI panel**) offers three ways. You can
connect several at once and switch between them in the message box.

| Way | For whom | What the AI can do |
|---|---|---|
| **Sign in with your browser** — Claude, ChatGPT | You have a Claude or ChatGPT subscription | Reads and changes the files of the project a chat is in (asks for anything else) |
| **A cloud AI with an API key** — Anthropic, OpenAI, Google Gemini, Mistral, GitHub Models, OpenRouter, DeepSeek, xAI, Groq, or any server that speaks the usual chat API | You have an API key | Answers in the chat; a file it writes is saved after your click |
| **A local AI** — Ollama, LM Studio, llama.cpp, or any local server | You run a model on this computer | The same; nothing leaves the computer |

**Browser sign-in, no terminal (v0.0.41).** SPM Studio uses the provider's own command-line program (Claude Code
for Claude, Codex for ChatGPT) but runs it hidden: *Install…* installs it in a small window that shows the
progress, *Sign in…* opens your browser on the provider's page. If the browser does not open, the window shows the
link; if the provider gives a code to paste back, the window has a field for it. The program keeps the sign-in;
SPM Studio never sees it.

**Key page (Gemini, Mistral, GitHub Models, OpenRouter, DeepSeek, xAI, Groq).** These providers sign in through
their web page only to make an API key (their own sign-in programs need a terminal). *Connect…* opens the key page
in your browser; create a key there and paste it once in the window. GitHub Models needs a token with
*Models: read*.

**API keys** are kept in the system keyring (a private file of your account when the computer has none), never
in a settings file.

## Choose the model, and the effort

The message box has two buttons:

* **Model** — every connected AI with the models *your account offers now*. The list is read from the provider
  each time (and again with *Read the models again*), so a model released tomorrow appears without an update of
  SPM Studio.
* **Effort** — the reasoning levels that model accepts (for example low, medium, high, extra high, maximum), or
  the model's own default.

SPM Studio never chooses a model or an effort for you and never switches by itself. A new chat starts with what
you chose last.

## Chats and projects

* **New chat**, several chats open at once (tabs, side by side, or a grid), and the list of all chats on the left
  (search, rename, archive, delete).
* **Attach** files or pictures, add the **open scan** (its path, channel, size and processing steps), or dictate
  with the **microphone** (offline; the first use offers to download the language model).
* **Projects** group chats and give them a folder and instructions. Two projects are built in:
  * **Scripts** — the chat works in your scripts folder and the AI is told to read its guide (`README.md`: the
    folder layout, `module.json`, the `ctx` API, options, figures, results, the checks to run) before it creates
    or changes a script. Ask *"write a script that measures step heights along a line"*: the new tool appears in
    the Tools list within a few seconds.
  * **Personalisation** — the same for themes, colour maps, profiles, export profiles, plot styles, shortcuts and
    templates, each with the guide of its folder.
  You can add your own projects (a name, a folder, instructions).

## Usage

For an AI connected with your subscription, a ring per account shows the share used of the **5-hour** window
(outer arc) and of the **week** (inner arc), with the time to reset — as the provider reports them, never
guessed. Click a ring for the details. API and local connections show what SPM Studio counted on this computer.

## Safety

* An AI with file tools may change files **in the folder of the chat's project** only; reading or changing
  anything else, and every command, asks first (*Allow once*, *Always allow …*, *Deny*).
* Anything that would leave the computer (an upload, a message, a network command) asks every time and cannot be
  allowed for good.
* A file is backed up as `name.bak` before a connected API or local AI replaces it.
* Coding agents are not an operating-system sandbox, and a generated tool is not scientifically validated by
  running without an error. Read [`SECURITY.md`](../SECURITY.md) and check results on your own data.

## Where things are

| | |
|---|---|
| Chats, projects, connections (no keys) | `<SPM Studio data>/assistant/` |
| API keys | system keyring, or a private file of your account |
| Browser sign-ins | kept by the provider's program (`~/.claude`, `~/.codex`) |

Removing a connection in *Connections…* removes its key. *Disconnect* on a browser sign-in only stops SPM Studio
from using it; sign out with the provider's program to remove it from the computer.
