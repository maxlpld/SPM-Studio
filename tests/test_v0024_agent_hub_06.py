"""v0.0.24: Agent Hub 0.6 inside SPM Studio — the Literature page (flat sections, chevron "Advanced" parts, every
"&" shown, wrapped help), Agent Hub updated on its own (newest compatible copy at start, fallback to the bundled one),
and English only (a test flags French words in user-visible strings)."""
from __future__ import annotations

import ast
import hashlib
import json
import re
import subprocess
import sys
import textwrap
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
from test_v007_updates_and_assistant import qt_home  # noqa: E402,F401  (the same isolated home + QApplication)


def test_literature_page_is_flat_with_collapsible_advanced_parts(qt_home):
    tmp_path, app = qt_home
    from PySide6.QtWidgets import QAbstractButton, QGroupBox, QLabel, QMainWindow
    from spm_studio.assistant.literature_page import LiteraturePage
    from spm_studio.shared.collapsible import Collapsible
    page = LiteraturePage(QMainWindow(), embedded=True)
    page.resize(720, 900)
    page.show()
    app.processEvents()
    assert not page.findChildren(QGroupBox)                        # no box inside a box
    titles = [w.text() for w in page.findChildren(QLabel) if w.objectName() == 'hubSectionTitle']
    assert titles == ['Consensus', 'Zotero']
    assert 'Literature' not in [w.text() for w in page.findChildren(QLabel)]   # Agent Hub shows the page title
    for adv in (page.consensus_advanced, page.zotero_advanced):
        assert isinstance(adv, Collapsible) and adv.title().startswith('Advanced:')
        assert not adv.header.icon().isNull()
    assert not page.consensus_advanced.isChecked() and page.consensus_advanced.body.isHidden()
    page.consensus_advanced.setChecked(True)
    assert not page.consensus_advanced.body.isHidden()
    for w in page.findChildren(QAbstractButton):
        assert '&' not in w.text().replace('&&', ''), w.text()
    # empty status lines take no space; the help at the bottom is shown whole and wrapped
    assert page.literature_result.isHidden() and page.consensus_status.isHidden()
    agent = page.literature_agent
    assert agent.wordWrap() and agent.text()
    app.processEvents()
    if agent.isVisible():
        assert agent.heightForWidth(agent.width()) <= agent.height() + 1
    page.stop()
    page.close()
    # outside Agent Hub (tests, older callers) the page keeps its own title
    alone = LiteraturePage(QMainWindow())
    assert 'Literature' in [w.text() for w in alone.findChildren(QLabel)]
    alone.stop()
    alone.close()


def test_host_contract_1_3_reports_the_agent_hub_in_use():
    from agent_hub import host as ah_host
    from spm_studio.assistant import hub_versions
    from spm_studio.assistant.host import SPMHost
    assert hub_versions.NEEDS == ah_host.CONTRACT[:2] or hub_versions.NEEDS <= ah_host.CONTRACT
    info = SPMHost(None).agent_hub_versions()
    # v0.0.33: nothing comes with SPM Studio (Mona is a module): an empty "bundled" tells Mona's Updates page so
    assert info['bundled'] == '' and info['needs'] == (1, 3)
    assert info['restart'] is None                                # no window: nothing to restart


def _wheel(tmp: Path, version: str, broken: bool = False) -> tuple[Path, dict]:
    sys.path.insert(0, str(ROOT / 'src'))
    from spm_studio.assistant import mona_versions as versions
    src = tmp / f'pkg-{version}' / 'agent_hub'
    src.mkdir(parents=True)
    (src / '__init__.py').write_text(f"__version__ = '{version}'\n" + ("raise ImportError('x')\n" if broken else ''))
    (src / 'host.py').write_text('CONTRACT = (1, 3)\n')
    wheel = tmp / f'agent_hub-{version}-py3-none-any.whl'
    with zipfile.ZipFile(wheel, 'w') as z:
        for p in src.rglob('*'):
            z.write(p, 'agent_hub/' + p.relative_to(src).as_posix())
    return wheel, {'wheel_sha256': hashlib.sha256(wheel.read_bytes()).hexdigest(),
                   'tree_sha256': versions.tree_sha256(src)}


START = textwrap.dedent('''
    import json, sys
    sys.path.insert(0, sys.argv[1])
    from spm_studio.assistant import hub_versions
    hub_versions.activate()
    loaded = sys.modules.get('agent_hub')          # what SPM Studio loaded (nothing when Mona is off)
    imported, where = (loaded.__version__, loaded.__file__) if loaded is not None else ('', '')
    print(json.dumps(dict(hub_versions.info(), available=hub_versions.available(), imported=imported, file=where)))
''')


