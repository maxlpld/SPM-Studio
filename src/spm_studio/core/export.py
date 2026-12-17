"""Collision-safe numerical and figure export, with adjacent JSON provenance."""
from __future__ import annotations
from dataclasses import asdict
from pathlib import Path
from datetime import datetime, timezone
import hashlib, json
import numpy as np
from .models import Scan, ImageStyle, ProcessingStep
from .display import bounds,render_rgb
from .painting import qimage_rgb, paint_frame
from .presets import validate_export, DEFAULT_EXPORT


def safe_file_stem(text: str, limit: int = 90) -> str:
    """A file-name part every operating system accepts: no ``< > : " / \\ | ? *`` and no control character (Windows
    refuses them), no dot or space at the end, not a reserved device name, at most ``limit`` characters."""
    import re
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', '_', str(text or '')).strip(' .')
    clean = re.sub(r'_{2,}', '_', clean)
    if len(clean) > limit:
        clean = clean[:limit].rstrip(' ._')
    if re.fullmatch(r'(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])', clean or ''):
        clean += '_'
    return clean or 'figure'


def check_writable(dest: Path) -> None:
    """Raises ``OSError`` with a clear sentence when ``dest`` cannot be written: before anything is rendered.

    On Windows a figure that is open in another program (a PDF in a reader, an SVG in a browser) is locked: the
    writer then fails without saying why, or leaves the old file in place. A folder that cannot be written
    (read-only share, the instrument's data folder) and a path longer than Windows accepts are caught the same way.
    """
    import os
    import sys
    dest = Path(dest)
    folder = dest.parent
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise OSError(f'The folder {folder} cannot be created: {exc.strerror or exc}') from exc
    if sys.platform == 'win32' and len(str(dest.resolve())) + len('/backup/export/.provenance.json') + len(dest.name) > 255:
        raise OSError(f'The path is too long for Windows ({len(str(dest))} characters): choose a shorter name or a '
                      'folder closer to the drive.')
    try:
        if dest.exists():
            with open(dest, 'r+b'):               # opens for writing without changing the file
                pass
        else:
            fd = os.open(str(dest), os.O_WRONLY | os.O_CREAT | os.O_EXCL)
            os.close(fd)
            os.unlink(str(dest))
    except PermissionError as exc:
        if dest.exists():
            raise OSError(f'{dest.name} is open in another program (or is read-only): close it there, or export '
                          'under another name.') from exc
        raise OSError(f'This folder cannot be written: {folder}. Choose another folder.') from exc
    except OSError as exc:
        raise OSError(f'{dest.name} cannot be written in {folder}: {exc.strerror or exc}') from exc


def explain_export_error(error, destination='') -> str:
    """One sentence for the user from the text of a failed export (the last line of its traceback)."""
    lines = [ln.strip() for ln in str(error or '').strip().splitlines() if ln.strip()]
    last = lines[-1] if lines else 'unknown error'
    for prefix in ('OSError: ', 'PermissionError: ', 'ValueError: ', 'RuntimeError: ', 'FileNotFoundError: '):
        if last.startswith(prefix):
            last = last[len(prefix):]
            break
    low = last.lower()
    if 'permission denied' in low or 'access is denied' in low or 'winerror 5' in low or 'winerror 32' in low:
        return (f'{Path(str(destination)).name or "The file"} could not be written: it is open in another program, '
                'or the folder is read-only. Close the file there or choose another folder, then export again.')
    if 'no space left' in low or 'winerror 112' in low:
        return 'The disk is full.'
    if 'unable to write' in low:
        return last + ' — the file may be open in another program, or the folder read-only.'
    return last


def unique_target(path: Path):
    path = Path(path)
    if not path.exists():
        return path
    for idx in range(1,100000):
        candidate = path.with_name(f'{path.stem}_{idx:03}{path.suffix}')
        if not candidate.exists():
            return candidate
    raise RuntimeError('Too many matching outputs')


def fingerprint(path: Path):
    st = path.stat()
    h = hashlib.sha256()
    with path.open('rb') as f:
        h.update(f.read(1024*1024))
    return {'size_bytes':st.st_size,'mtime_ns':st.st_mtime_ns,
            'sha256_first_1MiB':h.hexdigest()}


def provenance(scan: Scan, channel, direction, steps, style, preset, extra=None):
    return {'schema_version':1, 'utc':datetime.now(timezone.utc).isoformat(),
            'source':str(scan.path), 'fingerprint':fingerprint(scan.path),
            'channel':channel, 'trace':direction,'geometry':scan.channels[channel].geometry.to_dict(),
            'unit':scan.channels[channel].unit, 'processing':[asdict(s) for s in steps],
            'style':asdict(style),'export_preset':preset,'warnings':scan.warnings,
            'extra':extra or {}}


