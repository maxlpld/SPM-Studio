<p align="center">
  <img src="assets/spm-studio.svg" width="128" height="128" alt="SPM Studio logo: a scanning probe tip above a row of atoms">
</p>

<h1 align="center">SPM Studio</h1>

<p align="center">
  <b>Quick processing and analysis of scanning probe microscopy images — STM · AFM · KPFM —<br>
  with an optional AI panel for your own AI account.</b>
</p>

<p align="center">
  <img alt="Version 0.0.43" src="https://img.shields.io/badge/version-0.0.43-57758B">
  <img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-3776AB">
  <img alt="Linux, Windows, macOS" src="https://img.shields.io/badge/platform-Linux%20%7C%20Windows%20%7C%20macOS-555555">
  <img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-2E7D32">
</p>

SPM Studio is a desktop application for opening, processing and analysing SPM data quickly. Open a Nanonis
`.sxm` or Gwyddion `.gwy` file, level and filter it, look at every channel and its metadata, run an analysis
tool (lattice, molecules, heights, CPD histograms, KPFM edges, drift-corrected stacks) and export
publication-ready figures — in one window, on your own computer, with no cloud service required.

If you want, an **AI panel** docks next to your data: connect **your own AI** (your Claude or ChatGPT account, an
API key, or a local model), choose the model by hand, and ask it for a new analysis script — it knows how SPM
Studio's scripts are built and where they go. Or leave it closed: every scientific tool works without AI.

---

## Contents

