# Figures to Overleaf, and document templates

SPM Studio sends exported figures straight into your Overleaf projects, and keeps your LaTeX and presentation
templates with the rest of your personalisation.

## Overleaf

Overleaf has no upload interface for other programs, but every Overleaf project is a Git repository.
SPM Studio uses that **Git integration**:

1. On Overleaf: *Account Settings › Git integration › Generate token* (needs an Overleaf plan with Git
   integration — many universities provide Overleaf Professional/Commons — or Overleaf Server Pro).
2. In SPM Studio: *Settings › Documents › Overleaf* — paste the token (**Save**; it is kept in the system
   keyring, or a private file of your account), set the server if your institution runs its own Overleaf,
   and **Add project…** with the project address from the browser
   (`https://www.overleaf.com/project/…`). **Test connection** checks both.
3. Git must be installed (https://git-scm.com).

Then *Export…* (and right-click › *Send to Overleaf…* on results and graphs) offers **Upload to Overleaf**:
choose the project and a folder (it is created when needed). A figure exported only as SVG is also uploaded as a
vector PDF, which LaTeX can include.

## Templates

LaTeX templates live in `<customization>/latex_templates`, presentation templates in
`<customization>/presentation_templates`; each folder has a `README.md` that explains how to build one.
SPM Studio ships *Article*, *Scientific paper (two columns)*, *Beamer talk*, *Report / thesis*, *Lab notes*,
and the presentation themes *Clean light*, *Graphite dark*, *Scientific talk* (with starter slides) and
*Classic 4:3*. **Settings › Library** imports (a `.tex`, a LaTeX folder, an Overleaf `.zip`, a template
`.json`), creates (*New template…*), edits, duplicates, removes and exports them as one `.zip`, like every
other customization.
