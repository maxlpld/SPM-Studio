# Changelog

All notable changes to SPM Studio. Each `## x.y.z` section is what users see in
*Settings › Check for updates…* and what the release workflow publishes as the GitHub Release notes,
so write it for users. Add new versions **at the top**.

The internal builds that preceded the GitHub project (0.7.0 – 0.8.3) are documented in
[`docs/DEVELOPMENT_HISTORY.md`](docs/DEVELOPMENT_HISTORY.md).

## 0.0.43 — 2026-12-22

### New script: Bias-Z spectroscopy

The offline *Bias-Z* analysis page is now a script of SPM Studio, in **Tools › Spectroscopy**. Choose the folder of
the runs (ZIPs or folders) and press Run: **no scan has to be open**.

- **Fits**: a parabola on every sweep (OC M1 frequency shift), with contact potential, maximum shift, width and fit
  error against height, and the residuals, in one figure.
- **Dissipation**: the measured excitation and, once Q and the free oscillation are given, the energy per cycle.
- **Amplitude study**: contact potential, maximum shift, width, curvature, excitation and dissipation against the
  oscillation amplitude, at a height shared by the runs, all in one figure.
- Every run of the folder is analysed at once, sorted by amplitude, with tables for all of them. The Logs say which
  sweeps were not fitted and what is missing for the energy.
- The figures have the look of the other scripts and open in the Figure editor.
- Same calculations as the page (v4). One correction: its `fits.csv` had the columns `SSE_Hz2` and `residual_SD_Hz`
  exchanged.

### For script authors

- `"needs_scan": false` in `module.json`: a script that reads its own files runs with no scan open, keeps its options,
  and saves its results next to these files when no project is open.

## 0.0.42 — 2026-12-17

### A cleaner, more premium window

- **No system title bar** on Linux, Windows and macOS. The main window's minimise, maximise and close buttons are at
  the right end of its top bar; drag the top bar to move the window, double-click it to maximise, drag an edge to
  resize. Every other window and pop-up (Settings, Export, the Figure editor …) has its title and buttons inside it
  the same way. (`SPM_STUDIO_SYSTEM_FRAMES=1` brings the system frames back for a window manager that needs them.)
- **Icons only in the top bar**: Open project, New project, Import, Export, Resume, Figures, Compare, Logs, AI and
  Settings show their icon; the name is in the tooltip.
- **The profile next to the scan**: the processing profile and its Apply are one rounded control at the start of the
  image toolbar (its icon, the list, a green tick that applies it; the arrow for every listed scan, saving a profile
  and auto-crop).
- The image toolbar keeps only **Fit** and **Crop**, as icons. **Keep lines** is gone: every new line is added
  (select a line and press Delete to remove it).
- The **Figure** list of the top bar is gone: export profiles (page sizes, yours, the journal profiles) are chosen
  in the new **Profile** list of Export.
- **AI panel**: the title bar with its two buttons is gone; the stars of the top bar open and close the panel, the
  panel's own button still opens it in its own window.
- **Lists change only when clicked**: the mouse wheel over a closed drop-down list scrolls the page instead of
  changing the entry, everywhere in the app.
- Settings: the AI connection is in its own card like the other settings.

### Image tools: new icons, Profiles and Molecules inside the panel

- **New drawn icons** for every image tool and every processing step (a crosshair reads a value, bars are a
  histogram, a bell curve is a Gaussian smoothing …), with the tool's short name under it.
- **Profiles** (the icon of the former toolbar button) is now an image tool: its plot and all its options (lines,
  colours, channels, graphs, insets, exports) are shown in the Image tools panel instead of a separate window, and
  the plot **follows the lines live**: while a line is drawn, moved with the Hand or its ends are dragged.
- **Molecules** is an image tool too: its settings appear in the panel and a click places a molecule.
- **Hand** and **Region** moved from the image toolbar to the Image tools panel.
- **Profiles along axes** was removed: Shift draws lines exactly along or across the scan lines.
- The hint text written next to a line while it is drawn is gone.

### Fixed

- **Ctrl+C / Ctrl+V of lines** work wherever the keyboard focus is (after choosing another channel, for example),
  not only from the right-click menu. In text fields they still copy and paste text.
- **Lines no longer disappear** when another channel is shown: the lines of the other channels stay on the scan,
  dashed, with their channel's name (each channel still keeps and edits its own lines).
- The molecule placement test failed because it ran the tool without its folder on the import path, as the app
  does; the test now runs it like the app.

## 0.0.41 — 2026-12-17

### A clearer window: every control says what it is

- **Named buttons.** The button next to the figure preset of the Tools panel now reads **Figure editor**; that row
  has a title (*Figures of the tools*), a *Look* label for the preset and **Export directly** instead of *Auto*.
  The top bar labels its two lists (**Profile**, **Figure**); *Fit* and *Keep lines* show their names.
- **Processing steps with their names.** Every pictogram of *Processing* has its name beside it (*Plane subtract*,
  *Row mean*, *Gaussian smooth* …); clicking the name adds the step too.
- **Tools grouped by subject**: KPFM, Lattice and calibration, Molecules, Overlays and placement, Stacks, Topography,
  Figures and models. Searching hides empty groups.
- **New: a one-page map of the window**, [`docs/WHERE_IS_WHAT.md`](docs/WHERE_IS_WHAT.md).

### Colour palettes, everywhere

- Every colour button of the app opens the same colour selector: your **palettes**, the **recent colours** and the
  full picker. Its *Palette* menu creates, renames, imports and exports palettes and sets one as the **default**.
- The default palette colours new **plot curves**, **profile lines** and **drawn shapes** in turn. Without one of
  your own: five steps of blue, each lighter than the last, then the same with red, green, orange, purple …
- Palettes are `.json` files of `customization/color_palettes/` (guide inside, example included), listed in
  *Settings › Library* like every personalisation file.

### Profile lines

- **Shift** (Maj) while drawing: the line is exactly along the scan lines (0°) or exactly across them (90°).
  **Ctrl**: exactly as long as the previous line. Both together work. Shift + click still adds a segment.
- **Hand** (image toolbar): drag a line or a region to move it; drag on an empty place to select several, then move
  them together.
- **Copy and paste lines** (Ctrl+C / Ctrl+V, or right-click). Paste them on another channel and choose to plot them
  in the **same plot** or a **new plot next to it**.
- **Fixed: lines no longer follow you to another channel.** Each channel keeps its own lines (also in the project).

### Export: a live preview you can arrange

- The Export window shows the figure **as it will be written**. Drag a scale bar, a colour bar, the scan
  parameters, a title, a panel letter or a whole image to place it; double-click one to change its font;
  *Put moved elements back* undoes the moves.
- **Spacing**: between images (a scan and a plot) and after a colour bar, with − / + buttons or typed values.
- **Text**: font, size, colour, bold, italic, underline of scale bars, colour bars, scan parameters, titles and
  panel letters.
- **Scan parameters**: choose the values or write your own text; font, size, bold / italic / underline; a
  see-through, solid (any colour) or no box. **Save the parameters as their own file…** gives a PNG (transparent),
  SVG or PDF to put on a slide.
- **Journal profiles** for **ACS, Nature, Science, Beilstein J. Nanotechnol., Wiley and Small**: *Single column —
  scan*, *Square — scan*, *Scan + plot — double column*, *Multi-panel — double column*, with each publisher's
  widths, text sizes, panel letters and resolution. They are at the end of the *Figure* list, in the *Journal* list
  of Export (which says whether the page still follows the rules) and in the page sizes of the Figure editor.
- Export profiles keep all of it: spacing, moved elements, fonts, the parameter box and the journal.

### AI: sign in without a terminal

- Claude and ChatGPT install and sign in in a small window of SPM Studio: the browser opens on the provider's page,
  the link is shown if it does not, and a code to paste back has its own field. No terminal window opens.
- **New providers**: GitHub Models, xAI and Groq, beside Gemini, Mistral, OpenRouter and DeepSeek. *Connect…*
  opens the provider's key page in your browser; paste the key once (it goes to the system keyring).

### Fewer files beside your work

- Records kept to recover or trace your work now live in one **`backup/`** folder of the folder you work in, sorted
  into `backup/project`, `backup/scan`, `backup/graph`, `backup/table` and `backup/export` (the export records that
  used to sit beside every figure). Earlier histories are moved there once.
- The workspace index is written only when something it lists changes, not at every autosave.

### Fixed

