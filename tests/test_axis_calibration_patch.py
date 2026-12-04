"""Regression tests for the calibration tool (v1.5.6) and host changes."""
import io
import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

TOOL=Path(__file__).resolve().parents[1]/'scripts'/'microscope_calibration'
sys.path.insert(0,str(TOOL))
import calibration_core as cc
import scan_selection as sel


def test_cp1252_event_roundtrip(monkeypatch):
    from spm_studio.core.module_api import emit
    raw=io.BytesIO();stream=io.TextIOWrapper(raw,encoding='cp1252')
    monkeypatch.setattr(sys,'stdout',stream)
    message='γ Δ Å µ μ ° − ± √ × α β é 東京'
    emit('log',message=message)
    assert json.loads(raw.getvalue().decode('cp1252').removeprefix('SPM_EVENT '))['message']==message


def test_recap_append_and_collision(tmp_path):
    from spm_studio.core.scan_recap import copy_selection
    source=tmp_path/'source';source.mkdir()
    dest=tmp_path/'recap'
    files=[source/f'{i}.sxm' for i in range(9,13)]
    for file in files:file.write_bytes(file.name.encode())
    assert copy_selection(files[:3],dest,source)['copied']==3
    (dest/'spm-studio-project.json').write_text('preserve',encoding='utf-8')
    assert copy_selection(files[3:],dest,source)['copied']==1
    assert (dest/'spm-studio-project.json').read_text(encoding='utf-8')=='preserve'
    assert len(json.loads((dest/'scan_recap.json').read_text(encoding='utf-8'))['scans'])==4
    assert copy_selection(files[3:],dest,source)['skipped']==1
    files[3].write_bytes(b'new')
    assert copy_selection(files[3:],dest,source)['skipped']==1
    assert copy_selection(files[3:],dest,source,'rename')['renamed']==1
    assert (dest/'12.sxm').read_bytes()==b'12.sxm'
    assert (dest/'12_2.sxm').read_bytes()==b'new'


def test_zip_import_updates_and_rejects_traversal(tmp_path):
    import zipfile
    from spm_studio.core.module_import import import_analysis_module
    archive=tmp_path/'module.zip';folder=tmp_path/'scripts'
    with zipfile.ZipFile(archive,'w') as z:
        for path in TOOL.iterdir():
            if path.is_file():z.write(path,'microscope_calibration/'+path.name)
    dest=import_analysis_module(archive,folder,lambda _:True)
    assert dest.name=='microscope_calibration'
    assert (dest/'scan_selection.py').is_file()
    assert import_analysis_module(archive,folder,lambda _:False) is None
    assert import_analysis_module(archive,folder,lambda _:True)==dest
    assert list((tmp_path/'module_backups').iterdir())
    with zipfile.ZipFile(archive,'w') as z:z.writestr('../escape.py','bad')
    with pytest.raises(ValueError,match='Unsafe'):import_analysis_module(archive,folder,lambda _:True)


def test_two_stage_scan_scope(tmp_path):
    files=[tmp_path/f'{i}.sxm' for i in range(3)]
    for f in files:f.write_text('x')
    ctx=SimpleNamespace(scan_path=files[0],source_paths=files,
                        parameters={'scans_used':'Several scans','several_scans':'Choose scans',
                                    'selected_scans':json.dumps([str(files[1])])})
    assert sel.selected_paths(ctx)==[files[1]]
    ctx.parameters['several_scans']='All scans in the project'
    assert sel.selected_paths(ctx)==files
    ctx.parameters['scans_used']='This scan only'
    assert sel.selected_paths(ctx)==[files[0]]

def test_factory_calibration_upgrade_preserves_edits(tmp_path,monkeypatch):
    import hashlib
    from spm_studio.core import paths
    root=tmp_path/'app'
    source=root/'scripts'/'microscope_calibration'
    target=tmp_path/'local'/'microscope_calibration'
    source.mkdir(parents=True)
    target.mkdir(parents=True)
    old=b'{"version":"1.4.0"}'
    new=b'{"version":"1.5.1"}'
    (source/'module.json').write_bytes(new)
    (source/'axis_calibration.py').write_text('# new helper',encoding='utf-8')
    (target/'module.json').write_bytes(old)
    (target/'user_notes.txt').write_text('preserve',encoding='utf-8')
    monkeypatch.setattr(paths,'bundled_studio_root',lambda:root)
    monkeypatch.setattr(paths,'scripts_dir',lambda:target.parent)
    sha=hashlib.sha1(b'blob '+str(len(old)).encode()+b'\0'+old).hexdigest()
    monkeypatch.setattr(paths,'CALIBRATION_KNOWN_BLOBS',{'module.json':[sha]})
    assert 'upgraded' in paths.upgrade_factory_calibration_v0026()[0]
    assert (target/'module.json').read_bytes()==new
    assert (target/'axis_calibration.py').is_file()
    assert (target/'user_notes.txt').read_text(encoding='utf-8')=='preserve'
    assert list((target.parent/'.factory_backups_v0026').glob('*/module.json'))[0].read_bytes()==old
    (target/'axis_calibration.py').write_text('# user edit',encoding='utf-8')
    assert 'local edits' in paths.upgrade_factory_calibration_v0026()[0]
    assert (target/'axis_calibration.py').read_text(encoding='utf-8')=='# user edit'
