"""JCAMP-DX text -> blocks, labelled data records (LDRs), tables and NTUPLES pages.

Nothing is decoded here except the header values; numeric tables are located (line ranges) so
they can be decoded on demand (asdf.py). The structure is what reader.py stores as a file's
`parsed` content.

Label names are compared after normalisation (JCAMP-DX 5.01, section 4.2: labels are case
insensitive, and blanks, '-', '/' and '_' are ignored): '##DATA TYPE', '##DATATYPE' and
'##data_type' are the same label (key 'DATATYPE'). The label as written is kept.

Block structure: a block starts at ##TITLE= and ends at ##END=. A block whose ##DATA TYPE= is
LINK holds child blocks (##BLOCKS= declares how many); a ##TITLE= inside an open LINK block
starts a child, inside any other open block it means the previous block was never closed.
"""
import base64
import binascii
import hashlib
import re

LDR_RE = re.compile(r'^##([^=]*)=(.*)$')
NORMALISE_RE = re.compile(r'[\s\-/_]')
NUMBER_RE = re.compile(r'^[+-]?(?:\d+\.?\d*|\.\d+)(?:[Ee][+-]?\d+)?$')
XPP_RE = re.compile(r'^\s*\(\s*([A-Za-z0-9]+)\s*\+\+\s*\(\s*([A-Za-z0-9]+)\s*\.\.\s*([A-Za-z0-9]+)\s*\)\s*\)\s*(?:,\s*([^$]*?))?\s*$')
TUPLE_RE = re.compile(r'^\s*\(\s*([A-Za-z0-9,\s]+?)\s*\.\.\s*([A-Za-z0-9,\s]+?)\s*\)\s*(?:,\s*([^$]*?))?\s*$')
PARAMETER_FILE_RE = re.compile(r'^\s*\((.*?),\s*([A-Za-z0-9]+)\s*,\s*(.*)\s*,\s*(\d+)\s*\)\s*$')
METADATA_RE = re.compile(r'^\s*\(\s*([^,]*?)\s*,\s*([A-Za-z0-9]+)\s*\)\s*$')

DATA_LABELS = {'XYDATA', 'XYPOINTS', 'PEAKTABLE', 'PEAKASSIGNMENTS', 'RADATA', 'DATATABLE'}


def normalize_label(label):
    """Label key per JCAMP-DX 5.01: upper case, without blanks, '-', '/', '_'."""
    return NORMALISE_RE.sub('', label).upper()


def split_lines(text):
    """Lines without terminators, and the line-ending style ('LF', 'CRLF', 'CR', 'mixed', 'none').

    str.splitlines() would also split at \\x0b, \\x0c, \\x1c-\\x1e, \\x85 and \\u2028, which can
    occur inside latin-1 text, so only CR and LF are line terminators here."""
    crlf = text.count('\r\n')
    cr = text.count('\r') - crlf
    lf = text.count('\n') - crlf
    kinds = [k for k, c in (('CRLF', crlf), ('CR', cr), ('LF', lf)) if c]
    style = kinds[0] if len(kinds) == 1 else ('none' if not kinds else 'mixed')
    lines = re.split(r'\r\n|\r|\n', text)
    if lines and lines[-1] == '':
        lines.pop()
    if lines and lines[0].startswith('\ufeff'):
        lines[0] = lines[0][1:]                    # byte-order mark (kept in the stored bytes)
    return lines, style


def split_comment(value):
    """('value', 'comment') at the first '$$' (JCAMP-DX: $$ starts a comment anywhere on a line)."""
    i = value.find('$$')
    if i < 0:
        return value.strip(), None
    return value[:i].strip(), value[i + 2:].strip()


def to_number(text):
    """int / float for an AFFN number (Fortran 'D' exponents accepted), else None."""
    if text is None:
        return None
    t = str(text).strip()
    if not t:
        return None
    if NUMBER_RE.match(t):
        return float(t) if any(c in t for c in '.eE') else int(t)
    t2 = t.replace('D', 'E').replace('d', 'e')
    if NUMBER_RE.match(t2):
        return float(t2)
    return None


def split_list(text):
    """Comma-separated NTUPLES list -> stripped items ('' for empty positions)."""
    if text is None:
        return []
    return [p.strip() for p in str(text).split(',')]


def parse_table_format(text):
    """'(X++(Y..Y)), XYDATA' -> {'kind': 'xpp', 'abscissa': 'X', 'ordinate': 'Y', 'mode': 'XYDATA'}."""
    value, comment = split_comment(text or '')
    m = XPP_RE.match(value)
    if m:
        out = {'kind': 'xpp', 'abscissa': m.group(1), 'ordinate': m.group(2), 'mode': (m.group(4) or '').strip() or None}
        if m.group(2) != m.group(3):
            out['warning'] = f'ordinate symbols differ: {m.group(2)}..{m.group(3)}'
        return out
    m = TUPLE_RE.match(value)
    if m:
        syms = m.group(1).replace(',', '').replace(' ', '')
        return {'kind': 'tuples', 'symbols': syms, 'mode': (m.group(3) or '').strip() or None}
    return {'kind': 'unknown', 'text': value}


