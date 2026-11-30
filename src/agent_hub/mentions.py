"""Hand one message to another AI from the chat (Qt-free).

``@claude``, ``@codex``, ``@pi``, ``@local`` (anywhere in the message, case-insensitive) or a plain request at the
start of the message such as "ask Claude …", "ask Codex to …", "demande à Claude …". The message is sent to that
backend in the same chat; the explicit choice is never re-routed (see ``scheduler.plan(explicit=True)``).
"""
from __future__ import annotations

import re

# alias → canonical target
ALIASES = {'claude': 'claude', 'claude-code': 'claude', 'claudecode': 'claude', 'cc': 'claude',
           'codex': 'codex', 'chatgpt': 'codex', 'gpt': 'codex', 'openai': 'codex',
           'pi': 'pi', 'local': 'local', 'ollama': 'local', 'qwen': 'local'}
TARGETS = {'claude': ('Claude Code', 'claude-code'), 'codex': ('Codex', 'codex'), 'pi': ('Pi', 'pi'),
           'local': ('Local model', '')}
# what the composer offers when "@" is typed: (mention, description)
SUGGESTIONS = [('@claude', 'Send this message to Claude Code'), ('@codex', 'Send this message to Codex'),
               ('@pi', 'Send this message to Pi'), ('@local', 'Send this message to a local model')]

_AT = re.compile(r'(?<![\w@.])@(claude-code|claudecode|claude|codex|chatgpt|gpt|openai|pi|local|ollama|qwen|cc)\b'
                 r'[,:]?\s*', re.I)
_ASK = re.compile(r'^\s*(?:please\s+|can you\s+|could you\s+)?(?:ask|demande\s+(?:à|a)|frag(?:e)?)\s+'
                  r'(claude(?:\s+code)?|codex|chatgpt|pi|the\s+local\s+model|local\s+model|ollama)\b'
                  r'(?:\s+(?:to|if|whether|si|de|d\'|ob))?[\s,:]*(.*)$', re.I | re.S)


def target_of(word: str) -> str:
    word = re.sub(r'\s+', ' ', word.strip().lower())
    if word.startswith('claude'):
        return 'claude'
    if 'local' in word or word == 'ollama':
        return 'local'
    return ALIASES.get(word.replace(' ', '-'), ALIASES.get(word, ''))


def pick_local(backends: list[dict]) -> dict | None:
    """The local model for ``@local``: a mid-size Ollama model (the smallest one is usually the Judge), else any
    local connection."""
    local = sorted([b for b in backends if b.get('kind') == 'ollama'], key=lambda b: b.get('size', 0))
    if len(local) > 1:
        local = local[1:] + local[:1]
    local += [b for b in backends if b.get('kind') == 'api' and b.get('group') == 'local']
    return local[0] if local else None


def parse(text: str, backends: list[dict]) -> dict | None:
    """``{'target', 'key', 'label', 'text', 'available'}`` when the message names another AI, else None.
    ``text`` is the message without the mention (the original one when nothing else is left)."""
    text = str(text or '')
    target, rest = '', text
    m = _AT.search(text)
    if m:
        target = target_of(m.group(1))
        rest = (text[:m.start()] + text[m.end():]).strip()
    else:
        m = _ASK.match(text)
        if m:
            target = target_of(m.group(1))
            rest = text.strip()                 # "ask Claude whether …" reads fine as the message itself
    if not target:
        return None
    label, key = TARGETS[target]
    if target == 'local':
        found = pick_local(backends)
    else:
        found = next((b for b in backends if b.get('key') == key), None)
    return {'target': target, 'key': found['key'] if found else key, 'label': found['label'] if found else label,
            'text': rest or text, 'available': found is not None}
