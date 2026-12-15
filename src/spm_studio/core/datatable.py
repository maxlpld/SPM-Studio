"""Data tables: columns of numbers (or text) read from a file, to look at, calculate with and plot.

SPM Studio is first a program for scans.  Measurements seldom come alone: a spectrum, a temperature log, the output
of a simulation, a table exported by another program.  This module reads such files into one plain structure, a
:class:`DataTable`, so they can sit in the same project as the scans and end up on the same figure.

Nothing here needs Qt, pandas or SciPy (a fit other than a straight line or a polynomial asks for SciPy and says so).

Files that are read
    ``.csv .tsv .txt .dat .asc .xy .prn .out``  text tables.  The separator (comma, semicolon, tab, spaces), a
    decimal comma, comment lines, a header line with the column names, an optional line of units and the
    ``[DATA]`` marker of Nanonis spectroscopy files are recognised.
    ``.npy .npz``  NumPy arrays.
    ``.xlsx``  the first sheet, when the ``openpyxl`` package is installed.
    ``.spmtable``  SPM Studio's own table file (JSON, see :data:`FORMAT`): the columns with their units and
    formulas, and the plot that was set up.  This is how a table that was changed is kept in a project.

The file a table was read from is never changed.
"""
from __future__ import annotations

import ast
import base64
import csv
import io
import json
import math
import os
import re
import zlib
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

FORMAT = 'spm-studio-table'
VERSION = 1
TABLE_SUFFIX = '.spmtable'
TEXT_SUFFIXES = ('.csv', '.tsv', '.txt', '.dat', '.asc', '.xy', '.prn', '.out')
ARRAY_SUFFIXES = ('.npy', '.npz')
SHEET_SUFFIXES = ('.xlsx',)
DATA_SUFFIXES = TEXT_SUFFIXES + ARRAY_SUFFIXES + SHEET_SUFFIXES + (TABLE_SUFFIX,)

MAX_COLUMNS = 512                      # more is an image or a matrix, not a table
COMMENT_MARKS = ('#', '%', '!', '//', ';;')
_UNIT_PATTERNS = (re.compile(r'^(?P<name>.*?)\s*\((?P<unit>[^()]*)\)\s*$'),
                  re.compile(r'^(?P<name>.*?)\s*\[(?P<unit>[^\[\]]*)\]\s*$'),
                  re.compile(r'^(?P<name>.*?\S)\s+/\s+(?P<unit>\S.*)$'))


class TableError(ValueError):
    """A file that cannot be read as a table, or an operation that cannot be done; the text is for the user."""


# ------------------------------------------------------------------------------------------------------- the table
@dataclass
class Column:
    name: str
    values: object                     # float64 array, or a list of str when ``text`` is set
    unit: str = ''
    text: bool = False
    formula: str = ''                  # when set, the values are calculated from the other columns

    def __len__(self):
        return len(self.values)

    def numbers(self) -> np.ndarray:
        """The values as numbers (text that is not a number becomes NaN)."""
        if not self.text:
            return np.asarray(self.values, float)
        return np.array([_number(v) for v in self.values], float)

    def label(self) -> str:
        return f'{self.name} ({self.unit})' if self.unit else self.name


