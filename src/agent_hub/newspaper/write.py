"""Stage 6 — the only step that may use a cloud model: one call per chosen paper, strict JSON out.

Token economy:

* the provider's batch API when there is one (Anthropic Message Batches; results are not needed before the print
  time), else normal calls;
* prompt caching: the fixed system prompt, the style rules and the writing notes come first, identical across the
  papers of an edition and across days (Anthropic ``cache_control``; OpenAI caches identical prefixes itself);
* one call per paper writes both a ``long`` and a ``short`` version of every text field (the short one fits print
  page limits without another call);
* a paper is never summarised twice: results are cached by DOI / arXiv id (``store.cache``);
* a daily budget (tokens, optional cost cap) checked on an estimate *before* writing: over budget, fewer papers,
  then the next model of the fallback order — another API key, the local model, then "abstract only" (no text);
* a subscription (Claude Code / Codex) only when the user picked it, and only while its usage ring shows at most
  ``guard_percent`` of the window used and a reset within ``guard_hours`` (the usage guard). Unknown usage counts
  as over the guard.
"""
from __future__ import annotations

import json
import re
import subprocess
import time

SCHEMA_VERSION = 1
SYSTEM_PROMPT = """You write one article of a personal research newspaper about one scientific paper.

Reader: a researcher in a neighbouring field. Explain, do not paraphrase sentence by sentence.

Rules, without exception:
- Keep the authors' claims and numbers exactly as written in the source, with their units.
- Never add results, interpretations, numbers or citations that are not in the source text.
- Separate what the paper says from commentary. Only "why_it_matters" is your own commentary.
- "limitations": only limitations the authors state themselves; an empty list if they state none.
- "results": every item cites where it is in the source ("source_ref": a section name or "p. N" exactly as marked in
  the source text, such as "Results" or "p. 4").
- "key_figure": the number of one figure from the captions given, and what to look at in it.
- "read_next": only works from the paper's own reference list or from the list of today's candidates given below,
  copied exactly (title and DOI); an empty list otherwise.
- Use plain, precise language. No emoji. No marketing words.
- Every text field has a "long" version (complete) and a "short" version (about a third as long) for print.

Answer with one JSON object only, no other text, with exactly these fields:
{"tldr": {"long": "two sentences", "short": "one sentence"},
 "question": {"long": "", "short": ""},
 "approach": {"long": "system or sample, method, instrument and conditions as stated", "short": ""},
 "results": [{"long": "", "short": "", "source_ref": ""}],
 "key_figure": {"figure_index": 1, "long": "", "short": ""},
 "why_it_matters": {"long": "", "short": ""},
 "limitations": [{"long": "", "short": ""}],
 "glossary": [{"term": "", "long": "", "short": ""}],
 "read_next": [{"title": "", "doi": "", "long": "why read it", "short": ""}]}"""
STYLE_RULES = """Style:
- Start "tldr" with the finding, not with "This paper".
- "question": the problem in one or two plain sentences, then why it was open.
- "approach": concrete (material, sample, setup, temperature, model) as the authors state it.
- Define every abbreviation once. Prefer short sentences. British or American spelling, consistently."""
TEXT_FIELDS = ('tldr', 'question', 'approach', 'why_it_matters')
LIST_FIELDS = ('results', 'limitations', 'glossary', 'read_next')
PRICES = {   # USD per million tokens (input, output) — rough public list prices, used only for estimates
    'claude-haiku': (1.0, 5.0), 'claude-sonnet': (3.0, 15.0), 'claude-opus': (15.0, 75.0),
    'gpt-4o-mini': (0.15, 0.6), 'gpt-4.1-mini': (0.4, 1.6), 'gpt-4.1-nano': (0.1, 0.4), 'gpt-4o': (2.5, 10.0),
    'gpt-4.1': (2.0, 8.0), 'gpt-5-mini': (0.25, 2.0), 'gemini-2.5-flash': (0.3, 2.5), 'mistral-small': (0.2, 0.6),
    'deepseek': (0.3, 1.2),
}
OUTPUT_ESTIMATE = 1800          # tokens per paper (long + short versions)