def _new_block(index, line, parent):
    return {'index': index, 'parent': parent, 'children': [], 'first_line': line, 'end_line': None,
            'closed': False, 'labels': [], 'comments': [], 'tables': [], 'embedded_files': [],
            'ntuples': None}


def parse_text(text):
    """Parse JCAMP-DX text. Returns {'line_count', 'line_ending', 'blocks', 'findings', 'preamble'}."""
    lines, style = split_lines(text)
    blocks, stack, findings, preamble = [], [], [], []
    cur = None            # current label record (dict) receiving continuation lines
    cur_kind = None       # 'label' | 'table' | 'embedded' | 'page_label'
    block = None
    nt = None             # current open NTUPLES dict
    page = None

    def finding(check, detail, line=None, ok=False, severity='warning'):
        f = {'check': check, 'ok': ok, 'severity': severity, 'detail': detail}
        if line is not None:
            f['line'] = line
        findings.append(f)

    def open_block(n, implicit=False):
        nonlocal block, nt, page
        parent = None
        while stack:
            top = stack[-1]
            if _is_link(top):
                parent = top['index']
                break
            finding('every block ends with ##END=', f'block {top["index"]} (line {top["first_line"]}) is not closed before '
                    f'the ##TITLE= on line {n}', n)
            stack.pop()
        b = _new_block(len(blocks), n, parent)
        if implicit:
            finding('a block starts with ##TITLE=', f'data before any ##TITLE= (line {n}); an implicit block was opened', n)
        if parent is not None:
            blocks[parent]['children'].append(b['index'])
        blocks.append(b)
        stack.append(b)
        block, nt, page = b, None, None
        return b

    for idx, line in enumerate(lines):
        n = idx + 1
        if line.startswith('##'):
            m = LDR_RE.match(line)
            if m:
                label, raw = m.group(1), m.group(2)
            else:
                label, raw = line[2:], ''
                finding('labelled data records have the form ##LABEL=value', f'"{line[:60]}" has no "="', n)
            key = normalize_label(label)
            if key == 'TITLE':
                block = open_block(n)
            elif block is None or (block['closed'] and key not in ('END',)):
                block = open_block(n, implicit=True)
            rec = {'label': label, 'key': key, 'line': n, 'raw': raw}
            cur, cur_kind = rec, 'label'
            if key == 'END':
                if stack:
                    b = stack.pop()
                    b['end_line'] = n
                    b['closed'] = True
                    v, c = split_comment(raw)
                    if c:
                        b['end_comment'] = c
                    if b.get('ntuples') is not None and b['ntuples'].get('end_line') is None:
                        finding('##NTUPLES= ends with ##END NTUPLES=', f'block {b["index"]} closes on line {n} inside '
                                'an open NTUPLES table', n)
                    block = stack[-1] if stack else b
                    nt, page = None, None
                else:
                    finding('##END= closes an open block', f'##END= on line {n} without an open block', n)
                cur, cur_kind = None, None
                continue
            if key == 'NTUPLES':
                nt = {'line': n, 'name': split_comment(raw)[0], 'labels': [], 'pages': [], 'end_line': None}
                if block['ntuples'] is not None:
                    finding('one NTUPLES table per block', f'second ##NTUPLES= on line {n}', n)
                    block.setdefault('extra_ntuples', []).append(nt)
                else:
                    block['ntuples'] = nt
                page = None
                continue
            if key == 'ENDNTUPLES':
                if nt is None:
                    finding('##END NTUPLES= closes an NTUPLES table', f'line {n} without an open table', n)
                else:
                    nt['end_line'] = n
                    nt['end_name'] = split_comment(raw)[0]
                nt, page = None, None
                cur, cur_kind = None, None
                continue
            if nt is not None:
                if key == 'PAGE':
                    page = {'line': n, 'page': split_comment(raw)[0], 'labels': [], 'table': None}
                    nt['pages'].append(page)
                    continue
                if page is None:
                    nt['labels'].append(rec)
                    continue
                if key in DATA_LABELS:
                    page['table'] = {'label': label, 'key': key, 'line': n, 'raw': raw, 'data_lines': None}
                    cur, cur_kind = page['table'], 'table'
                    continue
                page['labels'].append(rec)
                continue
            if key in DATA_LABELS:
                t = {'label': label, 'key': key, 'line': n, 'raw': raw, 'data_lines': None}
                block['tables'].append(t)
                cur, cur_kind = t, 'table'
                continue
            block['labels'].append(rec)
            if key == '$PARAMETERFILE':
                e = _embedded_from_label(rec)
                block['embedded_files'].append(e)
                cur, cur_kind = e, 'embedded'
            elif key == '$MNOVAMETADATA':
                m2 = METADATA_RE.match(split_comment(raw)[0])
                e = {'name': m2.group(1) if m2 else 'METADATA', 'encoding': (m2.group(2) if m2 else '').upper(),
                     'label_line': n, 'label': label, 'kind_hint': 'mnova_metadata', 'lines': None}
                block['embedded_files'].append(e)
                cur, cur_kind = e, 'embedded'
            continue

        # non-label lines
        if line.startswith('$$'):
            if cur_kind == 'embedded' and cur.get('encoding') != 'BASE64':
                _extend(cur, n)
            elif cur_kind == 'table':
                _extend(cur, n, 'data_lines')
                cur['comment_lines'] = cur.get('comment_lines', 0) + 1
            elif block is not None:
                block['comments'].append({'line': n, 'text': line[2:].strip()})
                if cur_kind == 'label':
                    cur_kind = 'after_comment'
            else:
                preamble.append({'line': n, 'text': line})
            continue
        if cur_kind == 'table':
            _extend(cur, n, 'data_lines')
        elif cur_kind == 'embedded':
            _extend(cur, n)
            cur['continuation_lines'] = cur.get('continuation_lines', 0) + 1
        elif cur_kind in ('label', 'after_comment') and cur is not None:
            cur['raw'] += '\n' + line
            cur['continuation_lines'] = cur.get('continuation_lines', 0) + 1
        elif line.strip():
            if block is None:
                preamble.append({'line': n, 'text': line})
            else:
                block.setdefault('orphan_lines', []).append(n)
        elif block is None:
            preamble.append({'line': n, 'text': line})

    for b in stack:
        finding('every block ends with ##END=', f'block {b["index"]} (##TITLE= on line {b["first_line"]}) is not closed '
                f'by its own ##END= at the end of the file', b['first_line'])
    if nt is not None and nt.get('end_line') is None:
        finding('##NTUPLES= ends with ##END NTUPLES=', f'the NTUPLES table opened on line {nt["line"]} is never closed',
                nt['line'])
    for b in blocks:
        _finish_block(b, findings)
    if preamble and any(p['text'].strip() for p in preamble):
        finding('the file starts with ##TITLE=', f'{len(preamble)} line(s) before the first block', preamble[0]['line'])
    return {'line_count': len(lines), 'line_ending': style, 'blocks': blocks, 'findings': findings,
            'preamble': preamble[:20]}


