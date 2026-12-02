"""The glossary of Agent Hub (docs/GLOSSARY.md), machine-readable: one word per concept.

``BANNED`` lists synonyms that must not appear in user-visible text, each with the word to use instead.
``ALLOWED`` lists phrases where a banned word is genuinely something else (a network connection, an OAuth client).
``WRITING`` lists generic phrasing that settings texts never use. ``problems(text)`` returns what is wrong with one
text; tests run it over every user-visible string and the user guides.
"""
from __future__ import annotations

import re

TERMS = {
    'engine': 'The part of Agent Hub that runs the AI work.',
    'server': 'A computer of yours, other than this one, that runs the engine.',
    'device': 'A phone, tablet or PC paired with a server.',
    'account': 'A cloud AI subscription or API key (or a local model server you added).',
    'agent': 'Pi, Claude Code or Codex.',
    'model': 'One AI model an account gives access to.',
    'routing': 'How Agent Hub picks the model when you choose Auto.',
    'approval': 'Your OK for one action an agent wants to take.',
    'full access': 'Agents run tools without asking for approval; sending still asks.',
}

BANNED = {
    r'\bbackends?\b': 'engine, account or model',
    r'\bhost engine\b': 'engine',
    r'(?<!agent )\bhub engine\b': 'engine',
    r'\bprovider connections?\b': 'account',
    r'\bconnections?\b': 'account',
    r'\bremote agent\b': 'My server (the mode) or server',
    r'\blocal agent\b': 'This computer (the mode)',
    r'\bremote engine\b': 'server',
    r'\bclients?\b': 'device',
    r'\bLLMs?\b': 'model',
    r'\bpermission requests?\b': 'approval',
    r'\byolo\b': 'full access',
    r'\bautonomy mode\b': 'full access',
    r'\bengine port\b': 'port (under Advanced)',
}

ALLOWED = [
    r'test(ing)? (the )?connection', r'connection test', r'(internet|network|secure|mail server|imap|smtp) connection',
    r'connection (failed|refused|lost|error|timed out)', r'no connection', r'oauth client', r'client (id|secret)',
    r'desktop client', r'mail client', r'web client', r'clients? of the (engine|api)', r'public client',
    r'\(client\) id',
]

WRITING = [r'\bnote that\b', r'\bthis allows you to\b', r'\ballows you to\b', r'\bseamless(ly)?\b', r'\bleverag\w*',
           r'\beffortless(ly)?\b', r'\bempower\w*']


def _strip_allowed(text: str) -> str:
    out = text
    for pattern in ALLOWED:
        out = re.sub(pattern, ' ', out, flags=re.I)
    return out


def problems(text: str, writing: bool = False) -> list[str]:
    """What is wrong with ``text``: banned synonyms (with the word to use) and, with ``writing``, generic phrasing."""
    found = []
    clean = _strip_allowed(str(text or ''))
    for pattern, instead in BANNED.items():
        m = re.search(pattern, clean, re.I)
        if m:
            found.append(f'"{m.group(0)}" → {instead}')
    if writing:
        for pattern in WRITING:
            m = re.search(pattern, clean, re.I)
            if m:
                found.append(f'"{m.group(0)}" (generic phrasing)')
    return found
