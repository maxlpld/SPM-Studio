"""The research crew: five agent roles that practise on the Daily Paper and help with research work (Qt-free).

Every edition is practice for the agents, the way reading papers is practice for a researcher. The crew keeps what
it learns in the data folder (``newspaper/crew/``), never in the repository:

* **Scout** — finding sources. Learns which sources, venues and topics gave papers the reader rated relevant
  (the ranking weights) and which routes to a full text worked (open access, library, abstract only).
* **Reader** — reading a paper faithfully. Learns from the fact checker: every number, source reference, figure
  or reference the checker had to remove is a mistake not to repeat.
* **Explainer** — writing and explaining. Learns from the reader's ratings of the presentation, the quick tags
  ("too long", "too technical" …) and the writing notes condensed from the comments.
* **Synthesist** — connecting work and theorising. Keeps a research notebook: every paper read (title, DOI, the
  finding in a sentence, its terms and topics) and a glossary with the papers each term came from, so later answers
  can connect ideas and cite real sources.
* **Critic** — checking claims. Carries the checker's rules and the mistakes found so far.

The roles become skills in the engine's skill library (Claude Code, Codex and Pi get them; chat models get them as
context when a message matches), each with its base instructions plus a "What practice has taught" section that
is rewritten after every edition. Learning costs no tokens: it is counting and copying. Optionally, once a week,
one small call (the writing model of the Daily Paper, inside its budget) reflects on the week's corrections,
ratings and comments and writes short "practice notes" for the Reader and the Explainer.

Nothing here contains user data in the code: the lessons are built from the user's own editions and settings.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

NOTEBOOK_MAX = 600              # papers kept in the notebook (oldest leave first; terms keep their sources)
GLOSSARY_MAX = 1500
RECENT_MAX = 60                 # recent corrections kept as examples
REFLECT_WORDS = 250

ROLES = {
    'research-scout': {
        'title': 'Scout',
        'description': 'Research crew: find and judge sources for a research question (papers, preprints, '
                       'reviews, data), open access first, with exact citations.',
        'base': """# Scout — finding sources

Use this when the user needs sources: literature for an article or report, background on a topic, the paper
behind a claim, or what is new in a field.

1. Turn the question into two to four precise search queries (the physical system or object, the method, the
   quantity measured). Add one broader query for background and one for recent reviews.
2. Search where research lives. First the user's own sources when the research tools are there (the
   `mona-research` tools or command, see "Research sources the user connected"): their Zotero library, then
   Consensus. Then arXiv, OpenAlex, Crossref, Semantic Scholar, the journals' own pages. A preprint and its journal
   version are one work: give both links. Say which papers were already in the user's library.
3. Prefer, in this order: the open-access version, the published version, the abstract. Never pretend to have read
   a full text that was not available; say "abstract only" when that is all.
4. Judge each source before listing it: peer review or preprint, date, whether it is retracted, whether it
   actually answers the question (not only shares words with it).
5. Give every source as title, first author et al., venue, year, DOI (or arXiv id) and one line on why it matters
   here. Never invent a DOI, a title or an author: leave out what you cannot confirm.
""",
    },
    'research-reader': {
        'title': 'Reader',
        'description': 'Research crew: read a scientific paper faithfully — question, approach, results with '
                       'their numbers and units, the authors\' own limitations, where each point is in the text.',
        'base': """# Reader — reading a paper faithfully

Use this when a paper, a report or a long document must be understood or summarised.

1. Find the question, the system or sample, the method and the conditions, as the authors state them.
2. List the main results. Copy every number with its unit and uncertainty exactly as written; give where each
   result is (section name or page). A number that is not in the text must not appear in your summary.
3. Limitations: only those the authors state. If they state none, say so; your own doubts go under a separate
   heading ("my comment").
4. Figures: say which figure carries the main result and what to look at in it.
5. Keep three things apart: what the paper says, what it cites, and what you think.
""",
    },
    'research-explainer': {
        'title': 'Explainer',
        'description': 'Research crew: explain and write clearly for a researcher in a neighbouring field — '
                       'articles, reports, summaries, introductions, answers to "how does this work".',
        'base': """# Explainer — writing and explaining

Use this when the user wants something explained, written or rewritten: a section of an article, a report, a
summary, an e-mail about results, an answer to "how does this work".

1. Start with the finding or the answer, not with "This paper" or "In this section".
2. Write for a researcher in a neighbouring field: define every abbreviation once, prefer short sentences and
   concrete words (the material, the instrument, the temperature) over general ones.
