"""Text that comes from external tools, made safe to show (Qt-free).

* ``plain()`` strips emoji and pictographic symbols from status lines, activity, tool names and model labels
  that Pi, its router extensions, Claude Code or Codex pass through (SPM Studio's interface uses line icons only).
* ``merge_final()`` replaces the streamed part of a message by the final text of that message, so a reply is
  never shown twice (stream + final glued together).
"""
from __future__ import annotations

import re

# Emoji, pictographs, dingbats, geometric status glyphs, keycaps, flags, variation selectors and joiners, as
# code point ranges (no glyph is written in the source). Plain punctuation and arrows used in sentences (→, ·, –)
# are kept.
_RANGES = (
    (0x1F000, 0x1FAFF),     # emoji, pictographs, symbols, flags (regional indicators), playing cards
    (0x1FB00, 0x1FBFF),
    (0x2300, 0x23FF),       # misc technical (watch, hourglass, media keys)
    (0x2460, 0x24FF),       # enclosed alphanumerics
    (0x25A0, 0x25FF),       # geometric shapes (squares, circles, triangles) used as coloured status marks
    (0x2600, 0x27BF),       # misc symbols and dingbats (sun, lightning, check marks, sparkles, crosses)
    (0x2900, 0x297F),       # supplemental arrows used as emoji
    (0x2B00, 0x2BFF),       # misc symbols and arrows (stars, big arrows, circles)
    (0x3030, 0x3030), (0x303D, 0x303D), (0x3297, 0x3297), (0x3299, 0x3299),
    (0xFE00, 0xFE0F),       # variation selectors
    (0x200D, 0x200D), (0x20E3, 0x20E3),     # zero-width joiner, combining keycap
    (0xE0000, 0xE007F),     # tag characters (subdivision flags)
)
_PICTO = re.compile('[' + ''.join(re.escape(chr(a)) + ('-' + re.escape(chr(b)) if b != a else '')
                                  for a, b in _RANGES) + ']')


def plain(text, limit: int | None = None) -> str:
    """``text`` without emoji / pictographic symbols, spaces tidied; ``limit`` cuts the result."""
    raw = str(text or '')
    out = _PICTO.sub('', raw)
    if out != raw:                               # a glyph removed: no dangling separator left in front
        out = out.lstrip(' \t|·:-')
    out = re.sub(r'[ \t]{2,}', ' ', out).strip()
    return out[:limit] if limit else out


def has_pictographs(text) -> bool:
    return bool(_PICTO.search(str(text or '')))


def merge_final(partial: str, streamed: str, final: str) -> str:
    """The run's text after one message ended: the ``streamed`` part of the current message (the end of
    ``partial``) is replaced by the message's ``final`` text. Never appends the same answer twice."""
    partial, streamed, final = str(partial or ''), str(streamed or ''), str(final or '')
    if streamed and partial.endswith(streamed):
        return partial[:len(partial) - len(streamed)] + final
    if streamed and streamed in partial:
        i = partial.rfind(streamed)
        return partial[:i] + final + partial[i + len(streamed):]
    if final.strip() and final.strip() in partial:
        return partial                          # already shown in full
    return partial + final


def final_text(message: dict) -> str:
    """The text of a finished assistant message (Pi ``message_end``). With OpenAI's phased output a message
    can hold a *commentary* text block and a *final_answer* block; the final answer alone is the reply."""
    blocks = [b for b in (message or {}).get('content') or [] if isinstance(b, dict) and b.get('type') == 'text']
    if not blocks:
        content = (message or {}).get('content')
        return content if isinstance(content, str) else ''

    def phase(block):
        sig = block.get('textSignature')
        if isinstance(sig, str) and '"phase"' in sig:
            m = re.search(r'"phase"\s*:\s*"([a-z_]+)"', sig)
            return m.group(1) if m else ''
        if isinstance(sig, dict):
            return str(sig.get('phase') or '')
        return str(block.get('phase') or '')
    finals = [b for b in blocks if phase(b) == 'final_answer']
    chosen = finals or blocks
    return '\n\n'.join(str(b.get('text') or '').strip() for b in chosen if str(b.get('text') or '').strip())