class SchemaError(ValueError):
    pass


class OverBudget(RuntimeError):
    pass


# ---------------------------------------------------------------- prompt (cached prefix first)
def prefix(notes: str = '', language: str = 'English') -> str:
    """The cached part: identical for every paper of an edition and across days (changes only with the notes)."""
    out = SYSTEM_PROMPT + '\n\n' + STYLE_RULES + f'\n- Write in {language}.'
    if notes.strip():
        out += '\n\nWriting notes from the reader (follow them):\n' + notes.strip()
    return out


def user_message(p: dict, source_text: str, profile_text: str, candidates: list[dict], abstract_only: bool) -> str:
    cands = '\n'.join(f"- {c.get('title', '')} (DOI {c.get('doi') or '-'})" for c in candidates[:20])
    refs = '\n'.join(f"- {r.get('text', '')[:200]}" + (f" (DOI {r['doi']})" if r.get('doi') else '')
                     for r in (p.get('_refs') or [])[:60])
    return (f"Reader's interests (for why_it_matters only):\n{profile_text[:1500]}\n\n"
            f"Paper: {p.get('title', '')}\nAuthors: {', '.join(p.get('authors') or [])[:400]}\n"
            f"Venue: {p.get('venue', '')}, {p.get('date', '')}\n"
            + ('Only the abstract is available: write from it and say nothing the abstract does not say.\n'
               if abstract_only else '')
            + f"\nSource text:\n{source_text}\n\nReference list of the paper:\n{refs or '(not available)'}\n\n"
            f"Today's other candidates:\n{cands or '(none)'}\n")


def estimate_tokens(text: str) -> int:
    return max(1, round(len(text or '') / 4))


def price(model: str) -> tuple[float, float] | None:
    m = str(model or '').lower()
    for k in sorted(PRICES, key=len, reverse=True):
        if k in m:
            return PRICES[k]
    return None


def estimate(jobs: list[dict], pre: str, model: str, batch: bool) -> dict:
    """Tokens and (when the model's price is known) cost of writing ``jobs``; cached prefix counted once in full."""
    pre_t = estimate_tokens(pre)
    inp = sum(estimate_tokens(j['user']) for j in jobs) + pre_t * len(jobs)
    out = OUTPUT_ESTIMATE * len(jobs)
    pr = price(model)
    cost = None
    if pr:
        cached_part = pre_t * max(0, len(jobs) - 1)
        cost = ((inp - cached_part) * pr[0] + cached_part * pr[0] * 0.1 + out * pr[1]) / 1e6
        if batch:
            cost *= 0.5
        cost = round(cost, 4)
    return {'input_tokens': inp, 'output_tokens': out, 'tokens': inp + out, 'cost_usd': cost, 'estimated': True}


# ---------------------------------------------------------------- schema
def _pair(v, name) -> dict:
    if isinstance(v, str):
        raise SchemaError(f'{name}: needs "long" and "short"')
    if not isinstance(v, dict) or not str(v.get('long', '')).strip() or not str(v.get('short', '')).strip():
        raise SchemaError(f'{name}: needs "long" and "short"')
    return {'long': str(v['long']).strip(), 'short': str(v['short']).strip()}


