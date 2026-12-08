"""Stage 1 — collect new papers (no model): arXiv, OpenAlex, Crossref, journal RSS feeds, Semantic Scholar.

Only metadata and abstracts are kept. A paper is one dict (``paper()``); the same work found in several places is
merged into one item by DOI, arXiv id and normalised title, so an arXiv preprint and its journal version become one
item with both links. Every parser takes the provider's response as it comes (recorded copies in the tests).
"""
from __future__ import annotations

import datetime as dt
import html
import re
import xml.etree.ElementTree as ET

ATOM = '{http://www.w3.org/2005/Atom}'
ARXIV_NS = '{http://arxiv.org/schemas/atom}'
ARXIV_API = 'https://export.arxiv.org/api/query'
OPENALEX = 'https://api.openalex.org'
CROSSREF = 'https://api.crossref.org'
UNPAYWALL = 'https://api.unpaywall.org/v2/'
S2 = 'https://api.semanticscholar.org/graph/v1/paper/'
ARXIV_ID = re.compile(r'(\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})(v\d+)?', re.I)


def paper(**fields) -> dict:
    p = {'title': '', 'abstract': '', 'authors': [], 'venue': '', 'date': '', 'doi': '', 'arxiv': '',
         'links': {}, 'sources': [], 'oa_url': '', 'license': '', 'cited_by': 0, 'citations_by_year': {},
         'references': [], 'concepts': [], 'issn': [], 'retracted': False, 'kind': 'article', 'openalex': ''}
    p.update({k: v for k, v in fields.items() if v not in (None, '')})
    p['doi'] = norm_doi(p['doi'])
    p['arxiv'] = norm_arxiv(p['arxiv'])
    p['title'] = clean_text(p['title'])
    p['abstract'] = clean_text(p['abstract'])
    if p['doi']:
        p['links'].setdefault('doi', 'https://doi.org/' + p['doi'])
    if p['arxiv']:
        p['links'].setdefault('arxiv', 'https://arxiv.org/abs/' + p['arxiv'])
    p['id'] = key(p)
    return p


def norm_doi(doi: str) -> str:
    doi = str(doi or '').strip().lower()
    doi = re.sub(r'^(https?://(dx\.)?doi\.org/|doi:)', '', doi)
    return doi if doi.startswith('10.') else ''


def norm_arxiv(value: str) -> str:
    value = str(value or '').strip()
    value = re.sub(r'^(https?://arxiv\.org/(abs|pdf)/|arxiv:)', '', value, flags=re.I).removesuffix('.pdf')
    m = ARXIV_ID.fullmatch(value)
    return m.group(1) if m else ''


def norm_title(title: str) -> str:
    return re.sub(r'\s+', ' ', re.sub(r'[^0-9a-z]+', ' ', str(title or '').lower())).strip()


def key(p: dict) -> str:
    if p.get('doi'):
        return 'doi:' + p['doi']
    if p.get('arxiv'):
        return 'arxiv:' + p['arxiv']
    return 'title:' + norm_title(p.get('title', ''))[:120]


def clean_text(text: str) -> str:
    text = re.sub(r'<[^>]+>', ' ', html.unescape(str(text or '')))          # JATS / HTML tags in abstracts
    text = re.sub(r'^\s*(abstract|summary)[:.]?\s+', '', text, flags=re.I)
    return re.sub(r'\s+', ' ', text).strip()


