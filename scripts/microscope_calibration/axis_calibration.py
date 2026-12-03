"""Scanner-axis lattice calibration. Nominal image coordinates, no image warping."""
from __future__ import annotations
import csv
import hashlib
import json
import math
from pathlib import Path

import numpy as np
from scipy.ndimage import map_coordinates
from scipy.optimize import minimize_scalar, lsq_linear

import calibration_core as cc


def selected_paths(ctx):
    current = Path(ctx.scan_path).resolve()
    paths = list(dict.fromkeys([current] + [Path(p).resolve() for p in ctx.source_paths or []]))
    paths = [p for p in paths if p.suffix.lower() in ('.sxm', '.gwy') or p == current]
    scope = ctx.parameters.get('scan_scope', 'All scans in current project')
    if scope == 'Current scan only':
        return [current]
    if scope == 'Multiple scans':
        scope = ctx.parameters.get('multiple_scan_scope', 'All scans in current project')
    if scope == 'Choose scans':
        raw = str(ctx.parameters.get('selected_scan_paths', '')).strip()
        if not raw:
            raise ValueError('Choose at least one scan in the project.')
        try:
            chosen = json.loads(raw)
        except ValueError:
            chosen = [x.strip() for x in raw.split(';') if x.strip()]
        if not isinstance(chosen, list):
            raise ValueError('Scan selection must be a list.')
        out = []
        for item in chosen:
            matches = [p for p in paths if str(p) == str(item) or p.name == str(item)]
            if len(matches) != 1:
                raise ValueError(f'Scan not uniquely present in current project: {item}')
            if matches[0] not in out:
                out.append(matches[0])
        if not out:
            raise ValueError('Choose at least one scan.')
        return out
    if scope != 'All scans in current project':
        raise ValueError(f'Unsupported scan scope: {scope}')
    return paths


def axis_for_angle(angle, tolerance=5.0):
    if angle is None or not np.isfinite(angle):
        raise ValueError('Scan angle unavailable.')
    a = float(angle) % 180.0
    dx, dy = min(a, 180-a), abs(a-90)
    if min(dx, dy) > tolerance:
        raise ValueError(f'Scan angle {angle:g} deg is not close to 0/90/180/270.')
    return 'X' if dx < dy else 'Y'


def axis_vector(basis, angle, ref, tolerance=10.0, scan_tolerance=5.0):
    """Choose a true direct-lattice translation, not a projected row spacing."""
    axis = axis_for_angle(angle, scan_tolerance)
    if not ref.square_like or ref.gamma_deg is None or abs(ref.gamma_deg-90) > 1e-6:
        raise ValueError('Axis method requires a known square reference; use the full lattice fit otherwise.')
    a, b = np.asarray(basis, float).T
    if not np.isfinite([a, b]).all() or abs(np.linalg.det(np.column_stack((a,b)))) < 1e-12:
        raise ValueError('Degenerate lattice basis.')
    candidates = [('a', a, ref.a_nm), ('b', b, ref.b_nm),
                  ('a+b', a+b, math.hypot(ref.a_nm, ref.b_nm)),
                  ('a-b', a-b, math.hypot(ref.a_nm, ref.b_nm))]
    i = 0 if axis == 'X' else 1
    records = []
    for label, vec, theory in candidates:
        if vec[0] < 0:
            vec = -vec
        physical = cc.rotation(angle) @ vec
        length = np.linalg.norm(vec)
        if length <= 0:
            continue
        local = math.degrees(math.atan2(abs(vec[1]), abs(vec[0])))
        deviation = math.degrees(math.atan2(abs(physical[1-i]), abs(physical[i])))
        records.append((max(local, deviation), local, deviation, label, vec, theory))
    if not records:
        raise ValueError('No usable lattice translation.')
    _, local, deviation, label, vec, theory = min(records, key=lambda r:r[:3])
    if max(local, deviation) > tolerance:
        raise ValueError(f'No near-axis direct translation: nearest is {max(local,deviation):.1f} deg; use full lattice fit or rotate crystal/scan.')
    return axis, label, vec, float(theory), float(deviation)


