"""v0.0.34: inside SPM Studio, Mona's Code page lists SPM Studio's folders (your scripts, the personalisation, the
app's own scripts and guides, documents, data, settings), one click to open each (Mona 0.16, host contract 1.5)."""
from __future__ import annotations

import pytest


@pytest.fixture
def data_home(tmp_path, monkeypatch):
    for name, folder in [('XDG_CONFIG_HOME', 'config'), ('XDG_DATA_HOME', 'data'), ('XDG_CACHE_HOME', 'cache')]:
        monkeypatch.setenv(name, str(tmp_path / folder))
    return tmp_path


def test_code_folders_name_every_spm_folder(data_home):
    from spm_studio.assistant.host import SPMHost
    from spm_studio.core import paths
    folders = SPMHost(None).code_folders()
    by_name = {f['name']: f['path'] for f in folders}
    assert by_name['My scripts'] == str(paths.scripts_dir())
    assert by_name['Personalisation'] == str(paths.customization_dir())
    assert by_name['SPM Studio (app)'] == str(paths.bundled_studio_root())
    assert {'Data', 'Settings'} <= set(by_name)
    assert len({f['path'] for f in folders}) == len(folders)                    # each folder once
    assert all(f['hint'] for f in folders)


def test_the_adapter_stays_compatible_with_older_mona(data_home):
    from spm_studio.assistant.host import SPMHost
    assert SPMHost.contract == (1, 3)          # code_folders is optional: an older Mona simply does not ask for it
