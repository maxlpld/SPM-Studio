# The AI assistant in SPM Studio (Agent Hub)

From 0.0.21 SPM Studio's assistant is the **Agent Hub** engine, with SPM Studio's context added by a small host
adapter, plus the calendar, the to-do list and e-mail.

Since **0.0.33 Mona (Agent Hub) is a separate module**: it is not in this repository, it is installed into Mona's own
versions folder (`<Mona data>/versions/<version>/agent_hub`), and it is updated on its own. SPM Studio and Mona are
released independently; working on one never requires touching the other.

| Where | What |
|---|---|
| `src/spm_studio/assistant/mona_module.py` | Install (newest compatible release from GitHub, or the `mona/` folder of the *with Mona* download; wheel, pin and package tree verified), uninstall, `ensure` after an update, and `activate` at start: the newest compatible copy among the module copies, the one in this Python environment (developers) and the standalone Mona app. Command line: `python -m spm_studio.assistant.mona_module status|install [--from DIR]|uninstall|ensure`. |
| `src/spm_studio/assistant/mona_versions.py` | Mona's host-side loader (a copy of Mona's `versions.py`, standard library only): needed before Mona is loaded, and when it is not there. |
| `src/spm_studio/assistant/hub_versions.py` | The older entry point (`activate`, `info`), now a wrapper around `mona_module`. |
| `src/spm_studio/assistant/host.py` | SPM Studio's side of the host contract: folders, guides, literature and editor requests, the managed Pi, theme, settings pages, the *Develop a tool* actions. |
| `src/spm_studio/assistant/controller.py` | What the main window keeps as `ai_dock` (None without Mona). Nothing is imported until the assistant is first opened. |
| `src/spm_studio/assistant/organizer.py` | Calendar and to-do windows and reminders (Mona's), without any AI. |
| `src/spm_studio/assistant/migrate.py` | One-time copy of the classic assistant's chats and preferences (never modifies them). |
| `tools/fetch_mona.py` | Downloads the newest compatible Mona release (release workflow: the *with Mona* zip; test suite: `--pip`). |
| `.github/workflows/mona-compatibility.yml` | Once a day: the full test suite with the newest Mona release; an issue when it breaks. |

## Developing with Mona

```bash
pip install -e ../Agent-Hub          # SPM Studio then uses this copy (source "environment")
python -m pytest -q
```

Without Mona installed, SPM Studio runs without the assistant, the calendar and the to-do list.

## Extensions

`spm_studio.assistant.BUILTIN` is `True` and the main window has `agent_hub_builtin = True`: an extension must not
add a second assistant panel. The extension API keeps working (`assistant_state` follows the engine's states:
thinking, working, talking, listening, success, error; `prefill_assistant`, `open_assistant`,
`set_assistant_instructions`, `open_todo_count`).

## Data

* Chats, projects, settings, calendar, to-do and mail settings: the per-user Agent Hub folder
  (`~/.local/share/agent-hub`, macOS `~/Library/Application Support/Agent Hub`, Windows `%APPDATA%\Agent Hub`),
  shared with the standalone Agent Hub app if you use it (one of them owns the chats at a time).
* Passwords, API keys, OAuth tokens: the system keyring only.
* The previous to-do file (`<SPM Studio data>/todo/todo.json`) and the classic assistant's sessions are only read.

## Agent Hub 0.4 (SPM Studio 0.0.22): engine, web interface, server mode

* Agent Hub (Mona) contains a Qt-free engine with an HTTP / WebSocket API on 127.0.0.1, and a web interface.
  Before 0.0.33 a pinned copy came with SPM Studio; since then it is a module (see above).
* **Interface.** Agent Hub › Settings › General › Interface: *native* (the default, unchanged) or *web*. With
  *web*, `AssistantController` creates `agent_hub.shell.HubWebDock` with an embedded engine (or connects to the
  engine already running for this user, or to a server set in Mode & server) and SPM Studio's bridge: theme,
  active scan (`SPMHost.scientific_context`), notifications, companion state. SPM Studio binds Ctrl+Alt+A itself.
* **Contract.** `SPMHost.contract = (1, 1)`; Agent Hub refuses a host of another major version, and SPM Studio
  refuses an Agent Hub outside `CONTRACT_RANGE` — in both cases the assistant's place shows the reason and
  SPM Studio keeps working.
* **Data.** The engine uses the same data folder and store as before; the classic assistant's chats are copied once
  (`migrate.run`, originals untouched), for the native and the web interface alike.
* Every AI option stays in Agent Hub's settings; SPM Studio's own settings duplicate none of it.
* Server mode, iPhone, pairing, worktrees, skills: see Agent Hub's README and `docs/SERVER_MODE.md`.