- A built-in tool missing from your scripts folder (for example Antoine Hinaut's **Molecule orientation**) is
  restored at every start, unless you removed it yourself in *Settings › Library*.

## 0.0.40 — 2026-12-15

- **Fixed: Molecule orientation (idea and method by Antoine Hinaut) was missing from the Tools list** of every
  installation that already had a scripts folder. 0.0.39 shipped the tool, but only new installations received it.
  At the next start it is now copied into your scripts folder (Tools tab, category *Molecules*); the log says
  "molecule_orientation: new tool installed". Your own scripts and edited copies are not touched, and if you delete
  the tool afterwards it does not come back.
- A test now fails whenever a new built-in tool would not reach existing installations.

## 0.0.39 — 2026-12-15

### Nothing is lost: everything you make or change is saved as you edit, and Resume brings it back

- **Saved while you edit.** A figure made in the Figure editor, the editable figure of a script result, a data
  table you change: each is written about a second after every change, without a Save. The state of the scans
  (display, processing, crop, selections) is saved as before.
- **Resume** (new button of the top bar). Lists the figures and plots of the project, its data tables and the
  scans you worked on, most recent first. *Open* continues where you left it. After a crash, a power cut or a
  killed session the project is reopened and Resume opens by itself: nothing has to be made again.
- **History: go back when a change was a mistake.** The state a thing had when you started changing it is kept,
  then one every few minutes, and one before every return. Figure editor: the *History* button (Ctrl+H). Data
  table: the history button of its bar (the first entry is always the file as imported). Scan: *Resume › History…*
  puts the processing, crop and selections of that one scan back, without touching the others. Going back can
  itself be undone.
- A changed figure of a script result is saved at once, but **its pictures change only when you export**; until
  then its tab and Resume say that an export is due.
- **One file for another computer**: *Resume › Project archive › Export this project as one file…* writes a
  `.zip` with the project, its scans and data (also those outside the project folder), figures, tables and results;
  *Open a project archive…* unpacks and opens it. Nothing in the archive refers to your computer.
- Where things are: a `Workspace` folder in the project (`Figures`, `Tables`, `History`). Plain text files,
  written so that an interrupted write leaves the previous state.

### Import: scans and data in one project — SPM Studio is also a data analyser

- **Import** replaces *Add scans* (same button place, same Ctrl+O): *Files…*, *Folder…*, or drop them on the
  window. Scans go to the scan list as before. Data files — `.csv`, `.tsv`, `.txt`, `.dat`, `.asc`, `.xy`, `.npy`,
  `.npz`, `.xlsx` (with openpyxl), Nanonis spectroscopy `.dat` — become **data tables**, listed under **Data**
  below the scans. Separators, decimal commas, comment lines, headers and units are recognised. A new project
  lists the data files of its folder too. The imported file is never changed.
- **Data table view** (click a table): the values in a table that stays fast with a million rows; type, paste,
  undo; **calculated columns** with formulas (`Current / max(Current)`); statistics; smoothing, derivative,
  integral and normalising as new columns; sort.
- **Plots**: line, points, bars, error bars, histogram, logarithmic axes, and **fits** (line, parabola, cubic,
  exponential, power law, Gaussian, Lorentzian) with parameters, errors and R² written under the plot. The preview
  follows your choices.
- **Scans and data on one figure**: *Open in Figure editor* makes the plot a figure of the project; *Add to the open
  figure*, or *Add › Plot of a data table* in the editor, puts it on a page beside scan images and other plots.
  Plots use the same look and presets as script figures.
- Right-click a `.csv` result of a script › **Open as a data table**.

### New analysis tool: Molecule orientation — idea and method by Antoine Hinaut

- **Molecule orientation** (Tools, category *Molecules*). For a molecular layer with two molecules per unit cell
  it finds every molecule, measures the direction of its long axis and how elongated it looks, sorts the molecules
  into the two sublattices, and draws them on the scan as red and blue lines; a second figure shows the tilt
  strength of every molecule as a disc on two colour scales. Tables: every molecule, the statistics of the two
  sublattices with the test that they differ, and optionally the Fourier periods.
- **The idea, the method and the original scripts are by Antoine Hinaut** (three scripts: the periods from the
  Fourier transform, the orientation of every molecule, and the map of discs). They are adapted into one SPM Studio
  tool: the calibrated size of the scan replaces typed-in numbers, the island is chosen with a rectangle or
  points on the scan instead of coordinates in the script, the molecular spacing is measured (or given in nm), and
  the two figures follow the figure settings of SPM Studio and are editable in the Figure editor. The tool names its
  author in its description, its guide and its code.
- Scripts can name their author: `"author"` in `module.json` is shown under the description of the tool.

### Figures: adjust them in SPM Studio, by hand or with a saved look

Every figure a script saves can now be finished inside SPM Studio: restyled with one click, edited element by
element, combined with other plots and scan images on one page, annotated and exported. No other program is
needed.

- **Auto**, at the top of the script panel. **On** (the default): the figures of a run are exported directly, with
  the selected preset. **Off**: after the run they open in the new **Figure editor**, starting from the preset;
  you export from there when they are right. With Auto on and *As the script draws it*, nothing changes from
  before.
- **Figure presets**: a named look — fonts, frame, ticks, line widths, colours, legend, colour bars, panel letters.
  Five are built in (*Paper*, *Paper, open frame*, *Colour-blind safe*, *Presentation*, *Dark slide*). Save your own
  from the editor; they are files of the personalisation folder `figure_presets`, listed in **Settings › Library**
  and described in a guide an AI can follow. A preset keeps the layout: with larger text, each plot keeps its
  room and its axes give way.
- **Figure editor** (the **Figures** button, **Edit figure…** under a result, or right-click a result › **Edit figure…**):
  - Click what you want to change — a curve, a legend row, the title, an axis, a note — and its settings open.
    Double-click any text to type in place. Every change is shown at once.
  - Titles, axes and ticks: text, font, size, bold, italic, colours, range, scale, ticks inside, outside, both or
    none, small ticks, tick numbers, their format and positions.
  - Curves and markers: colour, width, line style, marker shape, size, fill and edge, line with markers or markers
    only. The legend always follows its curves: rename a row and the curve is renamed, and the reverse.
  - Legends: no box, boxed or custom; anywhere on the plot or docked; rows reordered, grouped under titles, split
    into several legends; labels in the colour of their curve.
  - Several plots on one page, moved and resized freely or arranged in a grid with aligned axes; a plot, a scan or
    a picture as an **inset** of another, placed by dragging or by exact position and size.
  - Scan images: the open scan as displayed, any recorded channel, or a scan file, with colour bar and scale bar
    as in *Export…*.
  - Drawing tools: text, lines, arrows, curved lines, rectangles, ellipses, callouts, and numbered **markers**
    (for example where a spectrum was taken; on a scan their position is given in nanometres). Panel letters
    a, b, c. Select, move, resize, rotate, order, align, group, copy and paste; undo for everything.
  - Export as SVG, PDF, PNG or JPG — over the result files of the script, or anywhere. The page on screen is what
    is written.
- **Scripts need no change.** Beside each figure, `ctx.save_figure` now also saves `name.spmfig`, the figure in
  editable form (one file with its data). Guide for script authors: section 6 of the scripts guide.
- **Nothing is changed behind your back.** The editable form of each figure is compared with the figure the script
  drew, when it is saved. If it is not the same (a polar or 3-D plot, an unusual drawing), the figure is kept as a
  picture: you can still place and annotate it, a preset leaves it alone, and the log says so.

Also fixed: a plot with a second y axis got two panel letters; it now gets one.
A script figure can keep its own page colour (`fig._spm_background`), and titles above colour bars, the colour of
their outline and the numbers a short logarithmic axis writes at its small ticks are kept in the editable figure.

Guides: [`docs/FIGURES.md`](docs/FIGURES.md), [`docs/DATA_AND_WORKSPACE.md`](docs/DATA_AND_WORKSPACE.md).

## 0.0.38 — 2026-12-14

### SPM Studio has its own AI panel: connect your AI and work

SPM Studio is about image processing and analysis again, with one simple AI panel of its own. It is no longer
linked with any other app, and there is one download for everyone.

- **The AI button** shows the stars only. It opens the AI panel inside SPM Studio (Ctrl+Alt+A).
- **Connect your own AI** in *Connections…*: sign in with your browser (your Claude or ChatGPT account, through
  the provider's own program), a cloud AI with an API key, or a local AI. Several can be connected at once.
- **You choose, by hand.** The message box lists every connected AI with the models your account offers now — the
  list is read from the provider, so a new model appears without an update of SPM Studio — and, in its own menu,
  the effort levels of that model. Nothing is chosen, switched or optimised for you.
- **Chats**: new chats, several open at once (tabs, side by side, grid), the whole history on the left, files and
  pictures attached, the open scan added with one click, and the microphone.
- **Projects that know SPM Studio.** *Scripts* and *Personalisation* are built in: a chat there works in that
  folder, and the AI is given its guide (how a script or a profile is built, where it goes, the checks to run).
  Connect your account, open *Scripts*, write what you want. You can add projects of your own.
- **Usage rings**: for each AI connected with a subscription, the share used of the 5-hour window and of the week,
  as the provider reports them.
- **Safety, as before**: an AI changes files only in the folder of the chat's project without asking; anything
  else asks, and anything that would leave the computer asks every time. API keys are in the system keyring.

### Export on Windows

- An export that could not write its file looked finished and left only a line in the log. SPM Studio now checks
  before it renders that the file can be written (open in another program, read-only folder, path too long for
  Windows), and a failed export opens a window that says why.
- File names proposed by Export keep only characters every system accepts, and are shorter.
- The PDF and SVG writers no longer end silently when the file cannot be created.

### Removed

- Everything of the separate assistant app: its button, its install in *Settings › Updates*, the link with it,
  the "with / without" downloads and the question of the installers, the LaTeX and presentation destinations of
  Export (Overleaf stays).
- The Pi setup, the local Judge and automatic routing between models.
- The Consensus and Zotero lookups, which had no settings page any more.

## 0.0.37 — 2026-12-13

### The link with the assistant app works with any version of the assistant app on the PC, and says what it is doing

- SPM Studio's folders did not reach the assistant app's Code page when the assistant app on this computer was older than 0.18
  (it has no `link` command), and SPM Studio said nothing. SPM Studio now reads where the assistant app's engine is from the assistant app's
  own settings (your server and this computer's pairing, or the engine on this computer), whatever the version of
  the app here.
- When the link cannot work, the log, the assistant app button and *Settings › Updates* say why: the server does not
  answer, this computer is not paired yet, the assistant app's engine is too old, or the assistant app is not running. When it works, they
  say where the folders are linked.

## 0.0.36 — 2026-12-12

### SPM Studio and the assistant app: two apps that work as one

- **The assistant app is its own app now.** The assistant app button (Ctrl+Alt+A) opens the assistant app itself — no longer a panel inside SPM
  Studio. *SPM Studio with the assistant app* (downloads, one-command installer, *Settings › Updates*) installs the full
  assistant app with its own launcher. Each works alone; with both, they work together.
- **Your scripts in the assistant app's Code page, by category.** SPM Studio registers its folders with the assistant app you use —
  *Scripts* (yours, and the built-in ones), *Personalisation* (themes, export profiles, colour maps, templates …)
  and *Results* of the folder you work in — each with its guide for the agents.
- **Works from anywhere.** With the assistant app on a server, SPM Studio keeps the assistant app's copy of these folders in step both
  ways: a script the assistant app patched from your phone is in SPM Studio when you open it again. A file changed on both
  sides keeps both versions (a copy with its own name).
- **The assistant app can work with the open SPM Studio**: it sees what is open (scan, channels, script, newest results) and
  can read it, reload or run a script with options and look at the result, open a scan, or export the open scan
  into a LaTeX project or a presentation.

### LaTeX and presentations moved to the assistant app

- The **LaTeX editor** and the **presentation editor** are now pages of the assistant app, with the same options — so you can
  write from your phone too, and ask the assistant app to write or correct your document or slides. Your projects are copied
  into the assistant app once; the originals stay.
- **Export…** can still put a figure into a LaTeX project or a presentation (of the assistant app, while it runs), and into
  Overleaf.

### Removed (as asked)

- The **Calendar**, **To-do**, **LaTeX** and **Slides** buttons (they are in the assistant app), the docked assistant panel, and the
  LaTeX, presentation and to-do settings of *Settings › Documents* (Overleaf and templates stay). Also in
  SPM Studio without AI.

## 0.0.35 — 2026-12-12

### The assistant app's panel no longer closes SPM Studio

- Opening the AI panel could close SPM Studio at once (a crash of PySide6 6.12 with web pages inside the app). Fixed
  in SPM Studio and in the assistant app 0.17, so either update is enough.
- 0.0.34 was never published (its release step failed); everything of it is in this version.

### Every script works the same way

- **Same options layout everywhere**: a few basic options in groups, everything else behind *Advanced settings*,
  and every “Also save …” switch in *Extra files* (off).
- **Same figure look everywhere**, the one of Microscope calibration: titles on the left, dark blue / pale grey /
  red, values in nm, pm or mV, no panels or legends covering each other.
- **Save figures as SVG, PDF and/or PNG** right next to Run, like in Export.

### Results: one folder, clear names, nothing twice

- Results go to **Script results / <script>** in the folder you work in (the project, else the scan's folder),
  flat: `<scan>_<script>_<result>.svg`. A new run adds `_2`, `_3` …; nothing is overwritten. **Open results**
  opens the folder.
- Each script saves only what is useful: e.g. Microscope calibration 4 files instead of 10 and a sub-folder,
  multiframe 13 instead of 45. Extra figures, masks and diagnostics are options.
- Export… saves straight into the folder you work in (no more `selection/` sub-folder).

### Scripts stay yours

- Built-in scripts update by themselves when you have not changed them; edited ones are kept (Tools › Restore
  built-in tools replaces them, with a backup). Deleted ones stay deleted.
- **One guide for people and AI agents**: `README.md` in the scripts folder explains how to build or adapt a script
  and every personalisation file. Give it to any AI; the assistant app reads it before creating or changing anything.
- The assistant app's Code page lists each kind of personalisation (profiles, themes, colormaps …) with its guide.

### Shorter tutorial

- Each step of the tour is now one or two short sentences.

## 0.0.34 — 2026-12-11

### SPM Studio's folders on the assistant app's Code page

- With the assistant app 0.16 or newer, the assistant app's **Code** page lists SPM Studio's folders under *SPM Studio*: your scripts (with
  `README_SCRIPT.md`), the personalisation, the app's own scripts and guides, documents, LaTeX, slides, data,
  settings and the changes in progress. One click opens a folder with its files, the editor, Run and the assistant app, so the
  scripts, the `.md` guides and the personalisation are right there to read or change.
- Nothing changes with an older the assistant app; update the assistant app in the assistant app › Settings › Updates.

## 0.0.33 — 2026-12-09

### The assistant app is a module: install it or not, and it updates on its own

- **Two downloads.** Each release has *SPM-Studio-0.0.33.zip* (SPM Studio alone) and
  a second archive (with the assistant app, the AI assistant with the calendar, the to-do list and e-mail).
  The one-command installer asks at the first install whether to add the assistant app.
- **Install or uninstall the assistant app** at any time in Settings › Updates › *the assistant app, the AI assistant (module)*. Without the assistant app,
  SPM Studio shows nothing of it: no assistant button, no menu entry, no to-do list or calendar. Uninstalling keeps
  the assistant app's chats, notes, calendar and settings on the computer, so installing it again brings everything back.
- **The assistant app updates on its own** (the assistant app › Settings › Updates), and SPM Studio's updates never change it: it lives in
  its own folder, outside SPM Studio's install. A new the assistant app needs no new SPM Studio, and the other way round.
  SPM Studio uses the newest the assistant app that fits it: the module, or the standalone the assistant app on the same computer.
- **The assistant app follows SPM Studio's theme**, and changes with it when you pick another theme in SPM Studio.
- **Updating from 0.0.32 or earlier** (the assistant app came inside SPM Studio): if you used the assistant app, the installer (or the first
  start) installs it as a module for you; your chats and settings are where they were.
- Every the assistant app installation is checked before it is used: the SHA-256 of the download against the release's checksum
  file and its pin, the package files against the pin, and the assistant app's host contract.

## 0.0.32 — 2026-12-08

### The AI assistant inside SPM Studio is now an app of its own

- **The assistant app is here.** The assistant is now called the assistant app, with its black cat, the new logo and the quiet black-and-white
  look. The toolbar button says the assistant app; the panel shows the same the assistant app as the app, the browser and the iPhone. The
  0.0.31 changes (calendar, to-do and notes from the same engine, the panel opening what the assistant app opens, one
  pairing for every window) now really come with the assistant app inside SPM Studio.
- **Pair once.** A device stays signed in; the panel connects by itself when the assistant app on this computer is
  paired with your server.
- **Auto picks a model that can answer** (an agent without an account is skipped) and matches its strength to the
  request: a quicker model for short questions, the strongest for development work.
- **Personalisation** (in the assistant app's settings): its own two themes and all SPM Studio themes; inside SPM Studio
  the automatic choice keeps SPM Studio's colours.
- **Add a device from any device**, the research crew of the Daily Paper, usage shown as the fish, the kibble bowl
  and the yarn, and everything else of the assistant app 0.9 and 0.10.
- Newer assistant app versions arrive automatically in SPM Studio updates; the assistant app can also be updated on its own from its
  Settings › Updates.

## 0.0.31 — 2026-12-08

### The assistant 0.9.2: the same the assistant everywhere, notes on every device, a research crew that learns

- **Calendar, to-do and notes are the assistant's, everywhere.** The To-do and Calendar buttons now open the same Agent
  Hub pages as the app, the browser and the iPhone, from the same engine. With your own server ("My server" in
  the assistant's settings) you see there exactly what you wrote on the phone: start on the train, continue on the PC.
  The notes are a page of their own in the panel (Notes), saved by themselves; a change made meanwhile on another
  device is never overwritten. With the native interface chosen, the windows are the native ones, as before.
- **The panel opens what the assistant app opens**: your server when you use one, otherwise this computer.
- **Pair once.** When the assistant app on this computer is already paired with your server, the panel in SPM Studio
  connects by itself (the pairing is kept in the system keyring), and the other way round.
- **Reminders come from where the calendar lives**: with your server, it reminds you on all your devices, so SPM
  Studio no longer shows reminders from an old copy on this computer.
- **The research crew.** The Daily Paper now trains five research agents — Scout, Reader, Explainer, Synthesist and
  Critic — that learn from every edition and help Claude Code, Codex and Pi when you write, look for sources or want
  something explained (the assistant › Settings › Daily Paper › Research crew).
- The assistant 0.9.2 also brings everything since 0.8: the Daily Paper, the web interface by default, the new app icon,
  one-command installers and one Update button for your server.

## 0.0.30 — 2026-12-06

### The assistant 0.8: any file, visible uploads, project files that teach the assistant your tasks

- **Give the assistant any file**: PDFs (also the form fields), spreadsheets (ODS, XLSX, CSV), documents (ODT,
  DOCX), slides, e-mails, archives, images. Before, only small text files could be attached and the others were
  dropped without a word.
- **You see each file arrive**: a card with its type, size, pages / sheets / form fields, an upload bar and a check
  mark (or what went wrong). The cards stay on the sent message.
- **Paste a file path** and it is attached; or just say where the file is ("the newest invoice in Downloads") and the
  assistant finds it.
- **Project files** (the book icon beside a project): `instructions.md`, playbooks the assistant writes the first
  time it does a task with you (you approve them), templates it fills (PDF forms, spreadsheet cells, letters with
  placeholders), filled copies and files received by e-mail. A newer template replaces the old one, which is
  archived. Next time you only give the new file and confirm the values it shows you.
- **Your private values stay private**: your details and each project's values live only on your computer and are
  never in a shared project. Share a project as a .zip; whoever imports it is asked for their own values.
- **Waiting for an answer**: "when my supervisor sends the signed form back, prepare the e-mail to HR" — the chat
  continues by itself when the e-mail arrives; anything it drafts still waits for your Send.

## 0.0.29 — 2026-12-04

- Windows / macOS: figures drawn by scripts with the Export renderer (calibration, lattice, …) showed every text
  as empty boxes, because the analysis subprocess used Qt's headless "offscreen" platform, which has no fonts
  there. Scripts now draw with the normal platform on Windows and macOS (no window is shown); Linux unchanged.
- Microscope calibration v1.5.8: the Z calibration now has the same figure as X/Y — every scan with its step
  profiles (usual scan export: colour bar, scale bar, legends before → after, value of each scan), 1 / 1×2 /
  2×2 … panels, the final Z calibration underneath (`z_steps_scans`), plus the step-profile and statistics
  figures. The single Z scan figure and the Z overview are replaced by it.

## 0.0.28 — 2026-12-04

- Microscope calibration v1.5.7: same calculation and figures as 1.5.6, on every platform. The tool no longer
  imports its drawing helpers by the file name "module", which could load another file on some installations;
  the run log starts with the tool version and folder, and the figure shows the version under the final values.
  Unchanged copies of 1.5.6 (also a manually imported 1.5.6) are updated automatically.

## 0.0.27 — 2026-12-04

- Microscope calibration v1.5.6 (replaces 1.5.1). X/Y as measured by hand in Nanonis: the scan angle is read
  in every file, X is calibrated only from 0°/180° scans and Y only from 90°/270° scans, using the lattice row
  along the scan X axis (a, b or the diagonal — on KCl/KBr/NaCl seen at 45° the same-species diagonal). One
  figure shows every scan used (1, 2, 2 × 2 … panels, drawn with the Export layout: colour bar, scale bar, a, b,
  γ before → after, the value each scan gives) with the final calibration underneath; the scans are never
  resized. Check calibration on new scans (± 3 %), scan choice (this scan / all scans / chosen scans), every
  reference crystal prefilled with its source, lattice values bottom-left and calibration top-left, main
  options grouped and the rest under Advanced settings. The 1.4 joint fit stays available as an option.

## 0.0.26 — 2026-12-03

- Windows: UTF-8 module subprocess streams, ASCII-safe structured JSON events, incremental decoding, and a scientific font fallback for shared plots. Preserve Unicode paths and scientific symbols in logs and exported figures.
- Copy selected scans into a new, existing, or current project folder; append later acquisitions without creating another subfolder. Choose all listed scans or selected scans, including a single file; skip identical files and protect conflicting filenames by default.
- Microscope calibration v1.5.1: near-axis X/Y lattice profiles, 0°/90° scan assignment, KCl(001) reference with citations, scan checklist, independent check (±3% by default), grouped settings and collapsed Advanced settings. Existing full FFT, Au herringbone and Z methods remain available. The calibration is experimental and needs independent instrument verification.
- Direct analysis-module ZIP import with manifest validation and backups; automatic upgrade for unchanged installed calibration scripts.

## 0.0.25 — 2026-12-02

### Themes: all public, renamed, one tidy design, and three new ones

- **Every theme is in SPM Studio for everyone**, including the two that were only in the private beta. Names are
  short now: **The Grid** (was Graphite), **Porcelain**, **Ember** (was Studio Dark), **Apricot** (was Studio Light),
  **Monolith** and **Clean Slate** (the beta's Clean Dark / Light). Your saved theme follows the new name; a theme you
  changed yourself stays in the list as it is.
- **One design for every theme**: the same sizes, spacing, one height for buttons and fields, a visible focus ring
  and thin dividers, so text fits and rows line up in every theme. Only colours, fonts and corners change.
- **No logo in the header**, in every theme (the name stays in the window title). When the header is too narrow,
  Compare, LaTeX, Slides, Calendar, To-do, Logs and Assistant show as icons, with their names as tooltips.
- **Imperial**: near-black and cold greys, white text, one crimson accent, square corners and thin borders, with
  Orbitron headings. **Rebel**: warm sand, rust and olive, worn off-white text and slightly rounded corners, with
  Saira Stencil One headings. Body text stays in Inter. The fonts come with their open licences.
- **Unibasel Light and Unibasel Dark**, from the University of Basel's online colours: mint and anthracite areas,
  Unibas Red only for links, the main button and selection marks, PT Serif headings and Inter text, as in the
  university's online design manual. No logo.
- Every text colour of every theme passes the WCAG AA contrast check.
- A small colour swatch beside each name in the theme menu and in Settings › Appearance. Theme Studio lists every
  built-in theme and can edit a copy of one.

### The assistant 0.7

- **The calendar creates events again** (the editor did not open), with event types (Event, Task, Meeting, Out of
  office, Focus time), a Video call field that recognises Zoom, Teams, Meet, Webex and other links, and a meeting
  reminder window with Join a few minutes before each meeting (also on the phone). Undo after deleting.
- **To-do:** the detail panel opens only when you ask for it (double-click, Enter, Ctrl+E, Edit), empty dates read
  "No date", and nothing is cut off any more.
- **Clearer settings** with short names and one-line descriptions; Calendar, To-do and Email have a page each; Mode &
  server pairs devices right there. The Literature page got the same short texts.

## 0.0.24 — 2026-12-01

### The assistant 0.6: clearer settings, easy skill installs, updates on its own

- **Literature, not "SPM Studio".** In the assistant's settings, the page with Consensus and Zotero is called
  "Literature" again, with the book icon. The confusing "Connections · From SPM Studio" box is gone. The page uses
  SPM Studio's flat sections (no box inside a box), the "Advanced" parts open and close with a chevron, the help
  text is shown in full, and empty lines no longer leave gaps.
- **The assistant can be updated on its own**, without waiting for an SPM Studio release: the assistant's Updates page
  shows the version that comes with SPM Studio and the one in use, and "Check for the assistant updates" downloads a
  newer release, checks it and keeps it in your user folder (never in SPM Studio's install folder). SPM Studio uses
  the newest version that fits it at its next start; if that version fails it uses its own copy and says so in one
  line. "Return to the bundled version" and "Use the previous version" go back, and a newer the assistant that comes with
  an SPM Studio update replaces older downloaded ones. "Check for SPM Studio updates" is still on the same page.
- **Add a skill by pasting what the skills website shows** (a GitHub address, `owner/repo`, `npx skills add …`, or a
  SKILL.md), with a preview of its files before it is installed. Commands are read, never run.
- **Agents page at a glance**: one card each for Pi, Claude Code and Codex with its status and one button; the
  details are under "Advanced".

### Also

- The presentation editor's help text in the Format panel is shown in full (it was cut off).
- "Open zotero.org key page" and "Browse…" on the Literature page work again.
- English only: a test flags French words in the interface.
- For extension themes (no visible change in the shipped themes): hooks to add theme rules, hide the header logo,
  and show secondary header and editor-ribbon buttons as icons when the window is too narrow.

## 0.0.23 — 2026-11-30

### The assistant 0.5: it works with your real tools, clearer settings, a calmer look

- **The assistant answers with the tool you chose and says so.** Pi, Claude Code, Codex and local models were
  checked end to end; every reply shows which one answered and which model it used.
- **It knows its own setup.** Ask "Are you connected to my Claude subscription?" and it answers correctly: every
  backend gets a short note about the connected accounts, the routing and the permissions (never a key or token).
- **Ask another AI from the chat** with `@claude`, `@codex`, `@pi` or `@local` (completed as you type), or "ask
  Claude …": that one message goes to that AI, in the same chat.
- **No more doubled replies, no emoji** in status lines passed through by other tools.
- **Usage rings for your cloud accounts only** (no Pi ring), with a Refresh button and "updated … ago"; old values
  are refreshed when the assistant opens (one tiny Claude request; can be turned off).
- **Settings rebuilt** in SPM Studio's style, with a few clear pages and a search; SPM Studio's own assistant
  options (literature sources) are on a page named "SPM Studio", and SPM Studio's Pi setup is under Agents › Pi.
- **Calmer panel**: a thin spinner while working, a line warning icon when a chat waits for you or failed, a small
  dot for an unread reply; a small line cross to close a tab; fewer toolbar icons; a clean model selector.
- **One assistant for SPM Studio and the assistant app**, whichever you installed first: same chats, accounts,
  settings and skills, and one engine (the one already running is used).
- The assistant's Updates page points to SPM Studio's own update check (the assistant comes with SPM Studio).
- Behind the scenes: a workflow now bundles every new the assistant release after testing it on Linux, Windows and
  macOS, and opens a pull request (or an issue when a test fails).

## 0.0.22 — 2026-11-29

### The assistant 0.4: the same assistant in SPM Studio, your browser and your iPhone

- **The assistant now runs on its own engine** (bundled and verified by hash). Agent runs belong to
  the engine, so a reply keeps going when you close the panel; after a restart, a reply that was cut off is marked
  *interrupted* with a **Resume** button.
- **New web interface, optional.** In the assistant's settings (General › Interface) you can switch the panel to
  the new interface — the same pages as the assistant app, a browser and the iPhone — with SPM Studio's colours,
  the active scan as context, Ctrl+Alt+A, and detach / re-dock. The classic look stays the default for now.
- **Your phone and a home server.** The assistant can run on a home server or a VPS and be used from SPM Studio
  and from the iPhone (add it to the home screen; notifications for approvals, finished replies and reminders).
  The step-by-step guide is in the assistant's settings (Mode & server). Nothing is opened to the internet: the
  engine listens on the computer itself and your devices reach it through Tailscale; every device is paired once.
- **Parallel work on code**: a chat that changes a git repository gets its own copy and branch; *Review changes*
  shows the diff and the test result, and Merge is possible only when the tests are green.
- **Skills**: install skills for Claude Code, Codex and Pi from a folder, a file or a GitHub address — always after
  a card that shows the files first.
- Still guaranteed: the assistant never sends an e-mail or anything else for you without your click, whichever
  device you use; usage limits are shown only as reported by the provider.
- If a future the assistant is incompatible, the assistant's place shows a clear message and SPM Studio keeps working.
- For maintainers: a script of the repository updates the bundled the assistant from a release (hash checks, tests,
  commit only when green).

## 0.0.21 — 2026-11-29

### A new AI assistant, and a calendar, a to-do list and e-mail

The assistant is now built on the **the assistant** engine. Everything the classic panel did is still there, and much
more. Your conversations and choices from the classic assistant are copied over the first time you open it (the
originals stay untouched, so going back to 0.0.x still works).

- **Docked, and detachable.** The Assistant button (or Ctrl+Alt+A) opens a panel docked in the window. One click
  (or dragging the panel out) moves it into its own window on any screen, and back — a running reply, a waiting
  question, your draft and attachments are kept. The separate "classic panel" is gone: this panel does all of it
  (voice input, attaching the active scan, files, copying the conversation, building a new analysis tool in the
  *Scripts & analysis tools* project and installing it after checks).
- **Chats and projects** with a calmer sidebar: a *Projects* header with a + button, folder icons in colours you
  choose, chat counts, rename / colour / archive / delete, and *Recent chats* with times. Several chats can work at
  the same time, side by side or in a grid.
- **Brainstorming first** (light-bulb button): refine the idea with an economical model where nothing can run, then
  let it write the final prompt and start the real work.
- **Usage at a glance**: one ring per connected account (Claude, ChatGPT / Codex, Pi, API keys), in the provider's
  colour, showing how much of the current limit window is used and when it resets — as reported by the provider;
  "limit n/a" when the provider does not say. A click shows the 5-hour and weekly windows and what was used here.
- **Full access** is now an octopus button (its tentacles reach anything). Even with full access, **nothing that
  leaves your computer happens without your click**: sending an e-mail, a push, an upload, a form — you see it and
  confirm it every time, and such actions can no longer be "always allowed".
- **All AI settings in one place**: the assistant's own settings window (gear button in the panel) has the
  providers and accounts, models and routing, permissions, voice, usage, e-mail accounts, calendar sync, the
  literature sources (Consensus and Zotero, moved from Settings › Literature — your connections are kept) and SPM
  Studio's Pi setup. SPM Studio's Settings keep one line: *AI assistant: open its settings*.
- **No cost when unused**: nothing of the assistant is loaded until you open it.

### Calendar (new)

- Day, week, month and schedule views with a small month navigator, like a web calendar. Several calendars with
  their own colour; show or hide each one.
- Create an event by clicking or dragging in the grid; move it or change its length by dragging.
- Repeating events (daily, weekly, monthly, yearly or custom, with exceptions; change "this", "this and following"
  or "all" events), time zones, location, description, colour, and several notifications per event.
- Keyboard: d / w / m / a for the views, t for today, j / k (or n / p) for next / previous, c to create, / to search.
- Import and export `.ics`, subscribe to a read-only iCal / webcal address with a refresh interval, and — if you want
  — two-way sync with Google Calendar, Microsoft 365 / Outlook or iCloud / CalDAV (passwords and tokens in your
  system keyring; a guide is in `docs/EMAIL_CALENDAR_OAUTH.md`).
- Reminders as desktop notifications while SPM Studio runs, and on start a short summary of what you missed and what
  comes next.
- The assistant can read your calendar, find free time and plan ("plan 3 hours for the report this week"), add
  reminders on its own when something matters (a card you can dismiss) and propose preparation to-dos for a meeting.
  It asks before changing or deleting an event you made (unless full access is on).

### To-do list (upgraded)

- Lists with a colour and an icon, tags, priority, a deadline with an optional time, a start date, repeat, subtasks,
  notes, and links to files, chats, e-mails and events.
- Today, Upcoming, Overdue and Completed; search, sort, filter by priority, drag and drop to reorder.
- Quick add in plain words: *call Bob friday 10am #admin !high*, *report dec 5*, *timesheet every friday*,
  *Analysis: fit the CPD* (that list).
- A task with a deadline appears in the calendar, and the two stay linked: change one and the other follows; tick
  one and both are done.
- Your list and notes were copied into the new list once; the old file is kept as it was. Notes, "keep on top",
  how done tasks look, *Erase all* (with a copy kept) and the assistant buttons (do it, plan, write a report / paper /
  slides / summary from your notes) are still there. The window also works small, like a post-it.

### E-mail (new, in the assistant)

- Connect any mailbox: Gmail, Outlook, iCloud, Yahoo, your university or work server — with an app password, or by
  signing in with Google or Microsoft using your own client id (step-by-step guide in `docs/EMAIL_CALENDAR_OAUTH.md`).
- The assistant reads, searches and summarises e-mail and drafts replies. **Sending, replying, forwarding or moving
  always shows the complete message with Edit / Send / Discard, and only your Send click releases it.**
- E-mails that ask you to fill something in (home-office days, a form, a timesheet) become a to-do with the deadline;
  a small form asks only for what is missing (the rest comes from your calendar and earlier answers), the PDF is
  filled and the reply drafted, and you see both side by side before anything is sent.
- New mail is checked in the background only while an account is connected.


### Microscope calibration: Z from monatomic steps, X/Y from the Au(111) herringbones

The calibration tool (now 1.4) keeps everything it did — the lattice X/Y calibration, the thermal drift, the
statistics and the figures — and adds two methods. Installed copies of the tool are updated automatically
(a copy you edited is kept; *Restore built-in tools* replaces it, with a backup).

- **Z calibration from monatomic steps.** On the topography channel of every open scan the tool looks for steps of
  the reference crystal (Au(111): 2.355 Å; Ag, Cu, Si(111), HOPG, h-BN, KBr, NaCl, KCl too) and fits the new Z
  constant (Nanonis *Calib. Z*). Terraces are leveled without bending the steps (one plane, one offset per terrace,
  line jumps removed on the terraces only); step profiles are taken across every edge, never crossing another step,
  and each height is fitted on the two terraces in 2-D so the herringbone corrugation averages out. Lines you draw
  across steps are used instead of the automatic profiles. A constant Z drift / creep is absorbed by the terrace
  slope, and up/down pairs measure it.
  - Results: the scan drawn exactly like the Export panel (recalibrated heights) with the numbered profiles used,
    the profiles before → after, both side by side, and a statistics figure (every profile, terrace levels, every
    scan alone vs all with bootstrap, subsets, height vs step direction, drift); JSON and CSV.
  - *Z calibration*: Automatic (when steps are found — default), Required or Off.
- **X/Y from the Au(111) herringbone reconstruction** — when there is no atomic resolution. The two families of
  corrugation lines (63.4 Å, bent by 120°; J. V. Barth et al., *Phys. Rev. B* 42, 9307 (1990)) are found
  automatically; if they are not, the tool asks you to draw around the herringbones (rectangle, or a closed line
  with Shift+click). Their spacing goes into the same fit as an atomic lattice, with the same drift treatment,
  bootstrap, leave-one-out and statistics figure; the result figure shows the scan with the herringbones used
  (terraces flattened), the period arrows before → after and the region. Accuracy ≈ 1–2 %.
  *Automatic* (default) uses the atomic lattice, and the herringbones when no lattice is found on Au(111).

### Export: see the file size before exporting

- **Export figure** shows the size of every file it will write (SVG, PDF, PNG, with the pixel size of the PNG) and
  updates it a moment after you change the page, resolution, images, formats or any panel setting. The figure is
  rendered in the background exactly as it will be exported, so the size is the real one.
- **Animated overlay (GIF)** shows the size of the GIF (and of the MP4 when ticked) while you change the duration,
  frame rate, longest side, hold, opacity or labels, so you can optimise without exporting again and again.

## 0.0.20 — 2026-11-25

### Projects and crash recovery

- **A project is a folder.** *Open project* (Ctrl+Shift+O) opens a folder: its scans are listed and everything you
  do with them is saved in one readable file in that folder, `spm-studio-project.json` — display and colour maps,
  processing steps, crops, visible channels and titles, profiles, masks, drawn lines and regions, the analysis tool
  and its settings. Scan files are never changed. A folder of scans without that file simply becomes a project.
- **New project** chooses (or creates) the folder of a new project; the scans you have open can move into it.
  *Add scans* (Ctrl+O) adds single files to the current project. (*Open* and *Dataset* did the same thing; they
  are replaced by these three buttons.)
- **Several projects at once**: each open project is a tab above the scan list. Switching tabs saves the project
  you leave and brings the other back exactly as it was — nothing is shared between them.
- **Never lose your work**: the project state is saved automatically every 15 s when something changed (in the
  background, so a slow disk never freezes the window). Scans opened without a project are kept as an *unsaved
  session*. When SPM Studio starts again — after closing it, an accidental close or a crash — the projects that were
  open are reopened at the same scan, channel and step. Settings › General › *Projects and recovery* sets the
  interval or turns the reopening off.

### Scan list

- The commands are visible pictogram buttons under the list (no more “…” menu): **copy the scans to a folder**,
  **remove the selected scans**, **clear the list**. Files on disk are never deleted.
- **Select several scans**: hold **Shift**, browse with **↑ / ↓** (each scan is shown as you go, **← / →** still
  move between its channels) and press **Enter** on every scan you want — a check mark appears. Release Shift,
  then **Delete** (or the bin button) removes them all from the list; Esc clears the selection. Ctrl+click and
  Shift+click work too. The scan shown is in bold.
- *Copy scans to a folder* copies only the selected scans when several are selected, and opens the copy as a new
  project tab.

### Smooth channel switching

- Clicking another channel (or ← / →) no longer flashes the previous channel for a moment: the new channel appears
  at once (from its tile, or from memory when you come back to it), the channel you leave keeps its picture in its
  tile, and the strip is redrawn in one go. Switching scans shows an empty frame while reading instead of the old
  scan, and scans you visited before come back instantly.

### Compare results (redesigned)

- **Compare** now answers one question: *what value did the analysis tools measure on each scan?* Pick a quantity
  on the left (grouped by tool, with the number of scans); its value on every scan is listed and **drawn**, with
  the **mean ± standard deviation** band and a summary (n, mean, std, range). Untick a row to leave it out.
- Only the latest (or preferred) run of each scan by default; *This project* or *All scans ever analysed*; index
  columns are no longer mixed in. Values with different units are never put in one chart.
- **Export table** (CSV), **Save chart** (SVG, PDF or 300 dpi PNG), **Open run folder**, **Show scan** (double-click
  a row). It stays open next to the main window. When there is nothing to compare yet, it explains how to get
  results.

### Settings

- The Settings window **opens at once**: a page is built only when you open it.
- The page list on the left is always wide enough for its entries (also with extension pages), with comfortable
  rows.
- **Every option is in exactly one place**: a new *Appearance* page holds the theme, Theme Studio, help texts,
  pop-ups and the outline of the selected channel; *General* keeps projects, scans, logs, keyboard, assistant and
  performance; tools and folders are in *Library* (with *Restore built-in tools* for scripts); updates only in
  *Updates*; the project page and licence in *About*.

### Theme Studio (now for everyone)

- The visual theme editor from the private beta is part of SPM Studio: Settings › Appearance › **Open Theme
  Studio**. Click a control in the window to restyle it (colours with transparency, fonts, borders, corners,
  padding, for each state) with a live preview, undo / redo, save your theme, share it as a package, or import an
  SVG skin. Profiles made with the beta are imported automatically.

### Windows: no more short freezes

- Several things that could block the window for a moment, mostly on Windows (virus scanner, OneDrive or network
  folders), now run in the background or only once: the check of the scripts folder for new tools (it read the
  folder every 2 s), the comparison with the saved run on every change of a tool setting (it re-hashed the tool's
  files each time), indexing large folders (thousands of messages to the window), a settings read for every help
  text shown, and the database set-up on every query.
- If the window still stops responding for more than a second, SPM Studio notes what it was doing in
  `ui_freezes.log` (Settings › General › *Slow moments* › Open report) — please attach it to a bug report.

## 0.0.19 — 2026-11-24

- New built-in themes **Studio Light** and **Studio Dark** (menu View › Theme, or Settings › Appearance): borderless
  rounded cards with tinted neighbours, pill buttons, round step badges, one orange accent. Studio Dark has a new,
  warmer and more readable palette.
- Selected (checked) buttons never turn into a black block any more: soft accent fill with an accent outline, the
  icon and text stay visible.
- Pop-ups: no more green tick / red cross icons on their buttons; message pop-ups have all four corners rounded
  and can be moved by dragging them (Settings › General › Message pop-ups to go back to the system frame).
- Windows and dialogs open large enough for their content (no cut buttons, e.g. the unit buttons of Export
  figure); the side panels and the top bar start wide enough to show everything, and can still be shrunk.
- The README / guide viewer opens at a comfortable size with a wide, centred text column.
- Scan preview: every channel tile has the same size and a centred title (the first channel too); the selected
  channel keeps its place and gets an outline (Settings › General › Selected channel outline: on/off, colour,
  thickness, corner radius). The arrows move the selection from tile to tile.
- To-do & notes: complete redesign — a compact window (like a digital post-it) to keep in a corner or on another
  screen, large title with the open count, Tasks | Notes switch, round check marks, a pin to keep it on top; its
  size and place are remembered.

## 0.0.18 — 2026-11-23

### Ergonomics

- **Scrolling scrolls the panel**: the mouse wheel over a drop-down list, number box or slider no longer changes
  its value while you scroll through a panel; a control reacts to the wheel only after you clicked into it.
- **The Logs panel starts closed.** It opens with its button, or by itself when something fails (a script
  error, a crash). Other important messages put a mark on the Logs button instead. *Settings › General ›
  Logs when a script runs* opens it at every run, as before.
- **Less text**: long grey help texts show only their first sentence; the full text is in the tooltip
  (*Settings › General › Full help texts* shows the long versions again). Shorter beta and to-do texts.
- Windows and pop-ups always fit on the screen; the profile and figure-size lists in the top bar, the sidebar
  tabs and the LaTeX / presentation template lists are never cut off.

### One design everywhere

- **New README viewer** for every README and guide: title and file name, an outline of long documents,
  headings, code blocks and tables in the app's colours, a readable text column, find-in-page (Ctrl+F).
- **Pop-ups look like the rest of the app**: the confirming button of every message box and dialog is the
  primary (accent) button.
- **Numbered steps** in round outlined badges (01, 02, 03 …), first used in Settings › Beta Tester.
- The BETA mark follows the theme instead of its own purple, and the 3D-print preview uses the theme colours
  instead of a white Matplotlib background.

### For developers

- `tools/ui_screenshots.py` and the *UI screenshots* workflow render the main windows and dialogs offscreen
  for design review.
- The application-wide ergonomics filter returns at once for unrelated events; the Windows test runners get
  90 minutes.

## 0.0.17 — 2026-11-23

### 3D print (Tools › 3D print)

- **Sharper live 3D preview**: the plate is shown on a much finer grid (about 260 points along the long side,
  no extra halving), the reliefs are sampled exactly from their own height grid, the text edges are smooth
  and the lighting follows the real scale.
- After saving a Bambu Studio 3MF, the message now reminds that Bambu Studio shows a mixed filament in one
  blended colour in the Prepare view; the gradient is computed when slicing and appears in the Preview tab.

### Maintenance

- The start-up smoke test waits for background network checks to finish before closing, so a slow network
  no longer makes it crash at exit on Linux.

## 0.0.16 — 2026-11-23

### 3D print (Tools › 3D print)

- **Colour bar = image**: new range mode *Same as the image* (default) uses the contrast range of each channel
  in SPM Studio, and the colour-bar labels follow **Fix Zero** (they start at 0 when it is on). A
  *Colour-bar labels* choice forces measured values or 0-based labels.
- **STEP files open in Bambu Studio** (and other OpenCASCADE-based slicers / CAD programs): solids are now
  written as standard B-rep faces with shared edges instead of bare faceted faces, which those programs read
  as "no geometry". Flat areas are merged into single faces and the relief uses a lighter grid in STEP
  (STL and 3MF keep the full quality).
- **Automatic colour gradient for Bambu Studio**: *Save 3MF (colour gradient)* now writes a Bambu Studio
  project with the printer, nozzle and filaments already set and **one gradient mixed filament per channel**
  (Color Mixing, Gradient mode, low colour → high colour, mixed-colour sublayers on) assigned to the scan and
  its 3D colour bar only. The gradient follows the height, so the colour bar matches the relief. Each channel
  can have its own gradient. Untick *Bambu Studio project…* for the plain 3MF.
- **Printer and nozzle** choice (all current Bambu Lab printers, 0.2 / 0.4 / 0.6 / 0.8 mm): the project uses
  Bambu's own presets for them, the plate size is checked against the bed and the thinnest lines follow the
  nozzle.
- **Text colour** (black by default) for titles, ticks, scale bar and every text, and **background colour**
  (white by default) for the plate; the live preview now shows these colours and the gradients.

## 0.0.15 — 2026-11-22

### 3D print (Tools › 3D print)

- **Much better print quality**: every text, tick and scale bar is now drawn from bold vector font outlines on a
  0.05 mm grid with vertical walls (sharp, printable letters); the relief has Draft / Standard / Fine quality
  presets (the grid can still be set by hand) and the files only keep detail where it is visible.
- **Bigger default text** (5 mm, bold) and higher labels (1 mm).
- **Centred layout**: the plate gets equal margins on all four sides, with or without a title or colour bar.
- **Several channels on one plate**: one, two side by side or stacked, three in a row or as a triangle, four
  (2 × 2 or in a row) or a custom rows × columns grid; each panel has its own channel, range and 3D colour bar.
- **Channel titles** on/off and a **main title** centred on top of the plate.
- **Fridge magnet** option: four round pockets (radius 5.1 mm, 2 mm deep by default, adjustable) under the
  corners for small magnets; the plate is thickened automatically when needed.
- **Save 3MF (colour gradient)**: one part per channel (relief + its 3D colour bar) with its own low → high
  colours, plus the plate & labels part; the gradient recipe for Bambu Studio colour mixing (Gradient mode,
  along the height) is stored inside the file and in a `.colour_gradient.txt` next to it. Each channel can get
  a different gradient. Because the gradient follows the height, the 3D colour bar and the relief show the same
  colour at the same value.
- The plate is made of separate closed solids (plate, reliefs, colour bars, labels); STEP files contain one
  solid per part. The previous single-relief engine stays available in the code.

## 0.0.14 — 2026-11-22

### Simpler to-do list

- One box at the top: type a task, press Enter. Tick it when it is done. A hint explains what to do when the list is empty.
- Click a task to add details (optional) and press **✨ Do it with the assistant**, or **Delete**. Right-click a task for the same actions; double-click to rename; drag to reorder.
- **Tasks** and **Notes** tabs (the number of open tasks is shown on the tab). **✨ Assistant ▾** does all open tasks, makes a plan, or writes a report, a paper draft or slides from your notes.
- Finished tasks: crossed out, normal or hidden. Everything is still saved automatically.

### Beta testers

- The beta service address is built in: just paste your invitation key, name the computer, press **Activate beta access** (three numbered steps). SPM Studio then looks for the private extension by itself.
- Installing a private extension now works like an update: release notes, a progress bar, **Show details** (log), then **Restart now** or **Later**.
- Everything that only beta testers have is marked with a small **BETA** badge (pages in Settings, options and tools of private extensions).

## 0.0.13 — 2026-11-21

### Guided tutorial on real KBr scans

- First start: a small welcome card offers a **10-minute guided tour** (or “La science n’attend pas !” to skip it; it does not come back by itself).
- Twelve lessons on three real KBr(001) nc-AFM scans bundled with SPM Studio (unmodified Nanonis files, checked by SHA-256): open the dataset, open a scan, Z channel and forward/backward traces, apply a profile, duplicate a profile safely, compare an up and a down scan, inspect an incomplete scan, use a tool, read the guides, meet the assistant, export a figure.
- A lesson is completed by doing the real action in SPM Studio (or by **Skip step**), never by Next alone. **Esc** ends the tour at once from anywhere.
- The tour works offline, needs no AI and changes none of your data; the scans are copied to your tutorial folder, the originals stay untouched.
- **Settings › Tutorials** and **Help**: start, resume, replay *what’s new*, reset the progress, open the KBr tutorial scans.

### Updates & Beta Tester settings

- **Settings › Updates**: current version, check for public updates, changelog, daily check on/off.
- **Settings › Beta Tester**: invited testers enter their invitation key once per computer (the same key works on several computers, 5 by default) to receive optional private extensions; see and remove their computers; sign out. Nothing changes for everyone else, and no account is ever needed to use SPM Studio.

### Extensions (for invited testers)

- SPM Studio can load optional extensions installed from Settings › Beta Tester. An extension is installed only after you confirm, and only if its signature (pinned key) and checksum are correct; it can be disabled, rolled back or uninstalled at any time without touching your data.

## 0.0.12 — 2026-11-21

### To-do list & notes, connected to the assistant

- New **To-do** button (on by default; Settings › Documents): a to-do list and free notes in their own window, like the LaTeX and presentation editors.
- Add tasks in one line (`Analysis: CPD map of scan 0024` sets the category), describe what you need in the task's details, tick them when done, drag to reorder.
- **Ask the assistant ▾**: do the selected task(s), do every open task, plan the open tasks, or write a **report / paper draft** (LaTeX editor) or a **presentation** (Slides) from your notes and finished tasks. The assistant can also read the list, add tasks, tick a task it has finished and note what it did and where the result is.
- Finished tasks: struck through, normal or hidden (in the window and in Settings › Documents).
- **Erase everything** button (with confirmation; a copy is kept).
- Everything is saved automatically in the to-do folder (`<data>/todo/todo.json`, with a backup) and is still there after closing SPM Studio, restarting or updating.

### The assistant may work everywhere in SPM Studio

- With tools on, Pi, Claude Code and Codex may read and change files in every SPM Studio folder: scripts, profiles and templates, LaTeX projects, presentations, the to-do list, and the app's own source when you ask for a change of the app. They may also run commands. Claude Code and Codex now get these folders and the permissions explicitly, so they no longer refuse.
- **Consensus and Zotero** are on by default. Consensus still needs its sign-in in Settings › Literature; Zotero is found automatically.
- A new setup (Pi wizard, Claude Code, Codex) switches this on at once; the setup window says so. After updating, the assistant asks once at your next message (the tools button in its header switches tools off at any time).
- The assistant's instructions now state its permissions clearly, and tell it what to say when tools are off.

### 3D print: STL / STEP relief with a 3D colour bar

- New tool **3D print (STL / STEP)** in Tools: any channel of the open scan (topography, current, dI/dV map, Δf …), a **Lattice measurements** result (vectors raised on the relief, a, b, γ embossed) or a **Molecule placement** result (molecules raised on the relief) becomes a printable relief.
- **3D colour bar**: a wedge from the lowest value (base) to the highest (base + relief height), with raised ticks and values; place it right, left, top, bottom or not at all.
- **Cut the range** (percentiles or values) so a single high peak does not flatten everything; values outside are printed flat. Optional smoothing, invert, title, scale bar, text and overlay heights.
- **Live 3D preview**, rotatable with the mouse; size, highest point and triangle count shown.
- Exports a watertight binary **STL** and a **STEP** (AP214 faceted solid, grid coarsened automatically to keep CAD imports fast), plus a `.print3d.json` with every parameter.

## 0.0.11 — 2026-11-20

### Delete exactly the line you select

- Click a line (or a region / point) on the scan to select it: it gets a white halo and is selected in the *Selections* list too. Press **Delete** (Suppr) to remove only that one. Before, Delete always removed the most recent line.
- The remaining lines are renumbered (L1, L2 …) in drawing order but **keep their colours**; a custom name given in *Line profiles* is kept. A new line takes a colour that is not already on the scan. The *Line profiles* window follows the deletion.
- With nothing selected, Delete removes nothing (the status bar explains how to select). *Undo last* still removes the most recent line.
- Line colours are now the same on the scan, in the live profile preview and on the exported image.

### New tool: Microscope X/Y calibration (lattice)

- Calibrates the lateral X/Y piezo constants from atomic-resolution images of a known crystal, using **every open scan**: it reads the scan angle, the slow-scan direction and the previous calibration from each file, detects the lattice with the Lattice measurements engine and fits the new constants with their uncertainties (bootstrap and leave-one-out tests).
- **Thermal drift:** the drift compensation written in each file is taken into account, one session drift is fitted with the calibration when the scans allow it (up and down scans, 0°/90°, different speeds), and every up/down pair gives an independent drift estimate that does not use the reference lattice.
- Reference crystals: KBr(001) by default (a = 6.65 Å, γ = 90°, diagonal 4.7 Å — A. Hinaut, Ph.D. thesis, Université Toulouse III, 2012), NaCl, KCl, HOPG, Au/Ag/Cu(111), Si(111)-7×7, h-BN or custom; the conventional and the primitive surface cell are both recognised.
- Results: a before → after lattice figure of the active scan (old values and arrows pale, new ones in full colour; old → new calibration in the other corner), a statistics figure, a JSON and a CSV. See the tool's README.
- Installed automatically for existing users (once; a copy you already imported is left untouched).

## 0.0.10 — 2026-11-18

### Lines with angles (polylines)

- With the **Line** tool, draw a line as usual, then hold **Shift** and click: the line continues from its last point with a new segment, in any direction. While Shift is held a dashed preview follows the mouse and shows the segment's angle and its turn from the previous segment; hold **Ctrl** as well to snap to 15° steps. Add as many segments as you need.
- Every corner can be dragged afterwards. Profiles follow the whole path (distance measured along the line, exact at the corners): live profile preview, *Line profiles* (the CSV now lists all corners), Line profile and flake-height tools, and the lines drawn on exported images.

### Multipass profile

- The **Multipass** profile reads the Nanonis Multipass configuration of the scan header: for every channel recorded in several passes it shows all of them (`[P1]`, `[P2]` …) side by side, titles them *P1 · Z*, *P2 · Z* …, and the log lists what each pass changed (bias, setpoint, Δz, playback, time per line).
- Profiles accept `"multipass": true` (see `profiles/README.md`).

### Measurement parameters on exported images

- **Export › Measurement parameters…** (for each image): write the acquisition parameters inside the image, in the corner you choose (top/bottom, left/right), with your text colour and an optional semi-transparent box. Tick what to show: scan bias, setpoint, feedback, time per line, size, date … and for Multipass scans every value of every pass — *P1 · Bias*, *P2 · Bias*, setpoint, Δz, playback offset, speed ratio … Quick choices: *Default* (the pass of that channel: bias, setpoint, Δz), *Bias of every pass*, *Bias + setpoint + Δz of every pass*. A corner shared with the scale bar moves off it. Saved in export profiles.

### One spectroscopy figure composer for every method

- The *Bias figure composer* is now the **Spectroscopy figure composer**. Choose the **Measurement type** at the top — Δf(V) KPFM / CPD, **dI/dV (STS)**, I(V), I(z) / Δf(z), or a generic X–Y spectrum — and the axes, labels, default channel, units and available fits follow.
- **dI/dV:** use the lock-in channel or a numerical derivative of the current; optional normalised (dI/dV)/(I/V), Savitzky–Golay smoothing, averaging of forward/backward sweeps and a waterfall offset. Conductance is shown in nS/pS.
- Where each spectrum was measured is marked on the scan exactly as for bias spectra; images can also show the measurement parameters in a corner.
- **New figure layout:** titles, panel letters, axis labels, colourbars, the figure title and the legend are now placed by an automatic layout and never overlap; each colourbar sits right under (or beside) its image and the page height follows the content. CPD / kink fits remain available for Δf(V).

## 0.0.9 — 2026-11-18

### Assistant in a window of its own

- **Detach** (the window button at the top of the assistant) now opens the assistant in an ordinary window of its own: move it to any screen or virtual desktop, minimise it, keep it next to the LaTeX or presentation editor — it stays where you put it and no longer follows or brings back the SPM Studio window. The same button docks it back.
- **Asking the assistant from the LaTeX or presentation editor** (Assistant button, *Ask the assistant to fix*, *Ask the assistant about this*) opens it beside the editor, without switching to the SPM Studio window; the editor stays as it was.

### LaTeX editor

- **Package button** in the toolbar (also *Menu › Add a package…*): type one or more package names (with options if needed); they are added to the preamble, and installed if they are missing on the computer.
- **Missing or outdated packages:** when a compilation stops because a package is not installed (or is too old), the Logs show **Install …** / **Update …** buttons (and *Install all*). SPM Studio installs it with MiKTeX, TeX Live's tlmgr (on Ubuntu/Debian into your own `~/texmf`, no administrator rights), or apt as a last resort, shows the output in the raw log and recompiles. *Menu › Install or update a LaTeX package…* does the same for any package.

### Fixes

- The assistant's *insert at the end* and *create a file* actions in the LaTeX editor now always edit the file you have open.
- Check for updates understands hotfix numbers such as 0.0.9.1 for future releases.

## 0.0.8 — 2026-11-17

### LaTeX editor (optional)

- **Switch it on in *Settings › Documents*:** a **LaTeX** button appears in the header. It opens a start screen — *new project from a template*, *open*, *import an Overleaf “Download source” .zip*, *import from Overleaf*, *recent* — and then the project in its own window, in the same design as the scan window.
- **Like Overleaf:** project files and outline on the left; the source in the middle (syntax colours, line numbers, completion of commands, environments, `\ref`, `\cite` and file names, automatic brackets and `\end{…}`, find/replace, comment lines); the **PDF** on the right, kept at the same page when it is rebuilt.
- **Recompile** (Ctrl+Enter) and an **Auto-compile** button that rebuilds the PDF while you type. Choose pdfLaTeX, XeLaTeX, LuaLaTeX, latexmk (BibTeX/Biber automatically) or Tectonic; build files stay in a hidden `.spm_build` folder.
- **Logs:** errors and warnings with their file and line (click to jump, red marks in the margin), the raw log, and *Ask the assistant to fix*.
- A formatting bar for sections, bold/italic, math, equations, a symbol palette (Greek, operators, arrows, `siunitx` units), lists, figures, tables, references and citations.
- Files are saved while you type (can be switched off). *Save as…* copies the project elsewhere; *Download source (.zip)* and *Download PDF*; word count.
- Uses the TeX installation of your computer (TeX Live, MacTeX, MiKTeX); *Settings › Documents* shows what was found and how to install it.

### Presentation editor (optional)

- **Switch it on in *Settings › Documents*:** a **Slides** button appears in the header (new from a template, open, import a .zip or a **PowerPoint .pptx**, recent).
- **Like PowerPoint:** slide thumbnails (drag to reorder, hide), layouts, text boxes with fonts, sizes, colours, bold/italic/underline, alignment and bullets; **pictures, animated GIFs and videos**; shapes and arrows; snapping guides, rotation, opacity, borders; speaker notes; undo/redo for everything.
- **LaTeX boxes:** *Insert › LaTeX* adds a text box in which you write LaTeX (text with `$…$` math or `\[ … \]`); it is compiled and displayed automatically while you type, at any size and colour.
- **Themes:** colours, fonts, title band, footer, slide numbers, background picture, 16:9 / 4:3 / 16:10.
- **Slide show** (F5 / Shift+F5) in full screen with fade and push transitions, videos that play on click or automatically.
- **Export** to PDF, **PowerPoint (.pptx)** (text stays editable, LaTeX boxes become sharp pictures, GIFs stay animated, videos are embedded), PNG images of every slide, or a `.zip` to share.

### From the scan window to your documents — and to Overleaf

- **Export… now asks where the figure goes:** save in a folder (as before), **insert in a LaTeX document** (copied into `figures/`, inserted at the cursor with `\includegraphics`, caption and label; an SVG is converted to a vector PDF), **add to a presentation** (new slide with a title, or the current slide), and/or **upload to Overleaf** (project and folder of your choice) — any combination at once. The choice is remembered.
- Analysis results and graphs of the Logs panel: right-click › *Send to LaTeX / presentation / Overleaf…*. Both editors have a **From SPM Studio** button.
- **Overleaf** through its Git integration: paste a Git token (kept in the system keyring) and your project addresses in *Settings › Documents*; then upload figures, import whole projects into the LaTeX editor, and push/pull your changes from the editor.

### Templates

- New Library sections **LaTeX templates** (Article, Scientific paper, Beamer talk, Report/thesis, Lab notes) and **Presentation templates** (Clean light, Graphite dark, Scientific talk with starter slides, Classic 4:3): import (a `.tex`, a LaTeX folder, an Overleaf .zip, a template .json), *New template…*, edit, duplicate, remove and export them like profiles. Each folder has a `README.md` saying how to build one.
- *Save as template…* in both editors stores the open project (figures / slides optional).

### Assistant

- The assistant now also works **in the LaTeX and presentation editors**, with every assistant and in plain chat: it reads the open document (file, cursor, compile errors; slides and their items), writes and fixes LaTeX, compiles, creates projects and presentations, adds slides, text, LaTeX boxes and notes. Every change can be undone in the editor. The editors' **Assistant** button opens it next to the window; the source's right-click menu has *Ask the assistant about this*.

SPM processing, analysis scripts, existing scans, results, profiles and settings are unchanged. The editors are off until you switch them on. PowerPoint export/import uses the new `python-pptx` dependency, installed by the update.

## 0.0.7 — 2026-11-17

### Literature sources that connect from Settings

- **Zotero works out of the box.** *Settings › Literature › Connect Zotero* finds your library on this computer and reads it directly from Zotero's database (read-only). Nothing has to be enabled in Zotero, every Zotero version works, and Zotero does not need to be running. When the Zotero app (7 or later) answers, it is used as well, so indexed PDFs are searched too. *Advanced* keeps the other ways: the Zotero app only, a data folder in an unusual place, or a zotero.org library with a read-only key.
- **Sign in to Consensus directly in Settings.** *Sign in to Consensus* opens the Consensus page in your browser; sign in with your own account (a university e-mail uses your institution's licence) and the Settings page shows *Connected*. No terminal and no assistant program is involved any more. An API key can be used instead (*Advanced*).
- **They now work with every assistant and in ordinary chat.** In 0.0.5 and 0.0.6 the sources needed an agent with tools switched on, and each agent had to be configured separately — which is why they often looked “not connected”. Now SPM Studio runs the lookup itself when the assistant asks for one, with Pi, Claude Code, Codex or a direct API chat. The chat shows a short line (“Looked up: Zotero search …”).
- **Sign-ins survive a restart on every computer.** The zotero.org key and the Consensus sign-in are kept in the system keyring, or — on computers without one — in a private file of your account, instead of being lost when SPM Studio closes.
- Clear messages when something is missing (Zotero not found, Zotero too old for its app interface, sign-in expired).

### Assistant settings

- **Two pages, like Settings.** *Quick start* shows one card per way of getting an assistant — *Set it up for me* (recommended), *I have a Claude subscription*, *I have a ChatGPT subscription*, *I already use Pi*, *I have an API key*, *No assistant* — each with its status (installed? signed in?) and the one or two buttons it needs, plus a line saying what to do next.
- A finished guided setup is saved and used at once; no extra *Save* click.
- **Advanced** keeps every expert setting: program paths, workspace, API connections and fallbacks, Fast/Smart models, the local Judge, how development tasks are confirmed.

### Updates inside the app

- **No terminal window any more.** *Install update* downloads, builds and tests the new version inside the update window, with a progress bar and the current step. **Show details** shows what the installer prints (and *Copy details* copies it).
- **Restart now or later.** When the new version is installed, choose *Restart now* (SPM Studio closes and opens the new version) or *Later* (it starts the next time you open SPM Studio).
- A failed or cancelled update leaves the current version untouched, says why, and cleans up after itself so that *Try again* works.

SPM processing and the analysis scripts are unchanged; existing scans, results, profiles and settings are kept. Updating from 0.0.6 still uses the previous update window one last time; from 0.0.7 on, updates run inside the app.

## 0.0.6 — 2026-11-16

### Windows installation

- **Fixed the Windows update smoke test failing on Unicode content:** the assistant's generated UTF-8 system context is now decoded explicitly as UTF-8, avoiding `UnicodeDecodeError` under Windows cp1252 locales (including environments based on Anaconda Python).
- **Consistent Unicode startup:** Windows staging checks now set `PYTHONUTF8=1`, and desktop/Start-menu shortcuts and the command launcher start Python in UTF-8 mode. This keeps SPM Studio's generated configuration and assistant content readable on Windows machines regardless of legacy text encoding defaults.
- **Cross-platform regression coverage:** the automated Windows test workflow also runs the application smoke test with Python UTF-8 mode disabled to prevent this issue from returning.

This is a Windows installation and reliability patch. All scientific analysis features and existing user data are unchanged.

## 0.0.5 — 2026-11-16

### Interface

- **The menu bar is gone.** *File · Scan · Selection · Analysis · View · Settings · Help* repeated the buttons of the window. Every keyboard shortcut still works. Commands that had no button are now in **Settings**, opened with the new **gear button** at the right of the top bar. A **Logs** button next to it shows and hides the Logs panel.
- **Close buttons of the Logs and Assistant panels are easy to see and to click** (18 px cross in a 28 px button, instead of a few pixels).
- **Readable progress bars.** While a script runs, a full-width bar with the current step and percentage appears right under *Run analysis*; the bar of the Logs panel is larger; the Assistant shows a full-width “working” strip.
- **Read me button** at the top of the Analysis panel: opens the `README.md` of the selected script (what it does, the method, its parameters and outputs), when the script has one.
- The Tools list no longer shows a dotted ring beside script names. The window title is **SPM Studio**.
- **Copy listed scans to a folder…** now asks where: choose the location and the name of the folder (new or existing). The proposal is still `<dataset>_scan_recap`.

### Settings window

- **General**: theme, results and figures, shortcuts, assistant, updates, tools maintenance, folders, link to the project on GitHub.
- **Library**: one place for analysis scripts, profiles, export profiles, themes, colormaps, plot styles and shortcut files. **Import** a file or a folder, **Edit** (the file is checked before it is saved), **Duplicate**, **Remove** (moved to a `removed` folder, never deleted), and **Export…** the selection as one `.zip` that a colleague installs with *Import file…*. Lists in the main window follow at once; no restart.
- **Literature**: connect **Consensus** and **Zotero** for the assistant (see below).
- **About**: version, author (maxlpld), buttons to open the project on GitHub, report a problem and read the release notes.

### Export

- **Custom figures are fully customisable**: 1 to 12 images, in a row, a triangle or a **grid with the number of columns you choose**; each image can be a channel of the open scan, a channel of **another scan of the list**, or an analysis result / plot, with its own title, unit, colourbar and scale bar.
- **Save as export profile…** stores the whole figure (page, arrangement, every image) under a name. It is in the figure list immediately and rebuilds the same figure on any scan. Export profiles are shared like everything else, from *Settings › Library*.

### Assistant

- **Consensus** ([consensus.app](https://consensus.app/)): the assistant can search the peer-reviewed literature through Consensus’ own connection, signed in with your Consensus account (a university e-mail uses your institution’s licence; a Zotero library linked inside Consensus is used by Consensus). SPM Studio never sees the password.
- **Zotero, directly**: the assistant can search your own library, read abstracts, notes and indexed PDF text — from the Zotero app on this computer (Zotero 7 or later, no account needed, nothing leaves the computer) or from zotero.org with a read-only key kept in the system keyring. It works with or without Consensus, and is strictly read-only.
- Both are off until you enable them in *Settings › Literature*. They need an agent assistant (Pi, Claude Code or Codex); a direct API connection is chat-only.
- **A guide in every folder.** The scripts folder and each customization folder (profiles, export profiles, themes, colormaps, plot styles, shortcuts) now contain a `README.md` that states exactly how its files are built, with a complete example and how to check the result. The assistant is told to read the guide of a folder before it creates or changes anything there, and to write a `README.md` for every script it builds.

### Profiles

- Only one **KPFM** profile remains. Installations that had both *KPFM* and *KPFM v7* keep the current one as *KPFM*; the previous files are saved in `profiles/.profile_backups_v005`.

SPM processing and the analysis scripts are unchanged; existing scans, results, profiles and settings are kept.

## 0.0.4 — 2026-11-16

- **Improved first-time Pi assistant setup:** the Models step now proposes Fast/Smart defaults from models listed by connected providers, prefers subscription authentication, and filters out old GPT-4 models that are incompatible with ChatGPT OAuth. Users can override all choices, keep custom choices on refresh, or restore recommendations.
- **Updated ChatGPT subscription sign-in** to match Pi's current OpenAI login flow. The setup still checks actual model access with a live test, since model listings alone do not guarantee access.
- **Prevented unfinished AI setup:** the Finish button is now disabled until Pi answers a real test successfully, making unsupported model errors clear rather than silently accepting a broken setup.
- **Fixed Git installation during Windows Pi setup:** the wizard explicitly selects the `winget` source to bypass a broken Microsoft Store source (certificate error `0x8a15005e`), with manual installation instructions if necessary.
- SPM processing, scientific analysis modules, and existing user data are unchanged. The update is installed beside previous versions.

## 0.0.3 — 2026-11-16

- **Fixed Windows installation from PowerShell.** Python detection now keeps its interpreter-information hashtable separate from the private virtual environment's `python.exe` path. This resolves the `System.Collections.Hashtable is not recognized` failure when installing with Python 3.12 or 3.13, including Anaconda Python.
- Improved cross-platform Qt GUI test shutdown cleanup on Linux, Windows and macOS, preventing native shutdown crashes after otherwise successful tests.
- Kept SPM analysis tools, the optional AI assistant and user data unchanged. An existing incomplete `0.0.2` installation does not block the new `0.0.3` installation because releases are staged in separate directories.

## 0.0.2 — 2026-11-15

- Fixed installation on macOS by selecting Vosk 0.3.44 (its macOS Universal2 wheel) while retaining Vosk 0.3.45 on other platforms.
- Prefer Python 3.12 on macOS and reject untested Python 3.14+ interpreters, preventing accidental use of Python 3.15.
- Removed obsolete private-repository instructions from the public README.
- Improved Linux GUI test stability and crash diagnostics with Xvfb, Qt XCB, and Python faulthandler. All tests remain enabled.
- Improved release CI diagnostics: allow every platform job to finish even when another platform fails, and upgrade GitHub Actions to Node 24-compatible versions.
- Updated Python package metadata to avoid deprecated license-table warnings.

## 0.0.1 — 2026-11-15

First release of SPM Studio from its GitHub repository. The application is functionally the same as the
last internal build (0.8.3): the same scientific tools and the same optional AI assistant, now from one
shared source tree for Ubuntu/Linux, Windows and macOS.

### Install and update from GitHub

- One-command install or update per OS (`get-spm-studio.sh` for Linux and macOS, `get-spm-studio.ps1` for
  Windows). Each command downloads a released version and runs that version's own installer.
- **Private repositories are supported**: the installers and the in-app *Check for updates* use your GitHub
  sign-in from the GitHub CLI (`gh auth login`) or a read-only token in `SPM_STUDIO_GITHUB_TOKEN`. No
  credential is stored in SPM Studio or in the repository.
- *Settings › Check for updates…* shows the installed and the newest version and what is new; *Install update*
  builds the new version next to the current one and switches only after its self-test passes. User data,
  settings, tools and AI accounts are never touched.
- `spm-studio --check-update` and `spm-studio --update` on every OS.

### For maintainers

- Pushing a `vX.Y.Z` tag runs the tests, then publishes a GitHub Release with these notes, one
  cross-platform source archive and `SHA256SUMS.txt`. The workflow checks that the tag matches
  `pyproject.toml` and that the update repository is configured for this GitHub repository.
- `python tools/release_tools.py set-repo OWNER/SPM-Studio` points the README, installers and update check
  at your repository. See `GITHUB_FIRST_UPLOAD.md` and `docs/RELEASING.md`.

### Note for users of the internal 0.8.x builds

Version numbers restart at 0.0.1, so an internal 0.8.x installation does not offer 0.0.1 as an update.
Run the install command from the README once; it installs 0.0.1 next to the old build, and later
versions then arrive through *Check for updates* as usual.
