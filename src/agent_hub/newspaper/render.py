"""Stage 8 — the edition as HTML (the app's private copy, the print version) and as a print PDF.

Layout: masthead (date, edition number, reading time) → front page (each article: title, why it was chosen, slot
badge New / Background / Exploration) → the articles (title, authors, venue, date, DOI / arXiv links, open-access or
library badge, "Based on the abstract only" when so; TL;DR, The question, What they did, Main results, Key figure,
Why it matters to you [commentary], Limits, Glossary, Read next) → Sources → the tokens and cost used.

The print PDF is rendered from HTML with a print stylesheet (A4 or Letter, body text never below 10 pt, figures
sized to the column) by WeasyPrint when installed (``pip install "agent-hub[newspaper]"``), else by headless
Chromium through Playwright. ``fit_pages`` keeps it within the page limit: short versions, then smaller figures,
then no glossary, then without the exploration article, then without the background article — rendering and
counting the pages after each step.
"""
from __future__ import annotations

import base64
import html
import re
from pathlib import Path

MIN_PT = 10.0
SECTION_TITLES = (('tldr', 'TL;DR'), ('question', 'The question'), ('approach', 'What they did'))


def esc(text) -> str:
    return html.escape(str(text or ''), quote=True)


def _link(url: str, label: str) -> str:
    if not re.match(r'^https?://', str(url or '')):
        return esc(label)
    return f'<a href="{esc(url)}">{esc(label)}</a>'


CSS = """
:root { --ink:#1f1d1a; --muted:#6b665d; --rule:#d9d4c9; --accent:#8a5a2b; }
body { font-family: Georgia, 'Times New Roman', serif; color: var(--ink); margin: 0 auto; max-width: 46rem;
  padding: 1.2rem; line-height: 1.45; font-size: {body}pt; }
.masthead { text-align: center; border-bottom: 3px double var(--ink); padding-bottom: .4rem; margin-bottom: .8rem; }
.masthead h1 { font-size: 2.1em; margin: 0; letter-spacing: .04em; }
.masthead .meta { color: var(--muted); font-size: .9em; }
.front li { margin: .3rem 0; } .front .why { color: var(--muted); }
.badge { display: inline-block; font: 600 .72em/1.6 system-ui, sans-serif; border: 1px solid var(--rule);
  border-radius: 999px; padding: 0 .55em; margin-right: .3em; color: var(--accent); }
article { border-top: 1px solid var(--rule); margin-top: 1rem; padding-top: .6rem; }
article h2 { font-size: 1.35em; margin: .2rem 0; }
.byline { color: var(--muted); font-size: .9em; }
h3 { font: 600 .95em system-ui, sans-serif; margin: .7rem 0 .2rem; text-transform: uppercase; letter-spacing: .04em; }
.commentary { border-left: 3px solid var(--accent); padding-left: .6rem; }
.commentary .label { font: italic .85em system-ui, sans-serif; color: var(--accent); }
.ref { color: var(--muted); font-size: .85em; } .flag { color: #a33; font-size: .85em; }
figure { margin: .4rem 0; } figure img { max-width: {fig}%; height: auto; display: block; }
figcaption { font-size: .9em; color: var(--muted); }
.sources li { font-size: .9em; margin: .2rem 0; } footer { color: var(--muted); font-size: .85em; margin-top: 1rem; }
a { color: inherit; }
@media print {
  @page { size: {paper}; margin: 14mm 13mm; }
  body { max-width: none; padding: 0; font-size: {body}pt; }
  article { break-inside: auto; } h2, h3 { break-after: avoid; } figure { break-inside: avoid; }
  a { text-decoration: none; }
}
"""


def _text(item, version) -> str:
    return esc((item or {}).get(version) or (item or {}).get('long') or '')


