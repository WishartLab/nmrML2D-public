"""Where the numbers of a JCAMP-DX block are, and how they form spectra.

A layout describes one spectrum (or FID) of a block:
  storage      'XYDATA' (##XYDATA= (X++(Y..Y)) table) or 'NTUPLES'
  dimensionality, kind ('spectrum' | 'fid')
  axes         one per dimension, slowest first: symbol, name, units, first, last, size, factor
  components   [{'code': 'R'|'I'|'RR'|'RI'|..., 'table': i} or {'code', 'pages': {'start','stop','step'}}]
  findings     what did not agree while working this out

Component codes follow the Bruker convention: one letter per dimension, the direct dimension (F2)
first: 'RI' = real in F2, imaginary in F1 (Bruker 2ri).

Output orientation (load): Bruker convention, index 0 = the axis 'first' value, with axes always
reported in descending frequency (first = highest ppm, as Bruker OFFSET); data stored in ascending
order are reversed on load and the reversal is recorded.
"""
import math

import numpy as np

from . import asdf, parser

def _f(x):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def block_layouts(block):
    """Layouts of the spectra/FIDs in one block (possibly empty)."""
    out = []
    dtype = (block.get('data_type') or '').upper().replace(' ', '')
    is_fid = 'FID' in dtype
    xy = [(ti, t) for ti, t in enumerate(block['tables']) if t['key'] == 'XYDATA' and t['format']['kind'] == 'xpp']
    if xy:
        # one spectrum; (X++(R..R)) and (X++(I..I)) tables are its real and imaginary components
        lay = _xydata_layout(block, xy[0][0], xy[0][1], is_fid)
        comps, seen = [], set()
        for ti, t in xy:
            code = 'I' if (t['format'].get('ordinate') or '').upper() == 'I' else 'R'
            if code in seen:
                lay['findings'].append({'check': 'one XYDATA table per component', 'ok': False, 'severity': 'warning',
                                        'detail': f'another {code} table on line {t["line"]} is not used'})
                continue
            seen.add(code)
            comps.append(dict(lay['components'][0], code=code, table=ti))
        lay['components'] = sorted(comps, key=lambda c: c['code'] != 'R')
        out.append(lay)
    if block.get('ntuples'):
        lay = _ntuples_layout(block, is_fid)
        if lay:
            out.append(lay)
    return out


def _xydata_layout(block, ti, t, is_fid):
    g = lambda k: parser.to_number(parser.block_value(block, k))
    first, last, n = g('FIRSTX'), g('LASTX'), g('NPOINTS')
    findings = []
    units = (parser.block_value(block, 'XUNITS') or '').upper() or None
    axis = {'symbol': 'X', 'name': 'X', 'units': units, 'first': _f(first), 'last': _f(last),
            'size': n if isinstance(n, int) else None, 'factor': _f(g('XFACTOR')) or 1.0,
            'labels': {'first': '##FIRSTX', 'last': '##LASTX', 'size': '##NPOINTS', 'units': '##XUNITS',
                       'factor': '##XFACTOR'}}
    if g('DELTAX') is not None:
        axis['declared_step'] = _f(g('DELTAX'))
    y = {'factor': _f(g('YFACTOR')) or 1.0, 'units': parser.block_value(block, 'YUNITS'),
         'first': _f(g('FIRSTY')), 'min': _f(g('MINY')), 'max': _f(g('MAXY')),
         'labels': {'factor': '##YFACTOR', 'first': '##FIRSTY', 'min': '##MINY', 'max': '##MAXY'}}
    return {'storage': 'XYDATA', 'dimensionality': 1, 'kind': 'fid' if is_fid else 'spectrum', 'axes': [axis],
            'dependent': y, 'components': [{'code': 'R', 'table': ti, 'expected': axis['size'], 'factor': y['factor']}],
            'findings': findings, 'table_format': t['format_text']}


def _component_letter(var):
    name = (var.get('name') or '').upper()
    sym = (var.get('symbol') or '').upper()
    if 'IMAG' in name or sym == 'I':
        return 'I'
    return 'R'


