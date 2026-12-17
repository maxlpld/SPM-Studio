# Where is what — finding your way in SPM Studio

A one-page map of the window. Every button also says what it does when you rest the mouse on it.

## The window

Buttons show icons only; rest the mouse on one to read its name. The window has no system title bar: drag the top
bar to move it, double-click it to maximise, use the three buttons at its right end to minimise, maximise or close,
and drag any edge to resize. Every other window works the same way.

```
┌ Top bar ─────────────────────────────────────────────────────────────────────────────────────┐
│ Open project · New project · Import        Export · Resume · Figures · Compare · Logs · AI · │
│                                            Settings · minimise · maximise · close            │
├ Left ──────────┬ Image toolbar ─────────────────────────────────────┬ Right ──────────────────┤
│ Files          │ [Profile ✓] · Fit · Crop          Back to scan      │ Inspector               │
│ Tools          │                                                     │ Image tools             │
│ Metadata       │                  the scan                           │ Analysis                │
└────────────────┴─────────────────────────────────────────────────────┴─────────────────────────┘
```

| Where | What you do there |
|---|---|
| **Top bar · Open project / New project / Import** | Open a folder of measurements, start a project, bring in scans and data files (CSV, Excel, NumPy …). |
| **Image toolbar · Profile ✓** | A *profile* is a set of processing steps and display settings (STM, AFM, KPFM …). Choose it in the list; the green tick applies it to this scan; its arrow applies it to every listed scan. |
| **Top bar · Export** | Opens the export window, where the export profile is chosen (page sizes, your saved profiles, the journal profiles). |
| **Top bar · Resume** | Everything you made or changed, to open it again where you left it. |
| **Top bar · Figures** | The Figure editor: change any figure, put plots and scans on one page, export. |
| **Top bar · Compare / Logs / AI** | Compare measured values; the run output of the tools; your own AI (optional). |
| **Top bar · gear** | Settings: library of personalisation files, theme, documents, shortcuts, updates. |
| **Left · Files** | The scans of the project. |
| **Left · Tools** | The analysis tools, grouped by subject (KPFM, Lattice and calibration, Molecules …). Choosing one opens its options on the right. |
| **Left · Metadata** | Every value of the scan header, searchable. |
| **Right · Inspector** | Channel and trace, display (colour map, contrast), processing steps with their names, previews. |
| **Right · Image tools** | The tools that act on the image, each a drawn icon: Move, Hand, Region, **Profiles** (draw lines; their plot is here and follows every line live, with all its options), **Molecules** (place molecules; its settings appear here), measurements, levelling, masks … |
| **Right · Analysis** | Settings and results of the analysis tool chosen in *Tools*. |

## Drawing and moving lines

Choose **Profiles** in *Image tools*, then draw on the scan. Every new line is added (select one and press Delete
to remove it).

| Do | Result |
|---|---|
| Drag | A profile line; the plot follows it while you draw. |
| **Shift** (Maj on a French keyboard) while dragging | The line is exactly along the scan lines (0°) or exactly across them (90°). |
| **Ctrl** while dragging | The new line is exactly as long as the previous line. **Shift + Ctrl**: both. |
| **Shift**, click | Adds a segment to the line. |
| **Hand** (Image tools), drag a line or a region | Moves it. Drag on an empty place to select several (Ctrl or Shift adds to the selection); drag one of them to move them all. |
| **Ctrl+C / Ctrl+V**, or right-click | Copy and paste lines, wherever the keyboard focus is (not in a text field). Paste on another channel: the same lines there, and SPM Studio asks whether to plot them in the **same plot** or a **new plot next to it**. |
| Change channel | Each channel keeps its own lines; the lines of the other channels stay on screen, dashed, with their channel's name. |

## Colours

Every colour button opens the same colour selector: your **palettes**, the **recent colours** and a full colour
picker. In its *Palette* menu: create a palette, add the current colour, **use a palette as the default**, import
and export palettes (`.json` files, guide in `customization/color_palettes/README.md`).

The default palette colours new curves, profile lines and drawn shapes in turn. Without a palette of your own, the
first five are blue, each lighter than the one before, then red, green, orange … the same way.

## Exporting a figure

**Export** opens one window: the settings on the left, a **live preview** on the right.

* **Journal** — ACS, Nature, Science, Beilstein, Wiley or Small: column widths, text sizes, panel letters and
  resolution from the journal's own rules, with a line that says whether the page still follows them.
* **Preview** — drag a scale bar, a colour bar, the scan parameters, a title, a panel letter or a whole image to
  place it. Double-click one to change its font. *Put moved elements back* undoes the moves.
* **Spacing and text** — space between images and after a colour bar (− / + or type the value); font, size,
  colour, bold, italic, underline of each kind of text (scale bars included).
* **Measurement parameters…** of an image — which values, or your own text; font, size, box (see-through, solid,
  none); **Save the parameters as their own file…** gives a PNG, SVG or PDF for a slide.
* **Save as export profile…** keeps all of it (page, images, spacing, moved elements, fonts, journal) under a name.

## Where SPM Studio writes files

Exports and tool results go into the folder you work in (the project folder, else the scan's). Everything kept only
to recover or trace your work goes into its **`backup/`** folder, sorted: `backup/project`, `backup/scan`,
`backup/graph`, `backup/table`, `backup/export`. You never need to open it; deleting it loses only the history.

## Signing in to an AI

*AI › Connect* signs in through your browser; no terminal window opens. Claude and ChatGPT use their own sign-in
page; Gemini, Mistral, GitHub Models, OpenRouter, DeepSeek, xAI and Groq open their key page, where you create a
key and paste it once. Keys are kept in the system keyring (else a private file of your account), never in settings files.