# ---------------------------------------------------------------- parsers (recorded responses in the tests)
def parse_arxiv(xml_text: str) -> list[dict]:
    root = ET.fromstring(xml_text)
    out = []
    for e in root.findall(ATOM + 'entry'):
        aid = norm_arxiv((e.findtext(ATOM + 'id') or ''))
        cats = [c.get('term', '') for c in e.findall(ATOM + 'category')]
        pdf = next((link.get('href', '') for link in e.findall(ATOM + 'link') if link.get('title') == 'pdf'), '')
        journal = e.findtext(ARXIV_NS + 'journal_ref') or ''
        out.append(paper(title=e.findtext(ATOM + 'title'), abstract=e.findtext(ATOM + 'summary'),
                         authors=[clean_text(a.findtext(ATOM + 'name')) for a in e.findall(ATOM + 'author')],
                         date=(e.findtext(ATOM + 'published') or '')[:10], arxiv=aid,
                         doi=e.findtext(ARXIV_NS + 'doi') or '', venue=journal or 'arXiv', concepts=cats,
                         links={'pdf': pdf.replace('http://', 'https://')} if pdf else {}, sources=['arxiv'],
                         oa_url=pdf.replace('http://', 'https://'), license=_arxiv_license(e), kind='preprint'))
    return out


def _arxiv_license(entry) -> str:
    for link in entry.findall(ATOM + 'link'):
        if 'license' in (link.get('rel') or ''):
            return licence_name(link.get('href', ''))
    return ''


def licence_name(text: str) -> str:
    t = str(text or '').lower()
    for name, needle in (('cc-by-nc-nd', 'by-nc-nd'), ('cc-by-nc-sa', 'by-nc-sa'), ('cc-by-nc', 'by-nc'),
                         ('cc-by-nd', 'by-nd'), ('cc-by-sa', 'by-sa'), ('cc0', 'zero'), ('cc0', 'cc0'),
                         ('cc-by', 'by')):
        if needle in t and ('creativecommons' in t or t.startswith('cc')):
            return name
    return t[:40] if t else ''


def openalex_abstract(inverted: dict | None) -> str:
    if not inverted:
        return ''
    slots = {}
    for word, places in inverted.items():
        for i in places:
            slots[i] = word
    return ' '.join(slots[i] for i in sorted(slots))


def parse_openalex(data: dict) -> list[dict]:
    out = []
    for w in data.get('results', []) if isinstance(data, dict) else []:
        loc = w.get('primary_location') or {}
        src = loc.get('source') or {}
        best = w.get('best_oa_location') or {}
        arxiv = ''
        for l in w.get('locations') or []:
            if 'arxiv' in str((l.get('source') or {}).get('display_name', '')).lower():
                arxiv = norm_arxiv(l.get('landing_page_url') or l.get('pdf_url') or '')
        ids = w.get('ids') or {}
        out.append(paper(
            title=w.get('display_name') or w.get('title'), abstract=openalex_abstract(w.get('abstract_inverted_index')),
            authors=[(a.get('author') or {}).get('display_name', '') for a in w.get('authorships') or []],
            venue=src.get('display_name', ''), issn=list(src.get('issn') or []), date=w.get('publication_date', ''),
            doi=w.get('doi') or ids.get('doi', ''), arxiv=arxiv, cited_by=int(w.get('cited_by_count') or 0),
            citations_by_year={str(c['year']): c.get('cited_by_count', 0) for c in w.get('counts_by_year') or []
                               if c.get('year')},
            references=list(w.get('referenced_works') or []),
            concepts=[c.get('display_name', '') for c in (w.get('topics') or w.get('concepts') or [])][:8],
            oa_url=best.get('pdf_url') or '', license=licence_name(best.get('license') or ''),
            retracted=bool(w.get('is_retracted')), openalex=w.get('id', ''), sources=['openalex'],
            links={'landing': loc.get('landing_page_url') or ''} if loc.get('landing_page_url') else {}))
    return out