@dataclass
class DataTable:
    name: str = 'Table'
    columns: list = field(default_factory=list)
    source: str = ''                   # the file the data came from ('' = made in SPM Studio)
    notes: list = field(default_factory=list)     # comment and header lines found in the file
    plot: dict = field(default_factory=dict)      # the plot set up for this table (see figures.dataplot)

    # ---- reading
    @property
    def rows(self) -> int:
        return max((len(c) for c in self.columns), default=0)

    def names(self) -> list:
        return [c.name for c in self.columns]

    def column(self, name) -> Column:
        if isinstance(name, int):
            return self.columns[name]
        for col in self.columns:
            if col.name == name:
                return col
        raise TableError(f'There is no column named {name!r}.')

    def index(self, name) -> int:
        for i, col in enumerate(self.columns):
            if col.name == name:
                return i
        raise TableError(f'There is no column named {name!r}.')

    def numeric_names(self) -> list:
        return [c.name for c in self.columns if not c.text]

    def cell(self, row: int, column: int):
        col = self.columns[column]
        if row >= len(col):
            return '' if col.text else float('nan')
        return col.values[row]

    # ---- changing
    def unique_name(self, wanted: str) -> str:
        wanted = (wanted or 'Column').strip() or 'Column'
        names, name, n = set(self.names()), wanted, 2
        while name in names:
            name, n = f'{wanted} {n}', n + 1
        return name

    def add_column(self, name: str, values=None, unit: str = '', *, text=False, formula='', index=None) -> Column:
        rows = self.rows
        if values is None:
            values = [''] * rows if text else np.full(rows, np.nan)
        col = Column(self.unique_name(name), list(values) if text else np.array(values, float), unit, text, formula)
        self.columns.insert(len(self.columns) if index is None else index, col)
        self._square()
        return col

    def remove_columns(self, names):
        names = set(names)
        self.columns = [c for c in self.columns if c.name not in names]

    def rename(self, old: str, new: str) -> str:
        col = self.column(old)
        new = (new or '').strip()
        if not new or new == old:
            return old
        col.name = ''
        col.name = self.unique_name(new)
        for other in self.columns:                 # formulas follow the new name
            if other.formula:
                other.formula = _rename_in_formula(other.formula, old, col.name)
        plot = self.plot or {}
        if plot.get('x') == old:
            plot['x'] = col.name
        for key in ('y', 'yerr'):
            if isinstance(plot.get(key), list):
                plot[key] = [col.name if v == old else v for v in plot[key]]
            elif plot.get(key) == old:
                plot[key] = col.name
        return col.name

    def set_cell(self, row: int, column: int, value) -> bool:
        col = self.columns[column]
        if col.formula:
            raise TableError('This column is calculated; change its formula instead.')
        if col.text:
            value = '' if value is None else str(value)
            if col.values[row] == value:
                return False
            col.values[row] = value
        else:
            number = _number(value)
            old = col.values[row]
            if number == old or (math.isnan(number) and math.isnan(old)):
                return False
            col.values[row] = number
        self.recalculate()
        return True

    def insert_rows(self, at: int, count: int = 1):
        at = max(0, min(int(at), self.rows))
        for col in self.columns:
            if col.text:
                col.values[at:at] = [''] * count
            else:
                col.values = np.insert(np.asarray(col.values, float), at, np.nan * np.ones(count))
        self.recalculate()

    def remove_rows(self, rows):
        rows = sorted({int(r) for r in rows if 0 <= int(r) < self.rows})
        if not rows:
            return
        keep = np.ones(self.rows, bool)
        keep[rows] = False
        self.filter(keep)

    def filter(self, keep):
        keep = np.asarray(keep, bool)
        for col in self.columns:
            if col.text:
                col.values = [v for v, k in zip(col.values, keep) if k]
            else:
                col.values = np.asarray(col.values, float)[keep]
        self.recalculate()

    def sort(self, name: str, descending: bool = False):
        col = self.column(name)
        if col.text:
            order = sorted(range(len(col.values)), key=lambda i: str(col.values[i]).lower(), reverse=descending)
            order = np.array(order, int)
        else:
            values = np.asarray(col.values, float)
            order = np.argsort(values, kind='stable')          # NaN last, in both directions
            if descending:
                nan = np.isnan(values[order])
                order = np.concatenate([order[~nan][::-1], order[nan]])
        for c in self.columns:
            if c.text:
                c.values = [c.values[i] for i in order]
            else:
                c.values = np.asarray(c.values, float)[order]
        self.recalculate()

    def set_formula(self, name: str, formula: str):
        col = self.column(name)
        formula = (formula or '').strip()
        if formula:
            values = evaluate(self, formula, skip=name)        # raises with a readable text when it is wrong
            col.text, col.values = False, values
        col.formula = formula
        self.recalculate()

    def recalculate(self):
        """Calculate the formula columns again (in column order, so a formula may use one on its left)."""
        self._square()
        for col in self.columns:
            if col.formula:
                try:
                    col.values = evaluate(self, col.formula, skip=col.name)
                except TableError:
                    col.values = np.full(self.rows, np.nan)

    def _square(self):
        rows = self.rows
        for col in self.columns:
            missing = rows - len(col)
            if missing > 0:
                if col.text:
                    col.values = list(col.values) + [''] * missing
                else:
                    col.values = np.concatenate([np.asarray(col.values, float), np.full(missing, np.nan)])

    def copy(self) -> 'DataTable':
        return DataTable(self.name, [Column(c.name, list(c.values) if c.text else np.array(c.values, float), c.unit,
                                            c.text, c.formula) for c in self.columns], self.source,
                         list(self.notes), json.loads(json.dumps(self.plot or {})))


def _number(value) -> float:
    if isinstance(value, (int, float, np.floating, np.integer)):
        return float(value)
    text = str(value).strip()
    if not text:
        return float('nan')
    try:
        return float(text)
    except ValueError:
        try:
            return float(text.replace(',', '.'))
        except ValueError:
            return float('nan')


def split_unit(text: str) -> tuple:
    """``'Bias (V)'`` → ``('Bias', 'V')``; a name without unit is returned as it is."""
    text = str(text).strip()
    for pattern in _UNIT_PATTERNS:
        m = pattern.match(text)
        if m and m.group('name').strip() and len(m.group('unit')) <= 24:
            return m.group('name').strip(), m.group('unit').strip()
    return text, ''


# ------------------------------------------------------------------------------------------------- reading files
def is_data_file(path) -> bool:
    return Path(str(path)).suffix.lower() in DATA_SUFFIXES


def looks_like_table(path) -> bool:
    """A quick look at a file found in a folder: is it worth listing as data?  (``.txt``, ``.dat`` … are also
    notes and logs.)  Files with a clear data suffix are taken as they are."""
    path = Path(str(path))
    suffix = path.suffix.lower()
    if suffix in ('.csv', '.tsv') + ARRAY_SUFFIXES + SHEET_SUFFIXES + (TABLE_SUFFIX,):
        return True
    try:
        with path.open('rb') as handle:
            raw = handle.read(16384)
    except OSError:
        return False
    if b'\x00' in raw[:2048] and not raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        return False
    lines = [l for l in _decode(raw).splitlines()[:-1] if l.strip()]
    if any(l.strip().upper() == '[DATA]' for l in lines):
        return True
    rows = 0
    for line in lines:
        if _is_comment(line):
            continue
        tokens = [t for t in re.split(r'[\t;,| ]+', line.strip()) if t]
        if tokens and sum(_numeric(t) for t in tokens) >= max(1, 0.8 * len(tokens)):
            rows += 1
            if rows >= 3:
                return True
    return False


