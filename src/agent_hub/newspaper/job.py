"""The Daily Paper service: the schedule, the whole pipeline, article actions, printing and retention.

``Newspaper(root, hooks)`` is used by the engine (``engine.background.Ticker`` calls ``tick()`` every 30 s and
the API calls the actions) and by the native window when no engine runs. ``hooks`` connects it to its host:

* ``backends()`` — the models ``scheduler.detect_backends()`` found; ``ai_conf()`` — the local judge settings;
* ``limits(group)`` — a usage ring (for the subscription usage guard); ``api_key(backend)``;
* ``record_usage(row)`` — adds the tokens to the usage figures as "Daily Paper";
* ``notify(kind, title, text, **data)`` and ``publish(event, **payload)`` (``newspaper.progress``,
  ``newspaper.ready``, ``newspaper.print``);
* ``client(contact)`` — the HTTP client (tests give recorded fixtures); ``now()`` — the clock;
* ``create_chat(title, summary, context)`` — "Discuss in chat"; ``chat_texts(projects)`` — for suggestions.

Schedule: once a day at the set time (server's local time) on the chosen days. If the engine was down at that
time, it runs once at the next start the same day (catch-up). The day is recorded when the run *starts*, so an
edition is never prepared twice for the same day by the schedule (``Prepare an edition now`` can add another).
"""
from __future__ import annotations

import datetime as dt
import threading
import time
import traceback
from pathlib import Path

from . import crew as crewmod
from . import edition as ed
from . import feedback as fb
from . import fulltext, net, printing, profile as prof, rank, render, settings, sources, store as st, verify, write

STAGES = ('collect', 'rank', 'shortlist', 'slots', 'fulltext', 'write', 'verify', 'publish')
CATCH_UP_WINDOW_MIN = 20          # without catch-up: run only this close to the set time


class Hooks:
    """Default hooks: nothing connected (a test or a bare service). The engine passes its own."""

    def backends(self):
        return []

    def ai_conf(self):
        return {}

    def limits(self, group):
        return None

    def api_key(self, backend):
        return ''

    def record_usage(self, row):
        pass

    def notify(self, kind, title, text, **data):
        pass

    def publish(self, event, **payload):
        pass

    def client(self, contact):
        return net.Client(contact)

    def now(self):
        return dt.datetime.now()

    def create_chat(self, title, summary, context):
        raise RuntimeError('chats are not available here')

    def chat_texts(self, projects):
        return []

    def install_skills(self, skills: dict):
        """The research crew's skills (0.9.2): the engine writes them into its skill library."""
        return []


def _hm(text: str) -> dt.time:
    h, m = text.split(':')
    return dt.time(int(h), int(m))


