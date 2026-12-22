"""v0.0.40 — a built-in tool added in a release reaches people who already have a scripts folder.

0.0.39 shipped Molecule orientation (idea and method by Antoine Hinaut) but existing installations never got it:
the start-up copy only fills an empty folder, the update only refreshes tools already there, and the tool was
missing from ``paths.NEW_FACTORY_MODULES``.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# the tools of the first installations, which every scripts folder received when it was created
ORIGINAL = {'channel_overlay', 'cpd_histogram', 'flake_height', 'kpfm_edge', 'lattice_measurements',
            'molecule_placement', 'multiframe_drift_stack'}


def test_every_built_in_tool_is_either_original_or_offered_to_existing_installs():
    from spm_studio.core import paths
    bundled = {p.name for p in (ROOT / 'scripts').iterdir() if (p / 'module.json').is_file()}
    missing = bundled - ORIGINAL - set(paths.NEW_FACTORY_MODULES)
    assert not missing, f'add {sorted(missing)} to paths.NEW_FACTORY_MODULES, or existing users never get it'


def test_molecule_orientation_reaches_a_folder_made_by_an_earlier_release(tmp_path, monkeypatch):
    from spm_studio.core import factory_sync, paths, registry
    scripts = tmp_path / 'scripts'
    scripts.mkdir()
    for name in sorted(ORIGINAL | {'microscope_calibration'}):          # what 0.0.38 had installed
        shutil.copytree(ROOT / 'scripts' / name, scripts / name, ignore=factory_sync.IGNORE)
    (scripts / '.factory_modules_installed_v041').write_text('')
    (scripts / '.factory_new_modules.json').write_text(json.dumps(['microscope_calibration', 'bias_z_spectroscopy']))
    (scripts / 'my_own_tool').mkdir()                                     # the user's own script stays
    (scripts / 'my_own_tool' / 'module.json').write_text('{}')
    monkeypatch.setattr(paths, 'scripts_dir', lambda: scripts)
    paths.install_factory_modules()
    factory_sync.sync(ROOT / 'scripts', scripts)
    assert not (scripts / 'molecule_orientation').exists(), 'the gap of 0.0.39, reproduced'
    assert paths.install_new_factory_modules() == ['molecule_orientation: new tool installed']
    mod = registry.load_manifest(scripts / 'molecule_orientation' / 'module.json')
    assert mod.name == 'Molecule orientation' and mod.author == 'Antoine Hinaut'
    assert (scripts / 'my_own_tool' / 'module.json').read_text() == '{}'
    # offered once: deleted by the user, it stays deleted
    shutil.rmtree(scripts / 'molecule_orientation')
    assert paths.install_new_factory_modules() == []
    assert not (scripts / 'molecule_orientation').exists()


def test_v0041_a_missing_built_in_tool_comes_back_at_every_start(tmp_path, monkeypatch):
    """However the folder lost it (an earlier copy that never happened, a folder deleted by hand), a built-in tool
    is in the Tools list after the next start — unless it was removed on purpose in Settings › Library."""
    from spm_studio.core import library, paths
    scripts = tmp_path / 'scripts'
    scripts.mkdir()
    custom = tmp_path / 'custom'
    custom.mkdir()
    monkeypatch.setattr(paths, 'scripts_dir', lambda: scripts)
    monkeypatch.setattr(paths, 'customization_dir', lambda: custom)
    (scripts / '.factory_new_modules.json').write_text(json.dumps(['microscope_calibration', 'molecule_orientation']))
    messages = paths.heal_missing_factory_modules()
    bundled = {p.name for p in (ROOT / 'scripts').iterdir() if (p / 'module.json').is_file()}
    assert {p.name for p in scripts.iterdir() if p.is_dir()} == bundled
    assert 'molecule_orientation: built-in tool added to the Tools list' in messages
    # an edited copy is never replaced
    (scripts / 'molecule_orientation' / 'module.py').write_text('# my edit\n')
    assert paths.heal_missing_factory_modules() == []
    assert (scripts / 'molecule_orientation' / 'module.py').read_text() == '# my edit\n'
    # removed on purpose in the Library: it stays away
    monkeypatch.setattr(library, 'kind_dir', lambda kind: scripts if kind == 'scripts' else custom / kind)
    monkeypatch.setattr(library, 'trash_dir', lambda: tmp_path / 'trash')
    library.remove_item('scripts', 'molecule_orientation')
    assert 'scripts/molecule_orientation' in paths.removed_factory_items()
    assert paths.heal_missing_factory_modules() == [] and not (scripts / 'molecule_orientation').exists()
