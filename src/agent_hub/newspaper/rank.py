"""Stages 2 and 3 — rank the candidates without the cloud.

Score = similarity to the interest profile (embeddings from a local model through Ollama, or TF-IDF in pure Python
when no local model is set) + weights learned from the user's ratings (topic, source, venue, slot) + quality
signals (venue weight, citation velocity, followed authors) − already shown; muted topics are removed. The order is
then diversified with Maximal Marginal Relevance. A local model may read the top K titles and abstracts and give a
0–10 score with a one-line reason (``shortlist``); without one, the stage-2 order stays.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re
from collections import Counter

TOKEN = re.compile(r'[a-z0-9][a-z0-9-]*')
METHOD_WORDS = re.compile(r'\b(using|we use|we used|measur\w*|method\w*|techniqu\w*|spectroscop\w*|microscop\w*|'
                          r'simulat\w*|model\w*|calculat\w*|fabricat\w*|synthes\w*|characteri[sz]\w*|imag\w*|'
                          r'experiment\w*|algorithm\w*|instrument\w*|deposit\w*|grown|growth|probe\w*|'
                          r'diffraction|resolution|setup|apparatus|protocol)\b', re.I)
STOP = set('''a an and are as at be by for from has have in is it its of on or that the this to was were with we
our their these those which into using use used can may also than then there here such not but more most new
study results paper show shows shown based via between over under within without about after before during per'''
           .split())


def tokens(text: str) -> list[str]:
    """Words (no stop words) and two-word phrases ("topic a", "thin films"): phrases tell apart subjects that
    share a word."""
    raw = TOKEN.findall(str(text or '').lower())
    words = [t for t in raw if t not in STOP and len(t) > 1]
    pairs = [f'{a} {b}' for a, b in zip(raw, raw[1:]) if not (a in STOP or (b in STOP and len(b) > 1))]
    return words + pairs


def paper_text(p: dict) -> str:
    return f"{p.get('title', '')}. {p.get('abstract', '')}"


def method_text(text: str) -> str:
    """The sentences of a text that describe how (methods, techniques, instruments)."""
    sentences = re.split(r'(?<=[.!?])\s+', str(text or ''))
    return ' '.join(s for s in sentences if METHOD_WORDS.search(s))


def subject_text(text: str) -> str:
    sentences = re.split(r'(?<=[.!?])\s+', str(text or ''))
    return ' '.join(s for s in sentences if not METHOD_WORDS.search(s)) or str(text or '')


# ---------------------------------------------------------------- embedders
class TfidfEmbedder:
    """Sparse TF-IDF vectors (pure Python); fitted on the candidates and the profile of one edition."""
    name = 'tf-idf'

    def __init__(self, corpus: list[str]):
        docs = [set(tokens(t)) for t in corpus]
        n = max(1, len(docs))
        df = Counter(w for d in docs for w in d)
        self.idf = {w: math.log((1 + n) / (1 + c)) + 1.0 for w, c in df.items()}
        self.default_idf = math.log(1 + n) + 1.0

    def embed(self, texts: list[str]) -> list[dict]:
        out = []
        for t in texts:
            tf = Counter(tokens(t))
            vec = {w: (1 + math.log(c)) * self.idf.get(w, self.default_idf) for w, c in tf.items()}
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            out.append({w: v / norm for w, v in vec.items()})
        return out


class OllamaEmbedder:
    """Dense vectors from a local embedding model (Ollama ``/api/embed``), through the newspaper's client."""

    def __init__(self, model: str, client, base: str = 'http://127.0.0.1:11434'):
        self.model, self.client, self.base = model, client, base.rstrip('/')
        self.name = 'ollama:' + model

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for i in range(0, len(texts), 32):
            data = self.client.post(self.base + '/api/embed', json_body={'model': self.model,
                                                                         'input': texts[i:i + 32]}).json()
            out.extend(data.get('embeddings') or [])
        if len(out) != len(texts):
            raise RuntimeError('the embedding model returned the wrong number of vectors')
        return out


def cosine(a, b) -> float:
    if isinstance(a, dict):
        if len(a) > len(b):
            a, b = b, a
        return sum(v * b.get(k, 0.0) for k, v in a.items())
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def make_embedder(conf: dict, client, corpus: list[str], base: str = 'http://127.0.0.1:11434'):
    """The local embedding model when one is set and answers, else TF-IDF."""
    if conf.get('embedding_model'):
        emb = OllamaEmbedder(conf['embedding_model'], client, base)
        try:
            emb.embed(['probe'])
            return emb
        except Exception:
            pass
    return TfidfEmbedder(corpus)


# ---------------------------------------------------------------- scoring
def age_years(p: dict, today: dt.date) -> float:
    try:
        d = dt.date.fromisoformat((p.get('date') or '')[:10].ljust(10, '1')[:10].replace('-00', '-01'))
    except ValueError:
        return 0.0
    return max(0.0, (today - d).days / 365.25)


def citation_velocity(p: dict, today: dt.date) -> float:
    return math.log1p(int(p.get('cited_by') or 0)) / (1.0 + age_years(p, today))