def find_data_files(folder, *, limit: int = 5000, sniff: bool = True, stop=None) -> list:
    """The data files of a folder and its sub-folders (hidden folders and SPM Studio's own folders are skipped)."""
    found = []
    skip = {'script results', 'workspace', '__pycache__', 'exports'}
    for root, dirs, files in os.walk(str(folder)):
        dirs[:] = sorted(d for d in dirs if not d.startswith('.') and d.lower() not in skip)
        for name in sorted(files):
            if name.startswith('.') or name.startswith('~$'):
                continue
            if stop is not None and stop():
                return found
            if Path(name).suffix.lower() in DATA_SUFFIXES:
                if sniff and not looks_like_table(Path(root) / name):
                    continue
                found.append(str(Path(root) / name))
                if len(found) >= limit:
                    return found
    return found


def read_table(path) -> DataTable:
    """Read any supported file.  Raises :class:`TableError` with a text that can be shown as it is."""
    path = Path(str(path))
    suffix = path.suffix.lower()
    if not path.is_file():
        raise TableError(f'{path.name}: the file does not exist any more.')
    try:
        if suffix == TABLE_SUFFIX:
            return load(path)
        if suffix == '.npy':
            table = _from_array(np.load(path, allow_pickle=False), path.stem)
        elif suffix == '.npz':
            table = _from_npz(path)
        elif suffix in SHEET_SUFFIXES:
            table = _from_sheet(path)
        else:
            table = _from_text(path)
    except TableError:
        raise
    except (OSError, ValueError, UnicodeError, zlib.error, KeyError) as exc:
        raise TableError(f'{path.name} could not be read as a table: {exc}') from exc
    table.name = table.name or path.stem
    table.source = str(path)
    if not table.columns or not table.rows:
        raise TableError(f'{path.name} contains no rows of data.')
    return table


def _decode(raw: bytes) -> str:
    if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        return raw.decode('utf-16')
    for encoding in ('utf-8-sig', 'cp1252'):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode('latin-1')


def _is_comment(line: str) -> bool:
    stripped = line.lstrip()
    return not stripped or stripped.startswith(COMMENT_MARKS)


_NUMBER = re.compile(r'^[+-]?(\d+([.,]\d*)?|[.,]\d+)([eEdD][+-]?\d+)?$')


def _numeric(token: str) -> bool:
    token = token.strip().strip('"')
    return bool(_NUMBER.match(token)) or token.lower() in ('nan', 'inf', '-inf', '+inf', 'na', 'n/a', '')


def _split(line: str, delimiter) -> list:
    if delimiter is None:
        return line.split()
    if '"' in line:
        return next(csv.reader([line], delimiter=delimiter))
    return line.split(delimiter)


def _sniff(lines: list):
    """Separator and decimal mark of the data lines given (lines that are mostly numbers)."""
    best, best_score = None, -1.0
    for delimiter in ('\t', ';', ',', '|', None):
        counts = [len(_split(line, delimiter)) for line in lines]
        if not counts or max(counts) < 2 and delimiter is not None:
            continue
        common = max(set(counts), key=counts.count)
        if common < 2 and delimiter is not None:
            continue
        agree = counts.count(common) / len(counts)
        numeric = np.mean([np.mean([_numeric(t) for t in _split(line, delimiter)] or [0]) for line in lines])
        score = agree * (0.5 + numeric) * (1.0 if common > 1 else 0.6)
        if delimiter == ',' and best == ';':
            continue                                   # 1,5;2,5 is a decimal comma, not five columns
        if score > best_score + 1e-9:
            best, best_score = delimiter, score
    decimal_comma = False
    if best != ',':
        tokens = [t.strip() for line in lines for t in _split(line, best)]
        with_comma = sum(1 for t in tokens if re.match(r'^[+-]?\d+,\d+([eE][+-]?\d+)?$', t))
        with_point = sum(1 for t in tokens if re.match(r'^[+-]?\d*\.\d+([eE][+-]?\d+)?$', t))
        decimal_comma = with_comma > 0 and with_comma >= with_point
    return best, decimal_comma


