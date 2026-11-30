"""Reader for the JCAMP-DX dialect Bruker TopSpin writes.

Covers parameter files (acqus, acqu2s, procs, proc2s, specpar, ...), shape files
(spnam*, gpnam*, EA) and audit trails (audita.txt, auditp.txt).

The reader never discards anything: every labelled data record (LDR) keeps its
raw text, and comment lines ($$ ...) keep their position. Typed values are an
interpretation added on top of the raw text, not a replacement for it. The
byte-exact original is kept separately (see reader.py), so this module only
has to be faithful, not reversible.
"""
import hashlib
import math
import re

LDR_RE = re.compile(r'^##(\$?)([^=]*)=(.*)$')
END_RE = re.compile(r'^##END\s*$')
ARRAY_RE = re.compile(r'^\((\d+)\.\.(\d+)\)\s*(.*)$', re.S)
INT_RE = re.compile(r'^[+-]?\d+$')
FLOAT_RE = re.compile(r'^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$')
TOKEN_RE = re.compile(r'<[^>]*>|\S+')
HEX_LINE_RE = re.compile(r'^(?:[0-9A-Fa-f]{2}\s+){15}[0-9A-Fa-f]{2}$')


def _split_inline_comment(value):
    """Split 'value $$ comment' at the first $$ outside <...>."""
    depth = 0
    for i, ch in enumerate(value):
        if ch == '<':
            depth += 1
        elif ch == '>':
            depth = max(0, depth - 1)
        elif ch == '$' and depth == 0 and value.startswith('$$', i):
            return value[:i].rstrip(), value[i + 2:].strip()
    return value, None


def convert_token(token):
    """Typed value of one token: <string> -> str, numbers -> int/float, else bare word str."""
    if token.startswith('<') and token.endswith('>'):
        return token[1:-1]
    if INT_RE.match(token):
        return int(token)
    if FLOAT_RE.match(token):
        v = float(token)
        return v if math.isfinite(v) else token      # e.g. 1e+309 overflows: keep the text (JSON has no inf)
    return token


def token_type(token):
    if token.startswith('<') and token.endswith('>'):
        return 'string'
    if INT_RE.match(token):
        return 'integer'
    if FLOAT_RE.match(token):
        return 'float'
    return 'word'


def parse_value(text):
    """Typed interpretation of an LDR value (text may span several lines).

    Returns {'type': ..., 'value': ...} and, for arrays, 'index_range' and
    'element_types'. Types: integer, float, string, word, empty, array, multiline_string.
    """
    stripped = text.strip()
    if stripped == '':
        return {'type': 'empty', 'value': None}
    m = ARRAY_RE.match(stripped)
    if m:
        lo, hi, body = int(m.group(1)), int(m.group(2)), m.group(3)
        tokens = TOKEN_RE.findall(body)
        out = {'type': 'array', 'index_range': [lo, hi], 'value': [convert_token(t) for t in tokens]}
        kinds = sorted({token_type(t) for t in tokens})
        out['element_types'] = kinds
        expected = hi - lo + 1
        if len(tokens) != expected:
            out['count_mismatch'] = {'expected': expected, 'found': len(tokens)}
        return out
    if '\n' in stripped:
        if stripped.startswith('<') and stripped.endswith('>'):
            return {'type': 'multiline_string', 'value': stripped[1:-1]}
        return {'type': 'multiline_string', 'value': stripped}
    return {'type': token_type(stripped), 'value': convert_token(stripped)}


def split_records(text):
    """Split JCAMP-DX text into an ordered list of records.

    Record kinds:
      {'kind': 'ldr', 'label': 'TD', 'private': True, 'text': '<value incl. continuation lines>', 'line': n}
      {'kind': 'comment', 'text': '...', 'line': n}           ($$ lines)
      {'kind': 'preamble', 'text': '...', 'line': n}          (lines before the first LDR)
    """
    records = []
    current = None
    for n, line in enumerate(text.splitlines(), start=1):
        m = LDR_RE.match(line)
        if m is None and END_RE.match(line):
            m = END_RE.match(line)
            records.append({'kind': 'ldr', 'label': 'END', 'private': False, 'text': '', 'line': n})
            current = None
            continue
        if m:
            current = {'kind': 'ldr', 'label': m.group(2).strip(), 'private': m.group(1) == '$',
                       'text': m.group(3), 'line': n}
            records.append(current)
        elif line.startswith('$$'):
            records.append({'kind': 'comment', 'text': line[2:].strip(), 'line': n})
            # a $$ line ends a multi-line value only if the value is not inside an open <...>
            if current is not None and current['text'].count('<') <= current['text'].count('>'):
                current = None
        elif current is not None:
            current['text'] += '\n' + line
        else:
            records.append({'kind': 'preamble', 'text': line, 'line': n})
    return records