[Installation](#installation) · [Launch](#launch) · [Guided tutorial](#guided-tutorial) · [Where is what](docs/WHERE_IS_WHAT.md) · [Updating](#updating) · [Uninstall](#uninstall) ·
[Features](#features) · [Overleaf](#figures-to-overleaf) · [AI panel](#the-ai-panel-optional) · [Scientific scope](#scientific-scope-and-limitations) ·
[Developers](#developers) · [Help and contributing](#help-bugs-and-contributing)

## Installation

Copy **one** command for your system into a terminal and press Enter. It downloads the newest released
version, installs it **for your user only** (no administrator rights, its own private Python environment),
runs a self-test and creates the app launcher. Run it as your normal user — never with `sudo` or
*Run as administrator*. Running the same command again later updates SPM Studio.

**Ubuntu / Linux** (Terminal):

```bash
curl -fsSL https://raw.githubusercontent.com/maxlpld/SPM-Studio/main/get-spm-studio.sh | bash
```

**macOS** (Terminal; Python **3.12 recommended**, install via `brew install python@3.12` or [python.org](https://www.python.org/downloads/macos/). Supported: 3.12+ (subject to available wheels)):

```bash
curl -fsSL https://raw.githubusercontent.com/maxlpld/SPM-Studio/main/get-spm-studio.sh | bash
```

**Windows 10 / 11** (PowerShell — Start menu › type *PowerShell*; Python 3.12 is offered via winget if missing):

```powershell
irm https://raw.githubusercontent.com/maxlpld/SPM-Studio/main/get-spm-studio.ps1 | iex
```

Then open **SPM Studio** from the application menu, the Start menu or `~/Applications`.

On Ubuntu/Debian the script offers to install the few Qt system libraries SPM Studio needs with `sudo apt`
(it asks first; this is the only step that may ask for your password).

A specific version: `curl … | SPM_VERSION=0.0.1 bash` (Windows: `$env:SPM_VERSION='0.0.1'; irm … | iex`).

### Download the source archive instead

Prefer a ZIP? Each release on [GitHub Releases](https://github.com/maxlpld/SPM-Studio/releases) has one download,
**SPM-Studio-<version>.zip**. Extract it and run the installer for your system (`install_spm_studio_clean.sh`, `install_spm_studio_macos.command`, or `install_spm_studio_windows.bat`). Detailed instructions: [Ubuntu](INSTALL_README_Ubuntu.md) · [macOS](INSTALL_README_macOS.md) · [Windows](INSTALL_README_Windows.md).

### About the one-line commands

`curl … | bash` and `irm … | iex` run a script downloaded from this repository. Read it first if you like:
[`get-spm-studio.sh`](get-spm-studio.sh), [`get-spm-studio.ps1`](get-spm-studio.ps1). They only download the
release archive from GitHub (HTTPS) and start the installer inside it; nothing runs with administrator
rights, and the application's Python packages come from PyPI. Each release also lists `SHA256SUMS.txt` for
its archive.

## Launch

- **Ubuntu / Linux:** application menu › *SPM Studio*, or `spm-studio` in a terminal.
- **macOS:** `~/Applications/SPM Studio.app` (Launchpad / Spotlight), or `~/.local/bin/spm-studio`.
- **Windows:** Start menu or desktop › *SPM Studio*.

Then click **Open project** and choose a folder of `.sxm` / `.gwy` scans (or **New project**, then **Import**).
Your work on a project — display, processing, crops, selections, tool settings — is saved automatically in
`spm-studio-project.json` inside its folder and comes back the next time you open SPM Studio, even after a crash.
Several projects can be open at once (tabs above the scan list). Everything else is one click away: the
**gear button** at the right of the top bar opens *Settings*.

## Guided tutorial

At the first start SPM Studio offers a short guided tour (or skip it with *La science n’attend pas !*). It uses
three real KBr(001) nc-AFM scans bundled with the app (`src/spm_studio/resources/tutorial_scan`, unmodified Nanonis
files with their SHA-256 checksums) and the real controls: you open, inspect, apply a profile, duplicate a profile,
compare scans, inspect an incomplete scan, use a tool, read the guides, open the AI panel and export. A lesson
is finished by doing it (or *Skip step*); **Esc** ends the tour at any time. It works offline, needs no AI and
never changes your data. Replay it from *Settings › Tutorials* or *Help › Guided tutorial*.

## Beta testers

Invited testers can receive optional private extensions: *Settings › Beta Tester*, paste the invitation key,
name the computer and press *Activate beta access* — **once on each computer** (the same key works on several
computers, 5 by default). SPM Studio then offers the extension; *Install or update…* shows the release notes, a
progress bar and the details, then *Restart now* (signature and checksum are verified first). Everything that
only beta testers have carries a small **BETA** badge. *My computers…* lists your computers and can
remove an old one; *Sign out* / *Disconnect this computer* leave the beta on this computer. SPM Studio itself is
the same for everyone and never needs an account. A revoked or expired access stops future downloads and
updates; extensions already installed can be disabled or uninstalled, and your data are never touched.

## Updating

- **In the app:** *Settings (gear button) › Check for updates…* shows your version, the newest one and
  **what is new**. *Install update* downloads, builds and tests the new version **inside that window**, with a
  progress bar (*Show details* shows what the installer prints; no terminal opens). When it is done, choose
  **Restart now** or **Later**. A failed or cancelled update leaves your current version untouched.
  SPM Studio also checks quietly once a day (one request to GitHub; nothing about you or your data is sent;
  switch it off in the same window) and shows “⬆ … available — what's new?” in the status bar. Nothing is
  ever installed without you clicking.
- **From a terminal:** `spm-studio --check-update` or `spm-studio --update`
  (Windows: `& "$env:LOCALAPPDATA\SPMStudio\bin\spm-studio.cmd" --update`), or run the install command again.

Each update is built and self-tested **next to** the version you use, and only then switched on; if anything
fails, your current version keeps working. Scans, results, tools, settings, conversations and AI accounts are
never touched. Older versions are kept until you remove them (`--prune-old` on Linux/macOS,
`-Mode PruneOld` on Windows — see the install guides).

Only published releases are offered as updates — ordinary commits to the repository are not.

## Uninstall

The uninstallers default to a **dry run** (they list what they would remove) and always keep your scans,
results, scripts, settings, chats and AI connections. They are inside every
installed version:

```bash
# Ubuntu / Linux
cp ~/.local/share/spm-studio-ai-app/current/app/uninstall_new_spm_studio.sh /tmp/
bash /tmp/uninstall_new_spm_studio.sh            # dry run
bash /tmp/uninstall_new_spm_studio.sh --apply    # asks you to type REMOVE NEW SPM

# macOS
cp ~/Library/Application\ Support/SPMStudio/current/app/uninstall_spm_studio_macos.sh /tmp/
bash /tmp/uninstall_spm_studio_macos.sh --apply
```

```powershell
# Windows (PowerShell)
$v = (Get-Content "$env:LOCALAPPDATA\SPMStudio\current.txt").Trim()
Copy-Item "$env:LOCALAPPDATA\SPMStudio\releases\$v\app\uninstall_spm_studio_windows.ps1" $env:TEMP
powershell -ExecutionPolicy Bypass -File "$env:TEMP\uninstall_spm_studio_windows.ps1" -Apply
```

You can also run the same uninstaller from an extracted release archive. Details and options
(`--remove-ai-runtime` / `-RemoveAiRuntime`): [`README_INSTALL.md`](README_INSTALL.md) and the
[Windows](INSTALL_README_Windows.md) and [macOS](INSTALL_README_macOS.md) guides.

## Features

**Data**
- Native readers for Nanonis **`.sxm`** and Gwyddion **`.gwy`** files: all channels, forward/backward traces,
  physical units and the full header metadata (searchable metadata panel).
- Scan browser for folders of measurements; per-scan display settings are remembered.
- **Import** — one command for everything a project works with: scans, and data files (`.csv`, `.tsv`, `.txt`,
  `.dat`, `.npy`, `.npz`, `.xlsx` …, single files or a whole folder) that become **data tables** of the same
  project.
- **Data tables** — look at the values (a million rows scroll like ten), type and paste, add calculated columns
  with formulas, statistics, smoothing, derivative, integral, fits (line, polynomial, exponential, power law,
  Gaussian, Lorentzian), and plots (line, points, bars, error bars, histogram) that open in the Figure editor and
  share a page with scans and other plots. The imported file is never changed.
- **Saved while you edit, and Resume** — figures, plots, tables and the state of every scan are saved as you
  change them, with earlier states kept. **Resume** lists what you made or changed and opens it where you left it,
  also after a crash; **History** goes back to an earlier state. A project can be exported as one file for another
  computer. Guide: [`docs/DATA_AND_WORKSPACE.md`](docs/DATA_AND_WORKSPACE.md).
- Measurement **profiles** for STM, AFM molecular resolution, AFM dissipation/excitation, KPFM and multipass.

**Processing** (non-destructive, reorderable steps)
- Levelling: plane, three-point plane, path plane, 2-D polynomial, row/column mean, median and polynomial
  line correction, median difference.
- Corrections: scar and stripe removal, spot replacement, zero/mean/median offsets, clipping and thresholds.
- Filters: Gaussian, mean, median, minimum/maximum, high-pass, unsharp mask, difference of Gaussians,
  Laplace and Sobel; arithmetic (invert, absolute, square, square root, multiply, add).
- Cropping with metadata kept consistent; line profiles and multi-profiles; selections and ROIs.

**Analysis tools** (each is a plain Python module you can read, change or add to)

| Tool | What it does |
|---|---|
| Bias-Z spectroscopy | Bias sweeps at several heights (OC M1): parabola fits, contact potential, width, energy loss per cycle and the effect of the oscillation amplitude between runs. Reads its own run folders or ZIPs, no scan needed. |
| Channel overlay | Superimposes several calibrated channels with live opacity and per-channel colour maps. |
| CPD / Bias histogram | Scan panels with mask fitting: amplitude, fitted μ, σ, uncertainties and R² in the legend. |
| Flake / island height | Several line ROIs across an island; left/right edge heights and stripe statistics. |
| KPFM edge analysis | Topography/CPD edge metrics and 2-D gradient correlation (experimental, simplified). |
| Lattice measurements | Primitive lattice vectors measured on the scan. |
| Molecule placement | Molecules drawn at true scale on a lattice result. |
| Molecule orientation | Axis and tilt of every molecule of a two-sublattice layer: red/blue lines on the scan, tilt-strength map, tables. **Idea, method and original scripts: Antoine Hinaut.** |
| MultiFrame physical stack | Drift, primitive reciprocal lattice, overlap and stacking engines (SPM MultiFrame 0.1.2). |

**Script results** — every script saves into `Script results/<script>/` of the folder you work in (the project
folder, else the scan's), flat and named `<scan>_<script>_<result>.svg`; a new run adds `_2`, `_3` …. Only the
useful files are saved, figures in the formats ticked next to **Run** (SVG, PDF, PNG). All scripts share one option
layout (basic options, then *Advanced*) and one figure look.

**Figures and export**
- Publication exports in **SVG**, PDF and PNG with page presets (single/double column), scale bars,
  colour bars and consistent fonts; analysis figures use the same renderer as *Export…*.
- **Figure editor** — every figure a script saves stays editable. Click a curve, an axis, the legend or a title
  and change it; move and resize plots; add text, arrows, shapes, callouts and markers; put several plots, scan
  channels and pictures on one page, with insets and panel letters; export as SVG, PDF, PNG or JPG. What you see
  is what is exported.
- **Auto and figure presets** — at the top of the script panel, **Auto** on exports the figures of a run directly
  with the selected preset (fonts, frame, ticks, lines, colours, legend); **Auto** off opens them in the Figure
  editor first. Presets are files you can save from the editor, import and share.
  Guide: [`docs/FIGURES.md`](docs/FIGURES.md).
- Optional Gwyddion `.gwy` copies of results.
- Gwyddion colour gradients (also those of your own Gwyddion installation) and Matplotlib colour maps.

**Customisation by importing files** — themes, colour maps, profiles, figure presets, plot styles and
keyboard shortcuts are plain JSON/CSV files. **Settings › Library** imports a file or a folder, edits,
duplicates and removes them, and **exports** any selection (scripts included) as one `.zip` that a colleague
installs with *Import file…*; nothing needs a restart. Every folder contains a `README.md` guide that says
exactly how its files are built — an AI connected in the AI panel reads it before it creates a script or a profile for you.
**[`scripts/README.md`](scripts/README.md) is the complete guide** (scripts and every personalisation file): give
it to any AI agent to build or adapt something for SPM Studio.

**Export profiles** — in *Export*, *Custom* takes 1 to 12 images (channels, other scans of the list, analysis
results and plots) in a row, a triangle or a grid; **Save as export profile…** keeps the whole figure under a
name for later scans.

**Export window** — a **live preview** of the figure as it will be written: drag a scale bar, a colour bar, the scan
parameters, a title, a panel letter or a whole image to place it; set the space between images and after colour
bars; font, size, colour, bold, italic and underline of every kind of text. The scan parameters can be your own
text, on a see-through, solid or no box, and can be saved as their own picture for slides. **Journal profiles**
for ACS, Nature, Science, Beilstein, Wiley and Small (single column, square, scan + plot, multi-panel) follow each
publisher's figure rules, and the window says whether the page still does.

**Colour palettes** — every colour button opens the same selector with your palettes and recent colours. Make a
palette the default and new curves, profile lines and drawn shapes take its colours in turn (built in: five
lighter and lighter blues, then red, green …).

**Profile lines** — *Shift* (Maj) draws exactly along or across the scan lines, *Ctrl* repeats the length of the
last line; the **Hand** moves lines and regions, alone or several at once; copy and paste lines onto another channel
and plot them in the same plot or a new one beside it. Each channel keeps its own lines.

New here? [`docs/WHERE_IS_WHAT.md`](docs/WHERE_IS_WHAT.md) is a one-page map of the window.

## Figures to Overleaf

*Export…* (and right-click › *Send to Overleaf…* on results and graphs) can upload a figure into any folder of an
Overleaf project, through Overleaf's Git integration: add your token and your projects in **Settings ›
Documents**. LaTeX and presentation templates are kept in **Settings › Library** with the rest of your
personalisation. Guide: [`docs/DOCUMENTS.md`](docs/DOCUMENTS.md).

## The AI panel (optional)

The button with the stars in the header (or Ctrl+Alt+A) opens the AI panel. It is part of SPM Studio and stays
empty until you connect **your own AI**:

| Connect | For whom | What the AI can do |
|---|---|---|
| **Sign in with your browser** — Claude, ChatGPT (no terminal window) | You have a subscription | Reads and changes the files of the chat's project (asks for anything else) |
| **A cloud AI with an API key** — Anthropic, OpenAI, Gemini, Mistral, GitHub Models, OpenRouter, DeepSeek, xAI, Groq, any compatible server (the key page opens in your browser) | You have a key | Answers in the chat; a file it writes is saved after your click |
| **A local AI** — Ollama, LM Studio, llama.cpp | You run a model on this computer | The same; nothing leaves the computer |

* **Several AIs at once, chosen by hand.** The message box lists every connected AI with the models your account
  offers *now* (read from the provider, so new models appear without an update) and, in its own menu, the effort
  levels of that model. SPM Studio never picks a model or an effort for you.
* **Chats.** New chat, several chats open at once (tabs, side by side, grid), the history on the left with search;
  attach files and pictures, add the open scan, or dictate with the microphone (offline).
* **Projects that know SPM Studio.** Two are built in: **Scripts** and **Personalisation**. A chat there works in
  that folder and the AI reads its guide first — so *"write a script that measures step heights along a line"*
  gives a tool that appears in the Tools list, built the way SPM Studio expects. Add your own projects too.
* **Usage rings.** For an AI connected with a subscription: the share used of the 5-hour window and of the week,
  as the provider reports them.
* **You stay in control.** An AI may change files only in the folder of the chat's project; anything else asks,
  and anything that would leave the computer asks every time. API keys live in the system keyring.
* **Limits:** coding agents are not an operating-system sandbox, and a generated tool is not scientifically
  validated by running without an error. Read [`SECURITY.md`](SECURITY.md).

Guide: [`docs/AI_ASSISTANT_SETUP.md`](docs/AI_ASSISTANT_SETUP.md).

## Scientific scope and limitations

SPM Studio is offline analysis software: it does **not** control a microscope. The readers, processing,
channel tools, analysis scripts, figures and exports were carried forward from earlier laboratory versions;
their scientific validity is subject to the original data-validation constraints described in
[`docs/REAL_DATA_VALIDATION.md`](docs/REAL_DATA_VALIDATION.md) and
[`docs/SCIENTIFIC_PARITY_V050.md`](docs/SCIENTIFIC_PARITY_V050.md). The KPFM edge tool is marked experimental.
Check results on your own data before publishing them.

## Requirements

| | |
|---|---|
| Systems | Ubuntu 24.04+ (other Linux distributions with Qt 6 libraries should work), Windows 10 21H2+ / 11 (64-bit), macOS 12+ (Apple Silicon and Intel) |
| Python | 3.12 or newer with venv and ensurepip (installers validate the environment; package availability depends on the Python release and platform) |
| Disk / network | about 1.5 GiB; internet for the one-time download of the Python packages (PySide6, NumPy, SciPy, …) |
| AI panel | optional; you connect your own AI (an account, an API key, or a local model) |
| Overleaf | optional; uploading figures needs Git and an Overleaf plan with Git integration |

The releases are **source archives**, not compiled programs: the same archive serves every operating system,
and the installer builds a private Python environment on your computer.

## Developers

```bash
git clone https://github.com/maxlpld/SPM-Studio.git     # private: gh repo clone maxlpld/SPM-Studio
cd SPM-Studio
python3 -m venv .venv && . .venv/bin/activate                   # Windows: py -3.12 -m venv .venv; .venv\Scripts\activate
python -m pip install -e '.[all,dev]'
QT_QPA_PLATFORM=offscreen python -m spm_studio --smoke-test      # headless self-test
python -m pytest -q                                              # test suite
python -m spm_studio                                             # run from source
```

Project layout:

```text
src/spm_studio/        the application (core = readers, processing, export, updates; ui = Qt; assistant = the AI panel)
scripts/               the analysis tools shipped to users (copied to their scripts folder on first start)
customization/         themes, colour maps, profiles, presets, shortcuts
tests/                 pytest suite (headless; Qt tests run when PySide6 is installed)
tools/release_tools.py version bump, repository setting, release notes and the release archive
install_*/uninstall_*  per-OS installers and uninstallers; get-spm-studio.* = one-line bootstrap
docs/                  specifications, module API, validation reports, releasing guide
```

Publishing a version: `python tools/release_tools.py bump 0.0.7`, write the notes in `CHANGELOG.md`,
commit, then `git tag v0.0.7 && git push origin main v0.0.7`. GitHub Actions tests it and publishes the release;
every installed SPM Studio then offers it. Full guide: [`docs/RELEASING.md`](docs/RELEASING.md).
First upload of this repository: [`GITHUB_FIRST_UPLOAD.md`](GITHUB_FIRST_UPLOAD.md).

## Help, bugs and contributing

- **Bugs and questions:** open an issue on GitHub with your SPM Studio version (*Help › About*), operating
  system, what you did and what happened; attach `~/.cache/spm-studio-ai/crash.log` if there is one.
  Please do not attach unpublished data unless you are allowed to share it.
- **Contributing:** [`CONTRIBUTING.md`](CONTRIBUTING.md).
- **Security problems:** please report privately, see [`SECURITY.md`](SECURITY.md).
- **What is new:** [`CHANGELOG.md`](CHANGELOG.md) — the same notes appear in *Check for updates*.
  History of the internal builds before the first GitHub release: [`docs/DEVELOPMENT_HISTORY.md`](docs/DEVELOPMENT_HISTORY.md).

## Licence

[MIT](LICENSE). The bundled fonts are under the SIL Open Font Licence: Inter
([`OFL.txt`](src/spm_studio/resources/fonts/OFL.txt)), and the theme heading fonts Orbitron, Saira Stencil One and
PT Serif ([`OFL-Orbitron.txt`](src/spm_studio/resources/fonts/OFL-Orbitron.txt),
[`OFL-SairaStencilOne.txt`](src/spm_studio/resources/fonts/OFL-SairaStencilOne.txt),
[`OFL-PTSerif.txt`](src/spm_studio/resources/fonts/OFL-PTSerif.txt)).