def _from_text(path: Path) -> DataTable:
    text = _decode(path.read_bytes())
    if '\x00' in text[:4096]:
        raise TableError(f'{path.name} is not a text file.')
    lines = text.splitlines()
    notes, start = [], 0
    for i, line in enumerate(lines[:4000]):            # Nanonis: a header of "key<TAB>value" lines, then [DATA]
        if line.strip().upper() == '[DATA]':
            notes, start = [l for l in lines[:i] if l.strip()], i + 1
            break
    body = lines[start:]
    while body and _is_comment(body[0]):               # leading comment lines are kept as notes
        if body[0].strip():
            notes.append(body[0].strip())
        body.pop(0)
    sample = [l for l in body[:400] if not _is_comment(l)]
    if not sample:
        raise TableError(f'{path.name} contains no rows of data.')
    data_like = [l for l in sample if np.mean([_numeric(t) for t in re.split(r'[\t;,| ]+', l.strip())] or [0]) > 0.5]
    delimiter, decimal_comma = _sniff((data_like or sample)[:200])
    # header lines: the lines before the first row of numbers (names, then perhaps units and comments, as Origin)
    header = []
    while body and len(header) < 3:
        if _is_comment(body[0]):
            body.pop(0)
            continue
        tokens = [t.strip().strip('"') for t in _split(body[0], delimiter)]
        if tokens and np.mean([_numeric(t) for t in tokens]) < 0.5 and not all(not t for t in tokens):
            header.append(tokens)
            body.pop(0)
        else:
            break
    rows_text = [l for l in body if not _is_comment(l)]
    if not rows_text:
        raise TableError(f'{path.name} has a header but no rows of data.')
    width = max(len(_split(l, delimiter)) for l in rows_text[:200])
    if header:
        width = max(width, min(len(header[0]), width + 1))
    if width > MAX_COLUMNS:
        raise TableError(f'{path.name} has {width} columns: this looks like an image or a matrix, not a table.')
    columns = _parse_fast(rows_text, delimiter, decimal_comma, width)
    if columns is None:
        columns = _parse_slow(rows_text, delimiter, decimal_comma, width)
    names = header[0] if header else []
    units = header[1] if len(header) > 1 else []
    table = DataTable(path.stem, notes=notes[:200])
    for i, values in enumerate(columns):
        raw = names[i] if i < len(names) and names[i] else ''
        name, unit = split_unit(raw) if raw else (_letters(i), '')
        if i < len(units) and units[i] and not unit:
            unit = units[i].strip('()[] ')
        is_text = isinstance(values, list)
        table.columns.append(Column(table.unique_name(name), values, unit, is_text))
    if len(header) > 2:
        table.notes.append('Comments: ' + ' | '.join(header[2]))
    return table


def _letters(index: int) -> str:
    """0 → A, 25 → Z, 26 → AA (the column names of a file without header)."""
    out = ''
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        out = chr(65 + rest) + out
    return out


def _parse_fast(rows: list, delimiter, decimal_comma: bool, width: int):
    """All-numeric files (the usual case) through NumPy's C reader; ``None`` when the file is not that simple."""
    body = '\n'.join(rows)
    if '"' in body:
        return None
    if decimal_comma:
        body = body.replace(',', '.')
    try:
        data = np.loadtxt(io.StringIO(body), delimiter=delimiter, comments=None, ndmin=2, dtype=float)
    except (ValueError, IndexError):
        return None
    if data.shape[1] != width:
        return None
    return [np.ascontiguousarray(data[:, i]) for i in range(data.shape[1])]


def _parse_slow(rows: list, delimiter, decimal_comma: bool, width: int) -> list:
    cells = [[] for _ in range(width)]
    reader = csv.reader(rows, delimiter=delimiter) if delimiter is not None else (r.split() for r in rows)
    for tokens in reader:
        for i in range(width):
            cells[i].append(tokens[i].strip() if i < len(tokens) else '')
    out = []
    for column in cells:
        numbers = np.empty(len(column))
        bad = 0
        for j, token in enumerate(column):
            token = token.replace(',', '.') if decimal_comma else token
            try:
                numbers[j] = float(token) if token else np.nan
            except ValueError:
                low = token.lower()
                numbers[j] = np.nan
                if low not in ('nan', 'na', 'n/a', '-', '--', 'null', 'none'):
                    bad += 1
        filled = sum(1 for t in column if t)
        out.append(column if bad and bad > 0.2 * max(filled, 1) else numbers)
    return out


def _from_array(array, name: str) -> DataTable:
    array = np.asarray(array)
    table = DataTable(name)
    if array.dtype.names:
        for field_name in array.dtype.names:
            _add_array(table, field_name, array[field_name])
        return table
    if array.ndim == 0:
        array = array.reshape(1)
    if array.ndim == 1:
        _add_array(table, name or 'A', array)
        return table
    if array.ndim == 2:
        if array.shape[1] > MAX_COLUMNS and array.shape[0] <= MAX_COLUMNS:
            array = array.T                              # rows of series
        if array.shape[1] > MAX_COLUMNS:
            raise TableError(f'This array is {array.shape[0]} × {array.shape[1]}: an image or a matrix, not a table.')
        for i in range(array.shape[1]):
            _add_array(table, _letters(i), array[:, i])
        return table
    raise TableError(f'This array has {array.ndim} dimensions; a table needs one or two.')


def _add_array(table: DataTable, name: str, values):
    values = np.asarray(values)
    if values.ndim > 1:
        values = values.reshape(len(values), -1)
        for i in range(min(values.shape[1], MAX_COLUMNS)):
            _add_array(table, f'{name}_{i}', values[:, i])
        return
    if values.dtype.kind in 'fiub':
        table.columns.append(Column(table.unique_name(name), values.astype(float), '', False))
    elif values.dtype.kind == 'c':
        table.columns.append(Column(table.unique_name(name + ' (real)'), values.real.astype(float)))
        table.columns.append(Column(table.unique_name(name + ' (imag)'), values.imag.astype(float)))
    else:
        table.columns.append(Column(table.unique_name(name), [str(v) for v in values.tolist()], '', True))
    table._square()