def measure_profile(data, size_nm, vector):
    """Sample parallel profiles along a fitted direct translation; retain actual sampled endpoints."""
    data = np.asarray(data, float)
    ny, nx = data.shape
    dx, dy = np.asarray(size_nm, float) / [nx, ny]
    initial = float(np.linalg.norm(vector))
    if initial <= 0 or min(dx,dy) <= 0:
        raise ValueError('Invalid physical pixel size.')
    unit = np.asarray(vector, float) / initial
    direction = unit / [dx, -dy]
    normal = np.array([-unit[1], unit[0]]) / [dx, -dy]
    center = np.array([(nx-1)/2, (ny-1)/2])
    estimates = []
    for offset in np.linspace(-.4,.4,7)*initial:
        origin = center + offset*normal
        margins = np.minimum(origin-1, np.array([nx-2,ny-2])-origin)
        if np.any(margins < 0):
            continue
        half = min([m/abs(v) for m,v in zip(margins,direction) if abs(v)>1e-10])
        if 2*half < 3.5*initial:
            continue
        n = min(8192, max(64, int(2*half/min(dx,dy)*3)+1))
        t = np.linspace(-half,half,n)
        pos = origin[:,None]+direction[:,None]*t
        y = map_coordinates(data, [pos[1],pos[0]], order=1, mode='constant', cval=np.nan)
        if not np.isfinite(y).all() or np.std(y)<=np.finfo(float).tiny:
            continue
        y = (y-y.mean())/y.std()
        def fit(period):
            phase = 2*np.pi*t/period
            design = np.column_stack((np.ones(n), t/max(half,1e-12),
                                      np.cos(phase),np.sin(phase),np.cos(2*phase),np.sin(2*phase)))
            coef = np.linalg.lstsq(design,y,rcond=None)[0]
            return np.mean((y-design@coef)**2),coef
        grid=np.linspace(initial*.88,initial*1.12,41)
        costs=np.array([fit(p)[0] for p in grid])
        k=int(costs.argmin())
        if k==0 or k==len(grid)-1:
            continue
        opt=minimize_scalar(lambda p:fit(p)[0],bounds=(grid[k-1],grid[k+1]),method='bounded',
                            options={'xatol':initial*1e-6})
        period=float(opt.x)
        loss,coef=fit(period)
        fundamental=float(np.hypot(coef[2],coef[3]))
        if 1-loss < .20 or fundamental < .15 or fundamental < .15*np.hypot(coef[4],coef[5]):
            continue
        # Start at a maximum of the fitted fundamental, then span whole repeat intervals.
        phase=math.atan2(coef[3],coef[2])
        start=phase*period/(2*np.pi)
        start += math.ceil((-half-start)/period)*period
        intervals=int(math.floor((half-start)/period))
        if intervals<3:
            continue
        end=start+intervals*period
        endpoints=np.array([origin+direction*start,origin+direction*end])
        mask=(t>=start)&(t<=end)
        estimates.append((1-loss,period,endpoints,t[mask]-start,y[mask],intervals))
    if not estimates:
        raise ValueError('No reliable profile with at least three repeated features; check lattice/harmonic/ROI.')
    periods=np.array([x[1] for x in estimates])
    median=float(np.median(periods))
    spread=float(np.median(np.abs(periods-median))*1.4826)
    good=[r for r in estimates if abs(r[1]/median-1)<=.04]
    if len(good)<2 or spread/median>.04:
        raise ValueError('Parallel profiles disagree; ambiguous periodicity.')
    # The plotted line and reported value come from the same profile.
    best=max(good,key=lambda r:r[0])
    score,period,endpoints,t,y,intervals=best
    return {'period_nm':period,'spread_nm':spread,'score':float(score),'endpoints_px':endpoints,
            'distance_nm':t,'signal':y,'intervals':intervals,
            'profile_count':len(good),'vector_nm':unit*period}