def export_scan(scan:Scan, channel:str, direction:str, data:np.ndarray,
                steps:list[ProcessingStep], style:ImageStyle, destination:Path,
                preset:dict|None=None, overlays=(), plot_config=None, transparent=None):
    from PySide6.QtGui import QImage, QPainter, QPdfWriter, QPageSize
    from PySide6.QtCore import QSizeF, QSize, QRectF, QRect
    preset = validate_export(preset or DEFAULT_EXPORT)
    if transparent is None:
        transparent = bool((plot_config or {}).get('transparent_background', False))
    dest = unique_target(Path(destination))
    dest.parent.mkdir(parents=True,exist_ok=True)
    suffix = dest.suffix.lower()
    if suffix not in ('.png','.jpg','.jpeg','.svg','.pdf','.npy','.csv'):
        raise ValueError('Supported formats: PNG, JPG, SVG, PDF, NPY, CSV')
    if suffix == '.npy':
        with dest.open('wb') as f:
            np.save(f,data,allow_pickle=False)
    elif suffix == '.csv':
        np.savetxt(dest,data,delimiter=',',fmt='%.12g')
    else:
        frame = qimage_rgb(render_rgb(data,style))
        bnd = bounds(data,style)
        dpi = int(preset['dpi'])
        w,h = max(64,round(preset['width_mm']/25.4*dpi)),max(64,round(preset['height_mm']/25.4*dpi))
        if suffix in ('.png','.jpg','.jpeg'):
            surface = QImage(w,h,QImage.Format.Format_ARGB32)
            from PySide6.QtGui import QColor
            surface.fill(QColor(0,0,0,0) if transparent and suffix=='.png' else QColor('#ffffff'))
            painter = QPainter(surface)
        elif suffix == '.pdf':
            surface = QPdfWriter(str(dest))
            surface.setResolution(dpi)
            surface.setPageSize(QPageSize(QSizeF(preset['width_mm'],preset['height_mm']), QPageSize.Unit.Millimeter))
            w,h = surface.width(),surface.height()
            painter = QPainter(surface)
        else:
            try:
                from PySide6.QtSvg import QSvgGenerator
            except ImportError as exc:
                raise RuntimeError('SVG export requires the PySide6 QtSvg component') from exc
            surface = QSvgGenerator()
            surface.setFileName(str(dest))
            surface.setSize(QSize(w,h))
            surface.setViewBox(QRect(0,0,w,h))
            painter = QPainter(surface)
        paint_frame(painter, frame, bnd, channel, scan.channels[channel].unit,
                    scan.channels[channel].geometry, style, QRectF(0,0,w,h),
                    overlays, font_pt=(plot_config or {}).get('label_size',preset['font_size_pt']),
                    background=('transparent' if transparent and suffix!='.jpg' and suffix!='.jpeg'
                                else (plot_config or {}).get('background','#ffffff')))
        painter.end()
        if suffix in ('.png','.jpg','.jpeg') and not surface.save(str(dest)):
            raise RuntimeError(f'Unable to write {dest}')
    # v0.0.41: the provenance goes to backup/export/ of the export folder, not beside the picture
    from .backup import write_provenance
    write_provenance(dest,json.dumps(provenance(scan,channel,direction,steps,style,preset),
                                     indent=2,ensure_ascii=False,default=str)+'\n')
    return dest