def score(papers: list[dict], profile, embedder, weights: dict | None = None, shown: set | None = None,
          today: dt.date | None = None) -> list[dict]:
    """Scores every candidate (``score``, ``score_parts``), drops muted ones, sorts by score."""
    weights = weights or {}
    shown = shown or set()
    today = today or dt.date.today()
    anchors = profile.anchors()
    kept = [p for p in papers if not profile.muted(p) and not p.get('retracted')]
    if not kept:
        return []
    texts = [paper_text(p) for p in kept]
    vecs = embedder.embed(texts + [a[0] for a in anchors]) if anchors else embedder.embed(texts)
    pv, av = vecs[:len(kept)], vecs[len(kept):]
    total_w = sum(w for _t, w in anchors) or 1.0
    topic_w, source_w, venue_w = (weights.get('topic') or {}), (weights.get('source') or {}), (weights.get('venue') or {})
    for p, v in zip(kept, pv):
        p['_vec'] = v
        if anchors:
            sims = [cosine(v, a) for a in av]
            best = max(s * w for s, (_t, w) in zip(sims, anchors))
            mean = sum(s * w for s, (_t, w) in zip(sims, anchors)) / total_w
            sim = 0.7 * best + 0.3 * mean
        else:
            sim = 0.0
        learned = sum(topic_w.get(c.lower(), 0.0) for c in p.get('concepts') or []) + \
            sum(source_w.get(s, 0.0) for s in p.get('sources') or [])
        learned = max(-0.3, min(0.3, learned))
        quality = 0.05 * min(2.0, citation_velocity(p, today)) + max(-0.2, min(0.2, venue_w.get(
            (p.get('venue') or '').lower(), 0.0))) + (0.15 if profile.followed(p) else 0.0)
        penalty = 1.0 if p.get('id') in shown else 0.0
        p['score_parts'] = {'similarity': round(sim, 4), 'learned': round(learned, 4), 'quality': round(quality, 4),
                            'shown': -penalty}
        p['score'] = round(sim + learned + quality - penalty, 4)
    kept.sort(key=lambda p: -p['score'])
    return kept


def mmr(papers: list[dict], k: int, lam: float = 0.7) -> list[dict]:
    """Maximal Marginal Relevance: relevant, but not five versions of the same story."""
    pool = [p for p in papers if '_vec' in p]
    chosen: list[dict] = []
    while pool and len(chosen) < k:
        def value(p):
            redundancy = max((cosine(p['_vec'], c['_vec']) for c in chosen), default=0.0)
            return lam * p['score'] - (1 - lam) * redundancy
        best = max(pool, key=value)
        chosen.append(best)
        pool.remove(best)
    return chosen


def exploration_scores(papers: list[dict], profile, embedder) -> list[tuple[float, dict]]:
    """Close in method, technique or physics, further away in subject: (score, paper), best first."""
    anchors = profile.anchors()
    if not anchors or not papers:
        return []
    prof_text = ' '.join(t for t, _w in anchors)
    prof_method = method_text(prof_text) or prof_text
    prof_subject = subject_text(prof_text)
    texts = []
    for p in papers:
        t = paper_text(p)
        texts += [method_text(t) or t, subject_text(t)]
    vecs = embedder.embed(texts + [prof_method, prof_subject])
    pm, ps = vecs[-2], vecs[-1]
    out = []
    for i, p in enumerate(papers):
        m, s = cosine(vecs[2 * i], pm), cosine(vecs[2 * i + 1], ps)
        p['exploration'] = {'method': round(m, 4), 'subject': round(s, 4)}
        if m > 0 and m > s:
            out.append((round(m - s, 4), p))
    out.sort(key=lambda x: -x[0])
    return out


# ---------------------------------------------------------------- stage 3: local shortlist
SHORTLIST_PROMPT = ('You rate scientific papers for one reader. Reader interests:\n{profile}\n\nPaper:\nTitle: {title}\n'
                    'Abstract: {abstract}\n\nAnswer with JSON only: {{"score": <0-10>, "one_line_reason": "<why this '
                    'reader may care, at most 20 words>"}}')


def parse_judge(text: str) -> dict | None:
    m = re.search(r'\{.*\}', str(text or ''), re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
        s = float(data.get('score'))
    except (ValueError, TypeError):
        return None
    return {'score': max(0.0, min(10.0, s)), 'reason': str(data.get('one_line_reason', ''))[:200]}


def shortlist(papers: list[dict], profile, judge, k: int = 20) -> list[dict]:
    """``judge(prompt) -> text`` (a local model). Re-orders the top ``k``; the rest keep their order."""
    if judge is None or not papers:
        return papers
    head, tail = papers[:k], papers[k:]
    prof = '\n'.join(f'- {t} (weight {w:.2f})' for t, w in profile.anchors())[:2000]
    for p in head:
        try:
            got = parse_judge(judge(SHORTLIST_PROMPT.format(profile=prof, title=p.get('title', ''),
                                                             abstract=p.get('abstract', '')[:2500])))
        except Exception:
            got = None
        if got:
            p['judge'] = got
            p['reason'] = got['reason']
    if not any('judge' in p for p in head):
        return papers                                         # the local model did not answer: stage-2 order
    head.sort(key=lambda p: -((p.get('judge') or {}).get('score', 0) / 10.0 * 0.6 + p['score'] * 0.4))
    return head + tail


def ollama_judge(model: str, client, base: str = 'http://127.0.0.1:11434'):
    def judge(prompt: str) -> str:
        data = client.post(base.rstrip('/') + '/api/generate', json_body={
            'model': model, 'prompt': prompt, 'stream': False, 'format': 'json'}, timeout=120).json()
        return data.get('response', '')
    return judge
