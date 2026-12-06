"""Filling templates (Qt-free): the copy is always a new file, the template is never changed.

* PDF forms: :func:`fill_pdf` sets form fields by name (``Text2`` → ``"Doe Jane"``).
* Spreadsheets: :func:`fill_cells` writes cells (``"A4hoch!C14"`` or ``"C14"``) of an ODS or XLSX file and keeps
  everything else (styles, formulas elsewhere, other sheets).
* Documents and spreadsheets with placeholders: :func:`fill_placeholders` replaces ``{{name}}`` in ODT, DOCX, ODS
  and XLSX files; a table row holding ``{{item.…}}`` placeholders is repeated once per item (order lines,
  expenses).
* :func:`to_pdf` converts any office file to PDF with LibreOffice when it is installed.
"""
from __future__ import annotations

import copy
import io
import re
import shutil
import subprocess
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

from .files import col_index, _q, ODF

NUMBER = re.compile(r'-?\d+(?:\.\d+)?$')


# ================================================================================================== PDF
def fill_pdf(source, target, values: dict) -> dict:
    from pypdf import PdfReader, PdfWriter
    reader = PdfReader(str(source))
    fields = reader.get_fields() or {}
    if not fields:
        raise ValueError('This PDF has no form fields to fill. An agent with file tools can write the values onto '
                         'the page instead.')
    unknown = [k for k in values if k not in fields]
    writer = PdfWriter()
    writer.append(reader)
    known = {k: ('' if v is None else str(v)) for k, v in values.items() if k in fields}
    for page in writer.pages:
        try:
            writer.update_page_form_field_values(page, known, auto_regenerate=False)
        except Exception:
            continue
    writer.set_need_appearances_writer(True)
    Path(target).parent.mkdir(parents=True, exist_ok=True)
    with open(target, 'wb') as f:
        writer.write(f)
    return {'filled': len(known), 'unknown': unknown, 'path': str(target)}


# ================================================================================================== cells
def _split_ref(ref: str) -> tuple[str, int, int]:
    sheet = ''
    if '!' in ref:
        sheet, ref = ref.rsplit('!', 1)
        sheet = sheet.strip("'")
    m = re.fullmatch(r'\$?([A-Za-z]{1,3})\$?(\d{1,7})', ref.strip())
    if not m:
        raise ValueError(f'Not a cell reference: {ref!r} (use e.g. C14 or Sheet1!C14)')
    return sheet, int(m.group(2)) - 1, col_index(m.group(1))


def fill_cells(source, target, cells: dict) -> dict:
    src = Path(source)
    suffix = src.suffix.lower()
    if suffix == '.ods':
        return _fill_ods(src, Path(target), cells)
    if suffix in ('.xlsx', '.xlsm'):
        try:
            import openpyxl
        except ImportError:
            raise ValueError('Writing .xlsx cells needs the openpyxl package (pip install openpyxl); an agent with '
                             'file tools can do it too.')
        wb = openpyxl.load_workbook(src, keep_vba=suffix == '.xlsm')
        for ref, value in cells.items():
            sheet, row, col = _split_ref(ref)
            ws = wb[sheet] if sheet else wb.worksheets[0]
            ws.cell(row=row + 1, column=col + 1, value=_typed(value))
        Path(target).parent.mkdir(parents=True, exist_ok=True)
        wb.save(target)
        return {'filled': len(cells), 'path': str(target)}
    raise ValueError(f'Cells can be written in .ods and .xlsx files, not {suffix}')


