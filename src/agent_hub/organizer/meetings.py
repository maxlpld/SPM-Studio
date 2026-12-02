"""Meeting links (Qt-free): recognise video-call links, find them in an event, and choose how to join.

* :func:`detect` names the provider of one link (Zoom, Microsoft Teams, Google Meet, Webex, Jitsi, Whereby,
  GoTo Meeting, Skype, Slack huddles, Discord). Any other web address is a plain "Meeting link".
* :func:`event_link` looks, in order, at the event's video-call field, its URL, its location and its
  description. Outside the video-call field only a known provider counts, so a map link in the location is
  never taken for a meeting.
* :func:`join_targets` gives the addresses to try when the user presses Join: the provider's desktop-app link
  (``zoommtg://``, ``msteams:`` …) when the app is installed, then the https link (always last, so the
  default browser is the fallback). :func:`app_installed` checks the system for the app's link handler.

No provider has a line icon of its own in the icon set, so every provider uses the ``video`` line icon; the
``icon`` field is kept per provider so a drawn provider icon can be added later without changing callers.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import urllib.parse
from pathlib import Path

URL = re.compile(r'(?:https?://|(?:msteams|zoommtg|zoomus|slack|discord|jitsi-meet|webex|skype):)[^\s<>"\'\]\)]+',
                 re.I)
TRAILING = '.,;:!?»”’'

# id, label, host pattern (matched against "host/path"), desktop-app scheme ('' = browser only)
PROVIDERS = [
    ('zoom', 'Zoom', re.compile(r'^([a-z0-9-]+\.)*(zoom\.us|zoom\.com|zoomgov\.com)/(j|w|s|my|wc)/', re.I), 'zoommtg'),
    ('teams', 'Microsoft Teams', re.compile(r'^(teams\.microsoft\.com|teams\.live\.com|teams\.microsoft\.us)/'
                                             r'(l/meetup-join|meet|v2/\?meetingjoin|dl/launcher)', re.I), 'msteams'),
    ('meet', 'Google Meet', re.compile(r'^meet\.google\.com/[a-z0-9-]+', re.I), ''),
    ('webex', 'Webex', re.compile(r'^([a-z0-9-]+\.)*webex\.com/', re.I), ''),
    ('jitsi', 'Jitsi', re.compile(r'^(meet\.jit\.si|([a-z0-9-]+\.)*8x8\.vc|jitsi\.[a-z0-9.-]+)/[^/?#]+', re.I),
     'jitsi-meet'),
    ('whereby', 'Whereby', re.compile(r'^([a-z0-9-]+\.)*whereby\.com/[^/?#]+', re.I), ''),
    ('goto', 'GoTo Meeting', re.compile(r'^(global\.gotomeeting\.com/join|meet\.goto\.com|app\.goto\.com/meeting|'
                                        r'([a-z0-9-]+\.)?gotomeet\.me)/?', re.I), 'gotomeeting'),
    ('skype', 'Skype', re.compile(r'^(join\.skype\.com|meet\.lync\.com|([a-z0-9-]+\.)*skype\.com/(join|meet))/?',
                                  re.I), ''),
    ('slack', 'Slack huddle', re.compile(r'^(app\.slack\.com/huddle|[a-z0-9-]+\.slack\.com/huddle)/', re.I), 'slack'),
    ('discord', 'Discord', re.compile(r'^(discord\.com/channels|discord\.gg|discord\.com/invite|'
                                      r'discordapp\.com/channels)/', re.I), 'discord'),
]
LABELS = {p[0]: p[1] for p in PROVIDERS}
GENERIC = {'provider': 'link', 'label': 'Meeting link', 'icon': 'video'}

# ICS properties that hold the conference link itself
ICS_CONFERENCE_PROPS = ('X-GOOGLE-CONFERENCE', 'X-MICROSOFT-SKYPETEAMSMEETINGURL', 'X-MICROSOFT-ONLINEMEETINGCONFLINK',
                        'X-MICROSOFT-ONLINEMEETINGEXTERNALLINK', 'X-MS-OLK-CONFERENCEURL', 'CONFERENCE')


def find_urls(text: str) -> list[str]:
    """Every link in a text, trailing punctuation removed (Teams writes ``<https://…>``)."""
    out = []
    for m in URL.finditer(str(text or '')):
        url = m.group(0).rstrip(TRAILING)
        if url.count('(') < url.count(')'):
            url = url.rstrip(')')
        if url not in out:
            out.append(url)
    return out


def _host_path(url: str) -> str:
    parts = urllib.parse.urlsplit(url.strip())
    host = (parts.netloc or '').lower().split('@')[-1].split(':')[0]
    return host + (parts.path or '/') + (('?' + parts.query) if parts.query else '')


def detect(url: str) -> dict | None:
    """``{'url', 'provider', 'label', 'icon'}`` for a meeting link, ``GENERIC`` for any other web address,
    None for something that is not a link at all."""
    url = str(url or '').strip().strip('<>')
    if not url:
        return None
    if '://' not in url and not re.match(r'^(msteams|zoommtg|slack|discord):', url, re.I):
        if re.match(r'^[a-z0-9-]+(\.[a-z0-9-]+)+/', url, re.I):
            url = 'https://' + url                       # "zoom.us/j/123" pasted without the scheme
        else:
            return None
    scheme = url.split(':', 1)[0].lower()
    if scheme in ('msteams',):
        return {'url': url, 'provider': 'teams', 'label': LABELS['teams'], 'icon': 'video'}
    if scheme in ('zoommtg', 'zoomus'):
        return {'url': url, 'provider': 'zoom', 'label': LABELS['zoom'], 'icon': 'video'}
    if scheme not in ('http', 'https'):
        return None
    hp = _host_path(url)
    for pid, label, pattern, _scheme in PROVIDERS:
        if pattern.search(hp):
            return {'url': url, 'provider': pid, 'label': label, 'icon': 'video'}
    return dict(GENERIC, url=url)


def provider_links(text: str) -> list[dict]:
    """Known-provider meeting links in a free text (location, description)."""
    found = []
    for url in find_urls(text):
        hit = detect(url)
        if hit and hit['provider'] != 'link':
            found.append(hit)
    return found


def event_link(ev: dict) -> dict | None:
    """The meeting link of an event (or occurrence): ``{'url', 'provider', 'label', 'icon', 'source'}``."""
    if not ev:
        return None
    conference = str(ev.get('conference') or '').strip()
    if conference:
        hit = detect(conference) or (detect(find_urls(conference)[0]) if find_urls(conference) else None)
        if hit:
            return dict(hit, source='conference')
    for source in ('url', 'location', 'description'):
        hits = provider_links(ev.get(source) or '')
        if hits:
            return dict(hits[0], source=source)
    return None


def from_ics_props(props: dict) -> str:
    """The conference link of an imported event, from its conference properties ({NAME: value})."""
    for name in ICS_CONFERENCE_PROPS:
        for url in find_urls(props.get(name, '')):
            return url
    return ''


# ------------------------------------------------------------------------------------------ joining
def app_link(url: str) -> str:
    """The provider's desktop-app link for a meeting link ('' when the provider has none or the link does not
    carry enough to build one)."""
    hit = detect(url)
    if not hit:
        return ''
    url = hit['url']
    scheme = url.split(':', 1)[0].lower()
    if scheme not in ('http', 'https'):
        return url                                         # already an app link
    parts = urllib.parse.urlsplit(url)
    query = urllib.parse.parse_qs(parts.query)
    path = parts.path or '/'
    provider = hit['provider']
    if provider == 'zoom':
        m = re.match(r'^/(?:j|w|s)/(\d{6,13})', path)
        if not m:
            return ''
        bits = {'action': 'join', 'confno': m.group(1)}
        if query.get('pwd'):
            bits['pwd'] = query['pwd'][0]
        return f"zoommtg://{parts.netloc or 'zoom.us'}/join?" + urllib.parse.urlencode(bits)
    if provider == 'teams':
        if parts.netloc.lower() != 'teams.microsoft.com':
            return ''
        return 'msteams:' + path + (('?' + parts.query) if parts.query else '')
    if provider == 'jitsi':
        return f'jitsi-meet://{parts.netloc}{path}'
    if provider == 'goto':
        m = re.search(r'(\d{9,12})', path)
        return f'gotomeeting://SALaunch?Action=Join&MeetingID={m.group(1)}' if m else ''
    if provider == 'slack':
        m = re.match(r'^/huddle/(T[A-Z0-9]+)/(C[A-Z0-9]+|D[A-Z0-9]+|G[A-Z0-9]+)', path)
        return f'slack://channel?team={m.group(1)}&id={m.group(2)}' if m else ''
    if provider == 'discord':
        m = re.match(r'^/channels/(\d+|@me)/(\d+)', path)
        if m:
            return f'discord://-/channels/{m.group(1)}/{m.group(2)}'
        m = re.match(r'^/(?:invite/)?([A-Za-z0-9-]+)$', path)
        return f'discord://-/invite/{m.group(1)}' if m else ''
    return ''


def web_link(url: str) -> str:
    """The https form of a meeting link (an app link is turned back into https where it can be)."""
    hit = detect(url)
    if not hit:
        return ''
    url = hit['url']
    scheme = url.split(':', 1)[0].lower()
    if scheme in ('http', 'https'):
        return url
    if scheme == 'msteams':
        rest = url.split(':', 1)[1]
        return 'https://teams.microsoft.com' + (rest if rest.startswith('/') else '/' + rest)
    if scheme in ('zoommtg', 'zoomus'):
        parts = urllib.parse.urlsplit(url)
        q = urllib.parse.parse_qs(parts.query)
        if q.get('confno'):
            out = f"https://{parts.netloc or 'zoom.us'}/j/{q['confno'][0]}"
            return out + (f"?pwd={q['pwd'][0]}" if q.get('pwd') else '')
    return ''


def join_targets(url: str, installed=None) -> list[str]:
    """Addresses to open, in order, when the user presses Join: the desktop-app link when its app is installed
    (``installed(scheme) -> bool``, default :func:`app_installed`), then the https link."""
    installed = installed or app_installed
    out = []
    app = app_link(url)
    if app:
        scheme = app.split(':', 1)[0].lower()
        try:
            ok = bool(installed(scheme))
        except Exception:
            ok = False
        if ok:
            out.append(app)
    web = web_link(url)
    if web and web not in out:
        out.append(web)
    return out


MAC_APPS = {
    'zoommtg': ['zoom.us.app'],
    'msteams': ['Microsoft Teams.app', 'Microsoft Teams (work or school).app', 'Microsoft Teams classic.app'],
    'slack': ['Slack.app'],
    'discord': ['Discord.app'],
    'jitsi-meet': ['Jitsi Meet.app'],
    'gotomeeting': ['GoTo.app', 'GoTo Meeting.app', 'GoToMeeting.app'],
}
_installed_cache: dict[str, bool] = {}


def app_installed(scheme: str) -> bool:
    """True when this computer has an application registered for ``scheme`` (cached per run)."""
    scheme = str(scheme or '').lower().rstrip(':')
    if not scheme:
        return False
    if scheme in _installed_cache:
        return _installed_cache[scheme]
    found = False
    try:
        if sys.platform.startswith('win'):
            import winreg
            try:
                with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, scheme) as key:
                    winreg.QueryValueEx(key, 'URL Protocol')
                    found = True
            except OSError:
                found = False
        elif sys.platform == 'darwin':
            roots = [Path('/Applications'), Path.home() / 'Applications']
            found = any((r / name).exists() for r in roots for name in MAC_APPS.get(scheme, []))
        else:
            tool = shutil.which('xdg-mime')
            if tool:
                out = subprocess.run([tool, 'query', 'default', f'x-scheme-handler/{scheme}'], capture_output=True,
                                     text=True, timeout=3, env=dict(os.environ))
                found = bool(out.stdout.strip())
    except Exception:
        found = False
    _installed_cache[scheme] = found
    return found


def open_join(url: str, opener, installed=None) -> str:
    """Open the meeting with ``opener(address) -> bool`` (e.g. ``QDesktopServices.openUrl``): the app link
    first when its app is installed, the https link when that fails. Returns the address that opened ('' none)."""
    for target in join_targets(url, installed):
        try:
            if opener(target):
                return target
        except Exception:
            continue
    return ''