def _from_npz(path: Path) -> DataTable:
    table = DataTable(path.stem)
    with np.load(path, allow_pickle=False) as archive:
        for key in archive.files:
            array = archive[key]
            if array.ndim == 0:
                table.notes.append(f'{key} = {array.item()}')
            elif array.ndim <= 2 and (array.ndim == 1 or array.shape[1] <= 32):
                name, unit = split_unit(key)
                before = len(table.columns)
                _add_array(table, name, array)
                if unit and len(table.columns) == before + 1:
                    table.columns[-1].unit = unit
            else:
                table.notes.append(f'{key}: array {array.shape} left out (not a column)')
    return table


def _from_sheet(path: Path) -> DataTable:
    try:
        import openpyxl
    except ImportError as exc:
        raise TableError('Excel files need the "openpyxl" package (pip install openpyxl). '
                         'Saving the sheet as CSV works without it.') from exc
    book = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
    try:
        sheet = book.worksheets[0]
        rows = [list(r) for r in sheet.iter_rows(values_only=True)]
    finally:
        book.close()
    rows = [r for r in rows if any(v is not None and str(v).strip() for v in r)]
    if not rows:
        raise TableError(f'{path.name}: the first sheet is empty.')
    width = min(max(len(r) for r in rows), MAX_COLUMNS)
    header = []
    while rows and len(header) < 2 and np.mean([isinstance(v, (int, float)) for v in rows[0][:width]] or [0]) < 0.5:
        header.append(['' if v is None else str(v) for v in rows.pop(0)])
    table = DataTable(path.stem)
    for i in range(width):
        column = [r[i] if i < len(r) else None for r in rows]
        numeric = [isinstance(v, (int, float)) and not isinstance(v, bool) for v in column]
        raw = header[0][i] if header and i < len(header[0]) and header[0][i] else ''
        name, unit = split_unit(raw) if raw else (_letters(i), '')
        if len(header) > 1 and i < len(header[1]) and header[1][i] and not unit:
            unit = header[1][i]
        filled = sum(1 for v in column if v is not None and str(v) != '')
        if filled and sum(numeric) >= 0.8 * filled:
            values = np.array([float(v) if ok else np.nan for v, ok in zip(column, numeric)])
            table.columns.append(Column(table.unique_name(name), values, unit))
        else:
            table.columns.append(Column(table.unique_name(name), ['' if v is None else str(v) for v in column], unit, True))
    return table


# ------------------------------------------------------------------------------------------- SPM Studio's own file
def _pack(values: np.ndarray) -> dict:
    data = np.ascontiguousarray(values, '<f8')
    level = 6 if data.size <= 200_000 else 1          # large tables: saved fast rather than small
    return {'n': int(data.size), 'z': base64.b64encode(zlib.compress(data.tobytes(), level)).decode('ascii')}


def _unpack(packed) -> np.ndarray:
    if isinstance(packed, list):
        return np.array([np.nan if v is None else v for v in packed], float)
    raw = zlib.decompress(base64.b64decode(packed['z']))
    return np.frombuffer(raw, '<f8', count=int(packed['n'])).copy()


def to_document(table: DataTable) -> dict:
    return {'format': FORMAT, 'version': VERSION, 'name': table.name, 'source': table.source,
            'notes': list(table.notes)[:400], 'plot': table.plot or {},
            'columns': [{'name': c.name, 'unit': c.unit, 'kind': 'text' if c.text else 'number',
                         'formula': c.formula,
                         'data': [str(v) for v in c.values] if c.text else _pack(np.asarray(c.values, float))}
                        for c in table.columns]}


def from_document(doc: dict) -> DataTable:
    if not isinstance(doc, dict) or doc.get('format') != FORMAT:
        raise TableError('This is not an SPM Studio table file.')
    if int(doc.get('version', 1)) > VERSION:
        raise TableError('This table was saved by a newer SPM Studio; update to open it.')
    table = DataTable(str(doc.get('name') or 'Table'), source=str(doc.get('source') or ''),
                      notes=[str(n) for n in doc.get('notes') or []],
                      plot=doc.get('plot') if isinstance(doc.get('plot'), dict) else {})
    for item in doc.get('columns') or []:
        text = item.get('kind') == 'text'
        values = [str(v) for v in item.get('data') or []] if text else _unpack(item.get('data') or [])
        table.columns.append(Column(table.unique_name(str(item.get('name') or 'Column')), values,
                                    str(item.get('unit') or ''), text, str(item.get('formula') or '')))
    table._square()
    return table


def dumps(table: DataTable) -> str:
    return json.dumps(to_document(table), ensure_ascii=False, separators=(',', ':'))


