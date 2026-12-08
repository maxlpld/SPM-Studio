"""Stage 5 — a legal full text for each chosen paper, read locally.

Order for each paper (only the papers chosen for the edition, never the candidates):

1. An open-access copy: the arXiv version (also found by DOI and title for a journal paper), Unpaywall (needs the
   contact e-mail), OpenAlex ``best_oa_location``, the publisher's OA PDF. Always tried first, also for papers the
   library would give.
2. Institutional access (off by default): the user's EZproxy-style prefix with a session cookie kept in the keyring
   or vault (or, as a fallback, a username and password kept there too). At most ``library_daily_max`` papers a day
   (never more than 10), one request at a time with pauses. An expired session sends one "Library sign-in needed"
   notification and stops: no login loop.
3. Neither: the article is written from the abstract and metadata, labelled "Based on the abstract only", with a
   "Get full text" button (tries 2. now, or takes a PDF the user drops).

The text is extracted locally (PyMuPDF, else pypdf): sections, pages, figure captions; ``condense`` keeps the
abstract, the end of the introduction, results / discussion, the conclusion and every caption, within a token cap.
"""
from __future__ import annotations

import datetime as dt
import io
import re
import urllib.parse

from . import sources

HEADING = re.compile(r'^\s*(?:(?:\d{1,2}|[IVX]{1,4})[.)]?\s+)?(abstract|introduction|background|results?|'
                     r'results and discussion|discussion|conclusions?|summary|methods?|materials and methods|'
                     r'experimental(?: section| methods| details)?|outlook|acknowledg(?:e)?ments?|references|'
                     r'bibliography|supplementary information)\s*$', re.I)
CAPTION = re.compile(r'^\s*(fig(?:ure)?\.?\s*(\d+)[a-z]?[.:|]?)\s*(.*)', re.I)
DOI = re.compile(r'10\.\d{4,9}/[^\s"<>,;]+[^\s"<>,;.)]')
KEEP_SECTIONS = ('results', 'results and discussion', 'discussion', 'conclusion', 'conclusions', 'summary',
                 'outlook')


class LibrarySignIn(RuntimeError):
    """The library session is missing or expired: the user must sign in again (no automatic retries)."""


def is_pdf(data: bytes) -> bool:
    return bool(data) and data[:5] == b'%PDF-'


# ---------------------------------------------------------------- open access
def open_access_urls(p: dict, client, conf: dict) -> list[tuple[str, str, str]]:
    """(url, kind, licence) candidates, best first."""
    out = []
    arxiv = p.get('arxiv') or ''
    if not arxiv:
        try:
            arxiv = sources.find_arxiv_version(p, client)
        except Exception:
            arxiv = ''
        if arxiv:
            p['arxiv'] = arxiv
            p.setdefault('links', {})['arxiv'] = 'https://arxiv.org/abs/' + arxiv
    if arxiv:
        out.append((f'https://arxiv.org/pdf/{arxiv}', 'arxiv', p.get('license') if p.get('kind') == 'preprint' else ''))
    if p.get('doi') and conf.get('contact_email'):
        try:
            u = sources.unpaywall(p['doi'], client, conf['contact_email'])
        except Exception:
            u = {}
        if u.get('pdf'):
            out.append((u['pdf'], 'unpaywall', u.get('license', '')))
    if p.get('oa_url'):
        out.append((p['oa_url'], 'openalex', p.get('license', '')))
    seen, unique = set(), []
    for item in out:
        if item[0] not in seen:
            seen.add(item[0])
            unique.append(item)
    return unique


def fetch_open_access(p: dict, client, conf: dict) -> dict | None:
    for url, kind, licence in open_access_urls(p, client, conf):
        try:
            r = client.get(url, timeout=60)
        except Exception:
            continue
        if is_pdf(r.body):
            return {'pdf': r.body, 'via': 'open-access', 'source': kind, 'url': url, 'license': licence or ''}
    return None