def parse_crossref(data: dict) -> list[dict]:
    msg = (data or {}).get('message') or {}
    items = msg.get('items') if 'items' in msg else [msg]
    out = []
    for it in items or []:
        if not it:
            continue
        parts = ((it.get('issued') or it.get('published') or {}).get('date-parts') or [[]])[0]
        date = '-'.join(f'{int(x):02d}' if i else str(x) for i, x in enumerate(parts)) if parts else ''
        licence = next((licence_name(l.get('URL', '')) for l in it.get('license') or []), '')
        out.append(paper(
            title=(it.get('title') or [''])[0], abstract=it.get('abstract', ''),
            authors=[' '.join(x for x in (a.get('given', ''), a.get('family', '')) if x) for a in it.get('author') or []],
            venue=(it.get('container-title') or [''])[0], issn=list(it.get('ISSN') or []), date=date,
            doi=it.get('DOI', ''), cited_by=int(it.get('is-referenced-by-count') or 0), license=licence,
            references=[norm_doi(r.get('DOI', '')) for r in it.get('reference') or [] if r.get('DOI')],
            retracted=is_retraction_notice(it), sources=['crossref']))
    return out


def is_retraction_notice(item: dict) -> bool:
    """Crossref marks retractions with ``update-to`` (on the notice) or ``updated-by`` (on the retracted work)."""
    for field in ('update-to', 'updated-by'):
        for u in item.get(field) or []:
            if str(u.get('type', '')).lower() in ('retraction', 'removal', 'withdrawal'):
                return True
    return str(item.get('type', '')).lower() == 'retraction'


def parse_unpaywall(data: dict) -> dict:
    best = (data or {}).get('best_oa_location') or {}
    return {'is_oa': bool((data or {}).get('is_oa')), 'pdf': best.get('url_for_pdf') or '',
            'landing': best.get('url') or '', 'license': licence_name(best.get('license') or ''),
            'version': best.get('version') or ''}


def parse_semantic_scholar(data: dict) -> dict:
    refs = []
    for r in (data or {}).get('references') or []:
        ext = r.get('externalIds') or {}
        refs.append(paper(title=r.get('title', ''), doi=ext.get('DOI', ''), arxiv=ext.get('ArXiv', ''),
                          date=str(r.get('year') or ''), authors=[a.get('name', '') for a in r.get('authors') or []],
                          venue=r.get('venue', ''), sources=['semantic-scholar']))
    return {'citation_count': int((data or {}).get('citationCount') or 0),
            'influential': int((data or {}).get('influentialCitationCount') or 0), 'references': refs}


def parse_rss(xml_text: str, feed: str = '') -> list[dict]:
    """RSS 2.0, RSS 1.0 (RDF, as many journals publish) and Atom."""
    root = ET.fromstring(xml_text)
    out = []
    items = [e for e in root.iter() if e.tag.split('}')[-1] in ('item', 'entry')]
    for it in items:
        get = {c.tag.split('}')[-1].lower(): (c.text or '').strip() for c in it}
        link = get.get('link', '')
        if not link:
            link = next((c.get('href', '') for c in it if c.tag.split('}')[-1] == 'link'), '')
        doi = get.get('doi') or (get.get('identifier', '') if 'doi' in get.get('identifier', '').lower() or
                                 get.get('identifier', '').startswith('10.') else '')
        if not doi:
            m = re.search(r'10\.\d{4,9}/[^\s"<>]+', link)
            doi = m.group(0) if m else ''
        date = _rss_date(get.get('pubdate') or get.get('date') or get.get('published') or get.get('updated') or '')
        authors = [a.strip() for a in re.split(r',| and ', get.get('creator') or get.get('author') or '') if a.strip()]
        out.append(paper(title=get.get('title', ''), abstract=get.get('description') or get.get('summary') or '',
                         authors=authors, date=date, doi=doi, venue=get.get('publicationname', '') or feed,
                         links={'landing': link} if link else {}, sources=['rss']))
    return out


def _rss_date(text: str) -> str:
    text = text.strip()
    if re.match(r'\d{4}-\d{2}-\d{2}', text):
        return text[:10]
    from email.utils import parsedate_to_datetime
    try:
        return parsedate_to_datetime(text).date().isoformat()
    except (TypeError, ValueError, IndexError):
        return ''


