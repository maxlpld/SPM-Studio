"""Rules for the whole repository: nothing private in the public tree, English only, no emoji or font symbols in
the AI panel, the theme hooks of extensions, and a start that loads nothing of the AI panel."""
from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
from test_v007_updates_and_assistant import qt_home  # noqa: E402,F401  (the same isolated home + QApplication)


def test_main_window_starts_without_the_ai_panel(tmp_path):
    """No start-up cost: creating the main window loads nothing of the AI panel; the first click on its button does."""
    code = ('import sys\nfrom PySide6.QtWidgets import QApplication\napp = QApplication([])\n'
            'from spm_studio.ui.main_window import MainWindow\nw = MainWindow()\napp.processEvents()\n'
            "bad = sorted(m for m in sys.modules if m.startswith('spm_studio.assistant.') and m.split('.')[2] in "
            "('core', 'ui', 'agents', 'voice', 'store', 'models', 'accounts'))\n"
            "print('BAD', bad, flush=True)\nw.show()\nw.ai_toolbar_button.click()\napp.processEvents()\n"
            "print('OPEN', 'spm_studio.assistant.core' in sys.modules and w.ai_dock.is_open(), flush=True)\n"
            "w.close()\napp.processEvents()\n")
    env = {**os.environ, 'QT_QPA_PLATFORM': 'offscreen', 'PYTHONPATH': str(SRC), 'HOME': str(tmp_path),
           'USERPROFILE': str(tmp_path), 'XDG_DATA_HOME': str(tmp_path / 'd'), 'XDG_CONFIG_HOME': str(tmp_path / 'c'),
           'XDG_CACHE_HOME': str(tmp_path / 'k'), 'SPM_ASSISTANT_DATA': str(tmp_path / 'ai'),
           'SPM_ASSISTANT_NO_AUTO_REFRESH': '1'}
    out = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, env=env, timeout=240).stdout
    assert 'BAD []' in out, out
    assert 'OPEN True' in out, out


def test_no_emoji_or_font_symbols_in_the_ai_panel():
    banned = re.compile('[\U0001F000-\U0001FFFF\u2600-\u27bf\u2b00-\u2bff\u25a0-\u25ff\uff0b\u2318\u23e9-\u23fa]')
    offenders = []
    for path in (SRC / 'spm_studio' / 'assistant').rglob('*.py'):
        tree = ast.parse(path.read_text(encoding='utf8'))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and banned.search(node.value):
                offenders.append(f'{path.relative_to(SRC)}:{node.lineno}')
    assert not offenders, offenders
    from spm_studio.assistant import host
    assert host.Host().display_text('*' + chr(0x270E) + ' Editor: insert*') == '*Editor: insert*'


# The public client knows only the *public* verification key (update_config.json). Nothing of the private
# extension, its service, its admin console or its signing key may be here. Names are kept as hashes (first 16
# hex digits of SHA-256 of a word or a pair of words) so that this test does not contain them either.
PRIVATE_HASHES = {'0e2365b33be30d6d', '1c340d0edcc0d4f7', '21bf1cbf6d6cb895', '29ea2419bd2990dc', '74cf55f11db5d67d', '9b6d532ca9ab1d13', 'ab225843fda21ca5', 'c9d78a1e9c9656fd', 'd18c533d87b4ea1e', 'd1c128c18e18b5c8', 'fb45631099bb6147'}


def _private_names(text: str) -> list[str]:
    import hashlib
    words = re.findall(r'[A-Za-z_][A-Za-z0-9_-]*', text)
    return [w for w in words + [a + ' ' + b for a, b in zip(words, words[1:])]
            if hashlib.sha256(w.encode()).hexdigest()[:16] in PRIVATE_HASHES]


TOKENS = re.compile(r'gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|sk-(?:ant-)?[A-Za-z0-9]{32,}|'
                    r'AIza[0-9A-Za-z_-]{30,}|xox[abprs]-[0-9A-Za-z-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|'
                    r'ya29\.[0-9A-Za-z_-]{20,}')


def _tracked_files():
    try:
        out = subprocess.run(['git', '-C', str(ROOT), 'ls-files'], capture_output=True, text=True, check=True).stdout
        return [ROOT / f for f in out.splitlines() if f]
    except (OSError, subprocess.CalledProcessError):
        return [p for p in ROOT.rglob('*') if p.is_file() and '.git' not in p.parts]


def test_public_tree_privacy_scan():
    """No private extension, no signing key, no token, no personal path of this computer in the public tree."""
    home = str(Path.home())
    problems = []
    for path in _tracked_files():
        if not path.is_file() or path.suffix in ('.png', '.otf', '.ttf', '.sxm', '.gwy', '.ico', '.zip', '.npz',
                                                  '.jpg', '.pdf', '.icns'):
            continue
        if path.suffix in ('.b64', '.pem', '.key') or path.name in ('manifest.sig',):
            problems.append(f'{path.relative_to(ROOT)}: key-like file')
            continue
        try:
            text = path.read_text(encoding='utf8')
        except (UnicodeDecodeError, OSError):
            continue
        for name in _private_names(text):
            problems.append(f'{path.relative_to(ROOT)}: {name}')
        if TOKENS.search(text):
            problems.append(f'{path.relative_to(ROOT)}: token-like string')
        if len(home) > 6 and home not in ('/root',) and home in text:
            problems.append(f'{path.relative_to(ROOT)}: a path of this computer')
    assert not problems, problems