def _typed(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    text = '' if value is None else str(value).strip()
    norm = text.replace(',', '.') if text.count(',') == 1 and '.' not in text else text
    if not NUMBER.fullmatch(norm) or len(norm.lstrip('-').split('.')[0]) > 15:
        return str(value)
    if re.match(r'-?0\d', norm):                         # 0049…, 01234: an identifier, not a number
        return str(value)
    return float(norm) if '.' in norm else int(norm)


def _register_namespaces(data: bytes):
    for _event, (prefix, uri) in ET.iterparse(io.BytesIO(data), events=('start-ns',)):
        try:
            ET.register_namespace(prefix, uri)
        except ValueError:
            pass


def _fill_ods(src: Path, target: Path, cells: dict) -> dict:
    with zipfile.ZipFile(src) as z:
        items = [(i, z.read(i.filename)) for i in z.infolist()]
    content = dict((i.filename, d) for i, d in items)['content.xml']
    _register_namespaces(content)
    root = ET.fromstring(content)
    tables = list(root.iter(_q('table', 'table')))
    if not tables:
        raise ValueError('No sheet found in this file')
    for ref, value in cells.items():
        sheet, row, col = _split_ref(ref)
        table = next((t for t in tables if t.get(_q('table', 'name')) == sheet), None) if sheet else tables[0]
        if table is None:
            raise ValueError(f"No sheet named {sheet!r} (sheets: {', '.join(t.get(_q('table', 'name'), '') for t in tables)})")
        _set_ods_cell(_ods_cell(table, row, col), value)
    _drop_cached_results(root)
    new =_keep_namespaces(content, ET.tostring(root, encoding='UTF-8', xml_declaration=True))
    _write_zip(target, items, {'content.xml': new})
    return {'filled': len(cells), 'path': str(target)}


def _drop_cached_results(root):
    """Formula cells keep their last result, and LibreOffice shows it without recalculating: remove the stored
    results so totals are computed again from the new values when the file is opened."""
    office = ODF['office']
    calc = 'urn:org:documentfoundation:names:experimental:calc:xmlns:calcext:1.0'
    for cell in root.iter(_q('table', 'table-cell')):
        if cell.get(_q('table', 'formula')) is None:
            continue
        for attr in ('value', 'date-value', 'time-value', 'boolean-value', 'string-value'):
            cell.attrib.pop('{%s}%s' % (office, attr), None)
        for child in list(cell):
            if child.tag == _q('text', 'p'):
                cell.remove(child)
        cell.attrib.pop('{%s}value-type' % calc, None)


def _keep_namespaces(original: bytes, new: bytes) -> bytes:
    """ElementTree drops namespace declarations no element uses, but formulas refer to some by prefix
    (``of:=SUM(…)``): put every declaration of the original root element back."""
    m = re.search(rb'<office:document-content\b[^>]*>', original)
    n = re.search(rb'<office:document-content\b[^>]*>', new)
    if not m or not n:
        return new
    have = set(re.findall(rb'xmlns:([\w-]+)=', n.group(0)))
    extra = b''.join(b' ' + d for d in re.findall(rb'xmlns:[\w-]+="[^"]*"', m.group(0))
                     if re.match(rb'xmlns:([\w-]+)=', d).group(1) not in have)
    return new[:n.end() - 1] + extra + new[n.end() - 1:]


def _rows(table):
    """The row elements of a table in order, also inside row groups / header rows."""
    out = []
    for el in table.iter():
        if el.tag == _q('table', 'table-row'):
            out.append(el)
    return out


def _parent_map(root):
    return {c: p for p in root.iter() for c in p}


def _ods_cell(table, row: int, col: int):
    parents = _parent_map(table)
    rep_attr = _q('table', 'number-rows-repeated')
    index = 0
    target_row = None
    for r in _rows(table):
        n = int(r.get(rep_attr, '1'))
        if index <= row < index + n:
            target_row = _split_repeated(r, parents[r], row - index, n, rep_attr)
            break
        index += n
    if target_row is None:                                   # beyond the last row: add rows
        parent = parents[_rows(table)[-1]] if _rows(table) else table
        while index <= row:
            target_row = ET.SubElement(parent, _q('table', 'table-row'))
            index += 1
    parents = _parent_map(target_row)
    col_attr = _q('table', 'number-columns-repeated')
    index = 0
    cell_tags = (_q('table', 'table-cell'), _q('table', 'covered-table-cell'))
    for c in [c for c in target_row if c.tag in cell_tags]:
        n = int(c.get(col_attr, '1'))
        if index <= col < index + n:
            return _split_repeated(c, target_row, col - index, n, col_attr)
        index += n
    cell = None
    while index <= col:
        cell = ET.SubElement(target_row, _q('table', 'table-cell'))
        index += 1
    return cell


def _split_repeated(el, parent, offset: int, n: int, attr: str):
    """Split an element repeated ``n`` times so that copy number ``offset`` stands alone; returns it."""
    if n == 1:
        return el
    pos = list(parent).index(el)
    before, after = offset, n - offset - 1
    single = copy.deepcopy(el)
    single.attrib.pop(attr, None)
    pieces = []
    if before:
        b = copy.deepcopy(el)
        b.set(attr, str(before)) if before > 1 else b.attrib.pop(attr, None)
        pieces.append(b)
    pieces.append(single)
    if after:
        a = copy.deepcopy(el)
        a.set(attr, str(after)) if after > 1 else a.attrib.pop(attr, None)
        pieces.append(a)
    parent.remove(el)
    for i, p in enumerate(pieces):
        parent.insert(pos + i, p)
    return single


def _set_ods_cell(cell, value):
    office = ODF['office']
    calc = 'urn:org:documentfoundation:names:experimental:calc:xmlns:calcext:1.0'
    for child in list(cell):
        if child.tag in (_q('text', 'p'), _q('text', 'h')):
            cell.remove(child)
    for attr in list(cell.attrib):
        if attr.startswith('{%s}' % office) and attr.endswith(('value', 'value-type', 'date-value', 'time-value',
                                                               'boolean-value', 'string-value', 'currency')) \
                or attr == _q('table', 'formula') or attr == '{%s}value-type' % calc:
            del cell.attrib[attr]
    if cell.tag == _q('table', 'covered-table-cell'):
        cell.tag = _q('table', 'table-cell')
    text = '' if value is None else str(value)
    if text == '':
        return
    typed = _typed(text)
    if isinstance(typed, (int, float)):
        cell.set('{%s}value-type' % office, 'float')
        cell.set('{%s}value' % office, str(typed))
        cell.set('{%s}value-type' % calc, 'float')
    else:
        cell.set('{%s}value-type' % office, 'string')
        cell.set('{%s}value-type' % calc, 'string')
    for i, line in enumerate(text.split('\n')):
        p = ET.SubElement(cell, _q('text', 'p'))
        p.text = line


def _write_zip(target: Path, items, replace: dict):
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + '.tmp')
    with zipfile.ZipFile(tmp, 'w') as out:
        for info, data in items:                       # mimetype first and stored, as OpenDocument requires
            data = replace.get(info.filename, data)
            compress = zipfile.ZIP_STORED if info.filename == 'mimetype' else zipfile.ZIP_DEFLATED
            zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            zi.compress_type = compress
            zi.external_attr = info.external_attr
            out.writestr(zi, data)
    tmp.replace(target)


