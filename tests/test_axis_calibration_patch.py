"""Regression tests for the scanner-axis calibration and host changes."""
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
import axis_calibration as ac
import calibration_core as cc


@pytest.mark.parametrize('rotation',[0,45])
def test_scanner_axes_and_diagonal_reference(rotation):
    ref=cc.reference_from_parameters({'material':'KCl(001) — Cl–Cl square cell'})
    old=np.array([12.,12.]);true=np.array([13.3,11.3])
    true_basis=cc.rotation(rotation)*ref.a_nm
    rows=[]
    for angle in [90,180,0,270]:
        basis=cc.rotation(angle).T@np.diag(old/true)@true_basis
        axis,label,v,d,dev=ac.axis_vector(basis,angle,ref)
        assert axis==('X' if angle%180==0 else 'Y')
        assert d==pytest.approx(.6292 if rotation==45 else .6292/math.sqrt(2))
        rows.append({'axis':axis,'physical_nm':cc.rotation(angle)@v,'old':old,'reference_nm':d,'relative':False})
    result=ac.solve_scales(rows)
    assert result['X']==pytest.approx(true[0],rel=1e-7)
    assert result['Y']==pytest.approx(true[1],rel=1e-7)
    assert ac.solve_scales(rows[:1])==pytest.approx({'Y':true[1]})
    assert ac.solve_scales(rows[::-1])==pytest.approx(result)


def test_oblique_lattice_rejected():
    ref=cc.Reference(.4449,.4449,90.)
    with pytest.raises(ValueError,match='No near-axis'):
        ac.axis_vector(cc.rotation(22)*ref.a_nm,0,ref)
    with pytest.raises(ValueError,match='Scan angle'):
        ac.axis_vector(np.eye(2)*ref.a_nm,33,ref)


@pytest.mark.parametrize('angle',[0,90])
def test_profile_on_distorted_synthetic_lattice(angle):
    ref=cc.Reference(.6292/math.sqrt(2),.6292/math.sqrt(2),90.)
    old=np.array([12.,12.]);true=np.array([13.3,11.3])
    basis=cc.rotation(angle).T@np.diag(old/true)@cc.rotation(45)*ref.a_nm
    axis,label,v,d,dev=ac.axis_vector(basis,angle,ref)
    ny,nx=160,192;w,h=5.2,4.8
    xx,yy=np.meshgrid((np.arange(nx)+.5)*w/nx,(ny-np.arange(ny)-.5)*h/ny)
    coords=np.linalg.inv(basis)@np.vstack((xx.ravel(),yy.ravel()))
    data=(np.cos(2*np.pi*coords[0])+np.cos(2*np.pi*coords[1])).reshape(ny,nx)
    data+=np.random.default_rng(11).normal(0,.03,data.shape)
    out=ac.measure_profile(data,(w,h),v)
    assert out['period_nm']==pytest.approx(np.linalg.norm(v),rel=.01)
    assert out['intervals']>=3
    endpoints=out['endpoints_px']
    assert np.all(endpoints>=0) and np.all(endpoints[:,0]<nx) and np.all(endpoints[:,1]<ny)
    delta=(endpoints[1]-endpoints[0])*[w/nx,-h/ny]
    assert np.linalg.norm(delta)==pytest.approx(out['intervals']*out['period_nm'])


@pytest.mark.parametrize('err,expected',[(0,'PASS'),(2.9,'PASS'),(-2.9,'PASS'),(3,'PASS'),(-3,'PASS'),(3.1,'FAIL'),(-3.1,'FAIL')])
def test_check_boundary(err,expected):
    assert ac.deviation_status(.4449*(1+err/100),.4449,3)[1]==expected


def test_scan_selection(tmp_path):
    files=[tmp_path/f'{i}.sxm' for i in range(3)]
    ctx=SimpleNamespace(scan_path=files[0],source_paths=files,parameters={'scan_scope':'Current scan only'})
    assert ac.selected_paths(ctx)==[files[0]]
    ctx.parameters['scan_scope']='Choose scans'
    ctx.parameters['selected_scan_paths']=json.dumps([str(files[2])])
    assert ac.selected_paths(ctx)==[files[2]]
    ctx.parameters['scan_scope']='All scans in current project'
    assert ac.selected_paths(ctx)==files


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
    assert (dest/'axis_calibration.py').is_file()
    assert import_analysis_module(archive,folder,lambda _:False) is None
    assert import_analysis_module(archive,folder,lambda _:True)==dest
    assert list((tmp_path/'module_backups').iterdir())
    with zipfile.ZipFile(archive,'w') as z:z.writestr('../escape.py','bad')
    with pytest.raises(ValueError,match='Unsafe'):import_analysis_module(archive,folder,lambda _:True)


def test_two_stage_scan_scope(tmp_path):
    files=[tmp_path/f'{i}.sxm' for i in range(3)]
    ctx=SimpleNamespace(scan_path=files[0],source_paths=files,
                        parameters={'scan_scope':'Multiple scans','multiple_scan_scope':'Choose scans',
                                    'selected_scan_paths':json.dumps([str(files[1])])})
    assert ac.selected_paths(ctx)==[files[1]]
    ctx.parameters['multiple_scan_scope']='All scans in current project'
    assert ac.selected_paths(ctx)==files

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