def _extend(rec, n, field='lines'):
    r = rec.get(field)
    if r is None:
        rec[field] = [n, n]
    else:
        r[1] = n


def _is_link(block):
    for r in block['labels']:
        if r['key'] == 'DATATYPE':
            return split_comment(r['raw'])[0].upper().replace(' ', '') == 'LINK'
    return False


def _embedded_from_label(rec):
    value = split_comment(rec['raw'])[0]
    m = PARAMETER_FILE_RE.match(value)
    e = {'label': rec['label'], 'label_line': rec['line'], 'lines': None, 'kind_hint': 'parameter_file'}
    if m:
        e.update({'name': m.group(1).strip(), 'encoding': m.group(2).upper(), 'source_path': m.group(3).strip(),
                  'offset': int(m.group(4))})
    else:
        e.update({'name': None, 'encoding': None, 'unparsed_value': value[:200]})
    return e


def _finish_block(b, findings):
    """Typed header values, label lookup, table formats and NTUPLES variables."""
    seen = {}
    for r in b['labels']:
        v, c = split_comment(r['raw'])
        r['value'] = v
        if c is not None:
            r['comment'] = c
        if r['key'] in seen and r['key'] not in ('$PARAMETERFILE', '$MNOVAMETADATA'):
            r['repeat'] = True
        seen.setdefault(r['key'], r)
    b['title'] = _first(b, 'TITLE')
    b['data_type'] = _first(b, 'DATATYPE')
    b['data_class'] = _first(b, 'DATACLASS')
    b['jcamp_version'] = _first(b, 'JCAMPDX')
    bid = to_number(_first(b, 'BLOCKID'))
    b['block_id'] = bid if isinstance(bid, int) else _first(b, 'BLOCKID')
    for t in b['tables']:
        t['format'] = parse_table_format(t['raw'])
        t['format_text'] = split_comment(t['raw'])[0]
    nt = b['ntuples']
    if nt is not None:
        _finish_ntuples(nt, findings)