# ================================================================================================== placeholders
PH = re.compile(r'\{\{\s*([A-Za-z_][\w.-]{0,60})\s*\}\}')
ROW = {'.odt': re.compile(r'<table:table-row\b[^>]*>.*?</table:table-row>', re.S),
       '.ods': re.compile(r'<table:table-row\b[^>]*>.*?</table:table-row>', re.S),
       '.docx': re.compile(r'<w:tr\b[^>]*>.*?</w:tr>', re.S),
       '.xlsx': re.compile(r'<row\b[^>]*>.*?</row>', re.S)}
PARTS = {'.odt': ['content.xml', 'styles.xml'], '.ods': ['content.xml', 'styles.xml'],
         '.odp': ['content.xml', 'styles.xml'],
         '.docx': [r'word/document.xml', r'word/header\d*.xml', r'word/footer\d*.xml'],
         '.xlsx': ['xl/sharedStrings.xml', r'xl/worksheets/sheet\d+.xml']}


def placeholders_in(source) -> list[str]:
    src = Path(source)
    found = []
    with zipfile.ZipFile(src) as z:
        for name in z.namelist():
            if any(re.fullmatch(p, name) for p in PARTS.get(src.suffix.lower(), [])):
                text = re.sub(r'<[^>]+>', '', z.read(name).decode('utf8', 'replace'))
                for k in PH.findall(text):
                    if k not in found:
                        found.append(k)
    return found