def validate(obj) -> dict:
    """The writer's JSON in the stored shape, or SchemaError."""
    if isinstance(obj, str):
        m = re.search(r'\{.*\}', obj, re.S)
        if not m:
            raise SchemaError('no JSON object in the answer')
        try:
            obj = json.loads(m.group(0))
        except ValueError as exc:
            raise SchemaError(f'invalid JSON: {exc}') from None
    if not isinstance(obj, dict):
        raise SchemaError('the answer is not a JSON object')
    out = {name: _pair(obj.get(name), name) for name in TEXT_FIELDS}
    results = obj.get('results')
    if not isinstance(results, list) or not results:
        raise SchemaError('results: a non-empty list is needed')
    out['results'] = [dict(_pair(r, 'results'), source_ref=str((r or {}).get('source_ref', '')).strip())
                      for r in results]
    kf = obj.get('key_figure') or {}
    if kf:
        try:
            idx = int(kf.get('figure_index'))
        except (TypeError, ValueError):
            idx = 0
        out['key_figure'] = dict(_pair(kf, 'key_figure'), figure_index=idx) if idx else None
    else:
        out['key_figure'] = None
    out['limitations'] = [_pair(x, 'limitations') for x in obj.get('limitations') or [] if isinstance(x, dict)]
    out['glossary'] = [dict(_pair(x, 'glossary'), term=str(x.get('term', '')).strip())
                       for x in obj.get('glossary') or [] if isinstance(x, dict) and x.get('term')]
    out['read_next'] = [dict(_pair(x, 'read_next'), title=str(x.get('title', '')).strip(),
                             doi=str(x.get('doi', '')).strip().lower())
                        for x in obj.get('read_next') or [] if isinstance(x, dict) and x.get('title')]
    return out


# ---------------------------------------------------------------- writers
class Writer:
    """``write(jobs) -> {job id: (text, usage)}``; ``usage``: tokens as reported by the provider."""
    name = ''
    key = ''
    group = ''
    model = ''
    cloud = True
    batch = False

    def write(self, jobs: list[dict], pre: str, deadline: float | None = None) -> dict:
        raise NotImplementedError

    def complete(self, prompt: str) -> tuple[str, dict]:
        res = self.write([{'id': 'one', 'user': prompt}], 'You are a careful editor.')
        return res['one']