# ---------------------------------------------------------------- deduplication
def merge(a: dict, b: dict) -> dict:
    """One item for the same work: the journal version's metadata wins, links and sources add up."""
    first, second = (b, a) if (a.get('kind') == 'preprint' and b.get('kind') != 'preprint') else (a, b)
    out = dict(first)
    for k, v in second.items():
        if k in ('links',):
            out['links'] = dict(v, **first.get('links', {}))
        elif k in ('sources', 'concepts', 'issn'):
            out[k] = list(dict.fromkeys(list(first.get(k) or []) + list(v or [])))
        elif k == 'references':
            out[k] = list(dict.fromkeys(list(first.get(k) or []) + list(v or [])))
        elif k == 'retracted':
            out[k] = bool(first.get(k) or v)
        elif k == 'cited_by':
            out[k] = max(int(first.get(k) or 0), int(v or 0))
        elif not out.get(k) and v:
            out[k] = v
    if len(second.get('abstract', '')) > len(out.get('abstract', '')):
        out['abstract'] = second['abstract']
    out['doi'] = out.get('doi') or second.get('doi', '')
    out['arxiv'] = out.get('arxiv') or second.get('arxiv', '')
    if out['doi']:
        out['links'].setdefault('doi', 'https://doi.org/' + out['doi'])
    if out['arxiv']:
        out['links'].setdefault('arxiv', 'https://arxiv.org/abs/' + out['arxiv'])
    out['id'] = key(out)
    return out


def deduplicate(papers: list[dict]) -> list[dict]:
    items: list[dict] = []
    index: dict[str, int] = {}
    for p in papers:
        keys = [k for k in (('doi:' + p['doi']) if p.get('doi') else '', ('arxiv:' + p['arxiv']) if p.get('arxiv') else '',
                            ('title:' + norm_title(p.get('title', ''))) if len(norm_title(p.get('title', ''))) > 12 else '')
                if k]
        hit = next((index[k] for k in keys if k in index), None)
        if hit is None:
            items.append(dict(p))
            hit = len(items) - 1
        else:
            items[hit] = merge(items[hit], p)
        q = items[hit]
        for k in keys + [('doi:' + q['doi']) if q.get('doi') else '', ('arxiv:' + q['arxiv']) if q.get('arxiv') else '']:
            if k:
                index[k] = hit
    return items


# ---------------------------------------------------------------- collection (through net.Client)
def collect(conf: dict, profile, client, since: dt.date, log=None) -> list[dict]:
    """New papers since ``since`` from every source set in ``conf``; a failing source is logged and skipped."""
    log = log or (lambda *a: None)
    found: list[dict] = []
    queries = profile.queries() if profile is not None else []
    mail = {'mailto': conf.get('contact_email')} if conf.get('contact_email') else {}

    def guard(name, fn):
        try:
            got = fn()
            found.extend(got)
            log('source', name, len(got))
        except Exception as exc:                          # one source down never stops the edition
            log('source-error', name, str(exc)[:200])

    cats = conf.get('arxiv_categories') or []
    if cats:
        query = ' OR '.join('cat:' + c for c in cats)
        guard('arxiv', lambda: [p for p in parse_arxiv(client.get(ARXIV_API, params={
            'search_query': query, 'sortBy': 'submittedDate', 'sortOrder': 'descending',
            'max_results': min(200, conf.get('candidates_max', 300))}).text()) if (p['date'] or '9') >= since.isoformat()])
    issns = resolve_journals(conf.get('journals') or [], client, mail, log)
    if conf.get('use_openalex', True) and (issns or queries):
        filters = [f'from_publication_date:{since.isoformat()}']
        if issns:
            filters.append('primary_location.source.issn:' + '|'.join(issns[:40]))
        params = dict(mail, filter=','.join(filters), **{'per-page': 100, 'sort': 'publication_date:desc'})
        if queries and not issns:
            params['search'] = ' '.join(queries[:6])
        guard('openalex', lambda: parse_openalex(client.get_json(OPENALEX + '/works', params=params)))
    if conf.get('use_crossref', True) and issns:
        for issn in issns[:20]:
            params = dict(mail, filter=f'from-pub-date:{since.isoformat()},issn:{issn}', rows=50,
                          sort='published', order='desc')
            guard('crossref ' + issn, lambda p=params: parse_crossref(client.get_json(CROSSREF + '/works', params=p)))
    for url in conf.get('rss_feeds') or []:
        guard('rss', lambda u=url: [p for p in parse_rss(client.get(u).text(), feed='') if (p['date'] or '9') >= since.isoformat()])
    return deduplicate(found)