def parse_parameter_file(text):
    """Parse a TopSpin parameter file (acqus, procs, ...).

    Returns a dict with:
      header      standard LDRs (TITLE, JCAMPDX, DATATYPE, NPOINTS, ORIGIN, OWNER) in file order
      comments    $$ comment lines, with line numbers
      provenance  TopSpin's comment block decoded: timestamp, user@host, file path, process
      parameters  {name: {type, value, ...}} for every ##$ record, in file order
      order       record order as [kind, label/comment index] so the file layout is known
      warnings    anything unexpected (duplicate names, array count mismatches)
    """
    records = split_records(text)
    header, params, comments, order, warnings = {}, {}, [], [], []
    for r in records:
        if r['kind'] == 'comment':
            comments.append({'line': r['line'], 'text': r['text']})
            order.append(['comment', len(comments) - 1])
            continue
        if r['kind'] == 'preamble':
            comments.append({'line': r['line'], 'text': r['text'], 'preamble': True})
            order.append(['preamble', len(comments) - 1])
            continue
        value, inline_comment = _split_inline_comment(r['text'])
        label = r['label']
        if label == 'END':
            order.append(['end', None])
            continue
        entry = parse_value(value)
        entry['raw'] = r['text']
        entry['line'] = r['line']
        if inline_comment is not None:
            entry['comment'] = inline_comment
        if r['private']:
            if label in params:
                warnings.append(f'duplicate parameter {label} at line {r["line"]}')
                label = f'{label}#{r["line"]}'
            params[label] = entry
            order.append(['parameter', label])
        else:
            if label in header:
                label = f'{label}#{r["line"]}'
            header[label] = entry
            order.append(['header', label])
        if entry.get('count_mismatch'):
            warnings.append(f'{label}: array has {entry["count_mismatch"]["found"]} values, '
                            f'index range implies {entry["count_mismatch"]["expected"]}')
    return {'header': header, 'comments': comments, 'provenance': topspin_provenance(comments),
            'parameters': params, 'order': order, 'warnings': warnings}


PROV_TS_RE = re.compile(r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:\.\d+)?(?: [+-]\d{4})?)\s+(\S+)$')


def topspin_provenance(comments):
    """Decode TopSpin's standard comment block: timestamp + user@host, original path, process."""
    out = {}
    for c in comments:
        t = c['text']
        m = PROV_TS_RE.match(t)
        if m and 'written' not in out:
            out['written'] = m.group(1)
            out['user_host'] = m.group(2)
        elif t.startswith('process ') and 'process' not in out:
            out['process'] = t[len('process '):]
        elif t.startswith('/') and 'original_path' not in out:
            out['original_path'] = t
    return out


def parse_shape_file(text):
    """Parse a Bruker shape file (RF shape or gradient shape) in JCAMP-DX.

    Returns header LDRs, shape parameters, and the numeric table:
      XYDATA= (X++(Y..Y))  -> 'y' values (one amplitude per point)
      XYPOINTS= (XY..XY)   -> 'points' as [x, y] pairs (amplitude %, phase deg for RF shapes)
    """
    records = split_records(text)
    header, comments, table, warnings = {}, [], None, []
    for r in records:
        if r['kind'] != 'ldr':
            comments.append({'line': r['line'], 'text': r['text']})
            continue
        label = r['label']
        if label == 'END':
            continue
        first, _, rest = r['text'].partition('\n')
        if label in ('XYDATA', 'XYPOINTS', 'PEAK TABLE', 'DATA TABLE'):
            table = {'label': label, 'format': first.strip(), 'line': r['line']}
            lines = [ln for ln in rest.splitlines() if ln.strip()]
            try:
                if '..XY' in first or 'XY..XY' in first:
                    table['points'] = [[float(v) for v in re.split(r'[,\s]+', ln.strip()) if v] for ln in lines]
                else:
                    table['y'] = [float(v) for ln in lines for v in ln.split()]
            except ValueError as e:
                table['unparsed'] = True
                warnings.append(f'{label}: could not read numeric table ({e})')
            continue
        value, inline_comment = _split_inline_comment(r['text'])
        entry = parse_value(value)
        entry['raw'] = r['text']
        if inline_comment is not None:
            entry['comment'] = inline_comment
        key = ('$' if r['private'] else '') + label
        header[key] = entry
    shape_params = {}
    sp = header.get('$SHAPE_PARAMETERS')
    if sp and isinstance(sp.get('value'), str):
        for part in sp['value'].split(';'):
            if ':' in part:
                k, v = part.split(':', 1)
            elif part.strip().count(' ') and re.search(r'\s-?[\d.]+(?:[eE][+-]?\d+)?$', part.strip()):
                k, v = part.strip().rsplit(' ', 1)
            else:
                continue
            shape_params[k.strip()] = convert_token(v.strip())
    n = header.get('NPOINTS', {}).get('value')
    if table and isinstance(n, int):
        found = len(table.get('y') or table.get('points') or [])
        if found != n:
            warnings.append(f'shape table has {found} points, NPOINTS = {n}')
    return {'header': header, 'shape_parameters': shape_params, 'table': table,
            'comments': comments, 'warnings': warnings}