# ---------------------------------------------------------------- English only
FRENCH = ['vous', 'votre', 'vos', 'avec', 'dans', 'fichier', 'fichiers', 'paramètres', 'réglages', 'erreur',
          'enregistrer', 'annuler', 'ouvrir', 'fermer', 'merci', 'bonjour', 'modèle', 'télécharger', 'connexion',
          'être', 'sont', 'très', 'aussi', 'mais', 'une', 'les', 'cette', 'déjà', 'échec', 'réussi', 'aucun',
          'aucune', 'veuillez', 'cliquez', 'nouveau', 'nouvelle', 'dossier', 'supprimer', 'afficher', 'terminé',
          'chargement', 'précédent', 'suivant', 'quitter', 'outil', 'outils', 'analyse', 'ajuster', 'thème',
          'couleur', 'diapo', 'présentation', 'correctif', 'fonctionnalité', 'français']


WORD = re.compile(r'(?<![\w-])(' + '|'.join(map(re.escape, FRENCH)) + r')(?![\w-])', re.I)


REGEX = {'compile', 'search', 'match', 'sub', 'findall', 'fullmatch', 'split', 'finditer'}


def test_the_word_list_finds_french():
    assert WORD.search('Veuillez choisir un dossier') and not WORD.search('Choose a folder for the results.')


def test_user_visible_strings_are_english():
    """Every label, tooltip and message of SPM Studio is English."""
    found = []
    base = ROOT / 'src'
    for path in (base / 'spm_studio').rglob('*.py'):
        rel = path.relative_to(base).as_posix()
        tree = ast.parse(path.read_text(encoding='utf8'))
        parents = {c: n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
                continue
            p, skip = parents.get(node), False
            while p is not None and not skip:
                skip = (isinstance(p, ast.Call) and getattr(p.func, 'attr', getattr(p.func, 'id', '')) in REGEX) \
                    or (isinstance(p, ast.Expr) and isinstance(p.value, ast.Constant))
                p = parents.get(p)
            if not skip:
                found += [f'{rel}:{node.lineno}: {w}' for w in WORD.findall(node.value)]
    for path in list((base / 'spm_studio').rglob('*.json')) + list((base / 'spm_studio').rglob('*.md')):
        for w in WORD.findall(path.read_text(encoding='utf8', errors='ignore')):
            found.append(f'{path.relative_to(base)}: {w}')
    assert not found, found


# ---------------------------------------------------------------- theme hooks (used by extension themes)
def test_theme_hooks_change_nothing_by_default(qt_home):
    # v0.0.25: the logo and compact header rules changed on purpose (no logo in any theme); the hooks still work
    tmp_path, app = qt_home
    from spm_studio.shared import appearance
    from spm_studio.ui.main_window import MainWindow
    from spm_studio.documents.ui.common import HeaderBar, Ribbon
    win = MainWindow()
    win.resize(1440, 900)
    win.show()
    app.processEvents()
    seen = []
    win.themeApplied.connect(seen.append)
    # an extension's overlay is added for its own theme only, and a broken provider adds nothing (two theme changes
    # only: restyling the whole window takes minutes on the slow shared Windows runners)
    def provider(name, tokens):
        return '/* demo overlay */ QLabel { }' if name == 'porcelain' else ''

    def broken(name, tokens):
        raise RuntimeError('broken')
    appearance.register_theme_overlay(provider)
    appearance.register_theme_overlay(broken)
    try:
        assert appearance.theme_overlay('porcelain', {}) == '/* demo overlay */ QLabel { }'
        assert appearance.theme_overlay('graphite', {}) == ''
        win._apply_theme('the_grid')
        # v0.0.25: no theme shows the logo, and every theme fits the header (icons only when space runs out)
        assert seen == ['the_grid'] and not win.brand_visible() and not win.brand_mark.isVisible()
        assert '/* demo overlay */' not in app.styleSheet()
        assert HeaderBar.quiet is True and Ribbon.compact == 'auto'
        win.set_header_compact('off')
        labels = [b.text() for b in win._header_secondary()]
        assert all(labels)
        win._apply_theme('porcelain')
        assert seen == ['the_grid', 'porcelain'] and '/* demo overlay */' in app.styleSheet()
    finally:
        appearance.unregister_theme_overlay(provider)
        appearance.unregister_theme_overlay(broken)
    assert appearance.theme_overlay('porcelain', {}) == ''
    win.set_brand_visible(False)
    assert not win.brand_mark.isVisible() and not win.brand_copy.isVisible()
    win.set_brand_visible(True)                       # v0.0.25: ignored, the logo stays out of every theme
    assert not win.brand_mark.isVisible()
    # compact header: icons only, names kept as tooltips / accessible names, back to labels when switched off
    win.set_header_compact('on')
    for b in win._header_secondary():
        assert b.accessibleName() and b.toolTip() and b.property('compact')
    win.set_header_compact('off')
    assert [b.text() for b in win._header_secondary()] == labels
    win.close()