class ApiWriter(Writer):
    """Anthropic (prompt caching, Message Batches) or an OpenAI-compatible endpoint (JSON mode)."""

    def __init__(self, backend: dict, client, api_key: str, model: str = '', use_batch: bool = True, poll=60.0):
        self.backend, self.client, self.api_key = backend, client, api_key
        self.key = backend.get('key', '')
        self.group = backend.get('group', 'api')
        self.provider = backend.get('provider', '')
        self.wire = backend.get('wire', 'openai')
        self.model = model or backend.get('model', '')
        self.base = (backend.get('base') or {'anthropic': 'https://api.anthropic.com/v1',
                                            'openai': 'https://api.openai.com/v1'}.get(self.provider, '')).rstrip('/')
        self.name = backend.get('label', self.key)
        self.batch = bool(use_batch and self.wire == 'anthropic')
        self.poll = poll

    # anthropic
    def _anthropic_params(self, job, pre):
        return {'model': self.model, 'max_tokens': 4096,
                'system': [{'type': 'text', 'text': pre, 'cache_control': {'type': 'ephemeral'}}],
                'messages': [{'role': 'user', 'content': job['user']}]}

    def _headers(self):
        if self.wire == 'anthropic':
            return {'x-api-key': self.api_key, 'anthropic-version': '2023-06-01'}
        return {'Authorization': 'Bearer ' + self.api_key}

    @staticmethod
    def _anthropic_usage(u: dict, batch: bool) -> dict:
        usage = {'input_tokens': int(u.get('input_tokens') or 0) + int(u.get('cache_read_input_tokens') or 0) +
                 int(u.get('cache_creation_input_tokens') or 0), 'output_tokens': int(u.get('output_tokens') or 0),
                 'cached_tokens': int(u.get('cache_read_input_tokens') or 0),
                 'cache_write_tokens': int(u.get('cache_creation_input_tokens') or 0),
                 'source': 'reported by Anthropic' + (' (batch)' if batch else '')}
        return usage

    def _anthropic_one(self, job, pre):
        data = self.client.post(self.base + '/messages', json_body=self._anthropic_params(job, pre),
                                headers=self._headers(), timeout=180).json()
        text = ''.join(b.get('text', '') for b in data.get('content') or [] if b.get('type') == 'text')
        return text, self._anthropic_usage(data.get('usage') or {}, False)

    def _anthropic_batch(self, jobs, pre, deadline):
        created = self.client.post(self.base + '/messages/batches', headers=self._headers(), json_body={
            'requests': [{'custom_id': j['id'], 'params': self._anthropic_params(j, pre)} for j in jobs]}).json()
        bid = created['id']
        while True:
            status = self.client.get(f'{self.base}/messages/batches/{bid}', headers=self._headers()).json()
            if status.get('processing_status') == 'ended':
                break
            if deadline and time.time() + self.poll > deadline:
                try:
                    self.client.post(f'{self.base}/messages/batches/{bid}/cancel', headers=self._headers())
                except Exception:
                    pass
                raise TimeoutError('the batch did not finish in time')
            self.client.sleep(self.poll)
        out = {}
        lines = self.client.get(status['results_url'], headers=self._headers()).text().splitlines()
        for line in lines:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            res = row.get('result') or {}
            if res.get('type') == 'succeeded':
                msg = res.get('message') or {}
                text = ''.join(b.get('text', '') for b in msg.get('content') or [] if b.get('type') == 'text')
                usage = self._anthropic_usage(msg.get('usage') or {}, True)
                pr = price(self.model)
                if pr:
                    usage['cost_usd'] = round(((usage['input_tokens'] - usage['cached_tokens']) * pr[0] +
                                               usage['cached_tokens'] * pr[0] * 0.1 +
                                               usage['output_tokens'] * pr[1]) / 1e6 * 0.5, 5)
                out[row.get('custom_id')] = (text, usage)
        return out

    # openai-compatible
    def _openai_one(self, job, pre):
        body = {'model': self.model, 'response_format': {'type': 'json_object'},
                'messages': [{'role': 'system', 'content': pre}, {'role': 'user', 'content': job['user']}]}
        data = self.client.post(self.base + '/chat/completions', json_body=body, headers=self._headers(),
                                timeout=180).json()
        text = ((data.get('choices') or [{}])[0].get('message') or {}).get('content', '')
        u = data.get('usage') or {}
        usage = {'input_tokens': int(u.get('prompt_tokens') or 0), 'output_tokens': int(u.get('completion_tokens') or 0),
                 'cached_tokens': int((u.get('prompt_tokens_details') or {}).get('cached_tokens') or 0),
                 'source': f'reported by {self.provider or "the provider"}'}
        return text, usage

    def _with_cost(self, usage):
        pr = price(self.model)
        if pr and 'cost_usd' not in usage:
            cached = usage.get('cached_tokens', 0)
            usage['cost_usd'] = round(((usage['input_tokens'] - cached) * pr[0] + cached * pr[0] * 0.1 +
                                       usage['output_tokens'] * pr[1]) / 1e6, 5)
        return usage

    def write(self, jobs, pre, deadline=None):
        if self.batch and len(jobs) > 1:
            try:
                return self._anthropic_batch(jobs, pre, deadline)
            except TimeoutError:
                pass                                   # too slow before the print time: normal calls
        one = self._anthropic_one if self.wire == 'anthropic' else self._openai_one
        out = {}
        for j in jobs:
            text, usage = one(j, pre)
            out[j['id']] = (text, self._with_cost(usage))
        return out


class LocalWriter(Writer):
    """A local model (Ollama, JSON format). Free; its tokens are recorded but not billed."""
    cloud = False

    def __init__(self, model: str, client, base: str = 'http://127.0.0.1:11434', key: str = ''):
        self.model, self.client, self.base = model, client, base.rstrip('/')
        self.key = key or 'ollama:' + model
        self.group = 'local'
        self.name = 'Local · ' + model

    def write(self, jobs, pre, deadline=None):
        out = {}
        for j in jobs:
            data = self.client.post(self.base + '/api/chat', timeout=900, json_body={
                'model': self.model, 'stream': False, 'format': 'json',
                'messages': [{'role': 'system', 'content': pre}, {'role': 'user', 'content': j['user']}]}).json()
            usage = {'input_tokens': int(data.get('prompt_eval_count') or 0),
                     'output_tokens': int(data.get('eval_count') or 0), 'source': 'reported by Ollama'}
            out[j['id']] = ((data.get('message') or {}).get('content', ''), usage)
        return out