def _start(tmp_path, data):
    script = tmp_path / 'start.py'
    script.write_text(START, encoding='utf8')
    env = {'AGENT_HUB_DATA': str(data), 'SPM_STUDIO_NO_STANDALONE_HUB': '1', 'PATH': '/usr/bin:/bin',
           'HOME': str(tmp_path / 'home'), 'XDG_CONFIG_HOME': str(tmp_path / 'config'),
           'APPDATA': str(tmp_path / 'appdata'), 'SYSTEMROOT': __import__('os').environ.get('SYSTEMROOT', '')}
    done = subprocess.run([sys.executable, '-I', str(script), str(ROOT / 'src')], capture_output=True, text=True,
                          env=env, timeout=120, cwd=tmp_path)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_spm_studio_starts_the_newest_compatible_mona_and_falls_back(tmp_path):
    """v0.0.33: the newest compatible copy among the module copies and the one in this Python environment (the test
    environment has the newest Mona release); a copy that fails is skipped with one line; Uninstall means none."""
    sys.path.insert(0, str(ROOT / 'src'))
    from spm_studio.assistant import mona_versions as versions
    import agent_hub
    env_version = agent_hub.__version__
    data = tmp_path / 'data'
    root = data / 'versions'
    res = _start(tmp_path, data)
    assert res['source'] == 'environment' and res['imported'] == env_version and res['note'] == ''
    newer = '.'.join(map(str, versions.parse_version(env_version)[:2])) + '.99'
    wheel, sums = _wheel(tmp_path, newer)
    versions.install_wheel(wheel, sums['wheel_sha256'], sums, root=root, needs=(1, 3))
    res = _start(tmp_path, data)
    assert res['source'] == 'user' and res['imported'] == newer and str(root) in res['file']
    assert res['active'] == newer and res['bundled'] == ''
    # it fails to load: the next copy, said in one line, and the failed version is skipped from then on
    (root / newer / 'agent_hub' / '__init__.py').write_text(f"__version__ = '{newer}'\nraise ImportError('x')\n")
    res = _start(tmp_path, data)
    assert res['imported'] == env_version and res['source'] == 'environment'
    assert res['note'].startswith(f'Mona {newer} could not be loaded')
    assert newer in versions.read_state(root)['failed']
    # Uninstall Mona: SPM Studio starts without it
    (tmp_path / 'config' / 'spm-studio-ai').mkdir(parents=True, exist_ok=True)
    (tmp_path / 'config' / 'spm-studio-ai' / 'mona.json').write_text('{"enabled": false}')
    res = _start(tmp_path, data)
    assert res['source'] == 'off' and res['available'] is False and res['imported'] == ''


# ---------------------------------------------------------------- English only
FRENCH = ['vous', 'votre', 'vos', 'avec', 'dans', 'fichier', 'fichiers', 'paramètres', 'réglages', 'erreur',
          'enregistrer', 'annuler', 'ouvrir', 'fermer', 'merci', 'bonjour', 'modèle', 'télécharger', 'connexion',
          'être', 'sont', 'très', 'aussi', 'mais', 'une', 'les', 'cette', 'déjà', 'échec', 'réussi', 'aucun',
          'aucune', 'veuillez', 'cliquez', 'nouveau', 'nouvelle', 'dossier', 'supprimer', 'afficher', 'terminé',
          'chargement', 'précédent', 'suivant', 'quitter', 'outil', 'outils', 'analyse', 'ajuster', 'thème',
          'couleur', 'diapo', 'présentation', 'correctif', 'fonctionnalité', 'français']
WORD = re.compile(r'(?<![\w-])(' + '|'.join(map(re.escape, FRENCH)) + r')(?![\w-])', re.I)
# words SPM Studio *recognises* in what a user writes (they suggest a project for a French request; never shown)
ALLOWED = {('spm_studio/assistant/host.py', w) for w in ('outil', 'analyse', 'ajuster', 'thème', 'couleur', 'diapo',
                                                        'présentation', 'correctif', 'fonctionnalité')}
REGEX = {'compile', 'search', 'match', 'sub', 'findall', 'fullmatch', 'split', 'finditer'}


def test_the_word_list_finds_french():
    assert WORD.search('Veuillez choisir un dossier') and not WORD.search('Choose a folder for the results.')


def test_user_visible_strings_are_english():
    """Every label, tooltip and message of SPM Studio is English (Agent Hub has the same test for its own code)."""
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
                found += [f'{rel}:{node.lineno}: {w}' for w in WORD.findall(node.value)
                          if (rel, w.lower()) not in ALLOWED]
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


def test_slides_help_text_wraps(qt_home, tmp_path):
    tmp, app = qt_home
    from PySide6.QtWidgets import QLabel
    from spm_studio.documents import deck
    from spm_studio.documents.ui.common import HeaderBar, Ribbon
    from spm_studio.documents.ui.slides_editor import PresentationWindow
    win = PresentationWindow(deck.create_project(tmp_path, 'Talk'))
    win.resize(1280, 800)
    win.show()
    app.processEvents()
    hint = next(w for w in win.findChildren(QLabel) if w.text().startswith('Select an item on the slide'))
    assert hint.wordWrap()
    HeaderBar.set_quiet(True)
    Ribbon.set_compact('on')
    try:
        assert not win.header.brand.isVisible() and not win.header.kind.isVisible()
        assert win.header.title.isVisible()
        ribbon = win.findChild(Ribbon)
        assert ribbon._buttons() and all(b.toolTip() or b.accessibleName() for b in ribbon._buttons())
    finally:
        HeaderBar.set_quiet(False)
        Ribbon.set_compact('off')
    assert win.header.brand.isVisible()
    win.close()
