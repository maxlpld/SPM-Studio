"""Regression tests for the scanner-axis calibration and host changes."""
import io
import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

TOOL=Path(__file__).resolve().parent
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

