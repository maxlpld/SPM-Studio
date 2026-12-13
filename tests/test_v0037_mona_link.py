"""0.0.37: the link with Mona no longer depends on the version of the Mona app on this computer: when its
``link`` command is missing (an app older than 0.18) or its command is not found, SPM Studio reads where Mona's
engine is from Mona's own settings; and when the link does not work, SPM Studio says why."""
from __future__ import annotations

import json
import sys
import types

import pytest


@pytest.fixture
def mona_home(tmp_path, monkeypatch):
    monkeypatch.setenv('AGENT_HUB_DATA', str(tmp_path / 'mona'))
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    (tmp_path / 'mona' / 'hub').mkdir(parents=True)
    return tmp_path / 'mona' / 'hub'


def _old_mona(tmp_path, monkeypatch):
    old = tmp_path / 'agent-hub'
    old.write_text('#!/bin/sh\necho "usage: agent-hub [-h]"\nexit 2\n')
    old.chmod(0o755)
    monkeypatch.setenv('SPM_MONA_COMMAND', str(old))


def test_an_older_mona_app_still_links_to_the_server(mona_home, tmp_path, monkeypatch):
    from spm_studio.assistant import mona_app
    _old_mona(tmp_path, monkeypatch)
    (mona_home / 'settings.json').write_text(json.dumps({'mode': 'remote', 'remote_url': 'https://selene.example:8443/'}))
    asked = []
    fake = types.ModuleType('keyring')
    fake.get_password = lambda service, name: (asked.append((service, name)), 'device-token')[1]
    monkeypatch.setitem(sys.modules, 'keyring', fake)
    monkeypatch.setattr(mona_app, '_hello', lambda url, timeout=4.0: {'version': '0.20.0', 'contract': [1, 7]})
    where = mona_app.link(register={'id': 'spm-studio'})
    assert where['mode'] == 'server' and where['url'] == 'https://selene.example:8443' and where['token'] == 'device-token'
    assert where['running'] and where['native'] is True
    assert asked == [('spm-studio-ai', 'agent-hub-server:https://selene.example:8443')]
    assert mona_app.explain(where) == ''


def test_the_reason_is_said_when_the_link_cannot_work(mona_home, tmp_path, monkeypatch):
    from spm_studio.assistant import mona_app
    _old_mona(tmp_path, monkeypatch)
    (mona_home / 'settings.json').write_text(json.dumps({'mode': 'remote', 'remote_url': 'https://selene.example'}))
    fake = types.ModuleType('keyring')
    fake.get_password = lambda service, name: None
    monkeypatch.setitem(sys.modules, 'keyring', fake)
    monkeypatch.setattr(mona_app, '_hello', lambda url, timeout=4.0: {'version': '0.20.0', 'contract': [1, 7]})
    assert 'not paired' in mona_app.explain(mona_app.link())
    monkeypatch.setattr(mona_app, '_hello', lambda url, timeout=4.0: None)
    assert 'does not answer' in mona_app.explain(mona_app.link())
    fake.get_password = lambda service, name: 't'
    monkeypatch.setattr(mona_app, '_hello', lambda url, timeout=4.0: {'version': '0.17.0', 'contract': [1, 6]})
    assert 'update it' in mona_app.explain(mona_app.link())


def test_a_local_mona_is_found_from_its_engine_files(mona_home, tmp_path, monkeypatch):
    from spm_studio.assistant import mona_app
    _old_mona(tmp_path, monkeypatch)
    (mona_home / 'settings.json').write_text(json.dumps({'mode': 'local'}))
    where = mona_app.link()
    assert where['mode'] == 'local' and not where['running'] and 'open Mona' in mona_app.explain(where)
    (mona_home / 'engine').mkdir()
    (mona_home / 'engine' / 'server.json').write_text(json.dumps({'url': 'http://127.0.0.1:4567'}))
    (mona_home / 'engine' / 'local-token').write_text('local-token\n')
    monkeypatch.setattr(mona_app, '_hello', lambda url, timeout=4.0: {'version': '0.20.0', 'contract': [1, 7]})
    where = mona_app.link()
    assert (where['url'], where['token'], where['running']) == ('http://127.0.0.1:4567', 'local-token', True)


def test_without_any_mona_the_first_error_stays(tmp_path, monkeypatch):
    from spm_studio.assistant import mona_app
    monkeypatch.setenv('AGENT_HUB_DATA', str(tmp_path / 'none'))
    monkeypatch.setenv('SPM_MONA_COMMAND', 'none')
    assert not mona_app.known_to_this_computer()
    with pytest.raises(mona_app.MonaUnavailable, match='not installed'):
        mona_app.link()