def article_html(a: dict, version: str, private: bool, figure_scale: int = 100, glossary: bool = True,
                 image_data: bytes | None = None) -> str:
    t = a.get('text') or {}
    badges = [f'<span class="badge">{esc(a.get("slot_label") or "New")}</span>']
    if a.get('access') == 'open-access':
        badges.append('<span class="badge">Open access</span>')
    elif a.get('access') == 'library':
        badges.append('<span class="badge">Library</span>')
    if a.get('abstract_only'):
        badges.append('<span class="badge">Based on the abstract only</span>')
    links = []
    if a.get('doi'):
        links.append(_link('https://doi.org/' + a['doi'], 'DOI ' + a['doi']))
    if a.get('arxiv'):
        links.append(_link('https://arxiv.org/abs/' + a['arxiv'], 'arXiv:' + a['arxiv']))
    authors = ', '.join((a.get('authors') or [])[:8]) + (' et al.' if len(a.get('authors') or []) > 8 else '')
    parts = [f'<article id="a-{esc(a["id"])}">', ''.join(badges), f'<h2>{esc(a.get("title"))}</h2>',
             f'<div class="byline">{esc(authors)} · {esc(a.get("venue"))} · {esc(a.get("date"))}'
             + (' · ' + ' · '.join(links) if links else '') + '</div>']
    if a.get('slot') == 'background' and a.get('helps'):
        parts.append(f'<p class="why">Background: helps to understand <em>{esc(a["helps"])}</em></p>')
    if not t:
        parts.append(f'<h3>Abstract</h3><p>{esc(a.get("abstract") or "No abstract available.")}</p>')
    for key, title in SECTION_TITLES:
        if t.get(key) and (t[key].get(version) or t[key].get('long')):
            parts.append(f'<h3>{title}</h3><p>{_text(t[key], version)}</p>')
    if t.get('results'):
        items = ''.join(f'<li>{_text(r, version)} <span class="ref">({esc(r.get("source_ref"))})</span>'
                        + (f' <span class="flag">{esc(r["flag"])}</span>' if r.get('flag') else '') + '</li>'
                        for r in t['results'])
        parts.append(f'<h3>Main results</h3><ul>{items}</ul>')
    fig = a.get('figure')
    if t.get('key_figure') or fig:
        img = ''
        if image_data and fig and (private or fig.get('image_allowed')):
            img = f'<img alt="Figure {esc(fig.get("index"))}" src="data:image/png;base64,{base64.b64encode(image_data).decode()}">'
        caption = f'Figure {esc(fig.get("index"))} (original caption): {esc(fig.get("caption"))}' if fig else ''
        explain = f'<p>{_text(t.get("key_figure"), version)}</p>' if t.get('key_figure') else ''
        parts.append(f'<h3>Key figure</h3>{explain}<figure style="--fig:{figure_scale}">{img}'
                     f'<figcaption>{caption}{" — " + esc(a.get("title")) if caption else ""}</figcaption></figure>')
    if t.get('why_it_matters'):
        title = 'Why this could matter to you' if a.get('slot') == 'exploration' else 'Why it matters to you'
        parts.append(f'<div class="commentary"><h3>{title}</h3><div class="label">Commentary: the assistant\'s own '
                     f'reasoning, not a claim of the paper</div><p>{_text(t["why_it_matters"], version)}</p></div>')
    if t.get('limitations'):
        parts.append('<h3>Limits (as stated by the authors)</h3><ul>' +
                     ''.join(f'<li>{_text(x, version)}</li>' for x in t['limitations']) + '</ul>')
    if glossary and t.get('glossary'):
        parts.append('<h3>Glossary</h3><dl>' + ''.join(f'<dt><b>{esc(x.get("term"))}</b></dt><dd>{_text(x, version)}</dd>'
                                                       for x in t['glossary']) + '</dl>')
    if t.get('read_next'):
        parts.append('<h3>Read next</h3><ul>' + ''.join(
            f'<li>{_link("https://doi.org/" + x["doi"], x.get("title")) if x.get("doi") else esc(x.get("title"))}'
            f' — {_text(x, version)}</li>' for x in t['read_next']) + '</ul>')
    parts.append('</article>')
    return '\n'.join(parts)


def html_edition(edition: dict, private: bool = True, print_mode: bool = False, paper: str = 'A4',
                 body_pt: float = 10.5, figure_scale: int = 100, glossary: bool = True,
                 versions: dict | None = None, images: dict | None = None, drop: tuple = ()) -> str:
    body_pt = max(MIN_PT, float(body_pt))
    versions = versions or {}
    images = images or {}
    arts = [a for a in edition.get('articles') or [] if a.get('slot') not in drop]
    css = CSS.replace('{body}', f'{body_pt:g}').replace('{fig}', str(int(figure_scale))) \
        .replace('{paper}', 'A4' if paper == 'A4' else 'letter')
    front = ''.join(f'<li><span class="badge">{esc(a.get("slot_label"))}</span> <a href="#a-{esc(a["id"])}">'
                    f'{esc(a.get("title"))}</a><br><span class="why">{esc(a.get("reason"))}</span></li>' for a in arts)
    body = '\n'.join(article_html(a, versions.get(a['id'], a.get('version') or 'long'), private, figure_scale,
                                  glossary, images.get(a['id'])) for a in arts)
    sources = ''.join(
        f'<li>{esc(s.get("title"))}' + (f' — {esc(", ".join(s.get("authors") or []))}' if s.get('authors') else '')
        + (f' · DOI {_link("https://doi.org/" + s["doi"], s["doi"])}' if s.get('doi') else '')
        + (f' · {_link("https://arxiv.org/abs/" + s["arxiv"], "arXiv:" + s["arxiv"])}' if s.get('arxiv') else '')
        + (f' · {_link(s["fulltext"], "full text used")}' if s.get('fulltext') else '') + '</li>'
        for s in edition.get('sources') or [])
    u = edition.get('usage') or {}
    cost = f" · cost {'≈' if u.get('estimated') else ''}{u['cost_usd']:.4f} USD" if u.get('cost_usd') is not None else ''
    footer = (f"Tokens used: {int(u.get('input_tokens') or 0):,} in, {int(u.get('output_tokens') or 0):,} out{cost}."
              + (f" Written by {esc(', '.join(u.get('writers') or []))}." if u.get('writers') else ''))
    minutes = edition.get('reading_minutes') or ''
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>The Daily Paper — '
            f'{esc(edition.get("date"))}</title><style>{css}</style></head><body>'
            f'<header class="masthead"><h1>The Daily Paper</h1><div class="meta">{esc(edition.get("date"))} · Edition '
            f'{esc(edition.get("number"))} · about {esc(minutes)} min of reading</div></header>'
            f'<section class="front"><h3>Today</h3><ul>{front}</ul></section>{body}'
            f'<section class="sources"><h3>Sources</h3><ol>{sources}</ol></section><footer>{footer}</footer>'
            '</body></html>')