def _ntuples_layout(block, is_fid):
    nt = block['ntuples']
    vars_ = nt.get('variables') or []
    findings = []
    by_sym = {(v.get('symbol') or '').upper(): v for v in vars_ if v.get('symbol')}
    pages = nt['pages']
    if not pages:
        findings.append({'check': 'an NTUPLES table has pages', 'ok': False, 'detail': 'no ##PAGE= found'})
        return {'storage': 'NTUPLES', 'dimensionality': 0, 'kind': 'none', 'axes': [], 'components': [],
                'findings': findings}
    tabled = [p for p in pages if p.get('table') and p['table']['format']['kind'] == 'xpp']
    if len(tabled) != len(pages):
        findings.append({'check': 'every NTUPLES page holds an (X++(Y..Y)) table', 'ok': False,
                         'detail': f'{len(pages) - len(tabled)} of {len(pages)} pages have no such table'})
    abscissas = {p['table']['format']['abscissa'].upper() for p in tabled}
    absc = by_sym.get(sorted(abscissas)[0]) if abscissas else None
    page_keys = list(pages[0].get('page_variables', {}).keys())
    if len(page_keys) > 1:
        findings.append({'check': 'NTUPLES pages are addressed by one page variable', 'ok': False, 'severity': 'warning',
                         'detail': f'pages are addressed by {page_keys} (3D or higher): stored and parsed, not decoded'})
        return {'storage': 'NTUPLES', 'dimensionality': len(page_keys) + 1, 'kind': 'fid' if is_fid else 'spectrum',
                'axes': [], 'components': [], 'findings': findings, 'ntuples_name': nt.get('name'),
                'page_count': len(pages), 'page_layout': 'not decoded (more than one page variable)'}
    page_sym = page_keys[0].upper() if page_keys else None
    page_var = by_sym.get(page_sym)
    two_d = page_var is not None and (page_var.get('var_type') or '').upper() == 'INDEPENDENT'
    if absc is None:
        findings.append({'check': 'the page tables name a declared abscissa', 'ok': False, 'detail': str(abscissas)})
        return None

    def axis_of(v, role):
        return {'symbol': v.get('symbol'), 'name': v.get('name'), 'units': (v.get('units') or '').upper() or None,
                'first': _f(v.get('first')), 'last': _f(v.get('last')), 'size': v.get('var_dim'),
                'factor': _f(v.get('factor')) or 1.0, 'var_form': v.get('var_form'),
                'per_dimension': v.get('per_dimension') or {}, 'role': role,
                'labels': {'first': '##FIRST', 'last': '##LAST', 'size': '##VAR_DIM', 'units': '##UNITS',
                           'factor': '##FACTOR', 'variable': f'##VAR_NAME {v.get("name")} / ##SYMBOL {v.get("symbol")}'}}

    lay = {'storage': 'NTUPLES', 'kind': 'fid' if is_fid else 'spectrum', 'findings': findings,
           'ntuples_name': nt.get('name'), 'page_count': len(pages)}
    if not two_d:
        lay['dimensionality'] = 1
        lay['axes'] = [axis_of(absc, 'direct')]
        comps, seen = [], {}
        for i, p in enumerate(pages):
            if not p.get('table'):
                continue
            o = by_sym.get(p['table']['format'].get('ordinate', '').upper())
            if o is None:
                findings.append({'check': 'each page ordinate is a declared variable', 'ok': False,
                                 'detail': f'page {i}: {p["table"]["format_text"]}'})
                continue
            code = _component_letter(o)
            if code in seen:
                findings.append({'check': 'one page per component', 'ok': False,
                                 'detail': f'component {code} appears again on page {i}; the first one is used'})
                continue
            seen[code] = i
            comps.append({'code': code, 'pages': {'start': i, 'stop': i + 1, 'step': 1}, 'variable': o.get('name'),
                          'expected': absc.get('var_dim'), 'factor': _f(o.get('factor')) or 1.0,
                          'units': o.get('units'), 'declared_first': _f(o.get('first')),
                          'declared_last': _f(o.get('last')), 'declared_min': _f(o.get('min')),
                          'declared_max': _f(o.get('max'))})
        lay['components'] = sorted(comps, key=lambda c: c['code'] != 'R')
        pv = by_sym.get(page_sym)
        if pv is not None and isinstance(pv.get('var_dim'), int) and pv['var_dim'] != len(pages):
            findings.append({'check': 'number of pages = ##VAR_DIM of the page variable', 'ok': False,
                             'detail': f'{len(pages)} pages, {page_sym} VAR_DIM = {pv["var_dim"]}'})
        return lay

    # 2D: one page per row of the page (F1) dimension
    lay['dimensionality'] = 2
    lay['axes'] = [axis_of(page_var, 'indirect'), axis_of(absc, 'direct')]
    n1 = page_var.get('var_dim')
    ordinates = sorted({p['table']['format'].get('ordinate', '').upper() for p in tabled})
    dep = by_sym.get(ordinates[0]) if ordinates else None
    factor = _f(dep.get('factor')) if dep else None
    base = {'expected': absc.get('var_dim'), 'factor': factor or 1.0, 'units': dep.get('units') if dep else None,
            'variable': dep.get('name') if dep else None, 'declared_min': _f(dep.get('min')) if dep else None,
            'declared_max': _f(dep.get('max')) if dep else None}
    P = len(pages)
    if len(ordinates) > 1:
        # one group of pages per ordinate symbol (e.g. R and I pages)
        comps = []
        for o in ordinates:
            idx = [i for i, p in enumerate(pages) if p.get('table') and p['table']['format'].get('ordinate', '').upper() == o]
            step = idx[1] - idx[0] if len(idx) > 1 else 1
            ov = by_sym.get(o, {})
            comps.append(dict(base, code='R' + _component_letter(ov), pages={'start': idx[0], 'stop': idx[-1] + 1, 'step': step},
                              variable=ov.get('name'), factor=_f(ov.get('factor')) or 1.0))
        lay['components'] = comps
        lay['page_layout'] = 'one page group per ordinate symbol'
    elif isinstance(n1, int) and P == 2 * n1:
        lay['components'] = [dict(base, code='RR', pages={'start': 0, 'stop': P, 'step': 2}),
                             dict(base, code='RI', pages={'start': 1, 'stop': P, 'step': 2})]
        lay['page_layout'] = 'interleaved'
        lay['interleave'] = {'pages': P, 'rows': n1,
                             'reading': 'page 2k = F1-real row k, page 2k+1 = F1-imaginary row k (component RI)',
                             'evidence': 'pending'}
        findings.append({'check': 'number of pages = ##VAR_DIM of the page variable', 'ok': False, 'severity': 'warning',
                         'detail': f'{P} pages for {page_sym} VAR_DIM = {n1}: read as interleaved real/imaginary F1 rows '
                                   '(verified with a Hilbert transform along F1, see interleave evidence)'})
    else:
        stop = P
        if isinstance(n1, int) and P != n1:
            findings.append({'check': 'number of pages = ##VAR_DIM of the page variable', 'ok': False,
                             'detail': f'{P} pages, {page_sym} VAR_DIM = {n1}; the first {min(P, n1)} pages are used'})
            stop = min(P, n1)
        lay['components'] = [dict(base, code='R' + (_component_letter(dep) if dep else 'R'),
                                  pages={'start': 0, 'stop': stop, 'step': 1})]
        lay['page_layout'] = 'one page per row'
    # page order against ##FIRST/##LAST of the page variable (not for interleaved pages: their labels
    # count 2 x VAR_DIM rows)
    if lay.get('page_layout') == 'one page per row':
        lay['page_order'] = _page_order(pages[:lay['components'][0]['pages']['stop']], page_sym, page_var, findings)
    elif lay.get('page_layout') == 'interleaved':
        vals = [p['page_variables'].get(page_keys[0]) for p in pages]
        f1, l1 = _f(page_var.get('first')), _f(page_var.get('last'))
        if all(isinstance(v, (int, float)) for v in vals) and f1 is not None and l1 is not None and n1 and n1 > 1:
            step = (l1 - f1) / (n1 - 1)
            beyond = sum(1 for v in vals if (v - l1) * (1 if step > 0 else -1) > abs(step) * 0.5)
            lay['page_labels'] = {'first': vals[0], 'last': vals[-1], 'beyond_last': beyond,
                                  'note': 'the ##PAGE= values advance by one ##FIRST/##LAST step per page, so they run '
                                          f'past ##LAST on {beyond} pages; the F1 axis is taken from ##FIRST, ##LAST, '
                                          '##VAR_DIM'}
        lay['page_order'] = 'first_to_last'
    else:
        lay['page_order'] = 'first_to_last'
    return lay