AUDIT_ENTRY_RE = re.compile(
    r'\(\s*(\d+)\s*,\s*<([^>]*)>\s*,\s*<([^>]*)>\s*,\s*<([^>]*)>\s*,\s*<([^>]*)>\s*,\s*<([^>]*)>\s*,\s*<(.*?)>\)\s*(?=\n\(|\n##|\Z)',
    re.S)
DATA_HASH_RE = re.compile(r'data hash MD5:\s*([^\n]*)\n\s*((?:[0-9A-Fa-f]{2}\s+){15}[0-9A-Fa-f]{2})')
CONFIG_HASH_RE = re.compile(r'configuration hash MD5:\s*\n\s*((?:[0-9A-Fa-f]{2}\s+){15}[0-9A-Fa-f]{2})')


def _hex(s):
    return ''.join(s.split()).lower()


def parse_audit_trail(raw_bytes):
    """Parse a TopSpin audit trail (audita.txt / auditp.txt).

    Each entry: number, when, who, where, process, version, what (free text).
    'what' is mined for 'data hash MD5: <dims>' (the MD5 of the data file right after
    that step) and the configuration hash. The file's own trailing '$$ hash MD5' is
    the MD5 of every byte before '##END=' (checked on real files); it is verified here.
    """
    text = raw_bytes.decode('latin-1')
    header, columns, body, markers = {}, None, '', []
    m = re.search(r'^##AUDIT TRAIL=([^\n]*)\n(.*?)^##END=', text, re.S | re.M)
    if m:
        cm = re.search(r'\$\$\s*\((.*)\)', m.group(1))
        if cm:
            columns = [c.strip() for c in cm.group(1).split(',')]
        kept = []
        for line in m.group(2).splitlines():
            if line.startswith('$$'):
                # TopSpin writes the dataset path when a later session appends entries
                # (e.g. the data were reopened on another computer); keep it as a marker
                markers.append({'after_entry': len(re.findall(r'^\(\s*\d+\s*,', '\n'.join(kept), re.M)),
                                'text': line[2:].strip()})
            else:
                kept.append(line)
        body = '\n'.join(kept)
        for r in split_records(text[:m.start()]):
            if r['kind'] == 'ldr':
                header[r['label']] = parse_value(_split_inline_comment(r['text'])[0])
    entries = []
    for m in AUDIT_ENTRY_RE.finditer(body):
        what = m.group(7)
        entry = {'number': int(m.group(1)), 'when': m.group(2), 'who': m.group(3), 'where': m.group(4),
                 'process': m.group(5), 'version': m.group(6), 'what': what}
        first_line = what.strip().splitlines()[0].strip() if what.strip() else ''
        entry['action'] = first_line
        hashes = [{'dimensions': d.strip(), 'md5': _hex(h)} for d, h in DATA_HASH_RE.findall(what)]
        if hashes:
            entry['data_hashes'] = hashes
        cm = CONFIG_HASH_RE.search(what)
        if cm:
            entry['configuration_md5'] = _hex(cm.group(1))
        entries.append(entry)
    self_hash = None
    m = re.search(rb'\$\$ hash MD5\s*\r?\n\$\$ ((?:[0-9A-Fa-f]{2} ?){16})', raw_bytes)
    end = raw_bytes.find(b'##END=')
    if m and end >= 0:
        declared = _hex(m.group(1).decode())
        actual = hashlib.md5(raw_bytes[:end]).hexdigest()
        crlf = b'\r\n' in raw_bytes[:end]
        # TopSpin hashes the text with LF line endings: files stored with CRLF (written or copied
        # on Windows) match only after normalisation (22 of 22 such files in the NP-MRD survey)
        lf = hashlib.md5(raw_bytes[:end].replace(b'\r\n', b'\n')).hexdigest() if crlf else actual
        self_hash = {'declared_md5': declared, 'computed_md5': actual, 'match': declared in (actual, lf),
                     'covers': 'all bytes before "##END=", with LF line endings',
                     'line_endings': 'CRLF' if crlf else 'LF'}
        if crlf:
            self_hash['computed_md5_lf'] = lf
    expected_entries = len(re.findall(r'^\(\s*\d+\s*,', body, re.M))
    warnings = []
    if len(entries) != expected_entries:
        warnings.append(f'parsed {len(entries)} audit entries, found {expected_entries} entry starts')
    return {'header': header, 'columns': columns, 'entries': entries, 'session_markers': markers,
            'self_hash': self_hash, 'warnings': warnings}


def is_jcamp(text):
    return text.lstrip().startswith('##')
