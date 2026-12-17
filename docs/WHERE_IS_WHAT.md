# Where is what — finding your way in SPM Studio

A one-page map of the window. Every button also says what it does when you rest the mouse on it.

## The window

```
┌ Top bar ─────────────────────────────────────────────────────────────────────────────────────┐
│ Open project · New project · Import │ Profile [list] Apply │ Figure [list] Export │ Resume  │
│ Figures · Compare · Logs · AI │ Settings                                                     │
├ Left ──────────┬ Image toolbar ─────────────────────────────────────┬ Right ──────────────────┤
│ Files          │ Fit · Line · Region · Hand · Keep lines · Crop ·    │ Inspector               │
│ Tools          │ Profiles · Molecules · Back to scan                 │ Image tools             │
│ Metadata       │                                                     │ Analysis                │
│                │                  the scan                           │                         │
└────────────────┴─────────────────────────────────────────────────────┴─────────────────────────┘
```

| Where | What you do there |
|---|---|
| **Top bar · Open project / New project / Import** | Open a folder of measurements, start a project, bring in scans and data files (CSV, Excel, NumPy …). |
| **Top bar · Profile + Apply** | A *profile* is a set of processing steps and display settings (STM, AFM, KPFM …). *Apply* puts it on this scan; the arrow of *Apply* puts it on every listed scan. |
| **Top bar · Figure + Export** | *Figure* chooses the size of exported figures (single column, double column, square, your saved export profiles, and the journal profiles at the end of the list). *Export* opens the export window. |
| **Top bar · Resume** | Everything you made or changed, to open it again where you left it. |
| **Top bar · Figures** | The Figure editor: change any figure, put plots and scans on one page, export. |
| **Top bar · Compare / Logs / AI** | Compare measured values; the run output of the tools; your own AI (optional). |
| **Top bar · gear** | Settings: library of personalisation files, theme, documents, shortcuts, updates. |
| **Left · Files** | The scans of the project. |
| **Left · Tools** | The analysis tools, grouped by subject (KPFM, Lattice and calibration, Molecules …). Choosing one opens its options on the right. |
| **Left · Metadata** | Every value of the scan header, searchable. |
| **Right · Inspector** | Channel and trace, display (colour map, contrast), processing steps with their names, previews. |
| **Right · Image tools / Analysis** | Selections and measurements on the image; results of the tools. |

## Drawing and moving lines

| Do | Result |
|---|---|
| **Line**, drag | A profile line. |
| **Shift** (Maj on a French keyboard) while dragging | The line is exactly along the scan lines (0°) or exactly across them (90°). |
| **Ctrl** while dragging | The new line is exactly as long as the previous line. **Shift + Ctrl**: both. |
| **Shift**, click | Adds a segment to the line (as before). |
| **Hand**, drag a line or a region | Moves it. Drag on an empty place to select several (Ctrl or Shift adds to the selection); drag one of them to move them all. |
| **Ctrl+C / Ctrl+V**, or right-click | Copy and paste lines. Paste on another channel: the same lines there, and SPM Studio asks whether to plot them in the **same plot** or a **new plot next to it**. |
| Change channel | Each channel keeps its own lines. |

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
