"""Reading, fits and calibration of Bias-Z runs (no figures, no SPM Studio import: easy to test or reuse).

A *run* is one Bias-Z measurement: bias sweeps of the first oscillation mode (OC M1) at several heights. It is a
folder or a ZIP holding ``analysis.json`` or ``spectra_long.csv`` (with ``session.json`` / ``meta.json``).
Units used here: bias V, frequency shift Hz, excitation mV, height and amplitude nm, energy meV per cycle.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import os
import re
import zipfile
from pathlib import Path

import numpy as np

DIRECTIONS = ('Forward', 'Backward')
DEFAULT_STIFFNESS = 20.0            # N/m, when neither the options nor the run give one
ELEMENTARY_MEV = 1.602176634e-22    # J in 1 meV
MATCH_NM = 0.001                    # two offsets closer than this are the same height
MEMBERS = ('analysis.json', 'spectra_long.csv', 'session.json', 'meta.json')
SKIPPED_FOLDERS = {'Script results', 'SPM_Studio_Results', '__pycache__', '__MACOSX'}
FREE_DRIVE, SAVED_DRIVE = 'free drive (mV)', 'drive saved in the run'
RATIOS_TO_NM_PER_MV = {'ratio (nm/V)': 1e-3, 'ratio (pm/mV)': 1e-3, 'ratio (nm/mV)': 1.0}


def positive(value) -> float | None:
    """``value`` as a float when it is a finite number above zero, else ``None``."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) and v > 0 else None


