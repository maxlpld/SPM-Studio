"""Interactive multi-line island height analysis inside the Studio viewer.

Reference: legacy_reference/spm_image_selection_gui_v054*/.../flake_analysis.py.
The two endpoint-to-edge heights are reported individually; neither is
silently replaced by a difference between means of profile endpoints.
"""
from __future__ import annotations
import numpy as np
from spm_studio.core.analysis_utils import profile_between
from spm_studio.core.plots import plot_style


def _edge_peak(y,run=3):
    """Walk from endpoint until `run` consecutive decreasing finite samples."""
    last_rise=0
    decreasing=0
    for i in range(1,len(y)):
        if not np.isfinite(y[i-1]) or not np.isfinite(y[i]):continue
        if y[i]>y[i-1]:
            last_rise=i
            decreasing=0
        elif y[i]<y[i-1]:
            decreasing+=1
            if decreasing>=run and last_rise>0:
                return last_rise
        else:
            decreasing=0
    return int(np.nanargmax(y))


def measure_profile(y,run=3):
    """Return left/right peak indices and signed and absolute apparent heights."""
    y=np.asarray(y,float)
    if y.ndim!=1 or len(y)<2*run+3 or not np.isfinite(y).all():
        raise ValueError('Line too short or contains invalid samples; draw within valid image')
    left=_edge_peak(y,run)
    right=len(y)-1-_edge_peak(y[::-1],run)
    return {'left_index':left, 'right_index':right,
            'left_signed':float(y[left]-y[0]),
            'right_signed':float(y[right]-y[-1]),
            'left_height':float(abs(y[left]-y[0])),
            'right_height':float(abs(y[right]-y[-1]))}


def _distance(ctx,*points_and_n):
    """Distances along a line or polyline: ``_distance(ctx, p0, p1[, p2 …], n)`` (v0.0.10 polylines)."""
    from spm_studio.core.analysis_utils import polyline_length,geometry_spacing
    *points,n=points_and_n
    return np.linspace(0,polyline_length(points,geometry_spacing(ctx.geometry)),n)


