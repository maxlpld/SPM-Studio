"""Signing in to the library proxy for the Daily Paper (Qt): the proxy's sign-in page in a window with its own
browser profile. The user signs in there (single sign-on and two-factor work as in any browser); when the window is
closed, the session cookies of the proxy's host are returned (``name=value; …``) for the engine to keep in the
keyring or its vault until they expire. Nothing is stored here and the profile is thrown away afterwards."""
from __future__ import annotations

import urllib.parse


def sign_in(url: str, parent=None) -> str:
    from PySide6.QtCore import QUrl
    from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout
    try:
        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
        from PySide6.QtWebEngineWidgets import QWebEngineView
    except ImportError:
        return ''
    host = urllib.parse.urlsplit(url).hostname or ''
    dialog = QDialog(parent)
    dialog.setWindowTitle('Library sign-in')
    dialog.resize(900, 720)
    lay = QVBoxLayout(dialog)
    lay.addWidget(QLabel('Sign in to your library. Close this window (Done) when you see the library page. Your '
                         "institution's terms of use for e-resources apply."))
    profile = QWebEngineProfile(dialog)                 # off the record: nothing written to disk
    cookies: dict[str, str] = {}

    def added(cookie):
        domain = str(cookie.domain()).lstrip('.')
        if host == domain or host.endswith('.' + domain):
            cookies[bytes(cookie.name()).decode()] = bytes(cookie.value()).decode()
    profile.cookieStore().cookieAdded.connect(added)
    view = QWebEngineView(dialog)
    view.setPage(QWebEnginePage(profile, view))
    view.load(QUrl(url))
    lay.addWidget(view, 1)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    buttons.button(QDialogButtonBox.StandardButton.Ok).setText('Done')
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    lay.addWidget(buttons)
    ok = dialog.exec()
    view.setPage(None)
    return '; '.join(f'{k}={v}' for k, v in cookies.items()) if ok else ''