def fill_placeholders(source, target, values: dict, items: list[dict] | None = None) -> dict:
    """Replace ``{{name}}`` everywhere; repeat each table row with ``{{item.x}}`` once per entry of ``items``
    (``{{item.no}}`` is its number). Returns the placeholders that stayed empty."""
    src = Path(source)
    suffix = src.suffix.lower()
    if suffix not in PARTS:
        raise ValueError(f'Placeholders can be filled in .odt, .ods, .docx and .xlsx files, not {suffix}')
    with zipfile.ZipFile(src) as z:
        entries = [(i, z.read(i.filename)) for i in z.infolist()]
    flat = {str(k): '' if v is None else str(v) for k, v in (values or {}).items()}
    left: set[str] = set()
    changed = {}
    for info, data in entries:
        if not any(re.fullmatch(p, info.filename) for p in PARTS[suffix]):
            continue
        text = data.decode('utf8')
        text = _join_split_placeholders(text)
        if items is not None and suffix in ROW:
            text = ROW[suffix].sub(lambda m: _repeat_row(m.group(0), items, suffix), text)
        text = PH.sub(lambda m: _value(m.group(1), flat, suffix, left), text)
        changed[info.filename] = text.encode('utf8')
    _write_zip(Path(target), entries, changed)
    return {'path': str(target), 'empty': sorted(left)}


def _join_split_placeholders(text: str) -> str:
    """Word processors may split ``{{name}}`` over several runs (``{{na</span><span>me}}``): join them."""
    def fix(m):
        inner = re.sub(r'<[^>]+>', '', m.group(0))
        return inner if PH.fullmatch(inner) else m.group(0)
    return re.sub(r'\{(?:<[^>]+>)*\{(?:[^{}<]|<[^>]+>){1,400}?\}(?:<[^>]+>)*\}', fix, text)


def _repeat_row(row: str, items: list[dict], suffix: str) -> str:
    plain = re.sub(r'<[^>]+>', '', row)
    if '{{item.' not in plain.replace(' ', '') and not re.search(r'\{\{\s*item\.', plain):
        return row
    out = []
    for i, item in enumerate(items, 1):
        vals = {f'item.{k}': '' if v is None else str(v) for k, v in item.items()}
        vals.setdefault('item.no', str(i))
        out.append(PH.sub(lambda m: _value(m.group(1), vals, suffix, set()) if m.group(1).startswith('item.')
                          else m.group(0), row))
    return ''.join(out)


def _value(key: str, values: dict, suffix: str, left: set) -> str:
    if key not in values:
        left.add(key)
        return ''
    text = escape(values[key])
    if '\n' in text:
        if suffix in ('.odt', '.ods', '.odp'):
            text = text.replace('\n', '<text:line-break/>')
        elif suffix == '.docx':
            text = text.replace('\n', '</w:t><w:br/><w:t xml:space="preserve">')
    return text


# ================================================================================================== PDF export
def to_pdf(source, outdir=None) -> Path:
    src = Path(source)
    if src.suffix.lower() == '.pdf':
        return src
    exe = shutil.which('soffice') or shutil.which('libreoffice') or _mac_soffice()
    if not exe:
        raise ValueError('Converting to PDF needs LibreOffice (soffice); install it, or export the file to PDF '
                         'yourself.')
    out = Path(outdir or src.parent)
    out.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([exe, '--headless', '--convert-to', 'pdf', '--outdir', str(out), str(src)],
                       capture_output=True, timeout=180)
    target = out / (src.stem + '.pdf')
    if not target.is_file():
        raise RuntimeError('LibreOffice could not convert the file: ' + r.stderr.decode('utf8', 'replace')[:300])
    return target


def _mac_soffice() -> str:
    p = Path('/Applications/LibreOffice.app/Contents/MacOS/soffice')
    return str(p) if p.is_file() else ''