3. Explain the mechanism, not only the result: why it happens, what would change it.
4. Keep the authors' claims and numbers exactly; mark your own commentary as such.
5. Match the length and level asked for. When unsure, shorter and clearer wins.
""",
    },
    'research-synthesist': {
        'title': 'Synthesist',
        'description': 'Research crew: connect several papers, compare results, build an argument or a theory '
                       'and say where the evidence stops; uses the research notebook of papers read.',
        'base': """# Synthesist — connecting work and theorising

Use this when the user wants several sources brought together: a literature review, the state of a field, a
comparison of results, an argument for an article, a hypothesis or a model to explain observations.

1. Look in the research notebook (references/notebook.md) first: papers already read, with their findings and
   DOIs, and the glossary of terms with the papers they come from.
2. Group the sources by what they claim, not by when they appeared. Show where they agree, where they disagree,
   and what explains the difference (sample, method, conditions).
3. Build the argument step by step; every step names its source. Mark clearly what is established, what is
   likely and what is your hypothesis.
4. A theory must say what it predicts and what would prove it wrong.
5. End with the open questions and the one or two papers worth reading next.
""",
    },
    'research-critic': {
        'title': 'Critic',
        'description': 'Research crew: check a text against its sources — numbers, units, citations, '
                       'claims beyond the evidence — before it is sent, submitted or printed.',
        'base': """# Critic — checking claims

Use this before a text leaves the user's hands (an article, a report, a summary, a slide), or when asked whether
something is right.

1. Every number: is it in the source, with the same unit and precision? Flag the ones that are not.
2. Every citation: does the cited work exist, and does it say what the text claims? Flag invented or misattributed
   citations.
3. Every claim: is it supported by the evidence given, or does it go beyond it (a correlation stated as a cause,
   one sample stated as general)?
4. Limitations: are the authors' own limitations kept? Is commentary separated from results?
5. Report the problems as a short list (where, what, how to fix), most serious first. Do not rewrite the text
   unless asked.
""",
    },
}
CHECK_LESSONS = {
    'number': 'A number that is not in the source was written (or a unit or precision changed). Copy numbers with '
              'their units exactly as the source gives them; when unsure, leave the number out.',
    'source_ref': 'A result pointed to a place that is not in the source. Give the section name or page exactly as '
                  'marked in the source text.',
    'key_figure': 'The key figure did not exist in the captions given. Only name a figure whose caption you have.',
    'read_next': 'A "read next" work was not in the paper\'s references or today\'s candidates. Only suggest works '
                 'you were given, copied exactly.',
}
STYLE_LESSONS = {
    'shorter': 'Readers found presentations too long: say it in fewer, shorter sentences.',
    'simpler': 'Readers found presentations too technical: define terms and explain the mechanism in plain words.',
    'figure': 'Figure explanations were unclear: say which panel to look at and what the axes and the change mean.',
}
REFLECT_PROMPT = """You coach two research assistants: a Reader (reads scientific papers faithfully) and an
Explainer (explains them clearly to a researcher in a neighbouring field). Below is what happened in their recent
practice: mistakes the fact checker removed, the reader's ratings and tags, and the reader's comments.

Write practice notes for them: short imperative bullet points, first "Reader:" then "Explainer:", about what to do
differently and what to keep doing. Do not mention specific papers. At most 250 words.

{facts}

