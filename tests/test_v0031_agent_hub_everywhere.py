"""SPM Studio 0.0.31 — with Agent Hub 0.9.2: SPM Studio's calendar, to-do and notes open the same Agent Hub web
pages as the app and the phone, from the same engine (the user's server when "My server" is chosen); the panel opens
what the Agent Hub app opens; with an older bundled Agent Hub everything stays as before (native windows)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip('PySide6')


class FakeAssistant:
    def __init__(self, answer=True):
        self.pages = []
        self.answer = answer

    def open_page(self, page, detach=False):
        self.pages.append((page, detach))
        return object() if self.answer else None


@pytest.fixture
def organizer(monkeypatch, tmp_path):
    monkeypatch.setenv('HOME', str(tmp_path))
    from agent_hub import settings as hub_settings, shell
    from spm_studio.assistant import organizer as org_mod
    opened = []
    import agent_hub.ui.organizer.windows as windows
    monkeypatch.setattr(windows, 'open_window', lambda which, ident='', **kw: opened.append(which) or which)
    monkeypatch.setattr(shell, 'webengine_available', lambda: True)
    main = SimpleNamespace(ai_dock=FakeAssistant())
    org = org_mod.Organizer(None)
    org.main_window = main
    monkeypatch.setattr(org_mod.Organizer, 'organizer', lambda self: None)
    return SimpleNamespace(org=org, main=main, opened=opened, settings=hub_settings, shell=shell, mod=org_mod)


def _new_agent_hub(monkeypatch, env, choice):
    monkeypatch.setattr(env.settings, 'interface_choice', lambda conf: choice, raising=False)
    monkeypatch.setattr(env.shell.HubWebDock, 'open_page', lambda self, page, detach=False: None, raising=False)
    monkeypatch.setattr(env.mod.Organizer, '_conf', lambda self: {})


def test_pages_open_in_the_agent_hub_web_panel(organizer, monkeypatch):
    _new_agent_hub(monkeypatch, organizer, (True, 'https://host.example.org'))
    organizer.org.open('todo')
    organizer.org.open('notes')
    organizer.org.open('calendar')
    assert organizer.main.ai_dock.pages == [('todo', False), ('notes', False), ('calendar', True)]
    assert organizer.opened == []                                   # no native window, no local copy of the data


def test_native_windows_when_the_native_interface_is_chosen_or_the_panel_cannot_show_it(organizer, monkeypatch):
    _new_agent_hub(monkeypatch, organizer, (False, ''))
    organizer.org.open('todo')
    organizer.org.open('notes')                                     # the native to-do window holds the notes
    assert organizer.opened == ['todo', 'todo'] and organizer.main.ai_dock.pages == []
    _new_agent_hub(monkeypatch, organizer, (True, ''))
    organizer.main.ai_dock.answer = False
    organizer.org.open('calendar')
    assert organizer.opened[-1] == 'calendar'


def test_an_older_bundled_agent_hub_keeps_the_native_windows(organizer, monkeypatch):
    monkeypatch.delattr(organizer.settings, 'interface_choice', raising=False)
    monkeypatch.setattr(organizer.mod.Organizer, '_conf', lambda self: {})
    organizer.org.open('calendar')
    assert organizer.opened == ['calendar'] and organizer.main.ai_dock.pages == []


def test_no_local_reminders_when_the_server_keeps_the_calendar(organizer, monkeypatch):
    _new_agent_hub(monkeypatch, organizer, (True, 'https://host.example.org'))
    import agent_hub.ui.organizer.notifier as notifier
    started = []
    monkeypatch.setattr(notifier, 'Notifier', lambda *a, **k: started.append(1))
    organizer.org._start()
    assert started == []


def test_the_panel_opens_what_the_agent_hub_app_opens(monkeypatch, tmp_path):
    from agent_hub import settings as hub_settings
    from spm_studio.assistant.controller import AssistantController
    ctrl = AssistantController(None)
    ctrl.host = SimpleNamespace(data_dir=lambda: tmp_path)
    monkeypatch.setattr(hub_settings, 'load', lambda root: {'mode': 'remote', 'remote_url': 'https://host.example.org',
                                                            'interface': 'native'})
    monkeypatch.setattr(hub_settings, 'interface_choice',
                        lambda conf: (True, conf['remote_url']) if conf.get('mode') == 'remote' else (True, ''),
                        raising=False)
    assert ctrl._choice() == (True, 'https://host.example.org')
    assert ctrl.uses_server()
    monkeypatch.delattr(hub_settings, 'interface_choice')          # older Agent Hub: its own setting, as before
    assert ctrl._choice() == (False, 'https://host.example.org')