def solve_scales(rows):
    """Fit diagonal scanner scales using direct translation lengths in voltage coordinates.

    If both axes are represented, solve jointly. A single-axis oblique profile is only
    provisional: the perpendicular coefficient is held at its recorded old value.
    """
    axes={r['axis'] for r in rows}
    if not rows:
        return {}
    relative={r['relative'] for r in rows}
    if len(relative)>1:
        raise ValueError('Cannot combine scans with known and unknown previous calibration.')
    a=np.array([(np.asarray(r['physical_nm'])/np.asarray(r['old']))**2 for r in rows])
    b=np.array([r['reference_nm']**2 for r in rows])
    if axes=={'X','Y'}:
        # Scale columns to avoid conditioning problems; solve positive squared constants.
        col=np.linalg.norm(a,axis=0)
        if np.any(col<=0) or np.linalg.cond(a/col)>20:
            raise ValueError('Axis equations are poorly conditioned.')
        fit=lsq_linear(a/col,b,bounds=(0,np.inf))
        values=np.sqrt(fit.x/col)
        if not fit.success or np.any(values<=0):
            raise ValueError('No positive scanner calibration fits the measurements.')
        return {ax:float(v) for ax,v in zip(('X','Y'),values)}
    ax=next(iter(axes)); i=0 if ax=='X' else 1
    vals=[]
    for r,ar,br in zip(rows,a,b):
        remaining=br-ar[1-i]*r['old'][1-i]**2
        if remaining<=0 or ar[i]<=0:
            raise ValueError('Single-axis estimate is not physically supported.')
        vals.append(math.sqrt(remaining/ar[i]))
    return {ax:float(np.median(vals))}


def deviation_status(measured, reference, tolerance):
    error=100*(measured/reference-1)
    return error, 'PASS' if abs(error)<=tolerance+1e-10 else 'FAIL'


def file_identity(path):
    try:
        h=hashlib.sha256()
        with Path(path).open('rb') as f:
            for block in iter(lambda:f.read(1024*1024),b''):
                h.update(block)
        return h.hexdigest()
    except OSError:
        return None


