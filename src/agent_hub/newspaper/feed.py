"""The RSS feed for a Magic Mirror (``GET /feed/daily-paper.rss?token=…``).

Titles, the one-line "why chosen", authors, venue and the DOI link of the recent editions — no images and no
commentary beyond that one line. The feed is served only where the engine is reachable (this computer, or the
tailnet through Tailscale Serve: the engine's host check applies), and only with the feed's own token, which the
user can regenerate in Settings › Daily Paper.
"""
from __future__ import annotations

import datetime as dt
import secrets
from email.utils import format_datetime
from xml.sax.saxutils import escape

MAX_ITEMS = 30


def new_token() -> str:
    return secrets.token_urlsafe(24)


def token_ok(given: str, expected: str) -> bool:
    return bool(expected) and bool(given) and secrets.compare_digest(str(given), str(expected))


def _date(text: str) -> str:
    try:
        d = dt.datetime.fromisoformat(str(text)[:10]).replace(hour=6, tzinfo=dt.timezone.utc)
    except ValueError:
        d = dt.datetime.now(dt.timezone.utc)
    return format_datetime(d)


def rss(editions: list[dict], link: str = '') -> str:
    items = []
    for e in editions:
        for a in e.get('articles') or []:
            url = ('https://doi.org/' + a['doi']) if a.get('doi') else \
                  ('https://arxiv.org/abs/' + a['arxiv']) if a.get('arxiv') else ''
            authors = ', '.join((a.get('authors') or [])[:4]) + (' et al.' if len(a.get('authors') or []) > 4 else '')
            desc = ' · '.join(x for x in (a.get('reason', ''), authors, a.get('venue', '')) if x)
            items.append(
                '<item>'
                f'<title>{escape(a.get("title", ""))}</title>'
                + (f'<link>{escape(url)}</link>' if url else '')
                + f'<description>{escape(desc)}</description>'
                f'<guid isPermaLink="false">{escape(e["id"] + "/" + a["id"])}</guid>'
                f'<pubDate>{_date(e.get("date", ""))}</pubDate>'
                '</item>')
            if len(items) >= MAX_ITEMS:
                break
        if len(items) >= MAX_ITEMS:
            break
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>'
            '<title>The Daily Paper</title>'
            f'<link>{escape(link or "http://127.0.0.1/")}</link>'
            '<description>Papers chosen for you by Agent Hub</description>'
            f'<lastBuildDate>{format_datetime(dt.datetime.now(dt.timezone.utc))}</lastBuildDate>'
            + ''.join(items) + '</channel></rss>\n')
