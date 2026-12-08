"""Stage 7 — faithfulness checks, local, no tokens. A failing statement is removed or flagged, never kept silently.

* Every number (with its unit) in the generated text must occur in the extracted source text (spacing, minus signs,
  ``×10^`` / ``x 10-`` / ``e`` forms and thousands separators normalised). A statement with a number that is not in
  the source is removed and logged.
* Every ``results[].source_ref`` must point to an existing section or page; a bad one is flagged.
* ``read_next`` items must exist in the paper's reference list or in today's candidates; invented ones are dropped.
* Retraction check through Crossref happens before a paper is chosen (``sources.crossref_retracted``).
* Figures: the original caption is always shown with the citation; the image is embedded only when the licence
  allows it (CC-BY family, CC0) or in the private copy of the edition — never in the public feed.
"""
from __future__ import annotations

import re

from .sources import norm_doi, norm_title

NUMBER = re.compile(r'(?<![\w.])[-−–]?\d+(?:[.,]\d+)*(?:\s*(?:×|x|\*)\s*10\s*\^?\s*[-−–]?\d+|[eE][-−+]?\d+)?')
OPEN_LICENCES = ('cc-by', 'cc0', 'cc-by-sa', 'public-domain')


def normalise_numbers(text: str) -> set[str]:
    """Canonical forms of every number in ``text``."""
    t = str(text or '').replace('−', '-').replace('–', '-').replace(' ', ' ').replace(' ', ' ')
    t = re.sub(r'(\d)\s+(\d{3})(?!\d)', r'\1\2', t)                # 12 500 → 12500
    out = set()
    for m in NUMBER.finditer(t):
        out.add(canon(m.group(0)))
    return {x for x in out if x}


def canon(raw: str) -> str:
    s = raw.replace('−', '-').replace('–', '-').replace(' ', '')
    m = re.fullmatch(r'(-?[\d.,]+)(?:(?:×|x|\*)10\^?(-?\d+)|[eE]([-+]?\d+))?', s)
    if not m:
        return ''
    mant = m.group(1)
    if re.fullmatch(r'-?\d{1,3}(,\d{3})+(\.\d+)?', mant):          # 12,500.5
        mant = mant.replace(',', '')
    else:
        mant = mant.replace(',', '.')                              # 0,5 (European decimal comma)
    exp = m.group(2) or m.group(3)
    try:
        value = float(mant) * (10 ** int(exp)) if exp else float(mant)
    except (ValueError, OverflowError):
        return ''
    return f'{value:.6g}'


def numbers_ok(statement: str, source_numbers: set[str]) -> list[str]:
    """Numbers of ``statement`` not found in the source (small counting words like 'two' are not numbers)."""
    missing = []
    for n in normalise_numbers(statement):
        if n in source_numbers:
            continue
        missing.append(n)
    return missing


def _texts(art: dict):
    """(path, dict holding long/short) for every text of an article."""
    for name in ('tldr', 'question', 'approach', 'why_it_matters'):
        if art.get(name):
            yield name, art[name]
    if art.get('key_figure'):
        yield 'key_figure', art['key_figure']
    for name in ('results', 'limitations', 'glossary', 'read_next'):
        for i, item in enumerate(art.get(name) or []):
            yield f'{name}[{i}]', item


def check(art: dict, source_text: str, valid_refs: set[str], references: list[dict], candidates: list[dict],
          figures: list[dict] | None = None) -> tuple[dict, list[dict]]:
    """The checked article and the log of what was removed or flagged."""
    log = []
    src_numbers = normalise_numbers(source_text)
    out = {k: v for k, v in art.items()}
    # numbers: list items with a foreign number are removed; a single text field loses the sentences with it
    for name in ('results', 'limitations', 'glossary'):
        kept = []
        for i, item in enumerate(out.get(name) or []):
            bad = numbers_ok(item['long'] + ' ' + item['short'], src_numbers)
            if bad:
                log.append({'check': 'number', 'field': f'{name}[{i}]', 'removed': item['long'][:300], 'numbers': bad})
                continue
            kept.append(item)
        out[name] = kept
    for name in ('tldr', 'question', 'approach', 'why_it_matters', 'key_figure'):
        item = out.get(name)
        if not item:
            continue
        fixed = dict(item)
        for version in ('long', 'short'):
            sentences = re.split(r'(?<=[.!?])\s+', item[version])
            good = []
            for s in sentences:
                bad = numbers_ok(s, src_numbers)
                if bad:
                    log.append({'check': 'number', 'field': f'{name}.{version}', 'removed': s[:300], 'numbers': bad})
                else:
                    good.append(s)
            fixed[version] = ' '.join(good).strip()
        if not fixed['long'] and not fixed['short']:
            out[name] = None if name in ('key_figure', 'why_it_matters') else {'long': '', 'short': ''}
        else:
            fixed['long'] = fixed['long'] or fixed['short']
            fixed['short'] = fixed['short'] or fixed['long']
            out[name] = fixed
    # source references
    refs = {r.lower() for r in valid_refs}
    for i, r in enumerate(out.get('results') or []):
        ref = (r.get('source_ref') or '').strip()
        norm = re.sub(r'^(section|sec\.)\s*', '', ref.lower()).strip()
        page = re.search(r'p(?:age|\.)?\s*(\d+)', norm)
        ok = bool(norm) and (norm in refs or (page and f'p. {page.group(1)}' in refs) or
                             any(norm.startswith(x) for x in refs if len(x) > 3))
        if not ok:
            r['flag'] = 'source reference not found in the paper'
            log.append({'check': 'source_ref', 'field': f'results[{i}]', 'flagged': ref or '(none)'})
    # read next: only from the reference list or today's candidates
    known_dois = {norm_doi(x.get('doi', '')) for x in list(references) + list(candidates)} - {''}
    known_titles = {norm_title(x.get('title') or x.get('text', '')) for x in list(references) + list(candidates)}
    ref_texts = ' '.join(norm_title(x.get('text', '')) for x in references)
    kept = []
    for i, item in enumerate(out.get('read_next') or []):
        doi = norm_doi(item.get('doi', ''))
        title = norm_title(item.get('title', ''))
        if (doi and doi in known_dois) or (title and (title in known_titles or (len(title) > 20 and title in ref_texts))):
            kept.append(item)
        else:
            log.append({'check': 'read_next', 'field': f'read_next[{i}]', 'removed': item.get('title', '')[:200]})
    out['read_next'] = kept
    # key figure must exist among the extracted captions
    kf = out.get('key_figure')
    if kf and figures is not None and not any(f['index'] == kf.get('figure_index') for f in figures):
        log.append({'check': 'key_figure', 'field': 'key_figure', 'removed': f"figure {kf.get('figure_index')}"})
        out['key_figure'] = None
    return out, log


def image_allowed(licence: str, private: bool) -> bool:
    """A figure image may be embedded in the private copy, or anywhere else only under an open licence. The
    public RSS feed never embeds images (see ``feed``)."""
    if private:
        return True
    lic = str(licence or '').lower()
    return any(lic == x or lic.startswith(x + '-') and 'nd' not in lic and 'nc' not in lic for x in OPEN_LICENCES)