def plot_measurement(ctx, scan, row, profile, index, result, check):
    from spm_studio.core import script_figures as figures
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    p=ctx.parameters
    data=np.asarray(scan.extra['display'],float)
    ny,nx=data.shape
    w,h=scan.size_nm
    corners={'top_left':(.02,.98,'left','top'),'top_right':(.98,.98,'right','top'),
             'bottom_left':(.02,.02,'left','bottom'),'bottom_right':(.98,.02,'right','bottom')}
    ca=str(p.get('vector_a_color','#16d8f5'))
    ccal=str(p.get('calibration_color','#7ee081'))
    a,b,g=cc.cell_parameters(scan.basis_image_nm)
    details=f'a = {a*10:.3f} Å\nb = {b*10:.3f} Å\nγ = {g:.1f}°\n{row["translation"]}: {row["measured_nm"]*10:.3f} / {row["reference_nm"]*10:.3f} Å'
    if check:
        i=0 if row['axis']=='X' else 1
        applied='' if row['relative'] else f'\nRecorded/entered: {row["old"][i]:.5g} nm/V'
        cal=f'{row["axis"]}: {row["status"]} ({row["error_pct"]:+.2f}%){applied}\nAs acquired, no rescaling'
    else:
        lines=[]
        for i,axis in enumerate(('X','Y')):
            proposed=result.get(axis)
            if proposed is not None:
                lines.append(f'{axis}: ×{proposed:.5g}' if row['relative'] else
                             f'{axis}: {row["old"][i]:.5g} → {proposed:.5g} nm/V')
            else:
                lines.append(f'{axis}: not measured')
        cal='\n'.join(lines)
    cfg=getattr(ctx,'plot_config',None) or {'schema_version':1}
    style=figures.scan_display_style(cfg,ctx.channel,colormap_override=p.get('scan_colormap',''))
    def decorate(painter,rect):
        from PySide6.QtCore import QPointF,Qt
        from PySide6.QtGui import QColor,QPen,QFont
        pts=[QPointF(rect.left()+(c+.5)/nx*rect.width(),rect.top()+(r+.5)/ny*rect.height()) for c,r in profile['endpoints_px']]
        painter.save()
        painter.setPen(QPen(QColor('#151515'),4))
        painter.drawLine(*pts)
        painter.setPen(QPen(QColor(ca),2))
        painter.drawLine(*pts)
        # Arrow direction follows the sampled line, not an arbitrary image-centre anchor.
        vx,vy=pts[1].x()-pts[0].x(),pts[1].y()-pts[0].y()
        theta=math.atan2(vy,vx)
        for t in (theta-.5,theta+.5):
            painter.drawLine(pts[1],QPointF(pts[1].x()-10*math.cos(t),pts[1].y()-10*math.sin(t)))
        font=QFont('DejaVu Sans');font.setPixelSize(max(9,int(rect.width()*.025)));painter.setFont(font)
        from PySide6.QtCore import QRectF
        for text,corner,color in ((details,p.get('lattice_legend_corner','bottom_left'),'#ffffff'),
                                  (cal,p.get('calibration_legend_corner','top_left'),ccal)):
            x,y,ha,va=corners.get(corner,corners['bottom_left'])
            tw,th=rect.width()*.55,rect.height()*.24
            box=QRectF(rect.left()+x*rect.width()-(tw if ha=='right' else 0),
                       rect.top()+(1-y)*rect.height()-(th if va=='bottom' else 0),tw,th)
            painter.fillRect(box,QColor(0,0,0,145))
            painter.setPen(QColor(color))
            align=(Qt.AlignmentFlag.AlignLeft if ha=='left' else Qt.AlignmentFlag.AlignRight)| (Qt.AlignmentFlag.AlignTop if va=='top' else Qt.AlignmentFlag.AlignBottom)
            painter.drawText(box.adjusted(4,4,-4,-4),int(align),text)
        painter.restore()
    base=ctx.output_dir/f'axis_{index:03d}_{row["axis"]}_scan'
    formats=tuple(getattr(ctx,'plot_formats',None) or ('png','pdf'))
    try:
        written=figures.export_scan_figure(base,scan_path=scan.extra.get('path') or ctx.scan_path,
            data=data,size_nm=(w,h),channel=ctx.channel,unit=ctx.unit,plot_config=cfg,
            formats=formats,style=style,decorate=decorate,title=figures.colorbar_title(cfg,ctx.channel,''),
            figure_title=str(p.get('figure_title','') or ''))
        for path in written:
            if Path(path).is_file():ctx.result_file(path,'Axis measurement scan (as acquired)')
    except Exception as exc:
        ctx.log(f'Scan renderer failed: {exc}; using Matplotlib overlay.','warning')
        fig=Figure(figsize=(6,6)); FigureCanvasAgg(fig)
        ax=fig.subplots()
        cmap=p.get('scan_colormap','afmhot')
        if cmap=='Current scan display':cmap='afmhot'
        try: im=ax.imshow(data,extent=(0,w,0,h),origin='upper',cmap=cmap)
        except ValueError: im=ax.imshow(data,extent=(0,w,0,h),origin='upper',cmap='afmhot')
        pts=profile['endpoints_px']
        xx=(pts[:,0]+.5)*w/nx; yy=h-(pts[:,1]+.5)*h/ny
        ax.annotate('',xy=(xx[1],yy[1]),xytext=(xx[0],yy[0]),arrowprops={'arrowstyle':'->','color':ca,'lw':2})
        for text,corner,color in ((details,p.get('lattice_legend_corner','bottom_left'),'white'),(cal,p.get('calibration_legend_corner','top_left'),ccal)):
            x,y,ha,va=corners.get(corner,corners['bottom_left'])
            ax.text(x,y,text,transform=ax.transAxes,ha=ha,va=va,color=color,bbox={'facecolor':'black','alpha':.6,'pad':3})
        ax.set(xlabel='Scan-local x (nm)',ylabel='Scan-local y (nm)')
        fig.colorbar(im,ax=ax,label=f'{ctx.channel} ({ctx.unit})')
        for ext in formats:
            path=base.with_suffix('.'+ext);fig.savefig(path,bbox_inches='tight');ctx.result_file(path,'Axis measurement scan')
    fig=Figure(figsize=(7,3));FigureCanvasAgg(fig)
    ax=fig.subplots();ax.plot(profile['distance_nm'],profile['signal'],color='#2878b5',lw=1)
    for i in range(profile['intervals']+1):
        ax.axvline(i*profile['period_nm'],color='#888888',alpha=.45,lw=.7,ls='--')
    ax.set(xlabel='Distance along sampled line (nm)',ylabel='Normalized signal',
           title=f'{row["axis"]} · {row["translation"]} · {profile["period_nm"]*10:.3f} Å · {profile["intervals"]} intervals')
    for ext in formats:
        path=ctx.output_dir/f'axis_{index:03d}_{row["axis"]}_profile.{ext}'
        fig.savefig(path,bbox_inches='tight');ctx.result_file(path,'Measured line profile')


