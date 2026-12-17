# Colour palettes

Saved sets of colours. Every colour selector of SPM Studio shows them (graphs, text, annotations, profile lines,
masks, exports, the Figure editor, the 3D print colours, themes …): pick a colour of a palette with one click.

## The default colours of the app

Curves of plots, profile lines drawn on scans and lines and shapes drawn in the Figure editor take their colours
**in turn** from the default colours:

* the palette marked as default, when you marked one (**Palette ▸ Use this palette as the default of the app** in
  any colour selector), otherwise
* the built-in **fading** sequence: blue in five steps, each lighter than the one before, then red in five steps,
  then green, orange, purple, teal, brown and slate.

A figure preset that sets its own curve colours still wins for the figures it styles.

## The file

One palette per `.json` file in this folder:

```json
{"format": "spm-studio-palette", "version": 1, "name": "Group meeting",
 "colors": ["#1f5fbf", "#c62828", "#2e7d32", "#e06c00"]}
```

* `name`: shown in the list of every colour selector.
* `colors`: 1 to 64 colours as `#rrggbb`.

`palettes_settings.json` (written by the app) remembers which palette is the default and the colours you chose
recently; delete it to go back to the built-in fading colours.

Create, rename, import, export and delete palettes from the **Palette** button of any colour selector, or in
**Settings ▸ Library ▸ Colour palettes**. An AI asked to make a palette writes a file like the one above here.