def run(ctx):
    rois=[r for r in (ctx.rois or []) if r.kind=='line']
    if not rois and ctx.roi and ctx.roi.kind=='line':rois=[ctx.roi]
    if not rois:
        raise ValueError('Draw one or more Line ROIs across the island before running the flake module')
    directions=['forward','backward'] if ctx.parameters.get('trace_mode')=='both' else [
        ctx.direction if ctx.parameters.get('trace_mode')=='selected' else ctx.parameters['trace_mode']]
    traces=[]
    for k,roi in enumerate(rois,1):
        for direction in directions:
            if f'{ctx.channel}|{direction}' not in ctx.arrays:
                ctx.log(f'Skipping unavailable trace {direction} for line {k}')
                continue
            arr=ctx.image(ctx.channel,direction)
            xpix,z=profile_between(arr,*roi.points_px)
            x=_distance(ctx,*roi.points_px,len(z))
            try:m=measure_profile(z,int(ctx.parameters.get('edge_decrease_run',3)))
            except ValueError as e:
                ctx.log(f'Line {k}, {direction}: {e}',level='warning')
                continue
            traces.append((k,direction,x,z,m))
    if not traces:raise ValueError('No valid selected line profiles')
    rows=[]; stripe_rows=[]
    ctx.progress(30,'Measuring left and right island edges')
    for i,(number,direction,x,y,m) in enumerate(traces):
        rows.append([number,direction,m['left_height'],m['right_height'],
                     m['left_signed'],m['right_signed'],m['left_index'],m['right_index']])
        if ctx.parameters.get('find_stripes',True):
            from scipy.signal import find_peaks
            lo,hi=sorted((m['left_index'],m['right_index']))
            if hi-lo>=8:
                yy=y[lo:hi+1]
                xx=x[lo:hi+1]
                baseline=np.polyval(np.polyfit(xx,yy,1),xx)
                d=yy-baseline
                peak_idx,_=find_peaks(d,prominence=max(float(ctx.parameters.get('prominence_si',0)),0))
                if len(peak_idx)>1:
                    for a,b in zip(peak_idx[:-1],peak_idx[1:]):
                        stripe_rows.append([number,direction,float(xx[b]-xx[a])])
        ctx.progress(30+40*(i+1)/len(traces),f'Profile {i+1} / {len(traces)}')
    # v0.0.35: one table (every profile and trace) and one figure; the stripe table only when stripes were found
    u=ctx.unit
    ctx.save_table('heights',['line','trace',f'left_height_{u}',f'right_height_{u}',f'left_signed_{u}',
                              f'right_signed_{u}','left_peak_index','right_peak_index'],rows,'Edge heights')
    ctx.result_table(['Line','Trace','Left height ('+u+')','Right height ('+u+')'],[r[:4] for r in rows],'Edge heights')
    grouped={}
    for r in rows:grouped.setdefault(int(r[0]),[]).append(r)
    summaries=[]
    for number,group in sorted(grouped.items()):
        left=np.array([r[2] for r in group],dtype=float)
        right=np.array([r[3] for r in group],dtype=float)
        summaries.append([number,len(group),float(np.mean(left)),float(np.mean(right)),
                          float(np.std(left,ddof=1)) if len(left)>1 else float('nan'),
                          float(np.std(right,ddof=1)) if len(right)>1 else float('nan')])
    ctx.result_table(['Line','N traces','Left mean','Right mean','Left SD','Right SD'],
                     summaries,'Combined apparent heights')
    if stripe_rows:
        ctx.save_table('stripes',['line','trace','spacing_'+('m' if ctx.geometry.calibrated else 'px')],
                       stripe_rows,'Stripe spacings')
    col=ctx.colors()
    calibrated=bool(ctx.geometry.calibrated)
    all_x=np.concatenate([t[2] for t in traces])
    xs,xunit=ctx.display_units(all_x,'m',basis='max') if calibrated else (1.,'px')
    heights=np.array([[r[2],r[3]] for r in rows],float)
    zs,zunit=ctx.display_units(heights,u,basis='max')
    style=ctx.plot_config or {}
    panels=3 if stripe_rows else 2
    with plot_style(ctx.plot_config) as plt:
        fig,axes=plt.subplots(panels,1,figsize=(style.get('figure_width_in',7),
                                                style.get('figure_height_in',4.4)*(1.0+.5*panels)))
        ax=axes[0]
        palette=list(col['cycle'])
        for i,(number,direction,x,y,m) in enumerate(traces):
            colour=palette[(number-1)%len(palette)]
            ys,yunit=ctx.display_units(y-y[0],u,basis='max') if i==0 else (ys,yunit)
            ax.plot(x*xs,(y-y[0])*ys,color=colour,lw=1,ls='-' if direction=='forward' else '--',
                    label=f'Line {number} · {direction}')
            ax.scatter([x[m['left_index']]*xs],[(y[m['left_index']]-y[0])*ys],s=24,marker='o',color=colour,zorder=4)
            ax.scatter([x[m['right_index']]*xs],[(y[m['right_index']]-y[0])*ys],s=24,marker='^',color=colour,zorder=4)
        ax.set(xlabel=f'Distance ({xunit})',ylabel=f'{ctx.channel} ({yunit})',
               title='Profiles (relative to the start) · ○ left edge, △ right edge')
        ax.legend(loc='best',fontsize='x-small')
        ax=axes[1]
        ii=np.arange(len(summaries))
        yl=np.array([row[2] for row in summaries])*zs
        yr=np.array([row[3] for row in summaries])*zs
        el=np.nan_to_num(np.array([row[4] for row in summaries])*zs,nan=0.)
        er=np.nan_to_num(np.array([row[5] for row in summaries])*zs,nan=0.)
        ax.errorbar(ii-.08,yl,yerr=el,fmt='o',color=col['new'],label='Left edge')
        ax.errorbar(ii+.08,yr,yerr=er,fmt='^',color=col['accent'],label='Right edge')
        ax.set_xticks(ii,[str(row[0]) for row in summaries])
        ax.set_xlim(-.6,len(summaries)-.4)
        ax.set(xlabel='Line',ylabel=f'Apparent height ({zunit})',
               title='Height per line'+(' (mean ± SD of the traces)' if any(r[1]>1 for r in summaries) else ''))
        ax.legend(loc='best',fontsize='x-small')
        if stripe_rows:
            ax=axes[2]
            numbers=np.array([r[0] for r in stripe_rows],float)
            spacing=np.array([r[2] for r in stripe_rows],float)*xs
            ax.scatter(numbers,spacing,s=22,color=col['new'])
            ax.set_xticks(sorted(set(int(n) for n in numbers)))
            ax.set(xlabel='Line',ylabel=f'Spacing ({xunit})',title='Distance between neighbouring stripes')
        ctx.save_figure(fig,'heights')
    ctx.progress(100,'Finished')