def _page_order(pages, sym, var, findings):
    vals = [p.get('page_variables', {}).get(sym) for p in pages]
    vals = [v for v in vals if isinstance(v, (int, float))]
    f, l, n = _f(var.get('first')), _f(var.get('last')), var.get('var_dim')
    if len(vals) != len(pages) or f is None or l is None or not n or n < 2:
        return 'first_to_last'
    step = (l - f) / (n - 1)
    k = len(vals)
    fwd = max(abs(vals[i] - (f + i * step)) for i in range(k)) / abs(step) if step else 0
    rev = max(abs(vals[i] - (l - i * step)) for i in range(k)) / abs(step) if step else 0
    order = 'first_to_last' if fwd <= rev else 'last_to_first'
    dev = min(fwd, rev)
    findings.append({'check': f'##PAGE= {sym} values follow ##FIRST/##LAST/##VAR_DIM', 'ok': dev <= 0.5,
                     'severity': 'info' if dev <= 0.5 else 'warning',
                     'detail': f'pages run {order.replace("_", " ")}; largest deviation {dev:.3g} points'})
    return order


# ---------------------------------------------------------------------------
# Decoding
# ---------------------------------------------------------------------------

def table_lines(lines, data_lines):
    if not data_lines:
        return []
    s, e = data_lines
    return [(n, lines[n - 1]) for n in range(s, e + 1)]