# ---------------------------------------------------------------- institutional access
class Library:
    """Institutional access through an EZproxy-style prefix. ``fetch`` is called only for chosen papers."""

    def __init__(self, conf: dict, store, client, notify=lambda *a, **k: None, secrets=None):
        from . import settings
        self.conf, self.store, self.client, self.notify = conf, store, client, notify
        self.secrets = secrets or settings
        host = urllib.parse.urlsplit(conf.get('library_proxy') or '').netloc
        if host:
            client.intervals.setdefault(host, 6.0)              # one request at a time, with pauses

    @property
    def enabled(self) -> bool:
        return bool(self.conf.get('library_enabled') and self.conf.get('library_proxy'))

    def remaining(self, day: str) -> int:
        from .settings import LIBRARY_HARD_MAX
        cap = min(LIBRARY_HARD_MAX, int(self.conf.get('library_daily_max') or 0))
        return max(0, cap - self.store.library_count(day))

    def proxied(self, url: str) -> str:
        return (self.conf.get('library_proxy') or '') + urllib.parse.quote(url, safe=':/')

    def _session_expired(self, reason: str):
        state = self.store.state()
        today = dt.date.today().isoformat()
        if state.get('library_notice_day') != today:              # one notification a day, never a loop
            self.store.update_state(library_notice_day=today, library_session='expired')
            self.notify('newspaper', 'Library sign-in needed',
                        'Sign in to your library again to get full texts.', action='library-signin')
        raise LibrarySignIn(reason)

    def _cookie(self) -> str:
        cookie = self.secrets.secret_get('library_session')
        if cookie:
            return cookie
        if self.conf.get('library_signin') == 'password' and self.secrets.secret_get('library_password'):
            return self._password_login()
        self._session_expired('no library session')
        return ''

    def _password_login(self) -> str:
        """One login attempt with the stored username and password; a failure is not retried today."""
        state = self.store.state()
        today = dt.date.today().isoformat()
        if state.get('library_login_failed') == today:
            self._session_expired('the library login failed today')
        parts = urllib.parse.urlsplit(self.conf['library_proxy'])
        login = f'{parts.scheme}://{parts.netloc}/login'
        body = urllib.parse.urlencode({'user': self.conf.get('library_username', ''),
                                       'pass': self.secrets.secret_get('library_password')}).encode()
        try:
            r = self.client.post(login, data=body, headers={'Content-Type': 'application/x-www-form-urlencoded'},
                                 accept_errors=(302, 401, 403))
        except Exception:
            r = None
        cookie = ''
        if r is not None:
            cookie = '; '.join(c.split(';', 1)[0] for k, c in r.headers.items() if k == 'set-cookie')
        if not cookie:
            self.store.update_state(library_login_failed=today)
            self._session_expired('the library login failed')
        self.secrets.secret_set('library_session', cookie)
        return cookie

    def fetch(self, p: dict, day: str | None = None) -> dict | None:
        if not self.enabled:
            return None
        day = day or dt.date.today().isoformat()
        if self.remaining(day) <= 0:
            return None
        target = (p.get('links') or {}).get('doi') or (p.get('links') or {}).get('landing')
        if not target:
            return None
        cookie = self._cookie()
        self.store.library_add(day)
        try:
            r = self.client.get(self.proxied(target), headers={'Cookie': cookie}, timeout=90,
                                accept_errors=(401, 403))
        except Exception:
            return None
        if r.status in (401, 403) or (not is_pdf(r.body) and b'login' in r.body[:4000].lower()):
            self.secrets.secret_set('library_session', '')
            self._session_expired('the library session expired')
        if is_pdf(r.body):
            self.store.update_state(library_session='ok')
            return {'pdf': r.body, 'via': 'library', 'source': 'library', 'url': target, 'license': ''}
        m = re.search(rb'href="([^"]+\.pdf[^"]*)"', r.body)    # a landing page with a PDF link
        if m and self.remaining(day) > 0:
            link = urllib.parse.urljoin(r.url, m.group(1).decode('utf8', 'replace'))
            self.store.library_add(day)
            r2 = self.client.get(link, headers={'Cookie': cookie}, timeout=90, accept_errors=(401, 403))
            if is_pdf(r2.body):
                return {'pdf': r2.body, 'via': 'library', 'source': 'library', 'url': target, 'license': ''}
        return None


def get_full_text(p: dict, client, conf: dict, library: Library | None, day: str | None = None) -> dict | None:
    """Open access first, then the library (only for a chosen paper)."""
    found = fetch_open_access(p, client, conf)
    if found is None and library is not None and library.enabled:
        found = library.fetch(p, day)
    return found


# ---------------------------------------------------------------- extraction (local)
def extract(pdf: bytes) -> dict:
    """{'pages': [text], 'sections': [{'title', 'page'}], 'figures': [{'index', 'caption', 'page'}],
    'references': [{'doi', 'text'}]}"""
    return analyse(_pages(pdf))


