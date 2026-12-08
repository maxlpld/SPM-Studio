"""The Daily Paper: a personalised newspaper of scientific papers, prepared by the engine (Qt-free).

Every day at the time the user sets, the engine collects new papers (arXiv, OpenAlex, Crossref, journal feeds,
Semantic Scholar), ranks them against the user's interests without any model in the cloud, picks a few, reads a
legal full text, writes a faithful and pedagogical presentation of each paper (the only cloud step), checks every
number and reference against the source, and publishes the edition in the app, as a print PDF and as an RSS feed.

Modules: ``settings`` (defaults and storage), ``profile`` (interests, fading focus), ``net`` (the one HTTP client),
``sources`` (collect and deduplicate), ``rank`` (score, MMR, local shortlist), ``edition`` (slots, reading time),
``fulltext`` (open access first, library access when allowed), ``write`` (the cloud call, budget, fallbacks),
``verify`` (faithfulness checks), ``render`` (HTML and PDF), ``printing`` (CUPS / Windows, paired devices),
``feed`` (RSS), ``feedback`` (ratings, tags, comments, writing notes), ``store`` (files in the data folder) and
``job`` (the schedule and the whole pipeline).

Nothing user-specific is written in this package: every value is a setting stored in the data folder, and every
secret goes to the keyring or the engine's vault.
"""
from __future__ import annotations

USER_AGENT_NAME = 'AgentHub'