# ------------------------------------------------------------------ the fit
def fit_parabola(x, y, half_window_v: float, drop_hz: float) -> dict:
    """Least-squares parabola around the measured maximum, in a window symmetric about it.

    ``cpd`` is the vertex bias, ``top`` its value, ``width`` the full bias span ``drop_hz`` below the vertex.
    ``ok`` is False when there is no valid fit; ``status`` then says why (otherwise ``OK`` or a warning)."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    keep = np.isfinite(x) & np.isfinite(y)
    x, y = x[keep], y[keep]
    if not x.size:
        return {'ok': False, 'status': 'No finite data'}
    i = int(np.argmax(y))
    peak, raw = float(x[i]), float(y[i])
    fit = {'ok': False, 'peak': peak, 'raw': raw}
    if not (half_window_v > 0 and drop_hz > 0):
        return {**fit, 'status': 'Window and drop must be above 0'}
    w = fit['half'] = float(min(half_window_v, peak - x.min(), x.max() - peak))
    if w <= 0:
        return {**fit, 'status': 'Maximum at boundary'}
    inside = np.abs(x - peak) <= w + 2e-7               # 0.2 microvolt: round-off of 32-bit bias values
    px, py = x[inside], y[inside]
    n = fit['n'] = int(px.size)
    if n < 5 or np.unique(px).size < 5 or not (px < peak).any() or not (px > peak).any():
        return {**fit, 'status': 'Too few points on both sides'}
    # centred and scaled regressors u, u**2: well conditioned whatever the bias range
    u, t = (px - peak) / w, py - raw
    v = u * u
    aa, bb, ab = v @ v - v.sum() ** 2 / n, u @ u - u.sum() ** 2 / n, u @ v - u.sum() * v.sum() / n
    ay, by = v @ t - v.sum() * t.sum() / n, u @ t - u.sum() * t.sum() / n
    det = aa * bb - ab * ab
    if not det > 1e-12 * aa * bb:
        return {**fit, 'status': 'Ill-conditioned'}
    a, b = (bb * ay - ab * by) / det, (aa * by - ab * ay) / det
    c = (t.sum() - a * v.sum() - b * u.sum()) / n
    if not a < 0:
        return {**fit, 'status': 'No downward curvature'}
    cpd, top, curvature = peak - w * b / (2 * a), raw + c - b * b / (4 * a), a / w ** 2
    width = 2 * math.sqrt(-drop_hz / curvature)
    if not all(map(math.isfinite, (cpd, top, curvature, width))) or abs(cpd - peak) > w:
        return {**fit, 'status': 'Vertex outside window'}
    residual = py - (top + curvature * (px - cpd) ** 2)
    sse, sst = float(residual @ residual), float(((py - py.mean()) ** 2).sum())
    r2 = 1 - sse / sst if sst else math.nan
    notes = []
    if w < half_window_v - 1e-5:
        notes.append('Window clipped')
    extrapolated = abs(cpd - peak) + width / 2 > w
    if extrapolated:
        notes.append('Width extrapolated')
    return {**fit, 'ok': True, 'cpd': float(cpd), 'top': float(top), 'width': float(width),
            'a': float(curvature), 'b': float(-2 * curvature * cpd), 'c': float(top + curvature * cpd ** 2),
            'rmse': math.sqrt(sse / n), 'mae': float(np.abs(residual).mean()), 'worst': float(np.abs(residual).max()),
            'sigma': math.sqrt(sse / (n - 3)), 'sse': sse, 'r2': r2,
            'adjusted_r2': 1 - (1 - r2) * (n - 1) / (n - 3), 'x_fit': px, 'residual': residual,
            'extrapolated': bool(extrapolated), 'status': ' · '.join(notes) or 'OK'}


def parabola(fit: dict, x):
    return fit['top'] + fit['a'] * (np.asarray(x, float) - fit['cpd']) ** 2


# ------------------------------------------------------------------ dissipation
def free_loss_mev(amplitude_nm, stiffness, quality) -> float | None:
    """``E0 = pi k A**2 / Q``: energy lost per cycle by the free oscillation, in meV."""
    values = [positive(v) for v in (amplitude_nm, stiffness, quality)]
    if None in values:
        return None
    a, k, q = values
    return positive(math.pi * k * (a * 1e-9) ** 2 / q / ELEMENTARY_MEV)


def value_at(trace: dict, bias: float) -> float | None:
    """Linear interpolation at ``bias``, only inside the measured range (first crossing of the sweep)."""
    x, y = trace['x'], trace['y']
    for i in range(len(x)):
        if x[i] == bias:
            return float(y[i])
        if i and (x[i] - bias) * (x[i - 1] - bias) < 0:
            return float(y[i] + (y[i - 1] - y[i]) * (bias - x[i]) / (x[i - 1] - x[i]))
    return None


def statistics(amplitudes, values) -> dict:
    """Mean, sample SD and unweighted straight line of ``values`` against ``amplitudes``."""
    x, y = np.asarray(amplitudes, float), np.asarray(values, float)
    n = int(x.size)
    out = {'n': n, 'mean': math.nan, 'mean_x': math.nan, 'sd': math.nan, 'slope': math.nan, 'r2': math.nan}
    if not n:
        return out
    dx, dy = x - x.mean(), y - y.mean()
    xx, yy, xy = float(dx @ dx), float(dy @ dy), float(dx @ dy)
    out.update(mean=float(y.mean()), mean_x=float(x.mean()))
    if n > 1:
        out['sd'] = math.sqrt(yy / (n - 1))
    if xx > 1e-12:
        out['slope'] = xy / xx
        if n >= 3 and yy > 0:
            out['r2'] = min(1.0, xy * xy / xx / yy)
    return out


# ------------------------------------------------------------------ reading
def _trace(index, z, direction, channel, kind, x, y, axis=''):
    x, y = np.asarray(x, float), np.asarray(y, float)
    keep = np.isfinite(x) & np.isfinite(y)
    return {'index': index, 'z': float(z), 'direction': direction, 'channel': channel, 'kind': kind,
            'x': x[keep], 'y': y[keep], 'axis': str(axis or '')}


def _from_json(data: dict) -> dict:
    traces = []
    for t in data.get('traces') or []:
        points = [p for p in t.get('points') or [] if p[0] is not None and p[1] is not None]
        traces.append(_trace(t.get('index', len(traces)), t['z'], t['direction'], t['channel'], t['kind'],
                             [p[0] for p in points], [p[1] for p in points], t.get('axis')))
    heights = len({t['z'] for t in traces})
    return {'session': str(data.get('session') or 'Run'), 'simulated': bool(data.get('simulated')),
            'reference': dict(data.get('reference') or {}), 'median_nm': positive(data.get('median_nm')),
            'traces': traces, 'saved': data.get('saved') or heights, 'expected': data.get('expected') or heights}


_LINE = re.compile(r'^([^,]+),(Forward|Backward),([^,]+),(.*),([^,]+)$')
_UNIT = re.compile(r'[\[(](mV|V|Hz|kHz|µV|μV|uV)[\])]')
_SCALE = {'df': {'Hz': 1.0, 'kHz': 1e3}, 'exc': {'V': 1e3, 'mV': 1.0, 'uV': 1e-3, 'µV': 1e-3, 'μV': 1e-3}}


def _channel_kind(channel: str):
    """``(kind, factor to Hz or mV)`` of an OC M1 channel, ``None`` for the others."""
    if not re.match(r'OC\s*M1\b', channel, re.I):
        return None
    kind = 'df' if re.search(r'fr(?:e)?q(?:uency)?\.?\s*shift', channel, re.I) else \
        'exc' if re.search('excitation', channel, re.I) else None
    unit = _UNIT.search(channel)
    scale = _SCALE.get(kind, {}).get(unit.group(1)) if unit else None
    return (kind, scale) if scale else None


def _from_csv(raw: bytes, session: dict) -> dict:
    """``spectra_long.csv``: z offset (nm), direction, bias (V), channel, value, one sample per line."""
    settings = session.get('settings') or {}
    offsets = list(settings.get('z_offsets_nm') or [])
    if any(a == b for a, b in zip(offsets, offsets[1:])):
        raise ValueError('two consecutive heights are identical: the CSV cannot tell them apart')
    traces, seen, kinds, amplitudes = [], {}, {}, []
    index, last, last_text, z = -1, None, None, math.nan
    for line in io.TextIOWrapper(io.BytesIO(raw), encoding='utf-8-sig', errors='replace'):
        m = _LINE.match(line.strip())
        if not m:
            continue
        z_text, direction, x, channel, y = m.groups()
        if z_text != last_text:
            last_text = z_text
            try:
                z = float(z_text)
            except ValueError:
                z = math.nan
        if not math.isfinite(z):
            continue
        if z != last:
            index, last, seen = index + 1, z, {}
        channel = channel.strip().strip('"')
        if channel not in kinds:
            kinds[channel] = ('amplitude', 1e9) if re.fullmatch(r'OC\s*D1\s+Amplitude\s*\(m\)', channel, re.I) \
                else _channel_kind(channel)
        if kinds[channel] is None:
            continue
        kind, scale = kinds[channel]
        try:
            x, y = float(x), float(y) * scale
        except ValueError:
            continue
        if kind == 'amplitude':
            if math.isfinite(y) and y > 0:
                amplitudes.append(y)
            continue
        key = (direction, channel)
        if key not in seen:
            seen[key] = {'index': index, 'z': z, 'direction': direction, 'channel': channel, 'kind': kind,
                         'x': [], 'y': []}
            traces.append(seen[key])
        seen[key]['x'].append(x)
        seen[key]['y'].append(y)
    if index < 0:
        raise ValueError('no spectra in spectra_long.csv')
    return {'session': str(settings.get('session_name') or 'Run'), 'simulated': session.get('mode') == 'SIMULATION',
            'reference': dict(session.get('m1_reference') or {}),
            'median_nm': float(np.median(amplitudes)) if amplitudes else None,
            'traces': [_trace(**t) for t in traces], 'saved': index + 1, 'expected': len(offsets) or index + 1}


def amplitude_in_name(text: str) -> float | None:
    """Peak amplitude (nm) written in a name: ``A=2nm``, ``amp_500pm``; otherwise the first length in it."""
    number = r'(\d+(?:[.,]\d+)?)\s*(nm|pm)(?![a-z])'
    m = re.search(r'(?:^|[^a-z])A(?:mp(?:litude)?)?[\s=_-]*' + number, text, re.I) or \
        re.search(r'(?:^|[^a-z\d.,])' + number, text, re.I)
    return float(m.group(1).replace(',', '.')) / (1000 if m.group(2).lower() == 'pm' else 1) if m else None


def build_run(members: dict[str, bytes], path: str) -> dict:
    """One run from its files (``{file name: content}``)."""
    def parsed(name):
        return json.loads(members[name].decode('utf-8-sig')) if name in members else {}
    csv = members.get('spectra_long.csv')
    data = _from_json(parsed('analysis.json')) if 'analysis.json' in members else _from_csv(csv, parsed('session.json'))
    if not data['traces']:
        raise ValueError('no OC M1 frequency shift or excitation channel')
    reference = data['reference']
    if csv and data['median_nm'] is None and not reference.get('A_nm') and 'analysis.json' in members:
        try:
            data['median_nm'] = _from_csv(csv, {})['median_nm']
        except ValueError:
            pass
    saved, hint, median = positive(reference.get('A_nm')), amplitude_in_name(f"{data['session']} {path}"), \
        data['median_nm']
    if hint and median and abs(median - hint) >= 0.02 * hint:
        hint = None                                        # the name contradicts the measured amplitude
    amplitude, source = (saved, 'saved setpoint') if saved else (hint, 'name of the run') if hint else \
        (median, 'median of measured D1 (not a setpoint)') if median else (None, 'unknown')
    identity = parsed('meta.json').get('id') or data['session']
    key = f"{identity}-{hashlib.sha256(csv or members['analysis.json']).hexdigest()}"
    return {**data, 'path': path, 'key': key, 'amplitude': amplitude, 'amplitude_source': source}


def _groups(names):
    """Files of each run in a ZIP: ``{folder: {file name: member}}`` (one run may keep its files in sub-folders)."""
    found = [(n.rpartition('/')[0], n.rpartition('/')[2], n) for n in names
             if n.rpartition('/')[2] in MEMBERS and '__MACOSX' not in n]
    counts = [sum(name == main for _, name, _ in found) for main in ('analysis.json', 'spectra_long.csv')]
    if max(counts) <= 1:
        return {'': {name: member for _, name, member in found}} if any(counts) else {}
    out: dict[str, dict[str, str]] = {}
    for folder, name, member in found:
        out.setdefault(folder, {})[name] = member
    return {f: g for f, g in out.items() if 'analysis.json' in g or 'spectra_long.csv' in g}


def _read_zip(source, label: str, depth: int = 0):
    """Yields ``(label, run or exception)``; a ZIP may hold several runs or the ZIPs of several runs."""
    try:
        with zipfile.ZipFile(source) as z:
            names = z.namelist()
            groups = _groups(names)
            for folder, files in groups.items():
                name = f'{label}/{folder}' if folder else label
                try:
                    yield name, build_run({k: z.read(v) for k, v in files.items()}, name)
                except (ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
                    yield name, exc
            inner = [n for n in names if n.lower().endswith('.zip')] if depth == 0 and not groups else []
            for n in inner:
                yield from _read_zip(io.BytesIO(z.read(n)), f'{label}/{n}', depth + 1)
            if not groups and not inner and depth == 0:
                yield label, None                          # a ZIP of something else
    except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError) as exc:
        yield label, exc


def load_runs(source, progress=None):
    """``(runs, skipped, duplicates)`` of a folder (searched with its sub-folders) or of one ZIP."""
    source = Path(source).expanduser()
    if not source.exists():
        raise ValueError(f'{source} does not exist')
    jobs = []
    if source.is_file():
        jobs.append((source, source.stem))
    else:
        for folder, folders, files in os.walk(source):
            folders[:] = sorted(f for f in folders if f not in SKIPPED_FOLDERS and not f.startswith('.'))
            here = Path(folder)
            relative = here.relative_to(source).as_posix()
            if 'analysis.json' in files or 'spectra_long.csv' in files:
                jobs.append((here, source.name if relative == '.' else relative))
            jobs += [(here / f, (here / f).relative_to(source).as_posix()) for f in sorted(files)
                     if f.lower().endswith('.zip')]
    runs, skipped, duplicates, seen = [], [], 0, set()
    for i, (path, label) in enumerate(jobs):
        if progress:
            progress(i / len(jobs), label)
        if path.is_dir():
            try:
                found = [(label, build_run({n: (path / n).read_bytes() for n in MEMBERS if (path / n).is_file()},
                                           label))]
            except (ValueError, KeyError, TypeError, IndexError, AttributeError, OSError) as exc:
                found = [(label, exc)]
        else:
            found = _read_zip(path, label)
        for name, run in found:
            if isinstance(run, Exception):
                skipped.append(f'{name}: {run}')
            elif run is not None:
                duplicates += run['key'] in seen
                if run['key'] not in seen:
                    seen.add(run['key'])
                    runs.append(run)
    return runs, skipped, duplicates


# ------------------------------------------------------------------ calibration of a run
def parse_overrides(text: str) -> list[tuple[str, dict]]:
    """``"KBr_A2: A=2, U0=14.5; KBr_A5: A=5, k=22"`` → ``[('KBr_A2', {'A': 2.0, 'U0': 14.5}), …]``."""
    out = []
    for part in filter(None, (p.strip() for p in str(text or '').split(';'))):
        name, colon, values = part.rpartition(':')
        pairs = re.findall(r'([A-Za-z]\w*)\s*=\s*([^\s,;]+)', values)
        numbers = {{'a': 'A', 'k': 'k', 'q': 'Q', 'u0': 'U0'}.get(k.lower()): positive(v) for k, v in pairs}
        if not colon or not name.strip() or not pairs or None in numbers or None in numbers.values():
            raise ValueError(f'Values per run: cannot read "{part}". Write for example  KBr_A2: A=2, U0=14.5; '
                             'KBr_A5: A=5, k=22  (A in nm, k in N/m, U0 in mV, Q; all above 0).')
        out.append((name.strip(), numbers))
    return out


def overrides_for(runs, text: str) -> dict[str, dict]:
    """The values typed for each run; a name must designate exactly one run (part of its name is enough)."""
    result: dict[str, dict] = {}
    for name, values in parse_overrides(text):
        wanted = name.casefold()
        found = [r for r in runs if wanted in (r['path'].casefold(), r['session'].casefold())] or \
                [r for r in runs if wanted in f"{r['path']} {r['session']}".casefold()]
        if len(found) != 1:
            raise ValueError(f'Values per run: "{name}" designates {len(found)} runs, it must designate one. '
                             'Runs: ' + ', '.join(r['path'] for r in runs))
        result.setdefault(found[0]['key'], {}).update(values)
    return result


def drive_range(run) -> tuple[float, float] | None:
    values = [t['y'] for t in run['excitation'] if t['y'].size]
    return (float(min(v.min() for v in values)), float(max(v.max() for v in values))) if values else None


def calibrate(run, options: dict, typed: dict, *, alone: bool, use_options: bool = True) -> dict:
    """Amplitude, stiffness, Q, free drive U0 and free loss E0 of one run, and what is missing for the energy."""
    reference = run['reference']
    given = options if use_options else {}
    amplitude = typed.get('A') or positive(given.get('amplitude_nm')) or run['amplitude']
    source = 'typed' if typed.get('A') or positive(given.get('amplitude_nm')) else run['amplitude_source']
    stiffness = typed.get('k') or positive(given.get('stiffness_n_m')) or positive(reference.get('k')) or \
        DEFAULT_STIFFNESS
    quality = typed.get('Q') or positive(given.get('quality_factor')) or positive(reference.get('Q'))
    mode, value = given.get('reference', ''), positive(given.get('reference_value'))
    notes, free = [], None
    if typed.get('U0'):
        free = typed['U0']
    elif mode in RATIOS_TO_NM_PER_MV and value:
        free = amplitude / (value * RATIOS_TO_NM_PER_MV[mode]) if amplitude else None
    elif mode == FREE_DRIVE and value and alone:
        free = value
    elif mode == FREE_DRIVE and value:
        notes.append('a free drive belongs to one run: type it in Values per run (U0=…) or use a ratio')
    elif mode == SAVED_DRIVE or not use_options or (run['simulated'] and not value):
        free = positive(reference.get('drive_mV'))
        if free is None:
            notes.append('no drive is saved in this run')
    missing = [label for label, v in (('peak amplitude', amplitude), ('quality factor', quality),
                                      ('free drive or ratio', free)) if not v]
    if missing:
        notes.insert(0, 'missing ' + ', '.join(missing))
    loss = free_loss_mev(amplitude, stiffness, quality)
    measured = drive_range(run)
    if free and measured and (free < measured[0] / 10 or free > measured[1] * 10):
        notes.append(f'free drive {free:.4g} mV is more than 10 times away from the measured {measured[0]:.4g} to '
                     f'{measured[1]:.4g} mV: check the unit of the ratio')
        trusted = bool(options.get('accept_reference'))
    else:
        trusted = bool(free)
    return {'A': amplitude, 'A_source': source, 'k': stiffness, 'Q': quality, 'U0': free, 'E0_free': loss,
            'E0': loss if trusted else None, 'notes': notes}


def energy(run, drive_mv, total: bool):
    """Energy per cycle (meV): ``E0 U/U0`` (total) or ``E0 (U/U0 - 1)`` (excess over the free oscillation)."""
    cal = run['calibration']
    if not cal['E0'] or not cal['U0']:
        return None
    return cal['E0'] * (np.asarray(drive_mv, float) / cal['U0'] - (0 if total else 1))