def analyse(pages: list[str]) -> dict:
    """Sections, figure captions and references of a text given page by page (see ``extract``)."""
    sections, figures = [], []
    for pi, text in enumerate(pages, start=1):
        lines = text.splitlines()
        for li, line in enumerate(lines):
            m = HEADING.match(line)
            if m and len(line) < 60:
                sections.append({'title': m.group(1).strip().lower(), 'page': pi, 'line': li})
            c = CAPTION.match(line)
            if c and len(line) > 12:
                caption = ' '.join([c.group(3)] + [l.strip() for l in lines[li + 1:li + 6]
                                                   if l.strip() and not HEADING.match(l) and not CAPTION.match(l)])
                idx = int(c.group(2))
                if not any(f['index'] == idx for f in figures):
                    figures.append({'index': idx, 'caption': re.sub(r'\s+', ' ', caption).strip()[:1200], 'page': pi})
    refs = []
    ref_start = next((s for s in sections if s['title'] in ('references', 'bibliography')), None)
    if ref_start:
        first = pages[ref_start['page'] - 1].splitlines()[ref_start['line'] + 1:]
        tail = '\n'.join(['\n'.join(first)] + pages[ref_start['page']:])
        for entry in re.split(r'\n(?=\s*\[?\d{1,3}[\].)]\s)', tail):
            entry = re.sub(r'\s+', ' ', entry).strip()
            if len(entry) > 20:
                m = DOI.search(entry)
                refs.append({'doi': sources.norm_doi(m.group(0)) if m else '', 'text': entry[:400]})
    return {'pages': pages, 'sections': sections, 'figures': sorted(figures, key=lambda f: f['index']),
            'references': refs}


def _pages(pdf: bytes) -> list[str]:
    try:
        import fitz                                  # PyMuPDF (pip install agent-hub[newspaper])
        with fitz.open(stream=pdf, filetype='pdf') as doc:
            return [page.get_text() for page in doc]
    except ImportError:
        pass
    try:
        from pypdf import PdfReader
        return [page.extract_text() or '' for page in PdfReader(io.BytesIO(pdf)).pages]
    except ImportError:
        raise RuntimeError('reading PDFs needs PyMuPDF or pypdf: pip install "agent-hub[newspaper]"') from None


def figure_image(pdf: bytes, page: int) -> bytes | None:
    """The largest image on ``page`` as PNG (PyMuPDF only); None when there is none or no PyMuPDF."""
    try:
        import fitz
    except ImportError:
        return None
    try:
        with fitz.open(stream=pdf, filetype='pdf') as doc:
            pg = doc[page - 1]
            best = max(pg.get_images(full=True), key=lambda im: im[2] * im[3], default=None)
            if best is None:
                return None
            pix = fitz.Pixmap(doc, best[0])
            if pix.n - pix.alpha >= 4:
                pix = fitz.Pixmap(fitz.csRGB, pix)
            return pix.tobytes('png')
    except Exception:
        return None


def condense(info: dict, abstract: str, token_cap: int = 8000) -> str:
    """Abstract + end of the introduction + results / discussion + conclusion + every caption, with page and
    section markers (``[p. 3, Results]``) the writer cites, cut to about ``token_cap`` tokens (4 characters each)."""
    pages = info.get('pages') or []
    marks = sorted(info.get('sections') or [], key=lambda s: (s['page'], s['line']))
    chunks: list[tuple[str, str, int]] = []           # (section, text, page)
    for i, s in enumerate(marks):
        nxt = marks[i + 1] if i + 1 < len(marks) else None
        parts = []
        for pg in range(s['page'], (nxt['page'] if nxt else len(pages)) + 1):
            lines = pages[pg - 1].splitlines()
            start = s['line'] + 1 if pg == s['page'] else 0
            end = nxt['line'] if (nxt and pg == nxt['page']) else len(lines)
            text = ' '.join(lines[start:end]).strip()
            if text:
                parts.append((text, pg))
        for text, pg in parts:
            chunks.append((s['title'], text, pg))
    budget = token_cap * 4
    out = [f'[Abstract] {abstract.strip()}'] if abstract else []
    intro = [c for c in chunks if c[0] in ('introduction', 'background')]
    if intro:
        sec, text, pg = intro[-1]
        out.append(f'[p. {pg}, Introduction (end)] {text[-1500:]}')
    for sec, text, pg in chunks:
        if sec in KEEP_SECTIONS:
            out.append(f'[p. {pg}, {sec.title()}] {text}')
    if not marks and pages:                            # no headings found: the text as it comes, page by page
        out += [f'[p. {i}] {" ".join(t.split())}' for i, t in enumerate(pages, start=1)]
    captions = [f"[p. {f['page']}, Figure {f['index']}] {f['caption']}" for f in info.get('figures') or []]
    cap_text = '\n'.join(captions)
    body = '\n'.join(out)
    room = max(0, budget - len(cap_text) - 1)
    if len(body) > room:
        body = body[:room].rsplit(' ', 1)[0] + ' …'
    return (body + ('\n' + cap_text if cap_text else '')).strip()


def valid_refs(info: dict) -> set[str]:
    """Section names and page numbers a ``source_ref`` may point to."""
    out = {f"p. {i}" for i in range(1, len(info.get('pages') or []) + 1)}
    out |= {s['title'] for s in info.get('sections') or []}
    out |= {'abstract'}
    return out