def _first(b, key):
    for r in b['labels']:
        if r['key'] == key:
            return r['value'] if 'value' in r else split_comment(r['raw'])[0]
    return None


def block_label(block, key, default=None):
    """First label record with this normalised key in a block (or default)."""
    for r in block['labels']:
        if r['key'] == key:
            return r
    return default


def block_value(block, key, default=None):
    r = block_label(block, key)
    return default if r is None else r.get('value', split_comment(r['raw'])[0])


def _finish_ntuples(nt, findings):
    lists = {}
    for r in nt['labels']:
        v, c = split_comment(r['raw'])
        r['value'] = v
        if c is not None:
            r['comment'] = c
        lists.setdefault(r['key'], (r['label'], v))
    names = split_list(lists.get('VARNAME', (None, ''))[1])
    nvar = len(names)
    variables = []
    for i in range(nvar):
        variables.append({'index': i})
    std = {'VARNAME': 'name', 'SYMBOL': 'symbol', 'VARTYPE': 'var_type', 'VARFORM': 'var_form', 'VARDIM': 'var_dim',
           'UNITS': 'units', 'FIRST': 'first', 'LAST': 'last', 'MIN': 'min', 'MAX': 'max', 'FACTOR': 'factor'}
    numeric = {'var_dim', 'first', 'last', 'min', 'max', 'factor'}
    for key, (label, value) in lists.items():
        items = split_list(value)
        field = std.get(key)
        if field is None:
            continue
        if len(items) > nvar:
            findings.append({'check': 'NTUPLES lists have one entry per variable', 'ok': False, 'severity': 'warning',
                             'detail': f'##{label}= has {len(items)} entries for {nvar} variables', 'line': nt['line']})
        for i in range(nvar):
            raw = items[i] if i < len(items) else ''
            if field in numeric:
                variables[i][field] = to_number(raw)
                if raw and variables[i][field] is None:
                    variables[i][field + '_text'] = raw
            else:
                variables[i][field] = raw or None
    # data-type specific per-dimension lists (.NUCLEUS, .OBSERVE FREQUENCY, ...) apply to the
    # independent variables in order (JCAMP-DX 6.00 nD NMR)
    indep = [v for v in variables if (v.get('var_type') or '').upper() == 'INDEPENDENT']
    extra = {}
    for key, (label, value) in lists.items():
        if key in std:
            continue
        items = split_list(value)
        extra[label] = items
        if key.startswith('.'):
            targets = variables if len(items) == nvar and len(indep) != nvar else indep
            if len(items) <= len(targets):
                for v, item in zip(targets, items):
                    v.setdefault('per_dimension', {})[label.strip()] = item
    nt['variables'] = variables
    nt['other_lists'] = extra
    for p in nt['pages']:
        pv = {}
        for part in re.split(r'[,;]', p['page']):
            if '=' in part:
                k, v = part.split('=', 1)
                num = to_number(v)
                pv[k.strip()] = num if num is not None else v.strip()
        p['page_variables'] = pv
        for r in p['labels']:
            v, c = split_comment(r['raw'])
            r['value'] = v
            if c is not None:
                r['comment'] = c
        if p['table'] is not None:
            p['table']['format'] = parse_table_format(p['table']['raw'])
            v, c = split_comment(p['table']['raw'])
            p['table']['format_text'] = v
            if c:
                p['table']['comment'] = c


# ---------------------------------------------------------------------------
# Embedded parameter files (##$PARAMETER FILE= (name, ASCII|BASE64, path, offset))
# ---------------------------------------------------------------------------

def embedded_content(lines, e, charset='utf-8'):
    """Bytes of an embedded file: ASCII content is the following '$$ ' lines without the prefix,
    BASE64 content the following continuation lines decoded. Returns (bytes, problems)."""
    problems = []
    if not e.get('lines'):
        return b'', problems
    s, t = e['lines']
    body = lines[s - 1:t]
    if (e.get('encoding') or '').upper() == 'BASE64':
        payload = ''.join(ln.strip() for ln in body if not ln.startswith('$$'))
        try:
            return base64.b64decode(payload, validate=False), problems
        except (binascii.Error, ValueError) as ex:
            problems.append(f'BASE64 content could not be decoded ({ex})')
            return b'', problems
    out = []
    for ln in body:
        if ln.startswith('$$ '):
            out.append(ln[3:])
        elif ln.startswith('$$'):
            out.append(ln[2:])
        else:
            problems.append('non-comment line inside ASCII content')
            out.append(ln)
    text = '\n'.join(out)
    return text.encode(charset, 'replace'), problems


def sha256(data):
    return hashlib.sha256(data).hexdigest()