def component_parts(block, layout, comp):
    """[(data_lines, expected_points, abscissa_factor)] for a component, in file order."""
    ax = layout['axes'][-1]
    if 'table' in comp:
        t = block['tables'][comp['table']]
        return [(t['data_lines'], comp.get('expected'), ax.get('factor') or 1.0, t)]
    pages = block['ntuples']['pages']
    pr = comp['pages']
    out = []
    for i in range(pr['start'], pr['stop'], pr['step']):
        t = pages[i]['table']
        out.append((t['data_lines'] if t else None, comp.get('expected'), ax.get('factor') or 1.0, t))
    return out


def decode_component(lines, block, layout, comp, with_info=False):
    """Decoded component in FILE order: 1D -> (n,), 2D -> (rows, n). Values times the factor."""
    rows, infos = [], []
    for data_lines, expected, xf, t in component_parts(block, layout, comp):
        form = None
        vals, info = asdf.decode_xpp(table_lines(lines, data_lines), form=form, expected=expected)
        rows.append(vals)
        infos.append(info)
    factor = comp.get('factor') or 1.0
    if layout['dimensionality'] == 1:
        arr = asdf.to_array(rows[0] if rows else [], factor)
    else:
        n = max((len(r) for r in rows), default=0)
        arr = np.full((len(rows), n), np.nan)
        for i, r in enumerate(rows):
            arr[i, :len(r)] = r
        if factor not in (None, 1, 1.0):
            arr *= float(factor)
    return (arr, infos) if with_info else arr


def orientation(layout):
    """Per axis: (step_in_file, reverse_on_load). Pages/points stored in ascending frequency are
    reversed so that index 0 is the highest frequency (Bruker convention)."""
    out = []
    for i, ax in enumerate(layout['axes']):
        f, l, n = ax.get('first'), ax.get('last'), ax.get('size')
        step = (l - f) / (n - 1) if (f is not None and l is not None and isinstance(n, int) and n > 1) else None
        ascending = step is not None and step > 0
        if ax.get('units') in ('SECONDS', 'SEC', 'S') or layout.get('kind') == 'fid':
            ascending = False           # time axes keep their order
        rev = ascending
        if i == 0 and layout['dimensionality'] == 2 and layout.get('page_order') == 'last_to_first':
            rev = not rev
        out.append({'step_in_file': step, 'reverse_on_load': rev})
    return out


def hilbert_imag(x, axis=0):
    """Imaginary part of the analytic signal along an axis (scipy.signal.hilbert without scipy)."""
    x = np.asarray(x, dtype=float)
    N = x.shape[axis]
    X = np.fft.fft(x, axis=axis)
    h = np.zeros(N)
    if N % 2 == 0:
        h[0] = h[N // 2] = 1
        h[1:N // 2] = 2
    else:
        h[0] = 1
        h[1:(N + 1) // 2] = 2
    shape = [1] * x.ndim
    shape[axis] = N
    return np.imag(np.fft.ifft(X * h.reshape(shape), axis=axis))


def correlation(a, b):
    a = np.asarray(a, float).ravel()
    b = np.asarray(b, float).ravel()
    ok = np.isfinite(a) & np.isfinite(b)
    a, b = a[ok] - a[ok].mean(), b[ok] - b[ok].mean()
    den = math.sqrt(float((a * a).sum()) * float((b * b).sum()))
    return float((a * b).sum() / den) if den else None