Practice notes:"""


def folder(root: Path) -> Path:
    from .settings import folder as paper_folder
    out = paper_folder(root) / 'crew'
    out.mkdir(parents=True, exist_ok=True)
    return out


def _words(text: str) -> str:
    return re.sub(r'\s+', ' ', str(text or '')).strip()


def _long(field) -> str:
    if isinstance(field, dict):
        return _words(field.get('long') or field.get('short') or '')
    return _words(field)


def _short(field) -> str:
    if isinstance(field, dict):
        return _words(field.get('short') or field.get('long') or '')
    return _words(field)


def _styles(feedback) -> dict:
    """The quick tags counted by style (shorter, simpler, figure)."""
    from .feedback import TAGS
    out: dict[str, int] = {}
    for tag, n in feedback.style_tags().items():
        style = TAGS.get(tag, {}).get('style')
        if style:
            out[style] = out.get(style, 0) + int(n)
    return out


class Crew:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.dir = folder(root)
        self.state_path = self.dir / 'crew.json'
        self.notebook_path = self.dir / 'notebook.json'
        self.reflection_path = self.dir / 'practice-notes.md'
        self._lock = threading.RLock()

    # ---------------------------------------------------------------- storage
    def _read(self, path: Path, default):
        try:
            data = json.loads(path.read_text(encoding='utf8'))
            return data if isinstance(data, type(default)) else default
        except (OSError, ValueError):
            return default

    def _write(self, path: Path, data):
        from ..agents.security import atomic_json
        atomic_json(path, data)

    def state(self) -> dict:
        s = self._read(self.state_path, {})
        s.setdefault('editions', 0)
        s.setdefault('papers', 0)
        s.setdefault('checks', {})
        s.setdefault('recent', [])
        s.setdefault('access', {})
        s.setdefault('learned_editions', [])
        return s

    def notebook(self) -> dict:
        nb = self._read(self.notebook_path, {})
        nb.setdefault('papers', [])
        nb.setdefault('glossary', {})
        return nb

    def practice_notes(self) -> str:
        try:
            return self.reflection_path.read_text(encoding='utf8')
        except OSError:
            return ''

    # ---------------------------------------------------------------- learning (no model)
    def learn(self, edition: dict) -> bool:
        """Take one finished edition as practice. Each edition is learned once. True when something was learned."""
        eid = str(edition.get('id') or '')
        articles = [a for a in edition.get('articles') or [] if isinstance(a, dict)]
        with self._lock:
            s = self.state()
            if not eid or eid in s['learned_editions'] or not articles:
                return False
            nb = self.notebook()
            known = {p.get('id') for p in nb['papers']}
            for a in articles:
                access = str(a.get('access') or ('abstract' if a.get('abstract_only') else 'unknown'))
                s['access'][access] = int(s['access'].get(access, 0)) + 1
                for c in a.get('checks') or []:
                    kind = str(c.get('check') or 'other')
                    s['checks'][kind] = int(s['checks'].get(kind, 0)) + 1
                    s['recent'].append({'edition': eid, 'check': kind, 'field': str(c.get('field', ''))[:60],
                                        'removed': _words(c.get('removed', ''))[:240]})
                text = a.get('text') or {}
                if a.get('id') in known:
                    continue
                s['papers'] += 1
                terms = []
                for g in text.get('glossary') or []:
                    term = _words(g.get('term', ''))[:120]
                    if not term:
                        continue
                    terms.append(term)
                    entry = nb['glossary'].setdefault(term.lower(), {'term': term, 'definition': '', 'papers': []})
                    if not entry['definition']:
                        entry['definition'] = _short(g)[:400]
                    if a.get('id') not in entry['papers']:
                        entry['papers'] = (entry['papers'] + [a.get('id')])[-12:]
                nb['papers'].append({
                    'id': a.get('id'), 'date': str(edition.get('date') or edition.get('ready') or '')[:10],
                    'title': _words(a.get('title', ''))[:300], 'authors': list(a.get('authors') or [])[:3],
                    'venue': _words(a.get('venue', ''))[:160], 'year': str(a.get('date') or '')[:4],
                    'doi': a.get('doi') or '', 'arxiv': a.get('arxiv') or '',
                    'finding': _short(text.get('tldr')) or _words(a.get('abstract', ''))[:300],
                    'basis': 'abstract only' if a.get('abstract_only') or not text else 'full text',
                    'terms': terms[:12], 'topics': [str(c) for c in (a.get('concepts') or [])[:6]]})
            s['recent'] = s['recent'][-RECENT_MAX:]
            nb['papers'] = nb['papers'][-NOTEBOOK_MAX:]
            if len(nb['glossary']) > GLOSSARY_MAX:
                keep = sorted(nb['glossary'].items(), key=lambda kv: len(kv[1]['papers']), reverse=True)[:GLOSSARY_MAX]
                nb['glossary'] = dict(keep)
            s['editions'] += 1
            s['learned_editions'] = (s['learned_editions'] + [eid])[-400:]
            s['updated'] = time.time()
            self._write(self.notebook_path, nb)
            self._write(self.state_path, s)
            return True

    # ---------------------------------------------------------------- lessons (what practice has taught)
    def lessons(self, role: str, feedback=None) -> list[str]:
        s = self.state()
        out: list[str] = []
        if role == 'research-scout':
            weights = feedback.weights() if feedback is not None else {}
            for dim, label in (('source', 'Sources'), ('venue', 'Venues'), ('topic', 'Topics')):
                w = weights.get(dim) or {}
                good = [k for k, v in sorted(w.items(), key=lambda kv: -kv[1]) if v >= 0.1][:6]
                bad = [k for k, v in sorted(w.items(), key=lambda kv: kv[1]) if v <= -0.1][:6]
                if good:
                    out.append(f'{label} that gave papers the reader rated relevant: ' + ', '.join(good) + '.')
                if bad:
                    out.append(f'{label} the reader found not relevant: ' + ', '.join(bad) + '.')
            total = sum(s['access'].values())
            if total:
                parts = ', '.join(f'{k} {round(100 * v / total)} %' for k, v in
                                  sorted(s['access'].items(), key=lambda kv: -kv[1]))
                out.append(f'Full texts reached over {total} papers: {parts}. Look for the open-access version '
                           'first; say "abstract only" when nothing else was available.')
        elif role in ('research-reader', 'research-critic'):
            total = sum(s['checks'].values())
            if s['papers']:
                out.append(f"Practice so far: {s['papers']} paper(s) in {s['editions']} edition(s); the fact checker "
                           f'removed {total} statement(s).')
            for kind, n in sorted(s['checks'].items(), key=lambda kv: -kv[1]):
                if kind in CHECK_LESSONS:
                    out.append(f'({n}x) ' + CHECK_LESSONS[kind])
            examples = [r for r in s['recent'] if r.get('check') == 'number' and r.get('removed')][-3:]
            for r in examples:
                out.append(f'Example of a removed statement: "{r["removed"][:160]}"')
        elif role == 'research-explainer':
            if feedback is not None:
                ratings = feedback.ratings()
                q = [r['quality'] for r in ratings if r.get('quality')]
                if q:
                    out.append(f'The reader rated the presentation {sum(q) / len(q):.1f} / 5 on average over {len(q)} '
                               'article(s).')
                for style, n in sorted(_styles(feedback).items(), key=lambda kv: -kv[1]):
                    if style in STYLE_LESSONS and n:
                        out.append(f'({n}x) ' + STYLE_LESSONS[style])
                notes = feedback.notes().strip()
                if notes:
                    out.append('Writing notes from the reader\'s comments:\n' + notes[:2000])
        elif role == 'research-synthesist':
            nb = self.notebook()
            if nb['papers']:
                out.append(f"The notebook holds {len(nb['papers'])} paper(s) and {len(nb['glossary'])} term(s): "
                           'see references/notebook.md and references/glossary.md.')
                topics: dict[str, int] = {}
                for p in nb['papers']:
                    for t in p.get('topics') or []:
                        topics[t] = topics.get(t, 0) + 1
                top = [t for t, _n in sorted(topics.items(), key=lambda kv: -kv[1])[:10]]
                if top:
                    out.append('Topics read most often: ' + ', '.join(top) + '.')
        notes = self.practice_notes().strip()
        if notes and role in ('research-reader', 'research-explainer'):
            out.append('Practice notes (weekly reflection):\n' + notes[:2000])
        return out

    def writer_notes(self) -> str:
        """For the Daily Paper's own writing prompt: what the Reader learned from the checker (kept short)."""
        s = self.state()
        lines = [CHECK_LESSONS[k] for k, n in sorted(s['checks'].items(), key=lambda kv: -kv[1])
                 if k in CHECK_LESSONS and n][:3]
        notes = self.practice_notes().strip()
        if notes:
            lines.append(notes[:1200])
        return '\n'.join('- ' + l if not l.startswith('-') else l for l in lines)

    # ---------------------------------------------------------------- the skills
    def notebook_markdown(self, limit: int = 300) -> str:
        nb = self.notebook()
        lines = ['# Research notebook', '',
                 'Papers read in the Daily Paper, newest first. "finding" is the checked one-sentence summary; '
                 '"abstract only" means the full text was not read.', '']
        for p in reversed(nb['papers'][-limit:]):
            ident = f"DOI {p['doi']}" if p.get('doi') else (f"arXiv {p['arxiv']}" if p.get('arxiv') else '')
            who = (p['authors'][0] + ' et al.') if p.get('authors') else ''
            lines.append(f"- **{p['title']}** — {', '.join(x for x in (who, p.get('venue', ''), p.get('year', '')) if x)}"
                         + (f' — {ident}' if ident else '') + f" ({p.get('basis', '')}, read {p.get('date', '')})")
            if p.get('finding'):
                lines.append(f"  - finding: {p['finding']}")
            if p.get('terms'):
                lines.append('  - terms: ' + ', '.join(p['terms']))
        return '\n'.join(lines) + '\n'

    def glossary_markdown(self) -> str:
        nb = self.notebook()
        titles = {p['id']: p['title'] for p in nb['papers']}
        lines = ['# Glossary', '', 'Terms met in the papers read, with the papers they come from.', '']
        for _k, g in sorted(nb['glossary'].items()):
            src = '; '.join(titles[i][:80] for i in g.get('papers', []) if i in titles)
            lines.append(f"- **{g['term']}**: {g.get('definition', '')}" + (f' (from: {src})' if src else ''))
        return '\n'.join(lines) + '\n'

    def skills(self, feedback=None) -> dict:
        """{name: {'description', 'files': {relative path: text}}} — the crew as skills."""
        out = {}
        for name, role in ROLES.items():
            lessons = self.lessons(name, feedback)
            body = role['base'].rstrip() + '\n\n## What practice has taught\n\n'
            body += ('\n'.join('- ' + l for l in lessons) if lessons else
                     '- Nothing yet: the Daily Paper has not given this role any practice.') + '\n'
            front = f'---\nname: {name}\ndescription: {role["description"]}\n---\n\n'
            files = {'SKILL.md': front + body}
            if name == 'research-synthesist':
                files['references/notebook.md'] = self.notebook_markdown()
                files['references/glossary.md'] = self.glossary_markdown()
            out[name] = {'description': role['description'], 'files': files, 'title': role['title']}
        return out

    def summary(self, feedback=None) -> dict:
        s = self.state()
        nb = self.notebook()
        roles = [{'name': n, 'title': r['title'], 'description': r['description'],
                  'lessons': self.lessons(n, feedback)} for n, r in ROLES.items()]
        return {'editions': s['editions'], 'papers': s['papers'], 'checks': s['checks'], 'access': s['access'],
                'notebook': len(nb['papers']), 'glossary': len(nb['glossary']), 'roles': roles,
                'practice_notes': self.practice_notes(), 'reflected': s.get('reflected', 0)}

    # ---------------------------------------------------------------- weekly reflection (one small call)
    def reflection_due(self, conf: dict, now: float | None = None) -> bool:
        if not conf.get('crew_reflection', True):
            return False
        s = self.state()
        now = now or time.time()
        if s['editions'] < 3:
            return False
        return now - float(s.get('reflected') or 0) >= float(conf.get('crew_reflect_days') or 7) * 86400

    def reflect(self, call, feedback=None) -> str:
        """``call(prompt) -> (text, usage)``."""
        s = self.state()
        facts = []
        for kind, n in sorted(s['checks'].items(), key=lambda kv: -kv[1]):
            facts.append(f'- fact checker removed {n} statement(s) of kind "{kind}"')
        for r in s['recent'][-12:]:
            facts.append(f'- removed ({r["check"]}): {r["removed"][:200]}')
        if feedback is not None:
            q = [r['quality'] for r in feedback.ratings() if r.get('quality')]
            if q:
                facts.append(f'- presentation rating: {sum(q) / len(q):.1f} / 5 over {len(q)} article(s)')
            for tag, n in feedback.style_tags().items():
                if n:
                    facts.append(f'- tag "{tag}" given {n} time(s)')
            for c in feedback.comments()[-20:]:
                facts.append('- comment: ' + _words(c.get('text', ''))[:300])
        if not facts:
            return self.practice_notes()
        text, _usage = call(REFLECT_PROMPT.format(facts='\n'.join(facts)))
        words = _words(text).split(' ')
        notes = str(text).strip()
        if len(words) > REFLECT_WORDS * 1.3:
            notes = ' '.join(words[:int(REFLECT_WORDS * 1.3)])
        with self._lock:
            self.reflection_path.write_text(notes + '\n', encoding='utf8')
            s = self.state()
            s['reflected'] = time.time()
            self._write(self.state_path, s)
        return notes

    def set_practice_notes(self, text: str) -> str:
        with self._lock:
            self.reflection_path.write_text(str(text or '').strip()[:4000] + '\n', encoding='utf8')
        return self.practice_notes()

    def forget(self):
        """Start the practice again (the notebook, the counts and the practice notes; nothing else)."""
        with self._lock:
            for p in (self.state_path, self.notebook_path, self.reflection_path):
                try:
                    p.unlink()
                except OSError:
                    pass