class Newspaper:
    def __init__(self, root: Path, hooks: Hooks | None = None):
        self.root = Path(root)
        self.hooks = hooks or Hooks()
        self.store = st.Store(self.root)
        self.feedback = fb.Feedback(self.root)
        self.crew = crewmod.Crew(self.root)
        self._crew_thread: threading.Thread | None = None
        self.devices = printing.Devices()
        self.suggestions = prof.Suggestions(self.root)
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self.current: str = ''
        self.log: list[tuple] = []

    # ---------------------------------------------------------------- settings
    @property
    def conf(self) -> dict:
        return settings.load(self.root)

    def save_settings(self, changes: dict) -> dict:
        secrets_in = {k: changes.pop(k) for k in list(changes) if k in settings.SECRET_KEYS}
        for k, v in secrets_in.items():
            if k != 'feed_token':
                settings.secret_set(k, str(v or ''))
        conf = settings.save(self.root, changes)
        prof.track_focus(self.root, conf, self.hooks.now().timestamp())
        if conf.get('feed_enabled') and not settings.secret_get('feed_token'):
            self.regenerate_feed_token()
        return conf

    def public_settings(self) -> dict:
        conf = settings.public(self.conf)
        conf['renderer'] = render.renderer_name()
        conf['feed_token'] = settings.secret_get('feed_token') if conf.get('feed_enabled') else ''
        conf['library_state'] = self.store.state().get('library_session', 'none' if not conf['has_library_session']
                                                       else 'ok')
        return conf

    def regenerate_feed_token(self) -> str:
        from .feed import new_token
        token = new_token()
        settings.secret_set('feed_token', token)
        return token

    # ---------------------------------------------------------------- schedule
    def due(self, now: dt.datetime | None = None) -> bool:
        now = now or self.hooks.now()
        conf = self.conf
        if not conf['enabled'] or now.weekday() not in conf['days']:
            return False
        state = self.store.state()
        today = now.date().isoformat()
        if state.get('last_run_day') == today:
            return False                                      # never twice for the same day
        at = dt.datetime.combine(now.date(), _hm(conf['time']))
        if now < at:
            return False
        if conf['catch_up']:
            return True
        return now - at <= dt.timedelta(minutes=CATCH_UP_WINDOW_MIN)

    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def tick(self, now: dt.datetime | None = None) -> str:
        """Called every 30 s: starts today's edition when due, prints when due, prunes old editions daily."""
        now = now or self.hooks.now()
        started = ''
        if not self.running() and self.due(now):
            started = self.start(scheduled=True, now=now)
        try:
            self._print_tick(now)
        except Exception as exc:
            self._log('print-error', str(exc)[:200])
        state = self.store.state()
        if state.get('pruned_day') != now.date().isoformat():
            self.store.update_state(pruned_day=now.date().isoformat())
            self.store.prune(self.conf['retention_days'], now.date())
        return started

    def start(self, scheduled: bool = False, now: dt.datetime | None = None, wait: bool = False) -> str:
        """Starts an edition in a thread and returns its id (RuntimeError when one is being prepared)."""
        now = now or self.hooks.now()
        with self._lock:
            if self.running():
                raise RuntimeError('an edition is being prepared')
            today = now.date()
            eid = today.isoformat()
            n = 2
            while (self.store.editions_dir / eid).exists():
                eid = f'{today.isoformat()}-{n}'
                n += 1
            state = self.store.state()
            number = int(state.get('number') or 0) + 1
            changes = {'number': number}
            if scheduled:
                changes['last_run_day'] = today.isoformat()
            self.store.update_state(**changes)
            edition = ed.new_edition(today, number, eid[10:])
            edition['scheduled'] = scheduled
            self.store.save_edition(edition)
            self.current = eid
            self._thread = threading.Thread(target=self._run_safe, args=(eid, now), daemon=True,
                                            name='daily-paper')
            self._thread.start()
        if wait:
            self._thread.join()
        return eid

    def wait(self, timeout: float = 60.0):
        if self._thread is not None:
            self._thread.join(timeout)
        if self._crew_thread is not None:                 # and the research crew's practice after it
            self._crew_thread.join(timeout)

    # ---------------------------------------------------------------- pipeline
    def _log(self, *entry):
        self.log.append(entry)
        self.log = self.log[-500:]

    def _progress(self, edition: dict, stage: str, done: int = 0, total: int = 0, note: str = ''):
        edition['progress'] = {'stage': stage, 'index': STAGES.index(stage) if stage in STAGES else len(STAGES),
                               'stages': len(STAGES), 'done': done, 'total': total, 'note': note}
        self.store.save_edition(edition)
        self.hooks.publish('newspaper.progress', edition=edition['id'], **edition['progress'])

    def _run_safe(self, eid: str, now: dt.datetime):
        try:
            self._run(eid, now)
        except Exception as exc:
            traceback.print_exc()
            try:
                e = self.store.edition(eid)
                e.pop('read', None)
                e['status'] = 'failed'
                e['error'] = str(exc)[:500]
                self.store.save_edition(e)
            except Exception:
                pass
            self.hooks.publish('newspaper.failed', edition=eid, error=str(exc)[:300])
        finally:
            self.current = ''

    def _since(self, today: dt.date) -> dt.date:
        days = []
        for e in self.store.editions():
            if e.get('status') == 'ready':
                try:
                    days.append(dt.date.fromisoformat(e['date']))
                except (TypeError, ValueError):
                    pass
        last = max((d for d in days if d < today), default=None)
        return last if last else today - dt.timedelta(days=3)

    def _judge(self, conf: dict, client):
        ai = self.hooks.ai_conf() or {}
        model = conf.get('shortlist_model') or (ai.get('judge_model') if ai.get('judge') == 'local' else '')
        if not model:
            return None
        return rank.ollama_judge(model, client, ai.get('judge_url') or 'http://127.0.0.1:11434')

    def _writers(self, conf: dict, client, notes_out: list) -> list:
        order, notes = write.chain(conf, self.hooks.backends(), self.hooks.limits, self.hooks.now().timestamp())
        notes_out.extend(notes)
        writers = []
        for b in order:
            w = write.make_writer(b, client, conf, self.hooks.api_key)
            if w is not None:
                writers.append(w)
        return writers

    def _deadline(self, conf: dict, now: dt.datetime) -> float:
        if conf.get('print_enabled'):
            at = dt.datetime.combine(now.date(), _hm(conf['print_time']))
            if at > now:
                return (at - dt.timedelta(minutes=10)).timestamp()
        return (now + dt.timedelta(hours=6)).timestamp()

    def _run(self, eid: str, now: dt.datetime):
        conf = self.conf
        edition = self.store.edition(eid)
        edition.pop('read', None)
        client = self.hooks.client(conf.get('contact_email', ''))
        today = now.date()
        state = prof.track_focus(self.root, conf, now.timestamp())
        if conf.get('seed_dois') and not all(d.lower() in (state.get('seeds') or {}) for d in conf['seed_dois']):
            seeds = []
            for doi in conf['seed_dois']:
                try:
                    seeds += sources.parse_crossref(client.get_json(sources.CROSSREF + '/works/' + doi,
                                                                    accept_errors=(404,)) or {})
                except Exception:
                    continue
            prof.remember_seeds(self.root, seeds)
            state = prof.load_state(self.root)
        profile = prof.Profile(conf, state, now.timestamp())
        log = lambda *a: self._log(*a)                                   # noqa: E731
        # 1. collect
        self._progress(edition, 'collect')
        candidates = sources.collect(conf, profile, client, self._since(today), log)[:conf['candidates_max']]
        edition['candidates'] = len(candidates)
        # 2. rank
        self._progress(edition, 'rank', total=len(candidates))
        corpus = [rank.paper_text(p) for p in candidates] + [t for t, _w in profile.anchors()]
        embedder = rank.make_embedder(conf, client, corpus, (self.hooks.ai_conf() or {}).get('judge_url') or
                                      'http://127.0.0.1:11434')
        shown = self.store.shown()
        ranked = rank.score(candidates, profile, embedder, self.feedback.weights(), shown, today)
        sources.enrich(ranked[:30], client, conf, log)
        # 3. shortlist (local model only)
        self._progress(edition, 'shortlist', total=min(len(ranked), conf['shortlist_size']))
        ranked = rank.shortlist(ranked, profile, self._judge(conf, client), conf['shortlist_size'])
        # 4. slots (a retracted paper is never chosen)
        self._progress(edition, 'slots')
        exclude = set(shown)
        chosen = []
        for _attempt in range(4):
            chosen = ed.choose([p for p in ranked if p['id'] not in exclude], conf, profile, embedder, exclude, today,
                               exploration_pool=[p for p in ranked if p['id'] not in exclude])
            retracted = [p for p in chosen if p.get('doi') and sources.crossref_retracted(p['doi'], client, conf)]
            if not retracted:
                break
            for p in retracted:
                exclude.add(p['id'])
                edition['notes'].append(f"Left out (retracted): {p.get('title', '')[:120]}")
        # 5. full text — only for the chosen papers
        library = fulltext.Library(conf, self.store, client, self.hooks.notify)
        prepared = []
        for i, p in enumerate(chosen):
            self._progress(edition, 'fulltext', i, len(chosen))
            prepared.append(self._prepare(p, edition['id'], conf, client, library, today))
        # 6. write — cached papers are never summarised again
        self._progress(edition, 'write', 0, len(prepared))
        notes = self.feedback.notes()
        if conf.get('crew_enabled') and conf.get('crew_in_writing'):
            learned = self.crew.writer_notes()                # what the crew learned from the fact checker
            if learned:
                notes = (notes.rstrip() + '\n' if notes.strip() else '') + learned
        pre = write.prefix(notes, conf['language'])
        jobs = []
        for a in prepared:
            cached = self.store.cached(a['id']) or {}
            if cached.get('article') and cached.get('schema') == write.SCHEMA_VERSION and \
                    (cached.get('basis') == 'fulltext' or a['abstract_only']):
                a['text'] = cached['article']
                a['writer'] = cached.get('writer', '') + ' (earlier)'
                continue
            if a['abstract_only'] and len(a.get('abstract', '').split()) < 30:
                continue                                          # too little to write from: metadata only
            jobs.append({'id': a['id'], 'user': write.user_message(dict(a, _refs=a.get('_refs')), a['_source'],
                                                                     self._profile_text(profile), candidates[:20],
                                                                     a['abstract_only'])})
        skip_notes: list[str] = []
        writers = self._writers(conf, client, skip_notes)
        edition['notes'] += skip_notes
        results, rows = write.write_all(jobs, writers, pre, conf, self._deadline(conf, now), log) if jobs else ({}, [])
        # 7. verify
        self._progress(edition, 'verify', 0, len(prepared))
        for a in prepared:
            res = results.get(a['id'])
            if res is not None:
                checked, checks = verify.check(res['article'], a['_source'], a['_valid_refs'], a.get('_refs') or [],
                                               candidates, a.get('_figures'))
                a['text'], a['checks'], a['writer'] = checked, checks, res['writer']
                self.store.cache(a['id'], article=checked, checks=checks, writer=res['writer'],
                                 schema=write.SCHEMA_VERSION, basis='abstract' if a['abstract_only'] else 'fulltext',
                                 source_text=a['_source'], figures=a.get('_figures') or [],
                                 references=a.get('_refs') or [], title=a.get('title', ''))
            elif not a.get('text'):
                a['text'] = None                                  # abstract only: metadata and abstract, no text
                a['writer'] = ''
                self.store.cache(a['id'], source_text=a['_source'], figures=a.get('_figures') or [],
                                 references=a.get('_refs') or [], title=a.get('title', ''))
        # 8. publish
        self._progress(edition, 'publish')
        for row in rows:
            self.hooks.record_usage(dict(row, edition=edition['id']))
        clean = [self._public_article(a) for a in prepared]
        articles, minutes = ed.fit_reading_time(clean, conf['reading_minutes'])
        edition['articles'] = articles
        edition['reading_minutes'] = minutes
        edition['sources'] = ed.sources_list(articles)
        costs = [r.get('cost_usd') for r in rows if r.get('cloud')]
        edition['usage'] = {'input_tokens': sum(int(r.get('input_tokens') or 0) for r in rows),
                            'output_tokens': sum(int(r.get('output_tokens') or 0) for r in rows),
                            'cached_tokens': sum(int(r.get('cached_tokens') or 0) for r in rows),
                            'cost_usd': round(sum(c for c in costs if c is not None), 5) if any(
                                c is not None for c in costs) else None,
                            'estimated': any(c is None for c in costs) and any(c is not None for c in costs),
                            'writers': sorted({r.get('backend', '') for r in rows if r.get('backend')}),
                            'rows': rows}
        edition['status'] = 'ready'
        edition['ready'] = dt.datetime.now().isoformat(timespec='seconds')
        self.store.save_edition(edition)
        self.store.mark_shown([a['id'] for a in articles])
        try:
            render.save_html(edition, self.store.edition_dir(eid), self._images(edition))
        except Exception as exc:
            self._log('render-error', str(exc)[:200])
        self.hooks.publish('newspaper.ready', edition=eid)
        if conf.get('push_ready', True):
            self.hooks.notify('newspaper', "Today's paper is ready",
                              ' · '.join(a['title'][:60] for a in articles[:3]), edition=eid, open='#/paper/' + eid)
        if self.feedback.notes_due(conf) and writers:
            try:
                self.regenerate_notes(writers)
            except Exception as exc:
                self._log('notes-error', str(exc)[:200])
        if conf.get('crew_enabled'):
            # on its own thread: the edition is finished, and preparing another one is not blocked by the practice
            self._crew_thread = threading.Thread(target=self.practise, args=(edition, writers), daemon=True,
                                                 name='research-crew')
            self._crew_thread.start()
        if conf.get('suggest_from_chats') and conf.get('suggest_projects'):
            words = prof.suggest_from_texts(conf, self.hooks.chat_texts(conf['suggest_projects']))
            if words:
                self.suggestions.add(words)

    @staticmethod
    def _profile_text(profile) -> str:
        return '\n'.join(f'- {t}' for t, w in profile.anchors() if w >= 0.2)

    def _prepare(self, p: dict, eid: str, conf: dict, client, library, today: dt.date, allow_library=True) -> dict:
        """Full text (open access first, library for chosen papers only), extraction and the source text."""
        a = dict(p)
        if not a.get('abstract') and a.get('doi'):           # a background work found through references
            try:
                found = sources.parse_crossref(client.get_json(sources.CROSSREF + '/works/' + a['doi'],
                                                               accept_errors=(404,)) or {})
                if found:
                    a = sources.merge(a, found[0])
                    a.update(slot=p.get('slot'), slot_label=p.get('slot_label'), reason=p.get('reason'),
                             helps=p.get('helps'), id=p['id'])
            except Exception:
                pass
        cached = self.store.cached(p['id']) or {}
        got = None
        if cached.get('source_text') and cached.get('basis') == 'fulltext':
            a['_source'] = cached['source_text']
            a['_figures'] = cached.get('figures') or []
            a['_refs'] = cached.get('references') or []
            a['_valid_refs'] = set(cached.get('valid_refs') or []) or {'abstract'}
            a['abstract_only'] = False
            a['access'] = cached.get('access', 'open-access')
            return a
        try:
            got = fulltext.get_full_text(a, client, conf, library if allow_library else None, today.isoformat())
        except fulltext.LibrarySignIn:
            got = None
        except Exception as exc:
            self._log('fulltext-error', a.get('title', '')[:80], str(exc)[:200])
        return self._from_pdf(a, eid, conf, got)

    def _from_pdf(self, a: dict, eid: str, conf: dict, got: dict | None) -> dict:
        if got is not None:
            try:
                info = fulltext.extract(got['pdf'])
                path = self.store.files_dir(eid) / (st.cache_key(a['id']) + '.pdf')
                path.write_bytes(got['pdf'])
                a['_source'] = fulltext.condense(info, a.get('abstract', ''), conf['token_cap'])
                a['_figures'] = info['figures']
                a['_refs'] = info['references'] or [{'doi': r.get('doi', ''), 'text': r.get('title', '')}
                                                    for r in a.get('s2_references') or []]
                a['_valid_refs'] = fulltext.valid_refs(info)
                a['abstract_only'] = False
                a['access'] = got['via']
                a['license'] = got.get('license') or a.get('license', '')
                a['fulltext_url'] = got.get('url', '')
                a['pdf_file'] = path.name
                self.store.cache(a['id'], valid_refs=sorted(a['_valid_refs']), access=a['access'])
                return a
            except Exception as exc:
                self._log('extract-error', a.get('title', '')[:80], str(exc)[:200])
        a['_source'] = f"[Abstract] {a.get('abstract', '')}"
        a['_figures'] = []
        a['_refs'] = [{'doi': r.get('doi', ''), 'text': r.get('title', '')} for r in a.get('s2_references') or []]
        a['_valid_refs'] = {'abstract'}
        a['abstract_only'] = True
        a['access'] = 'abstract'
        return a

    @staticmethod
    def _public_article(a: dict) -> dict:
        keep = ('id', 'title', 'authors', 'venue', 'date', 'doi', 'arxiv', 'links', 'abstract', 'slot', 'slot_label',
                'reason', 'helps', 'access', 'abstract_only', 'license', 'text', 'checks', 'writer', 'concepts',
                'sources', 'fulltext_url', 'pdf_file', 'oa_url')
        out = {k: a.get(k) for k in keep if k in a}
        out['key'] = st.cache_key(a['id'])             # URL-safe id of the article
        out['star'] = False
        fig = None
        t = a.get('text') or {}
        if t.get('key_figure'):
            fig = next((dict(f) for f in a.get('_figures') or [] if f['index'] == t['key_figure']['figure_index']), None)
        if fig:
            fig['image_allowed'] = verify.image_allowed(a.get('license', ''), private=False)
            out['figure'] = fig
        return out

    def _images(self, edition: dict) -> dict:
        """Figure images for the private copy (from the cached full texts)."""
        out = {}
        for a in edition.get('articles') or []:
            fig, name = a.get('figure'), a.get('pdf_file')
            if fig and name:
                path = self.store.edition_dir(edition['id']) / 'files' / name
                if path.is_file():
                    img = fulltext.figure_image(path.read_bytes(), fig['page'])
                    if img:
                        out[a['id']] = img
        return out

    # ---------------------------------------------------------------- reading the editions
    def editions(self) -> list[dict]:
        return self.store.editions()

    def edition(self, eid: str, mark_read: bool = False) -> dict:
        e = self.store.edition(eid)
        if mark_read and e.get('status') == 'ready':
            self.store.mark_read(eid)
            e['read'] = True
        for a in e.get('articles') or []:
            a['feedback'] = self.feedback.get(a['id'])
        return e

    def status(self) -> dict:
        cur, preparing = None, False
        if self.current and self.running():
            try:
                e = self.store.edition(self.current)
                preparing = e.get('status') == 'preparing'          # ready: only the follow-up work is left
                cur = e.get('progress') if preparing else None
            except KeyError:
                cur = None
        return {'running': preparing, 'edition': self.current if preparing else '', 'progress': cur,
                'unread': self.store.unread(),
                'next': self.next_run(), 'renderer': render.renderer_name(), 'enabled': self.conf['enabled']}

    def next_run(self, now: dt.datetime | None = None) -> str:
        now = now or self.hooks.now()
        conf = self.conf
        if not conf['enabled'] or not conf['days']:
            return ''
        for i in range(8):
            day = now.date() + dt.timedelta(days=i)
            at = dt.datetime.combine(day, _hm(conf['time']))
            if day.weekday() in conf['days'] and (at > now or (i == 0 and self.due(now))) and \
                    self.store.state().get('last_run_day') != day.isoformat():
                return at.isoformat(timespec='minutes')
        return ''

    def article(self, eid: str, aid: str) -> dict:
        e = self.store.edition(eid)
        a = next((x for x in e.get('articles') or [] if aid in (x['id'], x.get('key'))), None)
        if a is None:
            raise KeyError('no such article')
        return a

    # ---------------------------------------------------------------- article actions
    def rate(self, eid: str, aid: str, **fields) -> dict:
        a = self.article(eid, aid)
        return self.feedback.rate(a, **{k: v for k, v in fields.items()
                                        if k in ('quality', 'relevance', 'tags', 'comment')})

    def star(self, eid: str, aid: str, on: bool) -> dict:
        return self.store.update_article(eid, self.article(eid, aid)['id'], star=bool(on))

    def open_pdf(self, eid: str, aid: str) -> dict:
        """{'path'} of the cached legal copy, else {'url'}: the open-access link, else the DOI link (through the
        library prefix when library access is set)."""
        a = self.article(eid, aid)
        if a.get('pdf_file'):
            path = self.store.edition_dir(eid) / 'files' / a['pdf_file']
            if path.is_file():
                return {'path': str(path)}
        if a.get('star'):
            path = self.store.starred_dir / (st.cache_key(a['id']) + '.pdf')
            if path.is_file():
                return {'path': str(path)}
        if a.get('oa_url') or a.get('fulltext_url'):
            return {'url': a.get('fulltext_url') or a['oa_url']}
        links = a.get('links') or {}
        if links.get('arxiv'):
            return {'url': links['arxiv'].replace('/abs/', '/pdf/')}
        target = links.get('doi') or links.get('landing') or ''
        conf = self.conf
        if target and conf.get('library_enabled') and conf.get('library_proxy'):
            lib = fulltext.Library(conf, self.store, self.hooks.client(conf.get('contact_email', '')))
            return {'url': lib.proxied(target)}
        if not target:
            raise KeyError('no link for this paper')
        return {'url': target}

    def get_full_text(self, eid: str, aid: str) -> dict:
        """'Get full text' pressed: open access, then the library now (it counts toward the daily maximum)."""
        conf = self.conf
        a = self.article(eid, aid)
        client = self.hooks.client(conf.get('contact_email', ''))
        library = fulltext.Library(conf, self.store, client, self.hooks.notify)
        try:
            got = fulltext.get_full_text(dict(a), client, conf, library)
        except fulltext.LibrarySignIn as exc:
            return {'ok': False, 'reason': 'Library sign-in needed: ' + str(exc), 'signin': True}
        if got is None:
            return {'ok': False, 'reason': 'No legal full text was found. You can drop the PDF here instead.'}
        return self._rewrite(eid, a, got)

    def upload_pdf(self, eid: str, aid: str, data: bytes) -> dict:
        if not fulltext.is_pdf(data):
            raise ValueError('this is not a PDF')
        a = self.article(eid, aid)
        return self._rewrite(eid, a, {'pdf': data, 'via': 'upload', 'source': 'upload', 'url': '', 'license': ''})

    def _rewrite(self, eid: str, a: dict, got: dict) -> dict:
        """The article written again from the full text (one writing call, within the budget)."""
        conf = self.conf
        client = self.hooks.client(conf.get('contact_email', ''))
        prepared = self._from_pdf(dict(a), eid, conf, got)
        profile = prof.Profile(conf, prof.load_state(self.root))
        pre = write.prefix(self.feedback.notes(), conf['language'])
        job = {'id': a['id'], 'user': write.user_message(prepared, prepared['_source'], self._profile_text(profile),
                                                         [], False)}
        writers = self._writers(conf, client, [])
        results, rows = write.write_all([job], writers, pre, conf, None, lambda *x: self._log(*x))
        for row in rows:
            self.hooks.record_usage(dict(row, edition=eid))
        res = results.get(a['id'])
        changes = {'access': prepared['access'], 'abstract_only': prepared['abstract_only'],
                   'pdf_file': prepared.get('pdf_file'), 'fulltext_url': prepared.get('fulltext_url', '')}
        if res is None:
            self.store.update_article(eid, a['id'], **changes)
            return {'ok': True, 'rewritten': False, 'reason': 'The full text is kept, but no model could write the '
                                                                'article again (budget or no model).'}
        checked, checks = verify.check(res['article'], prepared['_source'], prepared['_valid_refs'],
                                       prepared.get('_refs') or [], [], prepared.get('_figures'))
        self.store.cache(a['id'], article=checked, checks=checks, writer=res['writer'], schema=write.SCHEMA_VERSION,
                         basis='fulltext', source_text=prepared['_source'], figures=prepared.get('_figures') or [],
                         references=prepared.get('_refs') or [], title=a.get('title', ''))
        fig = next((dict(f) for f in prepared.get('_figures') or [] if checked.get('key_figure') and
                    f['index'] == checked['key_figure']['figure_index']), None)
        if fig:
            fig['image_allowed'] = verify.image_allowed(prepared.get('license', ''), private=False)
        self.store.update_article(eid, a['id'], text=checked, checks=checks, writer=res['writer'], figure=fig,
                                  **changes)
        self.hooks.publish('newspaper.ready', edition=eid)
        return {'ok': True, 'rewritten': True}

    def discuss(self, eid: str, aid: str) -> dict:
        """A new chat in "Research & literature" with the stored summary and extracted text (no new download, no
        new summary)."""
        a = self.article(eid, aid)
        cached = self.store.cached(a['id']) or {}
        summary = render_markdown(a)
        context = cached.get('source_text') or f"[Abstract] {a.get('abstract', '')}"
        return self.hooks.create_chat(a.get('title', 'Paper')[:80], summary, context)

    # ---------------------------------------------------------------- writing notes
    def regenerate_notes(self, writers=None) -> str:
        conf = self.conf
        if writers is None:
            writers = self._writers(conf, self.hooks.client(conf.get('contact_email', '')), [])
        if not writers:
            raise RuntimeError('no model is available to condense the comments')
        w = writers[0]

        def call(prompt):
            text, usage = w.complete(prompt)
            self.hooks.record_usage(dict(usage, backend=w.key, group=w.group, model=w.model, cloud=w.cloud,
                                         edition='writing-notes'))
            return text, usage
        return self.feedback.regenerate_notes(call)

    # ---------------------------------------------------------------- the research crew (0.9.2)
    def practise(self, edition: dict, writers=None):
        """After an edition: the crew learns from it (no tokens), reflects once a week (one small call) and its
        skills are rewritten in the engine's skill library."""
        try:
            self.crew.learn(edition)
            if writers and self.crew.reflection_due(self.conf):
                w = writers[0]

                def call(prompt):
                    text, usage = w.complete(prompt)
                    self.hooks.record_usage(dict(usage, backend=w.key, group=w.group, model=w.model, cloud=w.cloud,
                                                 edition='research-crew'))
                    return text, usage
                try:
                    self.crew.reflect(call, self.feedback)
                except Exception as exc:
                    self._log('crew-reflection-error', str(exc)[:200])
            self.refresh_crew()
        except Exception as exc:
            self._log('crew-error', str(exc)[:200])

    def refresh_crew(self) -> list:
        """Write the crew's skills (with the current lessons) into the engine's skill library."""
        if not self.conf.get('crew_enabled'):
            return []
        return self.hooks.install_skills(self.crew.skills(self.feedback)) or []

    def learn_all(self) -> dict:
        """Practice on every stored edition not learned yet (for example right after turning the crew on)."""
        learned = 0
        for e in self.editions():
            try:
                full = self.store.edition(e['id'])
            except Exception:
                continue
            if full.get('status') == 'ready' and self.crew.learn(full):
                learned += 1
        written = self.refresh_crew()
        return {'learned': learned, 'skills': written}

    def reflect_now(self) -> str:
        writers = self._writers(self.conf, self.hooks.client(self.conf.get('contact_email', '')), [])
        if not writers:
            raise RuntimeError('no model is available for the reflection')
        w = writers[0]

        def call(prompt):
            text, usage = w.complete(prompt)
            self.hooks.record_usage(dict(usage, backend=w.key, group=w.group, model=w.model, cloud=w.cloud,
                                         edition='research-crew'))
            return text, usage
        notes = self.crew.reflect(call, self.feedback)
        self.refresh_crew()
        return notes

    def crew_summary(self) -> dict:
        return dict(self.crew.summary(self.feedback), enabled=bool(self.conf.get('crew_enabled')))

    # ---------------------------------------------------------------- printing
    def print_pdf(self, eid: str) -> Path:
        e = self.store.edition(eid)
        pdf, info = render.fit_pages(e, self.conf, images=self._images(e))
        path = self.store.edition_dir(eid) / 'print.pdf'
        path.write_bytes(pdf)
        e.pop('read', None)
        e['print'] = info
        self.store.save_edition(e)
        return path

    def print_edition(self, eid: str, where: str = '') -> dict:
        conf = self.conf
        path = self.print_pdf(eid)
        where = where or conf['print_where']
        if where == 'engine':
            res = printing.print_file(path, conf)
            self._printed(eid, res.get('ok'), 'engine')
            return dict(res, where='engine')
        online = self.devices.online()
        if not online:
            return {'ok': False, 'where': 'device', 'reason': 'No paired desktop that can print is online.'}
        self.hooks.publish('newspaper.print', edition=eid, devices=[d['id'] for d in online],
                           printer=conf.get('printer', ''), copies=conf.get('copies', 1),
                           duplex=conf.get('duplex', True), paper=conf.get('paper', 'A4'))
        self._printed(eid, True, 'device')
        return {'ok': True, 'where': 'device', 'devices': [d['name'] or d['id'] for d in online]}

    def _printed(self, eid: str, ok: bool, where: str):
        self.store.update_state(last_print_day=eid[:10] if ok else self.store.state().get('last_print_day', ''),
                                last_print={'edition': eid, 'ok': bool(ok), 'where': where, 'ts': time.time()})

    def _print_tick(self, now: dt.datetime):
        conf = self.conf
        if not conf['print_enabled']:
            return
        today = now.date().isoformat()
        state = self.store.state()
        if state.get('last_print_day') == today or state.get('print_skipped') == today:
            return
        if now < dt.datetime.combine(now.date(), _hm(conf['print_time'])):
            return
        ready = [e for e in self.store.editions() if e['date'] == today and e.get('status') == 'ready']
        if not ready:
            return
        if conf['print_where'] == 'device' and not self.devices.online():
            if conf['print_offline'] == 'skip':
                self.store.update_state(print_skipped=today)
            return                                         # 'later': try again when a device comes online today
        self.print_edition(ready[0]['id'])


def render_markdown(a: dict) -> str:
    """The stored presentation as Markdown (for a chat)."""
    t = a.get('text') or {}
    lines = [f"**{a.get('title', '')}**", ', '.join((a.get('authors') or [])[:6]) + f" · {a.get('venue', '')} · "
             f"{a.get('date', '')}" + (f" · DOI {a['doi']}" if a.get('doi') else '')]
    if not t:
        lines += ['', 'Based on the abstract only.', '', a.get('abstract', '')]
        return '\n'.join(lines)
    for key, title in (('tldr', 'TL;DR'), ('question', 'The question'), ('approach', 'What they did')):
        if t.get(key):
            lines += ['', f'*{title}* — {t[key]["long"]}']
    if t.get('results'):
        lines += ['', '*Main results*'] + [f"- {r['long']} ({r.get('source_ref', '')})" for r in t['results']]
    if t.get('why_it_matters'):
        lines += ['', f"*Why it matters (assistant's commentary)* — {t['why_it_matters']['long']}"]
    if t.get('limitations'):
        lines += ['', '*Limits stated by the authors*'] + [f"- {x['long']}" for x in t['limitations']]
    return '\n'.join(lines)