# ---------------------------------------------------------------- PDF
def renderer_name() -> str:
    """'weasyprint', 'chromium' or '' (what this computer can use to make the print PDF)."""
    try:
        import weasyprint  # noqa: F401
        return 'weasyprint'
    except Exception:
        pass
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
    except Exception:
        return ''
    return 'chromium'


def render_pdf(html_text: str, paper: str = 'A4') -> bytes:
    name = renderer_name()
    if name == 'weasyprint':
        import weasyprint
        return weasyprint.HTML(string=html_text).write_pdf()
    if name == 'chromium':
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                page = browser.new_page()
                page.set_content(html_text, wait_until='load')
                return page.pdf(format='A4' if paper == 'A4' else 'Letter', print_background=False,
                                prefer_css_page_size=True)
            finally:
                browser.close()
    raise RuntimeError('No PDF renderer: install WeasyPrint (pip install "agent-hub[newspaper]") or Playwright '
                       'with Chromium.')


def count_pages(pdf: bytes) -> int:
    try:
        from pypdf import PdfReader
        import io
        return len(PdfReader(io.BytesIO(pdf)).pages)
    except Exception:
        return len(re.findall(rb'/Type\s*/Page(?!s)', pdf))


STEPS = ('short versions', 'smaller figures', 'no glossary', 'without the exploration article',
         'without the background article')


def fit_pages(edition: dict, conf: dict, render=None, count=None, images: dict | None = None) -> tuple[bytes, dict]:
    """The print PDF within ``max_pages``: (pdf, {'pages', 'steps', 'body_pt'}). Body text stays at 10 pt or more.
    ``render(html, paper) -> pdf`` and ``count(pdf) -> pages`` can be replaced (tests)."""
    render = render or render_pdf
    count = count or count_pages
    limit = int(conf.get('max_pages') or 2)
    paper = conf.get('paper', 'A4')
    opts = {'versions': {}, 'figure_scale': 100, 'glossary': True, 'drop': ()}
    steps: list[str] = []

    def make():
        text = html_edition(edition, private=True, print_mode=True, paper=paper, body_pt=MIN_PT + 0.5,
                            figure_scale=opts['figure_scale'], glossary=opts['glossary'], versions=opts['versions'],
                            images=images, drop=opts['drop'])
        pdf = render(text, paper)
        return pdf, count(pdf)
    pdf, pages = make()
    plan = [
        ('short versions', lambda: opts['versions'].update({a['id']: 'short' for a in edition.get('articles') or []})),
        ('smaller figures', lambda: opts.update(figure_scale=55)),
        ('no glossary', lambda: opts.update(glossary=False)),
        ('without the exploration article', lambda: opts.update(drop=tuple(opts['drop']) + ('exploration',))),
        ('without the background article', lambda: opts.update(drop=tuple(opts['drop']) + ('background',))),
    ]
    for name, apply in plan:
        if pages <= limit:
            break
        apply()
        steps.append(name)
        pdf, pages = make()
    return pdf, {'pages': pages, 'steps': steps, 'body_pt': MIN_PT + 0.5, 'within_limit': pages <= limit}


def save_html(edition: dict, folder: Path, images: dict | None = None) -> Path:
    path = Path(folder) / 'edition.html'
    path.write_text(html_edition(edition, private=True, images=images), encoding='utf8')
    return path