class CliWriter(Writer):
    """A subscription agent (Claude Code or Codex) in print mode — only when the user chose it explicitly."""

    def __init__(self, backend: dict, model: str = '', run=subprocess.run):
        self.backend, self.run = backend, run
        self.key = backend.get('key', '')
        self.group = backend.get('group', '')
        self.model = model
        self.name = backend.get('label', self.key)

    def write(self, jobs, pre, deadline=None):
        out = {}
        exe = self.backend.get('executable') or self.key
        for j in jobs:
            prompt = pre + '\n\n' + j['user']
            if self.backend.get('kind') == 'codex':
                args = [exe, 'exec', '--skip-git-repo-check', '-']
            else:
                args = [exe, '-p', '--output-format', 'json'] + (['--model', self.model] if self.model else [])
            r = self.run(args, input=prompt, capture_output=True, text=True, timeout=900)
            if r.returncode != 0:
                raise RuntimeError(f'{self.name} stopped: {(r.stderr or "")[-300:]}')
            text, usage = r.stdout, {}
            try:
                data = json.loads(r.stdout)
                text = data.get('result', r.stdout)
                u = data.get('usage') or {}
                usage = {'input_tokens': int(u.get('input_tokens') or 0) + int(u.get('cache_read_input_tokens') or 0),
                         'output_tokens': int(u.get('output_tokens') or 0),
                         'cached_tokens': int(u.get('cache_read_input_tokens') or 0),
                         'source': 'reported by ' + self.name}
            except (ValueError, AttributeError):
                pass
            out[j['id']] = (text, usage)
        return out


# ---------------------------------------------------------------- choosing the writer
SUBSCRIPTIONS = ('claude-code', 'codex', 'pi')


def is_subscription(backend: dict) -> bool:
    return backend.get('kind') in SUBSCRIPTIONS or backend.get('group') in ('anthropic', 'openai', 'pi')


def usage_guard(backend: dict, limits_get, conf: dict, now: float | None = None) -> tuple[bool, str]:
    """May this subscription write today's edition? Only with at most ``guard_percent`` of each reported window
    used and every reset within ``guard_hours``. No reported window: no (usage unknown)."""
    now = now or time.time()
    info = limits_get(backend.get('group', '')) if limits_get else None
    windows = [w for w in ((info or {}).get('windows') or {}).values() if w.get('used') is not None]
    if not windows:
        return False, 'its usage is not reported, so the usage guard keeps it free'
    pct = float(conf.get('guard_percent', 50)) / 100
    hours = float(conf.get('guard_hours', 4))
    for w in windows:
        if w.get('reset'):
            continue
        if float(w['used']) > pct:
            return False, f"{round(float(w['used']) * 100)}% of its window is used (guard: {round(pct * 100)}%)"
        if w.get('resets_at') and float(w['resets_at']) - now > hours * 3600:
            return False, f"its window resets in more than {hours:g} h"
    return True, ''