# ---------------------------------------------------------------------------
# v31 — tight, transparent-aware rendering shared by every Qt figure export
# ---------------------------------------------------------------------------
def render_tight(dest, draw, width_px, height_px, dpi, *, transparent=False,
                 background='#ffffff', pad_px=None, crop=True):
    """Render ``draw(painter)`` (page coordinates width_px × height_px at ``dpi``)
    to PNG/JPG/PDF/SVG, cropped exactly to the drawn content.

    Pass 1 draws into a transparent probe image to find the bounding box of all
    painted pixels (scan, colourbars, labels, letters).  Pass 2 renders again
    into a page of exactly that size, so there is no empty band above/below or
    left/right of the figure and nothing must be cropped (and upscaled) later.
    Resolution is unchanged: the content keeps its pixel size at ``dpi``.
    Returns a dict with the final pixel size, the crop box and a transparency check.
    """
    from PySide6.QtCore import QRectF, QSizeF, QSize, QRect, QMarginsF
    from PySide6.QtGui import QImage, QPainter, QColor, QPdfWriter, QPageSize, QPageLayout
    dest=Path(dest);suffix=dest.suffix.lower()
    if suffix not in ('.png','.jpg','.jpeg','.pdf','.svg'):
        raise ValueError(f'Unsupported figure format {suffix}')
    W,H=int(width_px),int(height_px)
    if pad_px is None:pad_px=max(2,int(round(dpi/25.4*0.25)))   # 0.25 mm safety pad
    x0,y0,x1,y1=0,0,W,H
    if crop:
        s=min(1.,3000./max(W,H))
        pw,ph=max(1,int(np.ceil(W*s))),max(1,int(np.ceil(H*s)))
        probe=QImage(pw,ph,QImage.Format.Format_ARGB32)
        probe.fill(QColor(0,0,0,0))
        # Same logical DPI as the final device, so point-sized fonts measure identically.
        _dpm=int(round(dpi/0.0254));probe.setDotsPerMeterX(_dpm);probe.setDotsPerMeterY(_dpm)
        p=QPainter(probe)
        p.setRenderHint(QPainter.RenderHint.Antialiasing,True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing,True)
        p.scale(s,s)
        draw(p)
        p.end()
        ptr=probe.constBits()
        a=np.frombuffer(ptr,dtype=np.uint8,count=probe.sizeInBytes()).reshape(ph,probe.bytesPerLine()//4,4)[:,:pw,3]
        ys,xs=np.nonzero(a>6)
        if len(xs):
            extra=int(np.ceil(1/s))+pad_px
            x0=max(0,int(np.floor(xs.min()/s))-extra);y0=max(0,int(np.floor(ys.min()/s))-extra)
            x1=min(W,int(np.ceil((xs.max()+1)/s))+extra);y1=min(H,int(np.ceil((ys.max()+1)/s))+extra)
    bw,bh=max(8,x1-x0),max(8,y1-y0)
    opaque=(not transparent) or suffix in ('.jpg','.jpeg')
    def _paint(painter):
        if opaque:painter.fillRect(QRectF(0,0,bw,bh),QColor(background if background not in ('none','transparent') else '#ffffff'))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing,True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing,True)
        painter.translate(-x0,-y0)
        draw(painter)
    if suffix in ('.png','.jpg','.jpeg'):
        img=QImage(bw,bh,QImage.Format.Format_ARGB32)
        img.fill(QColor(0,0,0,0) if not opaque else QColor('#ffffff'))
        dpm=int(round(dpi/0.0254));img.setDotsPerMeterX(dpm);img.setDotsPerMeterY(dpm)
        painter=QPainter(img);_paint(painter);painter.end()
        if suffix!='.png':img=img.convertToFormat(QImage.Format.Format_RGB32)
        if not img.save(str(dest),None,100 if suffix!='.png' else -1):
            raise RuntimeError(f'Unable to write {dest}')
    elif suffix=='.pdf':
        writer=QPdfWriter(str(dest));writer.setResolution(int(dpi))
        writer.setPageLayout(QPageLayout(QPageSize(QSizeF(bw/dpi*25.4,bh/dpi*25.4),QPageSize.Unit.Millimeter,
                                         '',QPageSize.SizeMatchPolicy.ExactMatch),
                                         QPageLayout.Orientation.Portrait,QMarginsF(0,0,0,0),
                                         QPageLayout.Unit.Millimeter))
        painter=QPainter(writer)
        if not painter.isActive():raise RuntimeError(f'Unable to write {dest}')   # v0.0.38: never a silent no-file
        _paint(painter);painter.end()
    else:
        from PySide6.QtSvg import QSvgGenerator
        gen=QSvgGenerator();gen.setFileName(str(dest));gen.setSize(QSize(bw,bh))
        gen.setViewBox(QRect(0,0,bw,bh));gen.setResolution(int(dpi))
        painter=QPainter(gen)
        if not painter.isActive():raise RuntimeError(f'Unable to write {dest}')
        _paint(painter);painter.end()
    try:
        written=dest.is_file() and dest.stat().st_size>0
    except OSError:
        written=False
    if not written:raise RuntimeError(f'Unable to write {dest}')
    check=None
    if suffix=='.png' and transparent:
        saved=QImage(str(dest))
        corners=[saved.pixelColor(x,y).alpha() for x,y in ((0,0),(bw-1,0),(0,bh-1),(bw-1,bh-1))]
        check={'corner_alpha':corners,'transparent_ok':min(corners)==0 or saved.hasAlphaChannel()}
    return {'size_px':[bw,bh],'size_mm':[bw/dpi*25.4,bh/dpi*25.4],'crop_box_px':[x0,y0,x1,y1],
            'page_px':[W,H],'transparent':bool(transparent and not opaque),'png_check':check}