def run_axis(ctx, collect, select_reference, check=False):
    p=ctx.parameters;log=ctx.log
    ref=cc.reference_from_parameters(p)
    detected, skipped=collect(ctx,ref,log)
    # KBr conventional entry can legitimately be represented by a/√2. KCl is
    # explicitly the equivalent-ion primitive cell: never auto-switch its repeat.
    automatic=bool(p.get('auto_match_cell',True)) and not ref.name.startswith('KCl')
    prior=None
    previous=str(p.get('previous_run','')).strip()
    if check:
        # Never choose the reference by fitting the verification measurements.
        scans=detected
        if previous:
            prior=json.loads(Path(previous).read_text(encoding='utf-8'))
            if prior.get('kind')!='spm_studio_axis_calibration':
                raise ValueError('Choose an earlier axis calibration_result.json.')
            saved=prior.get('reference',{})
            candidates=cc.equivalent_references(ref) if automatic else [(ref,'as entered')]
            matches=[r for r,_ in candidates if r.name==saved.get('name') and
                     math.isclose(r.a_nm,saved.get('a_nm',0),rel_tol=1e-8) and
                     math.isclose(r.b_nm,saved.get('b_nm',0),rel_tol=1e-8) and r.gamma_deg==saved.get('gamma_deg')]
            if len(matches)!=1:
                raise ValueError('Verification must use the same reference cell as the earlier calibration.')
            ref=matches[0]
        elif automatic and ref.name.startswith('KBr'):
            ref=cc.equivalent_references(ref)[1][0]
    else:
        scans,ref,_=select_reference(ctx,detected,skipped,ref,log,automatic)
    log(f'Reference used: {ref.name}; a = {ref.a_nm*10:.4f} Å, b = {ref.b_nm*10:.4f} Å.')
    for note in ref.notes:log(note)
    tol=float(p.get('verification_tolerance_percent',3))
    if not 0<tol<=50:
        raise ValueError('Verification tolerance must be in (0, 50] percent.')
    rows=[];plot_rows=[];configuration_warnings=[]
    for scan in scans:
        try:
            angle=scan.extra.get('actual_angle',scan.angle_deg)
            ax,label,v,theory,dev=axis_vector(scan.basis_image_nm,angle,ref,float(p.get('axis_alignment_deg',10)),
                                            float(p.get('scan_angle_tolerance_deg',5)))
            profile=measure_profile(scan.extra['display'],scan.size_nm,v)
            measured=profile['period_nm']
            old=[1.,1.] if scan.extra.get('relative') else [scan.cx_old*1e9,scan.cy_old*1e9]
            physical=(cc.rotation(angle)@profile['vector_nm']).tolist()
            path=str(scan.extra.get('path',''))
            identity=file_identity(path)
            if check and prior:
                for old_row in prior.get('scans',[]):
                    if (identity and old_row.get('sha256')==identity) or Path(old_row.get('path','')).resolve()==Path(path).resolve():
                        raise ValueError('Source scan reused from calibration run; independent new scan required.')
            error,status=deviation_status(measured,theory,tol)
            if check and prior:
                proposed=(prior.get('new_calibration_nm_per_V') or {}).get(ax)
                i=0 if ax=='X' else 1
                if proposed is not None and (scan.extra.get('relative') or abs(old[i]/proposed-1)>.005):
                    configuration_warnings.append(f'{scan.name}: recorded/entered {ax} coefficient does not establish the previous proposed value ({proposed:.5g} nm/V).')
            row={'scan':scan.name,'path':path,'sha256':identity,'trace':scan.trace,'axis':ax,'scan_angle_deg':angle,
                 'translation':label,'measured_nm':measured,'reference_nm':theory,'angular_deviation_deg':dev,
                 'profile_spread_nm':profile['spread_nm'],'profile_score':profile['score'],'intervals':profile['intervals'],
                 'profile_count':profile['profile_count'],'endpoints_px':profile['endpoints_px'].tolist(),
                 'physical_nm':physical,'old':old,'relative':bool(scan.extra.get('relative')),
                 'error_pct':error,'status':status if check else 'MEASURED'}
            rows.append(row);plot_rows.append((scan,row,profile))
        except Exception as exc:
            skipped.append((scan.name,str(exc)))
    if not rows and not check:
        raise ValueError('No valid near-axis scans: '+'; '.join(f'{n}: {w}' for n,w in skipped))
    scales={} if check else solve_scales(rows)
    axes={r['axis'] for r in rows}
    independent=bool(prior) or bool(p.get('confirm_new_scans',False))
    if check:
        overall=('FAIL' if any(r['status']=='FAIL' for r in rows) else
                 'PASS' if axes=={'X','Y'} and not skipped and independent and not configuration_warnings else 'INCOMPLETE')
    else:
        overall='COMPLETE' if axes=={'X','Y'} and not skipped else 'PARTIAL'
    if not check:
        log('Axis estimates use direct lattice lengths; single-axis estimate holds the other coefficient fixed. '
            'Thermal drift/skew are not fitted in this method; use stable scans or the full lattice fit.','warning')
        for ax,val in scales.items():log(f'{ax}: {val:.6g} '+('correction factor' if rows[0]['relative'] else 'nm/V'))
    else:
        log(f'CHECK CALIBRATION: {overall} (±{tol:g}%; as acquired, no correction applied)')
        if not independent:log('Independence unverified: select previous run or confirm new scans.','warning')
        for warning in configuration_warnings:log(warning,'warning')
        for row in rows:
            if abs(abs(row['error_pct'])-tol)<=100*row['profile_spread_nm']/row['reference_nm']:
                log(f'{row["scan"]}: profile spread crosses tolerance boundary.','warning')
    for name,why in skipped:log(f'{name}: {why}','warning')
    cols=['scan','axis','scan_angle_deg','translation','measured_nm','reference_nm','error_pct','profile_spread_nm','status']
    ctx.result_table(cols,[[r[k] for k in cols] for r in rows]+[[n,'','','','','','','','INVALID: '+w] for n,w in skipped],
                     'Independent calibration check' if check else 'Axis lattice measurements')
    if scales:ctx.result_table(['axis','proposed','unit'],[[k,v,'factor' if rows[0]['relative'] else 'nm/V'] for k,v in scales.items()],'Proposed scanner calibration')
    result={'schema_version':1,'kind':'spm_studio_axis_check' if check else 'spm_studio_axis_calibration',
            'reference':{'name':ref.name,'a_nm':ref.a_nm,'b_nm':ref.b_nm,'gamma_deg':ref.gamma_deg,'notes':list(ref.notes)},
            'status':overall,'tolerance_percent':tol if check else None,'independence_confirmed':independent if check else None,
            'previous_run':previous or None,'configuration_warnings':configuration_warnings,'scans':rows,'skipped':[{'scan':n,'reason':w} for n,w in skipped],
            'new_calibration_nm_per_V':scales if rows and not rows[0]['relative'] and not check else None,
            'correction_factors':scales if rows and rows[0]['relative'] and not check else None,
            'model':'Near-axis direct translations; diagonal scale fit; no drift or skew fit. Profile spread is repeatability, not total uncertainty.'}
    path=ctx.output_dir/('calibration_check.json' if check else 'calibration_result.json')
    path.write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    ctx.result_file(path,'Calibration check (JSON)' if check else 'Axis calibration result (JSON)')
    csvpath=path.with_suffix('.csv')
    with csvpath.open('w',encoding='utf-8',newline='') as f:
        writer=csv.writer(f);writer.writerow(cols)
        writer.writerows([[r[k] for k in cols] for r in rows])
        writer.writerows([[n,'','','','','','','','INVALID: '+w] for n,w in skipped])
    ctx.result_file(csvpath,'Axis measurements (CSV)')
    for i,(scan,row,profile) in enumerate(plot_rows,1):
        ctx.progress(70+25*i/max(1,len(plot_rows)),'Axis profile and scan figures')
        try:plot_measurement(ctx,scan,row,profile,i,scales,check)
        except Exception as exc:log(f'{scan.name}: figure export failed: {exc}','warning')
    ctx.progress(100,'Check complete' if check else 'Axis calibration complete')
    return {'path':path,'result':result,'axis_only':True}