def chain(conf: dict, backends: list[dict], limits_get=None, now: float | None = None) -> tuple[list[dict], list[str]]:
    """Backends to try, in order, and notes on the ones skipped. The last resort (abstract only) is implicit."""
    notes = []
    api = [b for b in backends if b.get('kind') == 'api' and b.get('group') == 'api']
    local = [b for b in backends if b.get('group') == 'local' and b.get('kind') in ('ollama', 'api')]
    chosen = next((b for b in backends if b.get('key') == conf.get('writing_backend')), None) \
        if conf.get('writing_backend') else None
    order = []
    if chosen is not None:
        if is_subscription(chosen):
            ok, why = usage_guard(chosen, limits_get, conf, now)
            if ok:
                order.append(chosen)
            else:
                notes.append(f"{chosen.get('label', chosen['key'])} skipped: {why}")
        else:
            order.append(chosen)
    elif conf.get('writing_backend'):
        notes.append('the chosen writing model is not available')
    if conf.get('fallback', 'chain') == 'chain' or chosen is None:
        order += [b for b in api if b not in order]
        order += [b for b in local if b not in order]
    return order, notes


def make_writer(backend: dict, client, conf: dict, api_key_for=None):
    kind = backend.get('kind')
    if kind == 'api':
        key = api_key_for(backend) if api_key_for else ''
        if backend.get('group') == 'local' and not key:
            return ApiWriter(backend, client, '', conf.get('writing_model') if backend.get('key') ==
                             conf.get('writing_backend') else '', use_batch=False)
        if not key and backend.get('group') != 'local':
            return None
        model = conf.get('writing_model') if backend.get('key') == conf.get('writing_backend') else ''
        return ApiWriter(backend, client, key, model, use_batch=conf.get('batch_api', True))
    if kind == 'ollama':
        return LocalWriter(backend.get('model', ''), client, backend.get('base') or 'http://127.0.0.1:11434',
                           backend.get('key', ''))
    if kind in ('claude-code', 'codex'):
        return CliWriter(backend, conf.get('writing_model') if backend.get('key') == conf.get('writing_backend') else '')
    return None


def plan(jobs: list[dict], writer: Writer, pre: str, conf: dict, spent: int = 0) -> tuple[list[dict], dict]:
    """The jobs this writer may do within the daily budget (fewer papers when over), and their estimate.
    Local models are not limited by the budget."""
    if not writer.cloud:
        return jobs, estimate(jobs, pre, '', False)
    budget = int(conf.get('daily_token_budget') or 0)
    cap = float(conf.get('cost_cap_usd') or 0)
    keep = list(jobs)
    while keep:
        est = estimate(keep, pre, writer.model, writer.batch)
        over_tokens = budget and est['tokens'] + spent > budget
        over_cost = cap and (est['cost_usd'] is None or est['cost_usd'] > cap)
        if not over_tokens and not over_cost:
            return keep, est
        keep = keep[:-1]                                  # the lowest priority paper goes first
    return [], estimate([], pre, writer.model, writer.batch)


def write_all(jobs: list[dict], writers: list[Writer], pre: str, conf: dict, deadline: float | None = None,
              log=None) -> tuple[dict, list[dict]]:
    """Writes every job with the first writer that can, within the budget; returns ({job id: result}, usage rows).
    A result: {'article': validated dict, 'writer': name, 'usage': {...}}; jobs nobody could write are absent
    (the caller shows them as "abstract only")."""
    log = log or (lambda *a: None)
    results, rows, spent = {}, [], 0
    todo = list(jobs)
    for w in writers:
        if not todo:
            break
        allowed, est = plan(todo, w, pre, conf, spent)
        if not allowed:
            log('budget', w.name, est)
            continue
        try:
            out = w.write(allowed, pre, deadline)
        except Exception as exc:
            log('writer-error', w.name, str(exc)[:300])
            continue
        for j in allowed:
            if j['id'] not in out:
                continue
            text, usage = out[j['id']]
            try:
                art = validate(text)
            except SchemaError as exc:
                log('schema', w.name, str(exc))
                continue
            results[j['id']] = {'article': art, 'writer': w.name, 'usage': usage, 'model': w.model, 'key': w.key}
            rows.append(dict(usage, backend=w.key, group=w.group, model=w.model, cloud=w.cloud))
            if w.cloud:
                spent += int(usage.get('input_tokens') or 0) + int(usage.get('output_tokens') or 0)
        todo = [j for j in todo if j['id'] not in results]
    return results, rows