def save(table: DataTable, path) -> Path:
    path = Path(str(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(dumps(table), encoding='utf-8')
    os.replace(tmp, path)
    return path


def load(path) -> DataTable:
    try:
        doc = json.loads(Path(str(path)).read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise TableError(f'{Path(str(path)).name} could not be read: {exc}') from exc
    return from_document(doc)


def write_csv(table: DataTable, path, *, delimiter: str = ',') -> Path:
    """The table as a plain text file any program reads (names with units in the first line)."""
    path = Path(str(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='', encoding='utf-8') as handle:
        writer = csv.writer(handle, delimiter=delimiter)
        writer.writerow([c.label() for c in table.columns])
        columns = [c.values if c.text else [('' if math.isnan(v) else repr(float(v))) for v in
                                             np.asarray(c.values, float)] for c in table.columns]
        for row in zip(*columns):
            writer.writerow(row)
    return path


# -------------------------------------------------------------------------------------------------------- formulas
_FUNCTIONS = {
    'sin': np.sin, 'cos': np.cos, 'tan': np.tan, 'arcsin': np.arcsin, 'arccos': np.arccos, 'arctan': np.arctan,
    'arctan2': np.arctan2, 'sinh': np.sinh, 'cosh': np.cosh, 'tanh': np.tanh, 'exp': np.exp, 'log': np.log,
    'ln': np.log, 'log10': np.log10, 'log2': np.log2, 'sqrt': np.sqrt, 'abs': np.abs, 'sign': np.sign,
    'floor': np.floor, 'ceil': np.ceil, 'round': np.round, 'degrees': np.degrees, 'radians': np.radians,
    'minimum': np.minimum, 'maximum': np.maximum, 'where': np.where, 'isnan': np.isnan,
    'min': np.nanmin, 'max': np.nanmax, 'mean': np.nanmean, 'median': np.nanmedian, 'std': np.nanstd,
    'sum': np.nansum, 'cumsum': lambda a: np.nancumsum(np.asarray(a, float)),
    'diff': lambda a: np.gradient(np.asarray(a, float)) if np.size(a) > 1 else np.zeros(np.size(a)),
}
_CONSTANTS = {'pi': math.pi, 'e': math.e, 'nan': float('nan'), 'inf': float('inf'),
              'kB': 1.380649e-23, 'h': 6.62607015e-34, 'hbar': 1.054571817e-34, 'q': 1.602176634e-19}
_BINARY = {ast.Add: np.add, ast.Sub: np.subtract, ast.Mult: np.multiply, ast.Div: np.true_divide,
           ast.Pow: np.power, ast.Mod: np.mod, ast.FloorDiv: np.floor_divide}
_COMPARE = {ast.Lt: np.less, ast.LtE: np.less_equal, ast.Gt: np.greater, ast.GtE: np.greater_equal,
            ast.Eq: np.equal, ast.NotEq: np.not_equal}
FORMULA_HELP = ('Use the column names (or col("a name with spaces")), numbers, + - * / ** and brackets. '
                'Functions: ' + ', '.join(sorted(_FUNCTIONS)) + '. Also: i (row number from 0), n (number of rows), '
                + ', '.join(sorted(_CONSTANTS)) + '. Example: 2*Current / max(Current)')


def evaluate(table: DataTable, expression: str, *, skip: str = '') -> np.ndarray:
    """Calculate ``expression`` for every row.  Only arithmetic and the listed functions are possible: the text is
    read as a formula, never run as a program."""
    expression = (expression or '').strip()
    if not expression:
        raise TableError('The formula is empty.')
    if len(expression) > 2000:
        raise TableError('The formula is too long.')
    try:
        tree = ast.parse(expression.replace('^', '**'), mode='eval')
    except SyntaxError as exc:
        raise TableError(f'The formula cannot be read: {exc.msg} (position {exc.offset}).') from exc
    rows = table.rows

    def column(name):
        if name == skip:
            raise TableError('A formula cannot use its own column.')
        return table.column(name).numbers()

    def walk(node):
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
                return float(node.value)
            raise TableError(f'{node.value!r} cannot be used in a formula.')
        if isinstance(node, ast.Name):
            if node.id in table.names():
                return column(node.id)
            if node.id == 'i':
                return np.arange(rows, dtype=float)
            if node.id == 'n':
                return float(rows)
            if node.id in _CONSTANTS:
                return _CONSTANTS[node.id]
            raise TableError(f'{node.id!r} is neither a column nor a known constant.')
        if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
            return _BINARY[type(node.op)](walk(node.left), walk(node.right))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            value = walk(node.operand)
            return -value if isinstance(node.op, ast.USub) else value
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _COMPARE:
            return _COMPARE[type(node.ops[0])](walk(node.left), walk(node.comparators[0])).astype(float)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
            if node.func.id == 'col':
                if len(node.args) == 1 and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                    return column(node.args[0].value)
                raise TableError('col("name") takes the name of a column in quotes.')
            if node.func.id in _FUNCTIONS:
                return _FUNCTIONS[node.func.id](*[walk(a) for a in node.args])
            raise TableError(f'{node.func.id!r} is not a known function.')
        raise TableError('Only numbers, column names, + - * / ** and the listed functions can be used.')

    try:
        with np.errstate(all='ignore'):
            value = walk(tree)
    except TableError:
        raise
    except (TypeError, ValueError, ZeroDivisionError, OverflowError) as exc:
        raise TableError(f'The formula cannot be calculated: {exc}') from exc
    value = np.asarray(value, float)
    if value.ndim == 0:
        return np.full(rows, float(value))
    if value.shape != (rows,):
        raise TableError('The formula does not give one value per row.')
    return value


def _rename_in_formula(formula: str, old: str, new: str) -> str:
    formula = formula.replace(f'col("{old}")', f'col("{new}")').replace(f"col('{old}')", f'col("{new}")')
    if old.isidentifier():
        replacement = new if new.isidentifier() else f'col("{new}")'
        formula = re.sub(rf'(?<![\w"\'])' + re.escape(old) + r'(?![\w"\'(])', replacement, formula)
    return formula


# ------------------------------------------------------------------------------------------------------- analysis
def statistics(table: DataTable, names=None) -> list:
    """One dict per numeric column: N, mean, standard deviation, minimum, median, maximum, sum."""
    out = []
    for col in table.columns:
        if col.text or (names is not None and col.name not in names):
            continue
        values = np.asarray(col.values, float)
        good = values[np.isfinite(values)]
        if good.size:
            out.append({'column': col.name, 'unit': col.unit, 'n': int(good.size), 'mean': float(good.mean()),
                        'std': float(good.std(ddof=1)) if good.size > 1 else 0.0, 'min': float(good.min()),
                        'median': float(np.median(good)), 'max': float(good.max()), 'sum': float(good.sum())})
        else:
            out.append({'column': col.name, 'unit': col.unit, 'n': 0, 'mean': float('nan'), 'std': float('nan'),
                        'min': float('nan'), 'median': float('nan'), 'max': float('nan'), 'sum': 0.0})
    return out


def _finite_xy(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    good = np.isfinite(x) & np.isfinite(y)
    return x[good], y[good]


FIT_MODELS = {
    'linear': ('Line', 'y = a·x + b', ('a', 'b')),
    'quadratic': ('Parabola', 'y = a·x² + b·x + c', ('a', 'b', 'c')),
    'cubic': ('Cubic', 'y = a·x³ + b·x² + c·x + d', ('a', 'b', 'c', 'd')),
    'exponential': ('Exponential', 'y = A·exp(x / τ) + y0', ('A', 'τ', 'y0')),
    'power': ('Power law', 'y = A·x^p', ('A', 'p')),
    'gaussian': ('Gaussian', 'y = y0 + A·exp(−(x − μ)² / 2σ²)', ('y0', 'A', 'μ', 'σ')),
    'lorentzian': ('Lorentzian', 'y = y0 + A·γ² / ((x − x0)² + γ²)', ('y0', 'A', 'x0', 'γ')),
}


def _model(kind: str):
    if kind == 'exponential':
        return lambda x, a, tau, y0: a * np.exp(x / tau) + y0
    if kind == 'power':
        return lambda x, a, p: a * np.power(x, p)
    if kind == 'gaussian':
        return lambda x, y0, a, mu, sigma: y0 + a * np.exp(-0.5 * ((x - mu) / sigma) ** 2)
    if kind == 'lorentzian':
        return lambda x, y0, a, x0, gamma: y0 + a * gamma ** 2 / ((x - x0) ** 2 + gamma ** 2)
    raise TableError(f'Unknown fit: {kind}')


def _guess(kind: str, x, y):
    span = float(x.max() - x.min()) or 1.0
    if kind == 'exponential':
        y0 = float(y[np.argsort(x)][-1])
        return [float(y[np.argmin(x)] - y0) or 1.0, -span / 3.0, y0]
    if kind == 'power':
        return [float(np.nanmax(np.abs(y))) or 1.0, 1.0]
    base = float(np.median(y))
    peak = int(np.argmax(np.abs(y - base)))
    amplitude = float(y[peak] - base) or 1.0
    half = np.abs(y - base) > 0.5 * abs(amplitude)
    width = float(x[half].max() - x[half].min()) / 2.355 if half.sum() > 1 else span / 10.0
    return [base, amplitude, float(x[peak]), max(width, span / 1000.0)]


def fit(x, y, kind: str = 'linear', *, points: int = 400) -> dict:
    """Fit ``kind`` (a key of :data:`FIT_MODELS`) to the finite points.

    Returns the parameters with their standard errors, R², and the fitted curve on ``points`` values of x."""
    if kind not in FIT_MODELS:
        raise TableError(f'Unknown fit: {kind}')
    x, y = _finite_xy(x, y)
    names = FIT_MODELS[kind][2]
    if x.size < len(names) + 1:
        raise TableError(f'A {FIT_MODELS[kind][0].lower()} fit needs at least {len(names) + 1} points.')
    if float(np.ptp(x)) == 0:
        raise TableError('All x values are the same: nothing can be fitted.')
    if kind in ('linear', 'quadratic', 'cubic'):
        degree = {'linear': 1, 'quadratic': 2, 'cubic': 3}[kind]
        # fitted in u = (x − centre) / scale, where the problem is well conditioned whatever the size of x, then
        # expressed in x; the errors follow by the same linear change
        centre, scale = float(x.mean()), float(np.ptp(x)) / 2.0 or 1.0
        u = (x - centre) / scale
        design = np.vander(u, degree + 1)
        in_u, *_ = np.linalg.lstsq(design, y, rcond=None)
        change = np.zeros((degree + 1, degree + 1))            # coefficients in x = change @ coefficients in u
        for k in range(degree + 1):
            basis = np.poly1d([1.0 / scale, -centre / scale]) ** (degree - k)
            padded = np.concatenate([np.zeros(degree + 1 - len(basis.coeffs)), basis.coeffs])
            change[:, k] = padded
        coefficients = change @ in_u
        residual = y - design @ in_u
        dof = max(x.size - degree - 1, 1)
        try:
            covariance = np.linalg.pinv(design.T @ design) * float(residual @ residual) / dof
            errors = np.sqrt(np.clip(np.diag(change @ covariance @ change.T), 0, None))
        except np.linalg.LinAlgError:
            errors = np.full(degree + 1, np.nan)
        function = lambda v, c=in_u: np.polyval(c, (np.asarray(v, float) - centre) / scale)
        parameters = coefficients
    else:
        try:
            from scipy.optimize import curve_fit
        except ImportError as exc:
            raise TableError('This fit needs SciPy (it is installed with the analysis tools of SPM Studio).') from exc
        model = _model(kind)
        if kind == 'power' and np.any(x <= 0):
            raise TableError('A power law needs positive x values.')
        try:
            with np.errstate(all='ignore'):
                parameters, covariance = curve_fit(model, x, y, p0=_guess(kind, x, y), maxfev=20000)
        except (RuntimeError, ValueError, TypeError) as exc:
            raise TableError(f'The {FIT_MODELS[kind][0].lower()} fit did not converge on these points.') from exc
        errors = np.sqrt(np.clip(np.diag(covariance), 0, None)) if np.all(np.isfinite(covariance)) else \
            np.full(len(parameters), np.nan)
        function = lambda v: model(np.asarray(v, float), *parameters)
        residual = y - function(x)
    total = float(((y - y.mean()) ** 2).sum())
    r2 = 1.0 - float((residual ** 2).sum()) / total if total > 0 else float('nan')
    curve_x = np.linspace(float(x.min()), float(x.max()), int(points))
    return {'kind': kind, 'label': FIT_MODELS[kind][0], 'equation': FIT_MODELS[kind][1], 'names': list(names),
            'values': [float(v) for v in parameters], 'errors': [float(v) for v in errors], 'r2': r2,
            'n': int(x.size), 'x': curve_x, 'y': np.asarray(function(curve_x), float)}


def describe_fit(result: dict) -> str:
    parts = [f'{n} = {v:.6g} ± {e:.2g}' for n, v, e in zip(result['names'], result['values'], result['errors'])]
    return f"{result['label']}: {result['equation']};  " + ',  '.join(parts) + f";  R² = {result['r2']:.5f}"


def smooth(y, window: int = 5) -> np.ndarray:
    """Moving average over ``window`` points (odd; the ends use the points there are).  NaN are ignored."""
    y = np.asarray(y, float)
    window = max(1, int(window)) | 1
    if window == 1 or y.size < 2:
        return y.copy()
    good = np.isfinite(y)
    kernel = np.ones(window)
    total = np.convolve(np.where(good, y, 0.0), kernel, mode='same')
    count = np.convolve(good.astype(float), kernel, mode='same')
    with np.errstate(invalid='ignore', divide='ignore'):
        return np.where(count > 0, total / count, np.nan)


def derivative(x, y) -> np.ndarray:
    x, y = np.asarray(x, float), np.asarray(y, float)
    if x.size < 2:
        return np.zeros_like(y)
    with np.errstate(all='ignore'):
        return np.gradient(y, x)


def integral(x, y) -> np.ndarray:
    """Running integral (trapezoid rule), starting at 0."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    if x.size < 2:
        return np.zeros_like(y)
    steps = 0.5 * (np.nan_to_num(y[1:]) + np.nan_to_num(y[:-1])) * np.diff(x)
    return np.concatenate([[0.0], np.cumsum(np.nan_to_num(steps))])


def normalise(y, mode: str = 'max') -> np.ndarray:
    """``max``: divide by the largest absolute value; ``range``: 0 … 1; ``area``: unit sum; ``zscore``."""
    y = np.asarray(y, float)
    good = y[np.isfinite(y)]
    if not good.size:
        return y.copy()
    with np.errstate(all='ignore'):
        if mode == 'range':
            span = float(good.max() - good.min())
            return (y - good.min()) / span if span else np.zeros_like(y)
        if mode == 'area':
            total = float(good.sum())
            return y / total if total else y.copy()
        if mode == 'zscore':
            deviation = float(good.std())
            return (y - good.mean()) / deviation if deviation else np.zeros_like(y)
        largest = float(np.abs(good).max())
        return y / largest if largest else y.copy()


def decimate(x, y, limit: int = 20000) -> tuple:
    """At most about ``limit`` points that draw the same curve: per bucket, the first, lowest, highest and last
    point are kept, so peaks and noise bands stay as they are.  Short series are returned untouched."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    n = x.size
    if n <= limit or limit < 8:
        return x, y
    buckets = max(limit // 4, 1)
    size = int(math.ceil(n / buckets))
    full = (n // size) * size
    keep = []
    if full:
        block = np.where(np.isfinite(y[:full]), y[:full], np.nan).reshape(-1, size)
        base = np.arange(0, full, size)
        with np.errstate(all='ignore'):
            safe_low = np.where(np.isnan(block), np.inf, block)
            safe_high = np.where(np.isnan(block), -np.inf, block)
        keep += [base, base + safe_low.argmin(axis=1), base + safe_high.argmax(axis=1), base + size - 1]
    if full < n:
        keep.append(np.arange(full, n))
    index = np.unique(np.concatenate(keep))
    return x[index], y[index]