def resolve_journals(journals: list[str], client, mail: dict, log=None) -> list[str]:
    """ISSNs for journal settings (an ISSN as is; a name looked up in OpenAlex sources)."""
    out = []
    for j in journals:
        j = j.strip()
        if re.fullmatch(r'\d{4}-\d{3}[\dXx]', j):
            out.append(j.upper())
            continue
        try:
            data = client.get_json(OPENALEX + '/sources', params=dict(mail, search=j, **{'per-page': 1}))
            first = (data.get('results') or [{}])[0]
            if first.get('issn_l'):
                out.append(first['issn_l'])
        except Exception as exc:
            if log:
                log('source-error', 'journal ' + j, str(exc)[:200])
    return list(dict.fromkeys(out))


def enrich(papers: list[dict], client, conf: dict, log=None) -> None:
    """Semantic Scholar references and citation counts for the leading candidates (in place)."""
    if not conf.get('use_semantic_scholar', True):
        return
    fields = 'citationCount,influentialCitationCount,references.title,references.externalIds,references.year,' \
             'references.authors,references.venue'
    for p in papers:
        ident = ('DOI:' + p['doi']) if p.get('doi') else ('ARXIV:' + p['arxiv']) if p.get('arxiv') else ''
        if not ident:
            continue
        try:
            info = parse_semantic_scholar(client.get_json(S2 + ident, params={'fields': fields},
                                                          accept_errors=(404,)) or {})
        except Exception as exc:
            if log:
                log('source-error', 'semantic scholar', str(exc)[:200])
            continue
        p['cited_by'] = max(p.get('cited_by', 0), info['citation_count'])
        p['s2_references'] = info['references']


def unpaywall(doi: str, client, contact: str) -> dict:
    if not doi or not contact:
        return {}
    return parse_unpaywall(client.get_json(UNPAYWALL + doi, params={'email': contact}, accept_errors=(404,)) or {})


def crossref_retracted(doi: str, client, conf: dict) -> bool:
    """Is ``doi`` retracted? Looks at the work's ``updated-by`` and at retraction notices pointing to it."""
    if not doi:
        return False
    mail = {'mailto': conf.get('contact_email')} if conf.get('contact_email') else {}
    try:
        work = client.get_json(CROSSREF + '/works/' + doi, params=mail, accept_errors=(404,)) or {}
        if parse_crossref(work) and parse_crossref(work)[0]['retracted']:
            return True
        notices = client.get_json(CROSSREF + '/works', params=dict(mail, filter=f'updates:{doi}', rows=5)) or {}
        return any(is_retraction_notice(it) for it in (notices.get('message') or {}).get('items') or [])
    except Exception:
        return False


def find_arxiv_version(p: dict, client) -> str:
    """The arXiv id of a journal paper, by DOI then by exact (normalised) title."""
    if p.get('arxiv'):
        return p['arxiv']
    queries = []
    if p.get('doi'):
        queries.append(f'doi:"{p["doi"]}"')
    if p.get('title'):
        queries.append('ti:"' + re.sub(r'["]', '', p['title'])[:200] + '"')
    for q in queries:
        try:
            for hit in parse_arxiv(client.get(ARXIV_API, params={'search_query': q, 'max_results': 3}).text()):
                if (p.get('doi') and hit['doi'] == p['doi']) or norm_title(hit['title']) == norm_title(p['title']):
                    return hit['arxiv']
        except Exception:
            continue
    return ''
