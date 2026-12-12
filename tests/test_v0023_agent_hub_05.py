"""v0.0.23: the bundled Agent Hub 0.5 — host contract 1.2 (SPM Studio's Pi setup under Agents › Pi, the literature
sources on the page named after SPM Studio, SPM Studio's own update action on the assistant's Updates page), one
shared engine with the Agent Hub app, and the workflow that follows every Agent Hub release."""
from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_host_contract_pages_and_update_action():
    from agent_hub import host as ah_host
    from spm_studio.assistant.host import SPMHost
    opened = []

    class Window:
        def open_settings(self, page='general'):
            opened.append(page)
    h = SPMHost(Window())
    # v0.0.24 (contract 1.3): pages are named by what they hold ("Literature", book icon), never "SPM Studio"
    assert h.contract == (1, 3) and ah_host.check_host(h) == ''
    pages = h.settings_pages()
    places = {entry[0]: entry[3] for entry in pages}
    assert places == {'SPM Studio Pi setup': 'agents', 'Literature': 'page'}
    assert [e[4] for e in pages if e[0] == 'Literature'] == ['book']
    action = h.update_action()
    assert action['label'] == 'Check for SPM Studio updates'
    action['open'](None)
    assert opened == ['updates']
    assert SPMHost(None).update_action() is None
    # the same data folder as the Agent Hub app: no second setup, whichever was installed first
    from agent_hub.paths import hub_dir
    assert Path(h.data_dir()) == Path(hub_dir())


def test_settings_show_literature_as_its_own_page_and_pi_setup_under_agents(monkeypatch):
    # v0.0.24: the page is "Literature" (named by its content, as requested), not "SPM Studio"
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication, QLabel
    QApplication.instance() or QApplication([])
    from agent_hub import host as ah_host
    from agent_hub.core import HubCore
    from agent_hub.ui.settings_dialog import SettingsDialog
    from spm_studio.assistant.host import SPMHost

    class Host(SPMHost):
        def settings_pages(self):
            return [('SPM Studio Pi setup', lambda parent: QLabel('pi setup page'), None, 'agents'),
                    ('Literature', lambda parent: QLabel('literature page'), None, 'page', 'book', 'Papers.')]
    ah_host.set_host(Host(None))
    core = HubCore()
    try:
        d = SettingsDialog(core)
        assert 'SPM Studio' not in d.pages and d.pages.index('Literature') == d.pages.index('Updates') - 1
        page = d.stack.widget(d.pages.index('Literature')).widget()
        texts = [w.text() for w in page.findChildren(QLabel)]
        assert 'literature page' in texts and 'pi setup page' not in texts
        agents = d.stack.widget(d.page_keys.index('agents')).widget()
        assert 'pi setup page' in [w.text() for w in agents.findChildren(QLabel)]
    finally:
        core.shutdown()
        ah_host.set_host(ah_host.Host())


def test_mona_compatibility_workflow_uses_only_the_builtin_token():
    """v0.0.33: Mona is a module; nothing is bundled, so the workflow only tests SPM Studio with the newest Mona."""
    text = (ROOT / '.github' / 'workflows' / 'mona-compatibility.yml').read_text(encoding='utf8')
    assert 'workflow_dispatch' in text and 'schedule' in text
    assert 'secrets.' not in text                         # only GITHUB_TOKEN (github.token)
    assert 'update_agent_hub' not in text and 'git push' not in text and 'gh pr create' not in text
    for os_name in ('ubuntu-latest', 'windows-latest', 'macos-latest'):
        assert os_name in text
    assert 'gh issue create' in text
    suite = (ROOT / '.github' / 'workflows' / 'test-suite.yml').read_text(encoding='utf8')
    assert 'tools/fetch_mona.py mona-release --pip' in suite and "grep -q 'SMOKE Mona: not installed' smoke.txt" in suite
    assert not (ROOT / 'tools' / 'update_agent_hub.py').exists() and not (ROOT / 'tools' / 'vendor_agent_hub.py').exists()


def test_installers_install_mona_from_the_download_or_keep_it():
    """v0.0.33: the "with Mona" download installs its release offline; an update keeps Mona for those who used it.
    0.0.36: what is installed is the Mona app itself (spm_studio.assistant.mona_app), not a module of SPM Studio."""
    for name in ('install_spm_studio_clean.sh', 'install_spm_studio_macos.sh'):
        text = (ROOT / name).read_text(encoding='utf8')
        assert 'mona_app install --from "$ROOT/mona"' in text and 'mona_app ensure' in text, name
        assert 'src/agent_hub' not in text and 'SPM_STUDIO_NO_STANDALONE_HUB=1' in text, name
    ps1 = (ROOT / 'install_spm_studio_windows.ps1').read_text(encoding='utf8')
    assert 'mona_app install --from $monaDir' in ps1 and 'mona_app ensure' in ps1 and 'src\\agent_hub' not in ps1
    for name in ('get-spm-studio.sh', 'get-spm-studio.ps1'):
        text = (ROOT / name).read_text(encoding='utf8')
        assert 'SPM_WITH_MONA' in text and 'Also install Mona' in text, name


